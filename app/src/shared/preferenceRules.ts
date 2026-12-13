/**
 * What each preference may hold — one table, read by the renderer to validate as the user
 * types and by the main process to refuse a value before any argv exists.
 *
 * Two copies had already diverged once: the ranges lived only in the renderer, so the main
 * process accepted `model_max_tokens = true` (which `_coerce` in `prefs.py` stores as a
 * boolean, because it reads `true`/`false`/`null` before it looks at the default's type)
 * and any out-of-range number. A renderer is not trusted to have validated anything; this
 * table is what the process boundary checks against.
 *
 * Pure, no runtime imports: safe for the main process, the preload and the renderer alike.
 */

import type { PreferenceValue } from './api.js';
import type { MessageKey, Translate } from './i18n/index.js';

export type PreferenceRule =
  | { readonly kind: 'boolean' }
  /** `true`, `false`, or `null` for "not detected yet". */
  | { readonly kind: 'nullable-boolean' }
  | {
      readonly kind: 'integer';
      readonly min: number;
      readonly max: number;
      /** A value outside the range that still means something: "resolve it automatically". */
      readonly auto?: number;
    }
  | { readonly kind: 'choice'; readonly values: readonly string[] }
  | {
      readonly kind: 'text';
      /** `null` is a stored value meaning "ask" or "auto-detect". */
      readonly nullable: boolean;
      readonly validate: (text: string, t?: Translate) => string | null;
    }
  /** Never written from here — a deprecated key, or one with no effect in a bound project. */
  | { readonly kind: 'readonly' };

/**
 * Opt-in keys the app can turn on: doing so needs the user's own confirmation. `prefs.py`'s
 * `CONSENT_KEYS` also lists `auto_update`, which is `readonly` below and so never reaches
 * the confirmation.
 */
export const CONSENT_KEYS: ReadonlySet<string> = new Set(['telemetry']);

// ── text validators ─────────────────────────────────────────────────────────────

/**
 * A validator's message: the English text by default (the main process and the CLI path), or the
 * catalog text when the screen passes its translator.
 */
function say(t: Translate | undefined, key: MessageKey, english: string, vars?: Readonly<Record<string, string | number>>): string {
  return t === undefined ? english : t(key, vars);
}

/**
 * What no stored text may look like, whatever the key: a value `_coerce` would read as a
 * literal instead of text, one `argparse` would read as a flag, or one no field needs.
 */
export function textProblem(text: string, t?: Translate): string | null {
  if (text.trim() === '' || text.trim() !== text) {
    return say(t, 'preferences.problem.emptyOrSpaces', 'This cannot be empty or start or end with spaces.');
  }
  if (text.startsWith('-')) return say(t, 'preferences.problem.noDash', 'This cannot begin with "-".');
  if ([...text].some((char) => char.charCodeAt(0) < 0x20)) {
    return say(t, 'preferences.problem.controlChars', 'This cannot contain control characters.');
  }
  if (['null', 'none', 'true', 'false'].includes(text.toLowerCase())) {
    return say(t, 'preferences.problem.reserved', '"' + text + '" is a reserved word here.', { word: text });
  }
  if (text.length > 200) return say(t, 'preferences.problem.tooLong', 'Keep this under 200 characters.');
  return null;
}

/** BCP 47, loosely: a language subtag and optional region/script subtags (`pt-BR`, `zh-Hant-TW`). */
export function validateLanguageTag(text: string, t?: Translate): string | null {
  return /^[a-z]{2,3}(-[A-Za-z0-9]{2,8})*$/.test(text)
    ? null
    : say(t, 'preferences.problem.languageTag', 'Use a BCP 47 tag such as en, pt-BR or es-419.');
}

/**
 * A branch name `git check-ref-format --branch` would accept, minus the rare cases
 * (`@{`-sequences inside a name) that no base branch ever uses.
 */
