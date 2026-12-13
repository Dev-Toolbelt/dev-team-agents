/**
 * The settings screen's presentation table and its validators — pure, no React, no CLI.
 *
 * The table must describe exactly the keys the framework ships: a key the defaults gain
 * would otherwise land in "Other" as read-only without anyone noticing, and a key described
 * here that the defaults dropped would be dead code. Both directions are checked against
 * `scripts/lib/preferences-defaults.json`, the canonical schema, read from the repo. The
 * one exception is `INERT_KEYS`: shipped keys the app hides on purpose, by name.
 */
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

import { describe, expect, it } from 'vitest';

import {
  FIELDS,
  FIELD_BY_KEY,
  GROUPS,
  INERT_KEYS,
  crossFieldErrors,
  parseDraft,
  validateBranchName,
  validateLanguageTag,
  validateRelativePath,
  type Field,
} from '../src/renderer/preferences/schema.js';
import { CONSENT_KEYS, PREFERENCE_RULES, textProblem, valueProblem } from '../src/shared/preferenceRules.js';

const DEFAULTS = JSON.parse(
  readFileSync(fileURLToPath(new URL('../../scripts/lib/preferences-defaults.json', import.meta.url)), 'utf8'),
) as Record<string, unknown>;

/** `CONSENT_KEYS` as the CLI declares it, read from `prefs.py` so the two lists cannot drift unseen. */
const CLI_CONSENT_KEYS: readonly string[] = (() => {
  const source = readFileSync(fileURLToPath(new URL('../../scripts/lib/devteam/prefs.py', import.meta.url)), 'utf8');
  const tuple = /^CONSENT_KEYS = \(([^)]*)\)/m.exec(source)?.[1];
  if (tuple === undefined) throw new Error('CONSENT_KEYS not found in prefs.py');
  return [...tuple.matchAll(/"([a-z0-9_]+)"/g)].map((match) => match[1]!);
})();

function field(key: string): Field {
  const found = FIELDS.find((candidate) => candidate.key === key);
  if (found === undefined) throw new Error(`no field ${key}`);
  return found;
}

describe('the presentation table matches the shipped defaults', () => {
  it('describes every default key exactly once except the inert ones, and nothing else', () => {
    const described = FIELDS.map((candidate) => candidate.key);
    expect(new Set(described).size).toBe(described.length);
    expect([...described].sort()).toEqual(Object.keys(DEFAULTS).filter((key) => !INERT_KEYS.has(key)).sort());
  });

  it('hides `auto_update`, which does nothing in a bound project, and refuses to write it', () => {
    expect([...INERT_KEYS]).toEqual(['auto_update']);
    for (const key of INERT_KEYS) {
      expect(key in DEFAULTS, key).toBe(true);
      expect(PREFERENCE_RULES[key]?.kind, key).toBe('readonly');
      expect(valueProblem(key, true), key).toContain('read-only');
      expect(CONSENT_KEYS.has(key), key).toBe(false);
    }
  });

  it('has a main-process rule for every default key, and nothing else', () => {
    expect(Object.keys(PREFERENCE_RULES).sort()).toEqual(Object.keys(DEFAULTS).sort());
  });

  it('accepts every shipped default except the read-only one', () => {
    for (const [key, value] of Object.entries(DEFAULTS)) {
      if (PREFERENCE_RULES[key]?.kind === 'readonly') continue;
      expect(valueProblem(key, value as never), key).toBeNull();
    }
  });

  it('puts every field in a declared group, and leaves no group empty', () => {
    const groupIds = new Set(GROUPS.map((group) => group.id));
    for (const candidate of FIELDS) expect(groupIds.has(candidate.group), candidate.key).toBe(true);
    for (const group of GROUPS) expect(FIELDS.some((candidate) => candidate.group === group.id), group.id).toBe(true);
  });

  it('marks exactly the consent keys the app can turn on as consent', () => {
    expect(FIELDS.filter((candidate) => candidate.consent === true).map((candidate) => candidate.key).sort()).toEqual(
      [...CONSENT_KEYS].sort(),
    );
    expect([...CONSENT_KEYS]).toEqual(['telemetry']);
  });

  it('either asks before turning a CLI consent key on or never writes it', () => {
    expect(CLI_CONSENT_KEYS.length).toBeGreaterThan(0);
    for (const key of CLI_CONSENT_KEYS) {
      expect(CONSENT_KEYS.has(key) || PREFERENCE_RULES[key]?.kind === 'readonly', key).toBe(true);
    }
    // And the app asks about nothing the CLI does not treat as consent.
    for (const key of CONSENT_KEYS) expect(CLI_CONSENT_KEYS, key).toContain(key);
  });

  it('ships the context window on auto, the one integer default allowed outside its range', () => {
    expect(DEFAULTS.model_max_tokens).toBe(0);
    expect(field('model_max_tokens').control).toMatchObject({ auto: 0 });
  });

  it('has every integer default inside its own range, so the default is never shown as invalid', () => {
    for (const candidate of FIELDS) {
      if (candidate.control.type !== 'integer') continue;
      const value = DEFAULTS[candidate.key] as number;
      if (candidate.control.auto !== undefined && value === candidate.control.auto) continue;
      expect(value, candidate.key).toBeGreaterThanOrEqual(candidate.control.min);
      expect(value, candidate.key).toBeLessThanOrEqual(candidate.control.max);
    }
  });
});

