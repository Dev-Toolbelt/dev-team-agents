/**
 * The four project icon channels (ADR-0124). Project ids are checked against the registry, as
 * `renameProject` does, before anything is stored or a path is built from them. The picker runs
 * here, so the renderer never names a path; a dropped file arrives as bytes and is checked the
 * same way as a picked one.
 */

import { randomInt } from 'node:crypto';
import { constants } from 'node:fs';
import { open } from 'node:fs/promises';

import type { IpcMain, OpenDialogOptions, OpenDialogReturnValue } from 'electron';

import { CHANNELS } from '../shared/api.js';
import type { MessageKey } from '../shared/i18n/index.js';
import {
  PROJECT_ICON_COLOR_KEYS,
  type ProjectIconAnswer,
  type ProjectIconChoice,
  type ProjectIconColor,
  type ProjectIconFailure,
  type ProjectIcons,
} from '../shared/projectIcons.js';
import { readCapped, type AvatarImage } from './accountAvatar.js';
import { currentMainTranslator } from './mainTranslator.js';
import {
  encodeProjectIcon,
  PROJECT_ICON_MAX_BYTES,
  readProjectImage,
  removeProjectImage,
  writeProjectImage,
  type IconImageProblem,
} from './projectIcons.js';
import { trustedHandler, type RendererTarget } from './security.js';
import { assignProjectIconColors, readSettings } from './settings.js';

export interface ProjectIconIpcDeps {
  readonly ipcMain: Pick<IpcMain, 'handle'>;
  readonly rendererTarget: Pick<RendererTarget, 'indexUrl' | 'devServerOrigin'>;
  readonly userDataDir: string;
  /** The ids the registry knows, or `null` when the project list could not be read. */
  readonly listProjectIds: () => Promise<ReadonlySet<string> | null>;
  /** The native open dialog, over the window that asked. */
  readonly showOpenDialog: (event: never, options: OpenDialogOptions) => Promise<OpenDialogReturnValue>;
  readonly decode: (bytes: Buffer) => AvatarImage;
}

const PROBLEM_MESSAGES: Readonly<Record<IconImageProblem, { readonly reason: ProjectIconFailure['reason']; readonly key: MessageKey }>> = {
  'wrong-type': { reason: 'wrong-type', key: 'dialog.icon.wrongType' },
  'too-large': { reason: 'too-large', key: 'dialog.icon.tooLarge' },
  'too-many-pixels': { reason: 'too-large', key: 'dialog.icon.tooManyPixels' },
  unreadable: { reason: 'unreadable', key: 'dialog.icon.unreadable' },
};

function drawColor(): ProjectIconColor {
  return PROJECT_ICON_COLOR_KEYS[randomInt(PROJECT_ICON_COLOR_KEYS.length)]!;
}

function failure(reason: ProjectIconFailure['reason'], key: MessageKey, vars?: Readonly<Record<string, string>>): ProjectIconFailure {
  return { ok: false, reason, message: currentMainTranslator()(key, vars) };
}

function errorText(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}

function imageFailure(problem: IconImageProblem): ProjectIconFailure {
  return failure(PROBLEM_MESSAGES[problem].reason, PROBLEM_MESSAGES[problem].key);
}

/** The picked file's bytes, read through one handle and never past the size limit. */
async function readPicked(path: string): Promise<Buffer | IconImageProblem> {
  try {
    // O_NONBLOCK: a picked FIFO must not hang the open. Windows has no such flag.
    const handle = await open(path, constants.O_RDONLY | (constants.O_NONBLOCK ?? 0));
    try {
      const stat = await handle.stat();
      if (!stat.isFile()) return 'unreadable';
      if (stat.size > PROJECT_ICON_MAX_BYTES) return 'too-large';
      return (await readCapped(handle)) ?? 'too-large';
    } finally {
      await handle.close().catch(() => undefined);
    }
  } catch {
    return 'unreadable';
  }
}

