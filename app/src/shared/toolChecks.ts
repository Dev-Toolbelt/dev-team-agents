/**
 * The failed preflight checks of a tool's destination, in the app's language. A check is recognised by its `id` and
 * the CLI's `reason` code, never by its English sentences (ADR-0014 § 2). One with no `reason` (an older CLI), or
 * one this app does not know, shows what the CLI wrote.
 */

import type { WorkflowCheck } from './api.js';
import type { Translate } from './i18n/index.js';

/** What the request asked about: the check names neither. */
export interface CheckedDestination {
  readonly folder: string;
  readonly provider: string | null;
}

/** `checks` is the whole answer: a folder that is neither bound nor a git repository is told to `git init` first. */
export function localizeToolCheck(check: WorkflowCheck, checks: readonly WorkflowCheck[], { folder, provider }: CheckedDestination, t: Translate): WorkflowCheck {
  if (check.ok) return check;
  if (check.id === 'folder' && check.reason === 'unbound') {
    const noGit = checks.some((entry) => entry.id === 'git' && entry.reason === 'no-git');
    return {
      ...check,
      message: t('dialog.toolCheck.unbound', { path: folder }),
      fix: t(noGit ? 'dialog.toolCheck.unboundFixGit' : 'dialog.toolCheck.unboundFix'),
      command: `devteam bind "${folder}"`,
    };
  }
  if (check.id === 'git' && check.reason === 'no-git') {
    return { ...check, message: t('dialog.toolCheck.noGit', { path: folder }), fix: t('dialog.toolCheck.noGitFix') };
  }
  if (check.id === 'provider-bound' && check.reason === 'provider-unbound' && provider !== null) {
    return { ...check, message: t('dialog.toolCheck.providerUnbound', { provider }), fix: t('dialog.toolCheck.providerUnboundFix') };
  }
  return check;
}