describe('parsing a draft', () => {
  it('reads grouped digits and enforces the range', () => {
    const tokens = field('model_max_tokens');
    expect(parseDraft(tokens, { kind: 'text', text: '200,000' })).toEqual({ ok: true, value: 200000 });
    expect(parseDraft(tokens, { kind: 'text', text: '999' })).toMatchObject({ ok: false });
    expect(parseDraft(field('session_no_commit_turns'), { kind: 'text', text: '' })).toMatchObject({
      ok: false,
      error: 'Enter a number.',
    });
    expect(parseDraft(field('session_no_commit_turns'), { kind: 'text', text: '1.5' })).toMatchObject({ ok: false });
  });

  it('reads an empty or zero context window as auto, and still refuses a window below the range', () => {
    const tokens = field('model_max_tokens');
    expect(parseDraft(tokens, { kind: 'text', text: '' })).toEqual({ ok: true, value: 0 });
    expect(parseDraft(tokens, { kind: 'text', text: '0' })).toEqual({ ok: true, value: 0 });
    expect(parseDraft(tokens, { kind: 'text', text: '200,000' })).toEqual({ ok: true, value: 200000 });
    expect(parseDraft(tokens, { kind: 'text', text: '500' })).toMatchObject({ ok: false });
  });

  it('turns an empty nullable text into null, and refuses an empty required one', () => {
    expect(parseDraft(field('worktree_base_branch'), { kind: 'text', text: '  ' })).toEqual({ ok: true, value: null });
    expect(parseDraft(field('worktree_path'), { kind: 'text', text: '' })).toMatchObject({ ok: false });
  });

  it('validates a select’s free-text “Other” value', () => {
    expect(parseDraft(field('language'), { kind: 'text', text: 'fr-CA' })).toEqual({ ok: true, value: 'fr-CA' });
    expect(parseDraft(field('language'), { kind: 'text', text: 'French' })).toMatchObject({ ok: false });
  });

  it('passes a chosen value through untouched', () => {
    expect(parseDraft(field('ci_cd_detected'), { kind: 'value', value: false })).toEqual({ ok: true, value: false });
  });
});

