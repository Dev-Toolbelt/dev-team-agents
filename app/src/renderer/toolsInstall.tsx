import { toast } from 'sonner';

import { summarizeTools } from '../shared/toolsSummary.js';
import { toastAnswer, toastFailure, toastPartialFailure, toastRefusal, toastResult } from './toasts.js';
import { storeTranslator } from './i18n/languageStore.js';
import { unreachable } from './useOperation.js';

const TOOLS_TOAST_ID = 'tools-install';
const COPIED_TOAST_ID = 'tools-install-copied';
const COPY_FAILED_TOAST_ID = 'tools-install-copy-failed';

/**
 * The toast that carries Copy path has an id of its own, new on every run: Sonner merges props into a
 * toast re-created under a live id, even one whose dismissal is still pending, so a reused id would
 * hand this button and its directory to a later toast.
 */
let pathToastRun = 0;
let pathToastId: string | null = null;

function dismissPathToasts(): void {
  if (pathToastId !== null) toast.dismiss(pathToastId);
  pathToastId = null;
  toast.dismiss(COPIED_TOAST_ID);
  toast.dismiss(COPY_FAILED_TOAST_ID);
}

/** A refused clipboard shows the path, so it can be copied by hand. */
async function copyBinDir(dir: string): Promise<void> {
  const t = storeTranslator();
  try {
    await navigator.clipboard.writeText(dir);
    toast.dismiss(COPY_FAILED_TOAST_ID);
    toastAnswer({ ok: true }, t('projects.path.copied'), '', COPIED_TOAST_ID);
  } catch {
    toast.dismiss(COPIED_TOAST_ID);
    toastRefusal(t('projects.path.copyFailed'), <code className="select-all break-all font-mono">{dir}</code>, COPY_FAILED_TOAST_ID);
  }
}

/**
 * The helper-tool install that follows a bind or a first-run start (ADR-0060). Those commands
 * skip tools so they return quickly; this runs after they have succeeded and reports on its own.
 *
 * It never throws and never changes the caller's result: a tool that cannot be installed is a
 * toast, not a failed bind. A failure stays until closed (`toastFailure`); a bind already done is
 * still done.
 */
export async function runToolsInstall(): Promise<void> {
  dismissPathToasts();
  toast.loading(storeTranslator()('shell.tools.installing'), { id: TOOLS_TOAST_ID });
  try {
    const result = await window.devteam.installTools();
    toast.dismiss(TOOLS_TOAST_ID);
    if (!result.ok) {
      toastFailure(result, TOOLS_TOAST_ID);
      return;
    }
    const outcome = summarizeTools(result.data, storeTranslator());
    if (outcome.kind === 'installed') {
      const dir = outcome.binDir;
      if (dir === undefined) toastResult(result, outcome.title, TOOLS_TOAST_ID);
      else {
        pathToastId = `tools-install-path-${String(++pathToastRun)}`;
        toastResult(result, outcome.title, pathToastId, { label: storeTranslator()('projects.path.copy'), onClick: () => void copyBinDir(dir) });
      }
    } else if (outcome.kind === 'problem') toastPartialFailure(outcome.title, outcome.detail);
  } catch (error) {
    toast.dismiss(TOOLS_TOAST_ID);
    toastFailure(unreachable(error), TOOLS_TOAST_ID);
  }
}
