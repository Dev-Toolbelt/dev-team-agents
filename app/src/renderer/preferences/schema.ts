/**
 * How the settings screen presents each preference: group, control, validation, unit.
 *
 * Every text here is a catalog key (`MessageKey`), never a sentence: the screen resolves it with
 * `useT()` when it renders, so a language switch updates it. Preference keys and stored values
 * are never translated.
 *
 * **Presentation only.** The canonical schema — which keys exist and their defaults — is
 * `scripts/lib/preferences-defaults.json`, read by the CLI and returned by `prefs list`. A
 * key `prefs list` returns that is not described here is still shown, as a read-only row
 * under "Other", so a key added to the framework before this table learns about it is
 * visible rather than silently dropped. A key described here that `prefs list` does not
 * return is not rendered at all, and neither is a described key marked `hidden`.
 *
 * No React in this file: the validators are exercised directly by `test/preferences.test.ts`.
 */

import type { PreferenceValue } from '../../shared/api.js';
import { createTranslator, type MessageKey, type Translate } from '../../shared/i18n/index.js';
import {
  integerRange,
  textProblem,
  validateBranchName,
  validateBrowserName,
  validateLanguageTag,
  validateRelativePath,
} from '../../shared/preferenceRules.js';
import { formatNumber, regionalLocale, ungroupDigits } from '../i18n/format.js';

// The validators live beside the rules the main process enforces; re-exported so the
// screen and its tests have one import path for presentation concerns.
export { validateBranchName, validateBrowserName, validateLanguageTag, validateRelativePath };

export type GroupId = 'general' | 'context' | 'memory' | 'worktrees' | 'notifications' | 'qa';

export interface Group {
  readonly id: GroupId;
  readonly title: MessageKey;
  readonly description: MessageKey;
}

export const GROUPS: readonly Group[] = [
  { id: 'general', title: 'preferences.group.general.title', description: 'preferences.group.general.description' },
  {
    id: 'context',
    title: 'preferences.group.context.title',
    description: 'preferences.group.context.description',
  },
  { id: 'memory', title: 'preferences.group.memory.title', description: 'preferences.group.memory.description' },
  { id: 'worktrees', title: 'preferences.group.worktrees.title', description: 'preferences.group.worktrees.description' },
  { id: 'notifications', title: 'preferences.group.notifications.title', description: 'preferences.group.notifications.description' },
  { id: 'qa', title: 'preferences.group.qa.title', description: 'preferences.group.qa.description' },
];

export interface ChoiceOption {
  /** `null` is a real value here: it is what "ask" or "auto-detect" is stored as. */
  readonly value: string | null;
  readonly label: MessageKey;
  readonly description?: MessageKey;
}

export type Control =
  | { readonly type: 'switch' }
  | {
      readonly type: 'integer';
      readonly min: number;
      readonly max: number;
      readonly unit: MessageKey;
      /** Group digits as you type (`200,000`). Only for values large enough to misread. */
      readonly grouped?: boolean;
      readonly presets?: readonly { readonly label: MessageKey; readonly value: number }[];
      /** The stored value meaning "automatic"; an empty input writes it. */
      readonly auto?: number;
    }
  /** A fixed list rendered as a `<select>`, optionally with a free-text "Other…". */
  | {
      readonly type: 'select';
      readonly options: readonly ChoiceOption[];
      readonly other?: { readonly label: MessageKey; readonly placeholder: MessageKey; readonly validate: (text: string, t?: Translate) => string | null };
    }
  /** A short fixed list rendered as radio cards, each with its consequence. */
  | { readonly type: 'cards'; readonly options: readonly ChoiceOption[] }
  /** Free text where empty means `null` — the "Auto-detect" state. */
  | {
      readonly type: 'text';
      readonly placeholder: MessageKey;
      readonly nullable: boolean;
      readonly validate: (text: string, t?: Translate) => string | null;
    }
  | { readonly type: 'readonly'; readonly reason: MessageKey };