describe('validators', () => {
  it('accepts BCP 47 tags and refuses words', () => {
    for (const tag of ['en', 'pt-BR', 'es-419', 'zh-Hant-TW']) expect(validateLanguageTag(tag), tag).toBeNull();
    for (const tag of ['English', 'pt_BR', 'e']) expect(validateLanguageTag(tag), tag).not.toBeNull();
  });

  it('accepts real branch names and refuses what git refuses', () => {
    for (const name of ['main', 'release/2.x', 'feature/a-b_c']) expect(validateBranchName(name), name).toBeNull();
    for (const name of ['-x', 'a b', 'a..b', 'a~1', 'x.lock', 'x/', '/x']) expect(validateBranchName(name), name).not.toBeNull();
  });

  it('keeps the worktree directory inside the project', () => {
    for (const path of ['.worktrees', '.dev-team-agents/worktrees']) expect(validateRelativePath(path), path).toBeNull();
    for (const path of ['/tmp/wt', '~/wt', '../wt', 'a/../../b', 'C:\\wt']) expect(validateRelativePath(path), path).not.toBeNull();
  });

  it('requires the context warning to come before the critical level', () => {
    expect(crossFieldErrors({ context_window_percent_warning: 55, context_window_percent_limit: 60 })).toEqual({});
    const errors = crossFieldErrors({ context_window_percent_warning: 60, context_window_percent_limit: 60 });
    expect(Object.keys(errors).sort()).toEqual(['context_window_percent_limit', 'context_window_percent_warning']);
    // An unparsable partner is its own error; the pair rule does not pile a second one on.
    expect(crossFieldErrors({ context_window_percent_warning: 70, context_window_percent_limit: undefined })).toEqual({});
  });
});

describe('the rules the main process enforces', () => {
  it('refuses a value of the wrong type for its key', () => {
    expect(valueProblem('model_max_tokens', true)).not.toBeNull();
    expect(valueProblem('model_max_tokens', null)).not.toBeNull();
    // 0 is auto; 200000 is an explicit window like any other; the gap between them is not.
    expect(valueProblem('model_max_tokens', 0)).toBeNull();
    expect(valueProblem('model_max_tokens', 200000)).toBeNull();
    expect(valueProblem('model_max_tokens', 500)).not.toBeNull();
    expect(valueProblem('worktree_active', 'true')).not.toBeNull();
    expect(valueProblem('ci_cd_detected', null)).toBeNull();
    expect(valueProblem('qa_browser', null)).toBeNull();
    expect(valueProblem('worktree_path', null)).not.toBeNull();
    expect(valueProblem('not_a_key', 1)).not.toBeNull();
  });

  it('accepts only the listed review gate modes', () => {
    for (const mode of ['ask', 'auto', 'skip']) expect(valueProblem('review_gate_mode', mode), mode).toBeNull();
    for (const bad of ['AUTO', 'never', '', null, 1]) expect(valueProblem('review_gate_mode', bad), String(bad)).not.toBeNull();
  });

  it('accepts only the listed sprint orchestration values', () => {
    for (const value of ['worktree', 'native-forks']) expect(valueProblem('sprint_execution_strategy', value), value).toBeNull();
    for (const value of ['quiet', 'verbose']) expect(valueProblem('sprint_progress_mode', value), value).toBeNull();
    for (const value of ['fork', 'AUTO', '', null, true]) expect(valueProblem('sprint_execution_strategy', value), String(value)).not.toBeNull();
    for (const value of ['silent', 'AUTO', '', null, true]) expect(valueProblem('sprint_progress_mode', value), String(value)).not.toBeNull();
    expect(valueProblem('sprint_max_parallel', 1)).toBeNull();
    expect(valueProblem('sprint_max_parallel', 16)).toBeNull();
    expect(valueProblem('sprint_max_parallel', 0)).not.toBeNull();
    expect(valueProblem('sprint_max_parallel', 17)).not.toBeNull();
  });

  it('refuses text the CLI would read as a literal or as a flag', () => {
    for (const text of ['null', 'None', 'TRUE', '-x', ' padded', 'a'.repeat(201)]) expect(textProblem(text), text).not.toBeNull();
    expect(textProblem('chrome')).toBeNull();
  });
});

describe('hidden preferences', () => {
  it('marks recall_active hidden and no other described key', () => {
    expect(FIELD_BY_KEY.get('recall_active')?.hidden).toBe(true);
    expect(FIELDS.filter((field) => field.hidden === true).map((field) => field.key)).toEqual(['recall_active']);
  });
});
