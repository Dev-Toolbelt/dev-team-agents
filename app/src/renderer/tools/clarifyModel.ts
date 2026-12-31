/**
 * The state of a tool's pre-run check on the intake screen (ADR-0120, S22 to S30), as pure functions.
 *
 * One check is a read-only session that asks what the tool would otherwise stop on. The intake holds
 * its result only for the inputs it was asked about: the tool, the AI tool, the options and the
 * client files (`clarifyKey`). The answers travel with it. A change of any of the four discards the
 * result (`stale`) and the next Start asks again.
 *
 * Nothing here talks to main; the screen drives the calls and feeds their outcomes back in.
 */

import type { RepairKind, ToolClarifyAnswers, ToolClarifyItem, ToolClarifyOutcome, ToolClarifyQuestion } from '../../shared/api.js';
import { CLARIFY_ROUND_CAP, hasMarker, plainAnswer } from '../../shared/clarify.js';

export type ClarifyPhase = 'idle' | 'checking' | 'clear' | 'questions' | 'rechecking' | 'cap-reached' | 'failed' | 'cancelled' | 'stale';

/** One question as the intake shows it: the CLI's numbered question and the text in its field. */
export interface ClarifyField {
  readonly id: string;
  readonly step: string;
  readonly n: number;
  readonly text: string;
  readonly recommended: string | null;
  readonly answer: string;
}

export interface ClarifyFailure {
  /** The session's own explanation, when the CLI sent one. */
  readonly answer?: string;
  readonly message: string;
  /** The command that signs in to the AI tool, when sign-in is the cause. */
  readonly signin: string | null;
  /** Names the log main kept of this very check; absent when it kept none. */
  readonly logId?: string;
  /** Set when the app can repair what made the check fail. */
  readonly repair?: RepairKind;
}

export interface ClarifyState {
  readonly phase: ClarifyPhase;
  /** What the content below was produced for; `null` before the screen has said. */
  readonly key: string | null;
  /** Checks already run, 0 to the cap. */
  readonly round: number;
  /** Questions of earlier rounds with the answers they got: what the next check and the run are handed. */
  readonly settled: readonly ToolClarifyItem[];
  /** The latest round's questions, each with its field's text. */
  readonly fields: readonly ClarifyField[];
  readonly failure: ClarifyFailure | null;
  /** Said once beside the section: the last check was cancelled, or its result went out of date. */
  readonly notice: 'cancelled' | 'stale' | null;
  /** The state a running check returns to if it is cancelled; never nested further. */
  readonly previous: ClarifyState | null;
}

/** The inputs of a check that decide whether its result still applies. */
export interface ClarifyKeyParts {
  readonly tool: string;
  readonly provider: string | null;
  readonly options: Readonly<Record<string, string>>;
  readonly inputs: Readonly<Record<string, readonly { readonly id: string }[]>>;
}

/** A stable text for what a check was asked about: the same inputs give the same key, in any order. */
export function clarifyKey(parts: ClarifyKeyParts): string {
  const options = Object.entries(parts.options)
    .sort(([a], [b]) => a.localeCompare(b))
    .map(([key, value]) => `${key}=${value}`);
  const inputs = Object.entries(parts.inputs)
    .sort(([a], [b]) => a.localeCompare(b))
    .map(([key, files]) => `${key}:${files.map((file) => file.id).sort().join(',')}`);
  return JSON.stringify([parts.tool, parts.provider, options, inputs]);
}

/** Whether the user wrote nothing: an empty field and one holding only whitespace both leave the question open. */
const isBlank = (answer: string): boolean => answer.trim() === '';

function itemOf(field: ClarifyField): ToolClarifyItem {
  return { id: field.id, step: field.step, question: field.text, recommended: field.recommended, answer: isBlank(field.answer) ? '' : field.answer };
}