export interface Field {
  readonly key: string;
  readonly group: GroupId;
  readonly label: MessageKey;
  readonly help: MessageKey;
  readonly control: Control;
  /** Never rendered: not in its group, and not under "Other" either. What a stored value still does is up to its reader (the recall hook ignores `recall_active: false`, ADR-0048). */
  readonly hidden?: boolean;
  /**
   * A consent key the app can turn on (`CONSENT_KEYS` in `shared/preferenceRules.ts`): off
   * until someone explicitly opts in. `prefs.py` also lists `auto_update`; see `INERT_KEYS`.
   */
  readonly consent?: boolean;
  /** Dimmed with this note while the named switch is off. Still editable. */
  readonly dependsOn?: { readonly key: string; readonly note: MessageKey };
}

// ── the table ───────────────────────────────────────────────────────────────────

export const FIELDS: readonly Field[] = [
  // General
  {
    key: 'language',
    group: 'general',
    label: 'preferences.field.language.label',
    help: 'preferences.field.language.help',
    control: {
      type: 'select',
      options: [
        { value: 'en', label: 'preferences.option.english' },
        { value: 'pt-BR', label: 'preferences.option.portuguese' },
        { value: 'es', label: 'preferences.option.spanish' },
      ],
      other: { label: 'preferences.option.other', placeholder: 'preferences.placeholder.languageTag', validate: validateLanguageTag },
    },
  },
  {
    key: 'update_check_interval_hours',
    group: 'general',
    label: 'preferences.field.update_check_interval_hours.label',
    help: 'preferences.field.update_check_interval_hours.help',
    control: { type: 'integer', ...integerRange('update_check_interval_hours'), unit: 'preferences.unit.hours', presets: [{ label: 'preferences.preset.daily', value: 24 }, { label: 'preferences.preset.weekly', value: 168 }] },
  },
  {
    key: 'telemetry',
    group: 'general',
    label: 'preferences.field.telemetry.label',
    help: 'preferences.field.telemetry.help',
    consent: true,
    control: { type: 'switch' },
  },
  {
    key: 'orchestrator_default',
    group: 'general',
    label: 'preferences.field.orchestrator_default.label',
    help: 'preferences.field.orchestrator_default.help',
    control: { type: 'switch' },
  },

  // Context & session
  {
    key: 'model_max_tokens',
    group: 'context',
    label: 'preferences.field.model_max_tokens.label',
    help: 'preferences.field.model_max_tokens.help',
    control: {
      type: 'integer',
      ...integerRange('model_max_tokens'),
      unit: 'preferences.unit.tokens',
      grouped: true,
      presets: [
        { label: 'preferences.preset.auto', value: 0 },
        { label: 'preferences.preset.200k', value: 200_000 },
        { label: 'preferences.preset.1m', value: 1_000_000 },
      ],
    },
  },
  {
    key: 'context_window_percent_warning',
    group: 'context',
    label: 'preferences.field.context_window_percent_warning.label',
    help: 'preferences.field.context_window_percent_warning.help',
    control: { type: 'integer', ...integerRange('context_window_percent_warning'), unit: 'preferences.unit.percent' },
  },
  {
    key: 'context_window_percent_limit',
    group: 'context',
    label: 'preferences.field.context_window_percent_limit.label',
    help: 'preferences.field.context_window_percent_limit.help',
    control: { type: 'integer', ...integerRange('context_window_percent_limit'), unit: 'preferences.unit.percent' },
  },
  {
    key: 'session_no_commit_turns',
    group: 'context',
    label: 'preferences.field.session_no_commit_turns.label',
    help: 'preferences.field.session_no_commit_turns.help',
    control: { type: 'integer', ...integerRange('session_no_commit_turns'), unit: 'preferences.unit.turns' },
  },
  {
    key: 'recall_active',
    group: 'context',
    label: 'preferences.field.recall_active.label',
    hidden: true,
    help: 'preferences.field.recall_active.help',
    control: { type: 'switch' },
  },
  {
    key: 'check_active',
    group: 'context',
    label: 'preferences.field.check_active.label',
    help: 'preferences.field.check_active.help',
    control: { type: 'switch' },
  },
  {
    key: 'repair_hints_active',
    group: 'context',
    label: 'preferences.field.repair_hints_active.label',
    help: 'preferences.field.repair_hints_active.help',
    control: { type: 'switch' },
  },
  {
    key: 'branch_overlap_active',
    group: 'context',
    label: 'preferences.field.branch_overlap_active.label',
    help: 'preferences.field.branch_overlap_active.help',
    control: { type: 'switch' },
  },

  // Memory & docs
  {
    key: 'session_summary_max_days',
    group: 'memory',
    label: 'preferences.field.session_summary_max_days.label',
    help: 'preferences.field.session_summary_max_days.help',
    control: { type: 'integer', ...integerRange('session_summary_max_days'), unit: 'preferences.unit.days' },
  },
  {
    key: 'session_summary_max_entries',
    group: 'memory',
    label: 'preferences.field.session_summary_max_entries.label',
    help: 'preferences.field.session_summary_max_entries.help',
    control: { type: 'integer', ...integerRange('session_summary_max_entries'), unit: 'preferences.unit.entries' },
  },
  {
    key: 'docs_stale_after_days',
    group: 'memory',
    label: 'preferences.field.docs_stale_after_days.label',
    help: 'preferences.field.docs_stale_after_days.help',
    control: { type: 'integer', ...integerRange('docs_stale_after_days'), unit: 'preferences.unit.days' },
  },
  {
    key: 'auto_learn_before_commit',
    group: 'memory',
    label: 'preferences.field.auto_learn_before_commit.label',
    help: 'preferences.field.auto_learn_before_commit.help',
    control: { type: 'switch' },
  },

  // Worktrees
  {
    key: 'worktree_active',
    group: 'worktrees',
    label: 'preferences.field.worktree_active.label',
    help: 'preferences.field.worktree_active.help',
    control: { type: 'switch' },
  },
  {
    key: 'worktree_base_branch',
    group: 'worktrees',
    label: 'preferences.field.worktree_base_branch.label',
    help: 'preferences.field.worktree_base_branch.help',
    dependsOn: { key: 'worktree_active', note: 'preferences.note.worktreesOn' },
    control: { type: 'text', placeholder: 'preferences.placeholder.baseBranch', nullable: true, validate: validateBranchName },
  },
  {
    key: 'worktree_path',
    group: 'worktrees',
    label: 'preferences.field.worktree_path.label',
    help: 'preferences.field.worktree_path.help',
    dependsOn: { key: 'worktree_active', note: 'preferences.note.worktreesOn' },
    control: { type: 'text', placeholder: 'preferences.placeholder.worktreeDir', nullable: false, validate: validateRelativePath },
  },
  {
    key: 'worktree_commit_action',
    group: 'worktrees',
    label: 'preferences.field.worktree_commit_action.label',
    help: 'preferences.field.worktree_commit_action.help',
    dependsOn: { key: 'worktree_active', note: 'preferences.note.worktreesOn' },
    control: {
      type: 'cards',
      options: [
        { value: 'ask', label: 'preferences.option.askEachTime', description: 'preferences.option.commitAction.ask.description' },
        { value: 'finalize', label: 'preferences.option.commitAction.finalize.label', description: 'preferences.option.commitAction.finalize.description' },
        { value: 'rebase', label: 'preferences.option.commitAction.rebase.label', description: 'preferences.option.commitAction.rebase.description' },
        { value: 'commit-only', label: 'preferences.option.commitAction.commitOnly.label', description: 'preferences.option.commitAction.commitOnly.description' },
      ],
    },
  },
  {
    key: 'worktree_docker_isolate',
    group: 'worktrees',
    label: 'preferences.field.worktree_docker_isolate.label',
    help: 'preferences.field.worktree_docker_isolate.help',
    dependsOn: { key: 'worktree_active', note: 'preferences.note.worktreesOn' },
    control: { type: 'switch' },
  },
  {
    key: 'sprint_execution_strategy',
    group: 'worktrees',
    label: 'preferences.field.sprint_execution_strategy.label',
    help: 'preferences.field.sprint_execution_strategy.help',
    control: {
      type: 'cards',
      options: [
        { value: 'worktree', label: 'preferences.option.sprintStrategy.worktree.label', description: 'preferences.option.sprintStrategy.worktree.description' },
        { value: 'native-forks', label: 'preferences.option.sprintStrategy.nativeForks.label', description: 'preferences.option.sprintStrategy.nativeForks.description' },
      ],
    },
  },
  {
    key: 'sprint_max_parallel',
    group: 'worktrees',
    label: 'preferences.field.sprint_max_parallel.label',
    help: 'preferences.field.sprint_max_parallel.help',
    control: { type: 'integer', ...integerRange('sprint_max_parallel'), unit: 'preferences.unit.sprints' },
  },
  {
    key: 'sprint_progress_mode',
    group: 'worktrees',
    label: 'preferences.field.sprint_progress_mode.label',
    help: 'preferences.field.sprint_progress_mode.help',
    control: {
      type: 'cards',
      options: [
        { value: 'quiet', label: 'preferences.option.sprintProgress.quiet.label', description: 'preferences.option.sprintProgress.quiet.description' },
        { value: 'verbose', label: 'preferences.option.sprintProgress.verbose.label', description: 'preferences.option.sprintProgress.verbose.description' },
      ],
    },
  },
  // Notifications
  {
    key: 'suppress_notifications',
    group: 'notifications',
    label: 'preferences.field.suppress_notifications.label',
    help: 'preferences.field.suppress_notifications.help',
    control: { type: 'switch' },
  },

  // Review, QA & CI
  {
    key: 'review_gate_mode',
    group: 'qa',
    label: 'preferences.field.review_gate_mode.label',
    help: 'preferences.field.review_gate_mode.help',
    control: {
      type: 'cards',
      options: [
        { value: 'ask', label: 'preferences.option.askEachTime', description: 'preferences.option.review.ask.description' },
        { value: 'auto', label: 'preferences.option.review.auto.label', description: 'preferences.option.review.auto.description' },
        { value: 'skip', label: 'preferences.option.review.skip.label', description: 'preferences.option.review.skip.description' },
      ],
    },
  },
  {
    key: 'qa_browser',
    group: 'qa',
    label: 'preferences.field.qa_browser.label',
    help: 'preferences.field.qa_browser.help',
    control: {
      type: 'select',
      options: [
        { value: null, label: 'preferences.option.askFirstUse' },
        { value: 'chrome', label: 'preferences.option.chrome' },
        { value: 'chromium', label: 'preferences.option.chromium' },
        { value: 'firefox', label: 'preferences.option.firefox' },
        { value: 'safari', label: 'preferences.option.safari' },
        { value: 'edge', label: 'preferences.option.edge' },
      ],
      other: { label: 'preferences.option.other', placeholder: 'preferences.placeholder.browserName', validate: validateBrowserName },
    },
  },
  {
    key: 'ci_cd_detected',
    group: 'qa',
    label: 'preferences.field.ci_cd_detected.label',
    help: 'preferences.field.ci_cd_detected.help',
    control: {
      type: 'select',
      options: [
        { value: null, label: 'preferences.option.autoDetect' },
        { value: 'true', label: 'preferences.option.ciPresent' },
        { value: 'false', label: 'preferences.option.ciAbsent' },
      ],
    },
  },
];