export function registerProjectIconIpc(deps: ProjectIconIpcDeps): void {
  const handle = (channel: string, listener: Parameters<typeof trustedHandler>[1]): void =>
    deps.ipcMain.handle(channel, trustedHandler(deps.rendererTarget, listener));

  const registered = async (): Promise<ReadonlySet<string> | null> => {
    try {
      return await deps.listProjectIds();
    } catch {
      return null;
    }
  };

  /** The id when the registry knows it, or why it was refused. */
  const checkProject = async (rawId: unknown): Promise<{ readonly ok: true; readonly id: string } | ProjectIconFailure> => {
    if (typeof rawId !== 'string' || rawId === '' || rawId.length > 128) {
      return failure('unknown-project', 'dialog.app.projectUnidentified');
    }
    const known = await registered();
    if (known === null) return failure('unknown-project', 'dialog.icon.projectListUnreadable');
    if (!known.has(rawId)) return failure('unknown-project', 'dialog.app.projectNotBound');
    return { ok: true, id: rawId };
  };

  const iconOf = async (projectId: string): Promise<ProjectIconAnswer> => {
    const colors = await assignProjectIconColors(deps.userDataDir, [projectId], drawColor);
    return { ok: true, icon: { color: colors[projectId]!, image: await readProjectImage(deps.userDataDir, projectId) } };
  };

  const store = async (projectId: string, bytes: Buffer): Promise<ProjectIconAnswer> => {
    const encoded = encodeProjectIcon(deps.decode, bytes);
    if (!encoded.ok) return imageFailure(encoded.problem);
    try {
      await writeProjectImage(deps.userDataDir, projectId, encoded.png);
    } catch (error) {
      return failure('write-failed', 'dialog.icon.notSaved', { reason: errorText(error) });
    }
    return iconOf(projectId);
  };

  handle(CHANNELS.projectIcons, async (_event, rawIds: unknown): Promise<ProjectIcons> => {
    if (!Array.isArray(rawIds)) return {};
    const asked = [...new Set(rawIds.filter((id): id is string => typeof id === 'string'))];
    const known = await registered();
    let colors: Readonly<Record<string, ProjectIconColor>>;
    if (known === null) {
      // Without the registry only ids that were checked when their color was stored are answered.
      const stored = (await readSettings(deps.userDataDir)).projectIconColors;
      colors = Object.fromEntries(asked.filter((id) => Object.hasOwn(stored, id)).map((id) => [id, stored[id]!]));
    } else {
      colors = await assignProjectIconColors(deps.userDataDir, asked.filter((id) => known.has(id)), drawColor);
    }
    const icons = await Promise.all(
      Object.entries(colors).map(async ([id, color]) => [id, { color, image: await readProjectImage(deps.userDataDir, id) }] as const),
    );
    return Object.fromEntries(icons);
  });

  handle(CHANNELS.chooseProjectIcon, async (event, rawId: unknown): Promise<ProjectIconChoice> => {
    const project = await checkProject(rawId);
    if (!project.ok) return project;
    const t = currentMainTranslator();
    const picked = await deps.showOpenDialog(event, {
      title: t('dialog.icon.chooseImage'),
      properties: ['openFile'],
      filters: [{ name: t('dialog.icon.images'), extensions: ['png', 'jpg', 'jpeg'] }],
    });
    const path = picked.filePaths[0];
    if (picked.canceled || path === undefined) return { ok: false, reason: 'cancelled' };
    const bytes = await readPicked(path);
    return typeof bytes === 'string' ? imageFailure(bytes) : store(project.id, bytes);
  });

  handle(CHANNELS.setProjectIcon, async (_event, rawId: unknown, rawBytes: unknown): Promise<ProjectIconAnswer> => {
    const project = await checkProject(rawId);
    if (!project.ok) return project;
    if (!(rawBytes instanceof Uint8Array)) return imageFailure('wrong-type');
    // A view over the same memory: nothing is copied before the size check.
    return store(project.id, Buffer.from(rawBytes.buffer, rawBytes.byteOffset, rawBytes.byteLength));
  });

  handle(CHANNELS.removeProjectIcon, async (_event, rawId: unknown): Promise<ProjectIconAnswer> => {
    const project = await checkProject(rawId);
    if (!project.ok) return project;
    try {
      await removeProjectImage(deps.userDataDir, project.id);
    } catch (error) {
      return failure('write-failed', 'dialog.icon.notRemoved', { reason: errorText(error) });
    }
    return iconOf(project.id);
  });
}