/** The empty state for these inputs, optionally holding the questions an earlier run recorded (Run again, S29). */
export function initialClarifyState(key: string | null, prefill: readonly ToolClarifyItem[] = []): ClarifyState {
  const fields = prefill.map((item, index) => ({
    id: item.id,
    step: item.step,
    n: index + 1,
    text: item.question,
    recommended: item.recommended,
    answer: item.answer ?? '',
  }));
  return { phase: 'idle', key, round: 0, settled: [], fields, failure: null, notice: null, previous: null };
}

export type ClarifyAction =
  | { readonly type: 'keyChanged'; readonly key: string }
  | { readonly type: 'begin'; readonly key: string }
  | { readonly type: 'outcome'; readonly outcome: ToolClarifyOutcome }
  | { readonly type: 'cancel' }
  | { readonly type: 'dismiss' }
  | { readonly type: 'edit'; readonly id: string; readonly text: string }
  | { readonly type: 'useRecommendation'; readonly id: string };

export function isChecking(state: ClarifyState): boolean {
  return state.phase === 'checking' || state.phase === 'rechecking';
}

/**
 * Whether the state holds anything a check produced: questions, answers or a cleared result. The questions an earlier run
 * recorded (Run again, S29) are not that until a check has run on them: they are the starting point of the first check, so a
 * change of the inputs (a missing file added again, S43) keeps them.
 */
function hasContent(state: ClarifyState): boolean {
  if (state.round === 0 && state.settled.length === 0 && (state.phase === 'idle' || state.phase === 'cancelled')) return false;
  return state.settled.length > 0 || state.fields.length > 0 || state.phase === 'clear';
}

function fieldsOf(questions: readonly ToolClarifyQuestion[], earlier: readonly ToolClarifyItem[]): readonly ClarifyField[] {
  return questions.map((question) => ({
    id: question.id,
    step: question.step,
    n: question.n,
    text: question.text,
    recommended: question.recommended,
    // A question the tool asks again keeps what the user wrote the first time.
    answer: earlier.find((item) => item.id === question.id)?.answer ?? '',
  }));
}

/** What the next check, or the run after it, is handed: the settled items and the fields on screen. */
function itemsOf(state: ClarifyState): readonly ToolClarifyItem[] {
  // Before the first check the fields are the earlier run's questions: an empty one is asked again, so it is not sent.
  const shown = state.round === 0 ? state.fields.filter((field) => !isBlank(field.answer)) : state.fields;
  return [...state.settled, ...shown.map(itemOf)];
}

/** What a check is called with, or `undefined` when there is nothing to hand over (the first check of a fresh intake). */
export function checkAnswers(state: ClarifyState): ToolClarifyAnswers | undefined {
  const items = itemsOf(state);
  return state.round === 0 && items.length === 0 ? undefined : { round: state.round, items };
}

/**
 * What the run is handed after a check: the answers of every round. At the cap, **Run anyway** hands each open
 * question, empty ones as `null`, so the CLI applies the recommendation and records the cap (S25).
 */
export function runAnswers(state: ClarifyState): ToolClarifyAnswers | undefined {
  if (state.phase === 'cap-reached') {
    // An open question the user left empty is sent as `null`, which the CLI records as `cap-reached`; typed text stays.
    const open = state.fields.map((field): ToolClarifyItem => ({ ...itemOf(field), answer: isBlank(field.answer) ? null : field.answer }));
    return { round: state.round, items: [...state.settled, ...open] };
  }
  if (state.phase === 'clear') return { round: state.round, items: state.settled };
  return undefined;
}

/** Whether **Check again** is offered: there are questions and a check is left (S24, S25). */
export function canCheckAgain(state: ClarifyState): boolean {
  return state.phase === 'questions' && state.round < CLARIFY_ROUND_CAP;
}

/** The first field whose text holds what the CLI refuses, or `null`. */
export function markerField(state: ClarifyState): ClarifyField | null {
  return state.fields.find((field) => hasMarker(field.answer)) ?? null;
}