/** `ci_cd_detected` is the one select whose stored values are booleans, not strings. */
/**
 * Keys the framework still writes into `preferences.json` but no longer reads. Not shown at
 * all: listing them under "other keys" would offer a setting that does nothing. The main
 * process keeps refusing writes to them (`PREFERENCE_RULES` marks them `readonly`).
 */
export const RETIRED_KEYS: ReadonlySet<string> = new Set(['transcript_multiplier']);

/**
 * Keys the framework still ships and a v2 install still reads, but that do nothing in a
 * bound project — the only kind this app manages. `auto_update`: the session-start hook
 * only notifies there, whatever the key says (ADR-0071). Not shown, for the same reason as
 * a retired key, and `PREFERENCE_RULES` marks them `readonly` so nothing writes them either.
 */
export const INERT_KEYS: ReadonlySet<string> = new Set(['auto_update']);

export const BOOLEAN_SELECT_KEYS: ReadonlySet<string> = new Set(['ci_cd_detected']);

export const FIELD_BY_KEY: ReadonlyMap<string, Field> = new Map(FIELDS.map((field) => [field.key, field]));

// ── parsing a draft ─────────────────────────────────────────────────────────────

/**
 * What a control holds while the user edits. Numbers and text are kept as the typed
 * string so a half-typed value (`2,00`) is not rewritten under the cursor.
 */
