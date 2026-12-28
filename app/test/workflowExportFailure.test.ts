/** An export that hits its deadline is said in words, for one artifact's zip and for a tool run's results. */
import { mkdir, mkdtemp, realpath, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

const cli = vi.hoisted(() => ({ workflowList: vi.fn(), workflowArtifacts: vi.fn(), workflowHistory: vi.fn(), workflowExport: vi.fn(), workflowExportWritten: vi.fn() }));
vi.mock('electron', () => ({ ipcMain: { handle: vi.fn() } }));
vi.mock('../src/cli/workflowOperations.js', async (importOriginal) => ({ ...(await importOriginal<object>()), ...cli }));

import { createWorkflowHandlers, type WorkflowIpcDeps } from '../src/main/workflowIpc.js';
import { WorkflowSupervisor } from '../src/main/workflowSupervisor.js';

const ok = <T,>(data: T) => ({ ok: true as const, outcome: 'success' as const, data, command: 'devteam', durationMs: 1 });
const timedOut = { ok: false as const, kind: 'timeout' as const, message: 'devteam workflow export did not finish within 300000 ms', exitCode: null, command: 'devteam', durationMs: 300_000 };
const TRANSLATED = { saved: false, cancelled: false, message: 'Saving took too long and was stopped. Try again.' };

let folder: string;
beforeEach(async () => {
  folder = await realpath(await mkdtemp(join(tmpdir(), 'devteam-app-export-')));
  await mkdir(join(folder, 'kit'));
  cli.workflowList.mockResolvedValue(ok({ workflows: [], features: ['history'] }));
  cli.workflowArtifacts.mockResolvedValue(ok({ artifacts: [{ key: 'kit', path: join(folder, 'kit'), kind: 'directory', content: null, files: [] }] }));
  cli.workflowHistory.mockResolvedValue(ok({ runs: [{ run_id: 'r1', workflow: 'logo-kit', path: folder, destination: 'standalone', workspace: true, project_id: null }] }));
  cli.workflowExport.mockResolvedValue(timedOut);
  cli.workflowExportWritten.mockResolvedValue(timedOut);
});
afterEach(() => rm(folder, { recursive: true, force: true }));

function handlers() {
  const deps = {
    context: () => Promise.resolve({ binary: '/x/devteam', cwd: folder }),
    supervisor: new WorkflowSupervisor({ emit: () => undefined, notify: () => undefined, showWindow: () => undefined }),
    showOpenDialog: () => Promise.resolve({ canceled: false, filePaths: [folder] }),
    showSaveDialog: () => Promise.resolve({ canceled: false, filePath: join(folder, 'out.zip') }),
  };
  return createWorkflowHandlers(deps as unknown as WorkflowIpcDeps);
}

describe('an export that times out', () => {
  it('gives the translated message for an artifact zip', async () => {
    const h = handlers();
    await h.chooseWorkflowFolder();
    expect(await h.saveWorkflowArtifactZip(folder, 'logo', 'kit')).toEqual(TRANSLATED);
    expect(cli.workflowExport).toHaveBeenCalledTimes(1);
  });

  it('gives the translated message for the results of a tool run', async () => {
    const h = handlers();
    await h.workflowHistory({});
    expect(await h.saveToolResults(folder, 'logo-kit')).toEqual(TRANSLATED);
    expect(cli.workflowExportWritten).toHaveBeenCalledTimes(1);
  });
});