/**
 * What pressing Start does here: run with the cleared result, check, or nothing. It waits while a check runs, at the cap (which
 * asks for a choice), and after a failure, which stays until a check succeeds or the inputs change (S26).
 */
export function onStart(state: ClarifyState, key: string): 'run' | 'check' | 'wait' {
  if (isChecking(state) || state.phase === 'cap-reached' || state.phase === 'failed') return 'wait';
  if (state.phase === 'clear' && state.key === key) return 'run';
  return markerField(state) !== null ? 'wait' : 'check';
}

/** The state a cancelled check returns to, with its answers kept; a first check that never ran becomes `cancelled`. */
function returned(back: ClarifyState, key: string | null): ClarifyState {
  return { ...back, key, phase: back.phase === 'idle' ? 'cancelled' : back.phase, failure: back.phase === 'failed' ? back.failure : null, notice: 'cancelled', previous: null };
}

export function clarifyReducer(state: ClarifyState, action: ClarifyAction): ClarifyState {
  switch (action.type) {
    case 'keyChanged': {
      if (state.key === action.key) return state;
      // Inputs are locked while a check runs; a change that still arrives waits for the outcome, which the screen ignores.
      if (isChecking(state)) return state;
      if (state.key === null) return { ...state, key: action.key };
      if (hasContent(state)) return { ...initialClarifyState(action.key), phase: 'stale', notice: 'stale' };
      return { ...state, key: action.key, ...(state.phase === 'failed' ? { phase: 'idle' as const, failure: null } : {}) };
    }
    case 'begin': {
      if (isChecking(state)) return state;
      return {
        ...state,
        key: action.key,
        phase: state.round > 0 ? 'rechecking' : 'checking',
        failure: null,
        notice: null,
        previous: { ...state, previous: null },
      };
    }
    case 'outcome': {
      if (!isChecking(state)) return state;
      const back = state.previous ?? initialClarifyState(state.key);
      const { outcome } = action;
      if (outcome.status === 'cancelled') return returned(back, state.key);
      if (outcome.status === 'failed') return { ...back, key: state.key, phase: 'failed', failure: { message: outcome.message, signin: outcome.signin, ...(outcome.answer !== undefined ? { answer: outcome.answer } : {}), ...(outcome.repair !== undefined ? { repair: outcome.repair } : {}), ...(outcome.logId !== undefined ? { logId: outcome.logId } : {}) }, notice: null, previous: null };
      const sent = itemsOf(back);
      if (outcome.status === 'clear') return { ...initialClarifyState(state.key), phase: 'clear', round: outcome.round, settled: sent };
      const fields = fieldsOf(outcome.questions, sent);
      const open = new Set(fields.map((field) => field.id));
      return {
        ...initialClarifyState(state.key),
        phase: outcome.status === 'cap-reached' || outcome.round >= CLARIFY_ROUND_CAP ? 'cap-reached' : 'questions',
        round: outcome.round,
        settled: sent.filter((item) => !open.has(item.id)),
        fields,
      };
    }
    case 'cancel': {
      if (!isChecking(state)) return state;
      return returned(state.previous ?? initialClarifyState(state.key), state.key);
    }
    case 'dismiss': {
      // **Cancel** at the cap: back to the intake with the answers kept and nothing started. Start asks again and meets the cap again.
      if (state.phase !== 'cap-reached') return state;
      return { ...state, phase: 'cancelled', notice: 'cancelled' };
    }
    case 'edit': {
      if (isChecking(state) || state.phase === 'clear') return state;
      const text = plainAnswer(action.text);
      return { ...state, notice: null, fields: state.fields.map((field) => (field.id === action.id ? { ...field, answer: text } : field)) };
    }
    case 'useRecommendation': {
      if (isChecking(state) || state.phase === 'clear') return state;
      return {
        ...state,
        notice: null,
        fields: state.fields.map((field) => (field.id === action.id && field.recommended !== null ? { ...field, answer: plainAnswer(field.recommended) } : field)),
      };
    }
  }
}
