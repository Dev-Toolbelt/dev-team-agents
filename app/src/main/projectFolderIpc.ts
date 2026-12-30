/**
 * The channel that opens a bound project's own folder in the OS file manager.
 *
 * The renderer names a project id and nothing else: the folder is resolved here from the registry
 * (`resolveProject`), never taken from the renderer. The resolved path is checked to still be a
 * directory (after resolving links) and only that directory is handed to the OS, never a file. An
 * application bundle is a directory too, and opening it would launch it, so on macOS a package is
 * revealed in its parent folder instead.
 */

import { realpath, stat } from 'node:fs/promises';
import { extname, join } from 'node:path';

import { shell } from 'electron';

import { settle } from './accessDenied.js';
import { mainTranslator } from './mainTranslator.js';

import { CHANNELS, type OperationResult, type WorkflowActionAnswer } from '../shared/api.js';

export interface ProjectFolderDeps {
  readonly resolveProject: (projectId: string) => Promise<{ readonly path: string } | OperationResult<never>>;
  /** `shell.openPath`: resolves to an error string, empty on success. */
  readonly openPath: (path: string) => Promise<string>;
  /** `shell.showItemInFolder`: reveals in the parent, never launches. */
  readonly showItemInFolder: (path: string) => void;
  readonly platform: NodeJS.Platform;
}

const PACKAGE_EXTENSIONS = new Set(['.app', '.bundle', '.framework', '.plugin', '.pkg', '.mpkg', '.prefpane', '.workflow', '.action', '.appex', '.xpc']);

async function isPackage(path: string): Promise<boolean> {
  if (PACKAGE_EXTENSIONS.has(extname(path).toLowerCase())) return true;
  return (await stat(join(path, 'Contents', 'Info.plist')).catch(() => null)) !== null;
}

const refused = (message: string): WorkflowActionAnswer => ({ ok: false, message });

export function createProjectFolderHandler(deps: ProjectFolderDeps): (projectId: unknown) => Promise<WorkflowActionAnswer> {
  return async (projectId) => {
    const t = await mainTranslator();
    if (typeof projectId !== 'string' || projectId === '' || projectId.length > 128) {
      return refused(t('dialog.folder.notProject'));
    }
    try {
      const resolved = await deps.resolveProject(projectId);
      if (!('path' in resolved)) return refused(resolved.ok ? t('dialog.folder.notProject') : resolved.message);
      const { value: real, denied } = await settle(realpath(resolved.path));
      if (real === null) return refused(t(denied ? 'dialog.folderDenied' : 'dialog.folder.notOnDisk'));
      const { value: info, denied: infoDenied } = await settle(stat(real));
      if (info === null || !info.isDirectory()) return refused(t(infoDenied ? 'dialog.folderDenied' : 'dialog.folder.notFolder'));
      if (deps.platform === 'darwin' && (await isPackage(real))) {
        deps.showItemInFolder(real);
        return { ok: true };
      }
      const failure = await deps.openPath(real);
      return failure === '' ? { ok: true } : refused(t('dialog.folder.openFailed', { reason: failure }));
    } catch (error) {
      return refused(error instanceof Error ? error.message : String(error));
    }
  };
}

export interface ProjectFolderRegistration {
  readonly handle: (channel: string, listener: (event: never, ...args: unknown[]) => unknown) => void;
  readonly resolveProject: ProjectFolderDeps['resolveProject'];
  readonly openPath?: ProjectFolderDeps['openPath'];
  readonly showItemInFolder?: ProjectFolderDeps['showItemInFolder'];
  readonly platform?: NodeJS.Platform;
}

export function registerProjectFolderIpc(deps: ProjectFolderRegistration): void {
  const open = createProjectFolderHandler({
    resolveProject: deps.resolveProject,
    openPath: deps.openPath ?? ((path) => shell.openPath(path)),
    showItemInFolder: deps.showItemInFolder ?? ((path) => shell.showItemInFolder(path)),
    platform: deps.platform ?? process.platform,
  });
  deps.handle(CHANNELS.openProjectFolder, (_event, projectId) => open(projectId));
}