export function validateBranchName(text: string, t?: Translate): string | null {
  if (text.startsWith('-')) return say(t, 'preferences.problem.branchDash', 'A branch name cannot begin with "-".');
  if (/\s/.test(text)) return say(t, 'preferences.problem.branchSpaces', 'A branch name cannot contain spaces.');
  if (/[~^:?*[\\]/.test(text)) return say(t, 'preferences.problem.branchChars', 'A branch name cannot contain ~ ^ : ? * [ or \\.');
  if (text.includes('..') || text.includes('//') || text.includes('@{')) {
    return say(t, 'preferences.problem.branchSequences', 'A branch name cannot contain "..", "//" or "@{".');
  }
  if (text.startsWith('/') || text.endsWith('/') || text.endsWith('.') || text.endsWith('.lock')) {
    return say(t, 'preferences.problem.branchEnds', 'A branch name cannot start or end with "/", or end with "." or ".lock".');
  }
  return null;
}

/** A path inside the project: relative, no `..` segment, no home or drive prefix. */
export function validateRelativePath(text: string, t?: Translate): string | null {
  if (text.startsWith('/') || text.startsWith('~') || /^[A-Za-z]:[\\/]/.test(text) || text.startsWith('\\')) {
    return say(t, 'preferences.problem.pathRelative', 'Use a path relative to the project root, e.g. .worktrees.');
  }
  if (text.split(/[\\/]/).some((segment) => segment === '..')) {
    return say(t, 'preferences.problem.pathInside', 'The path must stay inside the project (no "..").');
  }
  if (text.startsWith('-')) return say(t, 'preferences.problem.pathDash', 'A path cannot begin with "-".');
  return null;
}

export function validateBrowserName(text: string, t?: Translate): string | null {
  return /^[A-Za-z0-9][A-Za-z0-9 ._+-]{0,40}$/.test(text) ? null : say(t, 'preferences.problem.browserName', 'Use the browser’s name, e.g. brave.');
}

// ── the table ───────────────────────────────────────────────────────────────────

export const PREFERENCE_RULES: Readonly<Record<string, PreferenceRule>> = Object.freeze({
  language: { kind: 'text', nullable: false, validate: validateLanguageTag },
  /** No effect in a bound project (ADR-0071): the hook only notifies; the app's update banner runs `devteam update` (ADR-0078). */
  auto_update: { kind: 'readonly' },
  update_check_interval_hours: { kind: 'integer', min: 1, max: 720 },
  telemetry: { kind: 'boolean' },
  /** `0` is auto: the window of the model that runs (scripts/lib/devteam/model_context.py). */
  model_max_tokens: { kind: 'integer', min: 1000, max: 10_000_000, auto: 0 },
  context_window_percent_warning: { kind: 'integer', min: 1, max: 100 },
  context_window_percent_limit: { kind: 'integer', min: 1, max: 100 },
  session_no_commit_turns: { kind: 'integer', min: 1, max: 200 },
  session_summary_max_days: { kind: 'integer', min: 1, max: 3650 },
  session_summary_max_entries: { kind: 'integer', min: 1, max: 1000 },
  docs_stale_after_days: { kind: 'integer', min: 1, max: 3650 },
  auto_learn_before_commit: { kind: 'boolean' },
  worktree_active: { kind: 'boolean' },
  worktree_base_branch: { kind: 'text', nullable: true, validate: validateBranchName },
  worktree_path: { kind: 'text', nullable: false, validate: validateRelativePath },
  worktree_commit_action: { kind: 'choice', values: ['ask', 'finalize', 'rebase', 'commit-only'] },
  worktree_docker_isolate: { kind: 'boolean' },
  sprint_execution_strategy: { kind: 'choice', values: ['worktree', 'native-forks'] },
  sprint_max_parallel: { kind: 'integer', min: 1, max: 16 },
  sprint_progress_mode: { kind: 'choice', values: ['quiet', 'verbose'] },
  suppress_notifications: { kind: 'boolean' },
  review_gate_mode: { kind: 'choice', values: ['ask', 'auto', 'skip'] },
  qa_browser: { kind: 'text', nullable: true, validate: validateBrowserName },
  ci_cd_detected: { kind: 'nullable-boolean' },
  recall_active: { kind: 'boolean' },
  check_active: { kind: 'boolean' },
  repair_hints_active: { kind: 'boolean' },
  branch_overlap_active: { kind: 'boolean' },
  orchestrator_default: { kind: 'boolean' },
});

/** The range of an integer key, for the renderer's controls. Throws on a non-integer key: a table error. */
export function integerRange(key: string): { readonly min: number; readonly max: number; readonly auto?: number } {
  const rule = PREFERENCE_RULES[key];
  if (rule === undefined || rule.kind !== 'integer') throw new Error(`${key} is not an integer preference`);
  return rule.auto === undefined ? { min: rule.min, max: rule.max } : { min: rule.min, max: rule.max, auto: rule.auto };
}

/**
 * Why `value` may not be written to `key`, or `null`. The message is shown to the user as-is: English
 * by default (the CLI path), or the catalog text when the caller passes its translator.
 */
export function valueProblem(key: string, value: PreferenceValue, t?: Translate): string | null {
  const rule = PREFERENCE_RULES[key];
  if (rule === undefined) {
    return say(t, 'preferences.problem.unknownKey', `\`${key}\` is not a preference this app edits.`, { key });
  }
  switch (rule.kind) {
    case 'readonly':
      return say(t, 'preferences.problem.readOnly', `\`${key}\` is read-only here.`, { key });
    case 'boolean':
      return typeof value === 'boolean' ? null : say(t, 'preferences.problem.onOrOff', `\`${key}\` must be on or off.`, { key });
    case 'nullable-boolean':
      return value === null || typeof value === 'boolean'
        ? null
        : say(t, 'preferences.problem.yesNoAuto', `\`${key}\` must be yes, no or auto-detect.`, { key });
    case 'integer':
      if (typeof value !== 'number' || !Number.isInteger(value)) {
        return say(t, 'preferences.problem.wholeNumber', `\`${key}\` must be a whole number.`, { key });
      }
      if (rule.auto !== undefined && value === rule.auto) return null;
      return value >= rule.min && value <= rule.max
        ? null
        : say(t, 'preferences.problem.between', `\`${key}\` must be between ${rule.min} and ${rule.max}.`, { key, min: rule.min, max: rule.max });
    case 'choice': {
      const values = rule.values.join(', ');
      return typeof value === 'string' && rule.values.includes(value)
        ? null
        : say(t, 'preferences.problem.oneOf', `\`${key}\` must be one of: ${values}.`, { key, values });
    }
    case 'text': {
      if (value === null) {
        return rule.nullable ? null : say(t, 'preferences.problem.cannotBeEmpty', `\`${key}\` cannot be empty.`, { key });
      }
      if (typeof value !== 'string') return say(t, 'preferences.problem.mustBeText', `\`${key}\` must be text.`, { key });
      return textProblem(value, t) ?? rule.validate(value, t);
    }
  }
}