export type DraftInput =
  | { readonly kind: 'value'; readonly value: PreferenceValue }
  | { readonly kind: 'text'; readonly text: string };

export type Parsed = { readonly ok: true; readonly value: PreferenceValue } | { readonly ok: false; readonly error: string };

/** Digits only, with the grouping the field displays. Anything else is left for the validator. */
export function formatInteger(value: number, grouped: boolean): string {
  return grouped ? formatNumber(value, regionalLocale()) : String(value);
}

/** `t` defaults to English for callers that have no screen to translate for; every screen passes its own. */
export function parseDraft(field: Field, input: DraftInput, t: Translate = createTranslator('en')): Parsed {
  const { control } = field;
  if (input.kind === 'value') return { ok: true, value: input.value };
  const text = input.text.trim();

  if (control.type === 'integer') {
    const digits = ungroupDigits(text, regionalLocale());
    if (digits === '' && control.auto !== undefined) return { ok: true, value: control.auto };
    if (digits === '') return { ok: false, error: t('preferences.validation.enterNumber') };
    if (!/^\d+$/.test(digits)) return { ok: false, error: t('preferences.validation.wholeNumbers') };
    const value = Number(digits);
    if (control.auto !== undefined && value === control.auto) return { ok: true, value };
    if (value < control.min || value > control.max) {
      return {
        ok: false,
        error: t('preferences.validation.between', {
          min: formatInteger(control.min, control.grouped === true),
          max: formatInteger(control.max, control.grouped === true),
          unit: t(control.unit),
        }),
      };
    }
    return { ok: true, value };
  }

  if (control.type === 'text') {
    if (text === '') return control.nullable ? { ok: true, value: null } : { ok: false, error: t('preferences.validation.notEmpty') };
    const error = textProblem(text, t) ?? control.validate(text, t);
    return error === null ? { ok: true, value: text } : { ok: false, error };
  }

  if (control.type === 'select' && control.other !== undefined) {
    if (text === '') return { ok: false, error: t('preferences.validation.enterValueOrPick') };
    const error = textProblem(text, t) ?? control.other.validate(text, t);
    return error === null ? { ok: true, value: text } : { ok: false, error };
  }

  return { ok: true, value: text };
}

/**
 * Rules that span two fields. Returned per key so each message sits under the field it
 * is about; both fields of a pair get it, since editing either one fixes it.
 */
export function crossFieldErrors(
  values: Readonly<Record<string, PreferenceValue | undefined>>,
  t: Translate = createTranslator('en'),
): Record<string, string> {
  const errors: Record<string, string> = {};
  const warning = values['context_window_percent_warning'];
  const limit = values['context_window_percent_limit'];
  if (typeof warning === 'number' && typeof limit === 'number' && warning >= limit) {
    errors['context_window_percent_warning'] = t('preferences.validation.warningBeforeCritical');
    errors['context_window_percent_limit'] = t('preferences.validation.criticalAboveWarning');
  }
  return errors;
}

/** Deep enough for every value `prefs set` can store. */
export function sameValue(left: unknown, right: unknown): boolean {
  if (Array.isArray(left) || Array.isArray(right)) return JSON.stringify(left) === JSON.stringify(right);
  return left === right;
}
