/** The tool pre-run check's state machine and the text limits it keeps (ADR-0120, S22 to S30). */
import { describe, expect, it } from 'vitest';

import {
  canCheckAgain,
  checkAnswers,
  clarifyKey,
  clarifyReducer,
  initialClarifyState,
  isChecking,
  markerField,
  onStart,
  runAnswers,
  type ClarifyAction,
  type ClarifyState,
} from '../../src/renderer/tools/clarifyModel.js';
import type { ToolClarifyItem, ToolClarifyOutcome, ToolClarifyQuestion } from '../../src/shared/api.js';
import { CLARIFY_ANSWER_MAX, hasMarker, plainAnswer } from '../../src/shared/clarify.js';

const question = (n: number, overrides: Partial<ToolClarifyQuestion> = {}): ToolClarifyQuestion => ({
  n,
  id: `logo-kit.q${n}`,
  step: 'logo-kit',
  text: `Question ${n}?`,
  recommended: `Recommended ${n}`,
  ...overrides,
});
const item = (n: number, answer: string | null, overrides: Partial<ToolClarifyItem> = {}): ToolClarifyItem => ({
  id: `logo-kit.q${n}`,
  step: 'logo-kit',
  question: `Question ${n}?`,
  recommended: `Recommended ${n}`,
  answer,
  ...overrides,
});
const asked = (round: number, count: number, status: 'questions' | 'cap-reached' = 'questions'): ToolClarifyOutcome => ({
  status,
  round,
  questions: Array.from({ length: count }, (_, index) => question(index + 1)),
});

function run(state: ClarifyState, ...actions: ClarifyAction[]): ClarifyState {
  return actions.reduce(clarifyReducer, state);
}
const begin = (key = 'k1'): ClarifyAction => ({ type: 'begin', key });
const outcome = (value: ToolClarifyOutcome): ClarifyAction => ({ type: 'outcome', outcome: value });
const edit = (id: string, text: string): ClarifyAction => ({ type: 'edit', id, text });

describe('the pre-run check state machine', () => {
  // [spec:app-tools#S22]
  it('S22 idle: a fresh intake has nothing to hand over and Start checks', () => {
    // Arrange
    const state = initialClarifyState('k1');

    // Assert
    expect(state).toMatchObject({ phase: 'idle', round: 0, settled: [], fields: [], notice: null });
    expect(checkAnswers(state)).toBeUndefined();
    expect(runAnswers(state)).toBeUndefined();
    expect(onStart(state, 'k1')).toBe('check');
  });

  // [spec:app-tools#S22]
  it('S22 checking: a check in progress waits for Start and ignores a second begin', () => {
    // Act
    const checking = run(initialClarifyState('k1'), begin());

    // Assert
    expect(checking.phase).toBe('checking');
    expect(isChecking(checking)).toBe(true);
    expect(onStart(checking, 'k1')).toBe('wait');
    expect(clarifyReducer(checking, begin('k2'))).toBe(checking);
  });

  // [spec:app-tools#S22]
  it('S22 clear: a check with no question is cleared, keeps its round and Start then runs', () => {
    // Act
    const state = run(initialClarifyState('k1'), begin(), outcome({ status: 'clear', round: 1 }));

    // Assert
    expect(state).toMatchObject({ phase: 'clear', round: 1, key: 'k1' });
    expect(runAnswers(state)).toEqual({ round: 1, items: [] });
    expect(onStart(state, 'k1')).toBe('run');
  });

  // [spec:app-tools#S22]
  it('S22 clear: a result for other inputs does not run; Start asks again', () => {
    // Arrange
    const state = run(initialClarifyState('k1'), begin(), outcome({ status: 'clear', round: 1 }));

    // Assert
    expect(onStart(state, 'k2')).toBe('check');
  });

  // [spec:app-tools#S23]
  it('S23 questions: a round with questions shows numbered fields with empty answers', () => {
    // Act
    const state = run(initialClarifyState('k1'), begin(), outcome(asked(1, 2)));

    // Assert
    expect(state.phase).toBe('questions');
    expect(state.round).toBe(1);
    expect(state.fields.map((field) => [field.n, field.text, field.answer])).toEqual([
      [1, 'Question 1?', ''],
      [2, 'Question 2?', ''],
    ]);
    expect(canCheckAgain(state)).toBe(true);
    expect(onStart(state, 'k1')).toBe('check');
  });

  // [spec:app-tools#S24]
  it('S24 rechecking: Check again hands every answer so far and keeps the typed text when a question comes back', () => {
    // Arrange
    const first = run(initialClarifyState('k1'), begin(), outcome(asked(1, 2)), edit('logo-kit.q1', 'Blue'), edit('logo-kit.q2', 'Round'));

    // Act
    const rechecking = clarifyReducer(first, begin());

    // Assert
    expect(rechecking.phase).toBe('rechecking');
    expect(isChecking(rechecking)).toBe(true);
    expect(checkAnswers(first)).toEqual({ round: 1, items: [item(1, 'Blue'), item(2, 'Round')] });
    const second = clarifyReducer(rechecking, outcome({ status: 'questions', round: 2, questions: [question(1, { id: 'logo-kit.q1' }), question(3)] }));
    expect(second.phase).toBe('questions');
    expect(second.settled).toEqual([item(2, 'Round')]);
    expect(second.fields.map((field) => [field.id, field.answer])).toEqual([
      ['logo-kit.q1', 'Blue'],
      ['logo-kit.q3', ''],
    ]);
  });

  // [spec:app-tools#S23]
  it('S23 an empty answer is handed to the check as empty, not dropped, once a round has run', () => {
    // Arrange
    const state = run(initialClarifyState('k1'), begin(), outcome(asked(1, 2)), edit('logo-kit.q1', 'Blue'));

    // Assert
    expect(checkAnswers(state)?.items.map((entry) => entry.answer)).toEqual(['Blue', '']);
  });

  // [spec:app-tools#S23]
  it('S23 an answer of only spaces or line breaks is empty: not handed to the first check, null at the cap, empty in a later round', () => {
    // Arrange
    const prefilled = initialClarifyState('k1', [item(1, '  \n '), item(2, 'Teal')]);
    const second = run(initialClarifyState('k1'), begin(), outcome(asked(1, 2)), edit('logo-kit.q1', ' \n '), edit('logo-kit.q2', 'Blue'));
    const capped = run(initialClarifyState('k1'), begin(), outcome(asked(3, 2, 'cap-reached')), edit('logo-kit.q1', '   '), edit('logo-kit.q2', 'Blue'));

    // Assert
    expect(checkAnswers(prefilled)).toEqual({ round: 0, items: [item(2, 'Teal')] });
    expect(checkAnswers(second)?.items.map((entry) => entry.answer)).toEqual(['', 'Blue']);
    expect(runAnswers(capped)?.items.map((entry) => entry.answer)).toEqual([null, 'Blue']);
  });

  // [spec:app-tools#S23]
  it('S23 a lone surrogate is removed from an answer, as the CLI refuses it', () => {
    expect(plainAnswer('a\ud800b')).toBe('ab');
    expect(plainAnswer('emoji \u{1F600}')).toBe('emoji \u{1F600}');
  });

  // [spec:app-tools#S25]
  it('S25 cap reached: the third round settles at the cap, with no Check again', () => {
    // Act
    const byStatus = run(initialClarifyState('k1'), begin(), outcome(asked(3, 2, 'cap-reached')));
    const byRound = run(initialClarifyState('k1'), begin(), outcome(asked(3, 2, 'questions')));

    // Assert
    for (const state of [byStatus, byRound]) {
      expect(state.phase).toBe('cap-reached');
      expect(state.round).toBe(3);
      expect(canCheckAgain(state)).toBe(false);
      expect(onStart(state, 'k1')).toBe('wait');
    }
  });

  // [spec:app-tools#S25]
  it('S25 cap reached: Run anyway sends null for open items and the typed text for answered ones', () => {
    // Arrange
    const state = run(initialClarifyState('k1'), begin(), outcome(asked(3, 3, 'cap-reached')), edit('logo-kit.q2', 'Keep it small'));

    // Act
    const answers = runAnswers(state);

    // Assert
    expect(answers?.round).toBe(3);
    expect(answers?.items.map((entry) => [entry.id, entry.answer])).toEqual([
      ['logo-kit.q1', null],
      ['logo-kit.q2', 'Keep it small'],
      ['logo-kit.q3', null],
    ]);
  });

  // [spec:app-tools#S25]
  it('S25 cap reached: answers of earlier rounds stay in the run alongside the open items', () => {
    // Arrange
    const state = run(
      initialClarifyState('k1'),
      begin(),
      outcome(asked(1, 2)),
      edit('logo-kit.q1', 'Blue'),
      begin(),
      outcome({ status: 'questions', round: 2, questions: [question(2)] }),
      begin(),
      outcome({ status: 'cap-reached', round: 3, questions: [question(2)] }),
    );

    // Assert
    expect(runAnswers(state)?.items.map((entry) => [entry.id, entry.answer])).toEqual([
      ['logo-kit.q1', 'Blue'],
      ['logo-kit.q2', null],
    ]);
  });

  // [spec:app-tools#S25]
  it('S25 cap reached: Cancel returns to the intake with the answers kept and nothing started', () => {
    // Arrange
    const state = run(initialClarifyState('k1'), begin(), outcome(asked(3, 1, 'cap-reached')), edit('logo-kit.q1', 'Blue'));

    // Act
    const dismissed = clarifyReducer(state, { type: 'dismiss' });

    // Assert
    expect(dismissed).toMatchObject({ phase: 'cancelled', notice: 'cancelled' });
    expect(dismissed.fields[0]?.answer).toBe('Blue');
    expect(clarifyReducer(initialClarifyState('k1'), { type: 'dismiss' }).phase).toBe('idle');
  });

  // [spec:app-tools#S26]
  it('S26 failed: a failed check keeps the failure and its sign-in command, and blocks Start until cleared', () => {
    // Act
    const state = run(initialClarifyState('k1'), begin(), outcome({ status: 'failed', message: 'Not signed in', signin: 'claude login' }));

    // Assert
    expect(state).toMatchObject({ phase: 'failed', failure: { message: 'Not signed in', signin: 'claude login' } });
    expect(onStart(state, 'k1')).toBe('wait');
    expect(clarifyReducer(state, { type: 'keyChanged', key: 'k2' })).toMatchObject({ phase: 'idle', failure: null, key: 'k2' });
  });

  // [spec:app-tools#S26]
  it('S26 failed: a failed re-check keeps the answers of the round it came from', () => {
    // Arrange
    const state = run(initialClarifyState('k1'), begin(), outcome(asked(1, 1)), edit('logo-kit.q1', 'Blue'), begin());

    // Act
    const failed = clarifyReducer(state, outcome({ status: 'failed', message: 'boom', signin: null }));

    // Assert
    expect(failed.phase).toBe('failed');
    expect(failed.fields[0]?.answer).toBe('Blue');
    expect(failed.round).toBe(1);
  });

  // [spec:app-tools#S27]
  it('S27 cancelled: cancelling a first check returns to cancelled with a notice', () => {
    for (const action of [{ type: 'cancel' } as const, outcome({ status: 'cancelled' })]) {
      // Act
      const state = run(initialClarifyState('k1'), begin(), action);

      // Assert
      expect(state).toMatchObject({ phase: 'cancelled', notice: 'cancelled', previous: null });
      expect(onStart(state, 'k1')).toBe('check');
    }
  });

  // [spec:app-tools#S27]
  it('S27 cancelled: cancelling a re-check returns to the questions with the answers kept', () => {
    // Arrange
    const state = run(initialClarifyState('k1'), begin(), outcome(asked(1, 1)), edit('logo-kit.q1', 'Blue'), begin());

    // Act
    const cancelled = clarifyReducer(state, { type: 'cancel' });

    // Assert
    expect(cancelled).toMatchObject({ phase: 'questions', round: 1, notice: 'cancelled' });
    expect(cancelled.fields[0]?.answer).toBe('Blue');
  });

  // [spec:app-tools#S27]
  it('S27 cancel and outcome do nothing when no check is running', () => {
    // Arrange
    const state = run(initialClarifyState('k1'), begin(), outcome(asked(1, 1)));

    // Assert
    expect(clarifyReducer(state, { type: 'cancel' })).toBe(state);
    expect(clarifyReducer(state, outcome({ status: 'clear', round: 2 }))).toBe(state);
  });

  // [spec:app-tools#S28]
  it('S28 stale: a change of inputs, AI tool or options discards the result and says so once', () => {
    // Arrange
    const state = run(initialClarifyState('k1'), begin(), outcome(asked(1, 2)), edit('logo-kit.q1', 'Blue'));

    // Act
    const stale = clarifyReducer(state, { type: 'keyChanged', key: 'k2' });

    // Assert
    expect(stale).toMatchObject({ phase: 'stale', notice: 'stale', key: 'k2', round: 0, settled: [], fields: [] });
    expect(clarifyReducer(stale, edit('x', 'y')).notice).toBeNull();
    expect(onStart(stale, 'k2')).toBe('check');
  });

  // [spec:app-tools#S28]
  it('S28 stale: a cleared result also goes stale when the key changes, and the same key changes nothing', () => {
    // Arrange
    const clear = run(initialClarifyState('k1'), begin(), outcome({ status: 'clear', round: 1 }));

    // Assert
    expect(clarifyReducer(clear, { type: 'keyChanged', key: 'k1' })).toBe(clear);
    expect(clarifyReducer(clear, { type: 'keyChanged', key: 'k2' }).phase).toBe('stale');
  });

  // [spec:app-tools#S28]
  it('S28 stale: a key change with nothing to lose, or before the AI tool is known, only records the key', () => {
    // Assert
    expect(clarifyReducer(initialClarifyState('k1'), { type: 'keyChanged', key: 'k2' })).toMatchObject({ phase: 'idle', key: 'k2', notice: null });
    expect(clarifyReducer(initialClarifyState(null), { type: 'keyChanged', key: 'k2' })).toMatchObject({ phase: 'idle', key: 'k2' });
  });

  // [spec:app-tools#S28]
  it('S28 stale: a key change while a check runs waits for its outcome', () => {
    // Arrange
    const checking = run(initialClarifyState('k1'), begin());

    // Assert
    expect(clarifyReducer(checking, { type: 'keyChanged', key: 'k2' })).toBe(checking);
  });

  // [spec:app-tools#S28]
  it('S28 result key: the same inputs give the same key in any order, and each input changes it', () => {
    // Arrange
    const base = { tool: 'logo-kit', provider: 'claude', options: { a: '1', b: '2' }, inputs: { x: [{ id: 'f1' }, { id: 'f2' }], y: [{ id: 'f3' }] } };
    const reordered = { ...base, options: { b: '2', a: '1' }, inputs: { y: [{ id: 'f3' }], x: [{ id: 'f2' }, { id: 'f1' }] } };

    // Assert
    expect(clarifyKey(reordered)).toBe(clarifyKey(base));
    const variants = [
      { ...base, tool: 'seo-guide' },
      { ...base, provider: 'codex' },
      { ...base, options: { ...base.options, a: '9' } },
      { ...base, inputs: { ...base.inputs, y: [{ id: 'f4' }] } },
    ];
    for (const variant of variants) expect(clarifyKey(variant)).not.toBe(clarifyKey(base));
  });

  // [spec:app-tools#S29]
  it('S29 Run again: the earlier questions are prefilled and only the answered ones are handed to the first check', () => {
    // Arrange
    const state = initialClarifyState('k1', [item(1, 'Blue'), item(2, '')]);

    // Assert
    expect(state.phase).toBe('idle');
    expect(state.fields.map((field) => [field.n, field.text, field.recommended, field.answer])).toEqual([
      [1, 'Question 1?', 'Recommended 1', 'Blue'],
      [2, 'Question 2?', 'Recommended 2', ''],
    ]);
    expect(checkAnswers(state)).toEqual({ round: 0, items: [item(1, 'Blue')] });
  });

  // [spec:app-tools#S29]
  it('S29 Run again: a change of the inputs before any check keeps the prefilled questions; once a check has run on them it drops them', () => {
    // Arrange
    const prefilled = initialClarifyState('k1', [item(1, 'Blue'), item(2, '')]);

    // Act
    const changed = clarifyReducer(prefilled, { type: 'keyChanged', key: 'k2' });
    const cancelled = run(prefilled, begin(), { type: 'cancel' }, { type: 'keyChanged', key: 'k2' });
    const checked = run(prefilled, begin(), outcome({ status: 'questions', round: 1, questions: [question(2)] }), { type: 'keyChanged', key: 'k2' });

    // Assert
    expect(changed).toMatchObject({ phase: 'idle', key: 'k2', notice: null });
    expect(changed.fields.map((field) => field.answer)).toEqual(['Blue', '']);
    expect(cancelled.fields.map((field) => field.answer)).toEqual(['Blue', '']);
    expect(cancelled.phase).not.toBe('stale');
    expect(checked).toMatchObject({ phase: 'stale', fields: [], settled: [] });
  });

  // [spec:app-tools#S29]
  it('S29 Run again: with nothing answered, the first check is handed nothing', () => {
    // Assert
    expect(checkAnswers(initialClarifyState('k1', [item(1, ''), item(2, '')]))).toBeUndefined();
  });

  // [spec:app-tools#S29]
  it('S29 Run again: a prefilled question the check does not ask again is settled with its answer', () => {
    // Arrange
    const prefilled = initialClarifyState('k1', [item(1, 'Blue'), item(2, '')]);

    // Act
    const state = run(prefilled, begin(), outcome({ status: 'questions', round: 1, questions: [question(2)] }));

    // Assert
    expect(state.settled).toEqual([item(1, 'Blue')]);
    expect(state.fields.map((field) => field.id)).toEqual(['logo-kit.q2']);
  });

  // [spec:app-tools#S23]
  it('S23 Use the recommendation fills the field, and does nothing for a question with none', () => {
    // Arrange
    const state = run(
      initialClarifyState('k1'),
      begin(),
      outcome({ status: 'questions', round: 1, questions: [question(1), question(2, { recommended: null })] }),
    );

    // Act
    const used = run(state, { type: 'useRecommendation', id: 'logo-kit.q1' }, { type: 'useRecommendation', id: 'logo-kit.q2' });

    // Assert
    expect(used.fields.map((field) => field.answer)).toEqual(['Recommended 1', '']);
  });

  // [spec:app-tools#S23]
  it('S23 answers and recommendations cannot change while a check runs or once the run is cleared', () => {
    // Arrange
    const questions = run(initialClarifyState('k1'), begin(), outcome(asked(1, 1)));
    const checking = clarifyReducer(questions, begin());

    // Assert
    expect(clarifyReducer(checking, edit('logo-kit.q1', 'x'))).toBe(checking);
    expect(clarifyReducer(checking, { type: 'useRecommendation', id: 'logo-kit.q1' })).toBe(checking);
  });
});

describe('what an answer may hold', () => {
  // [spec:app-tools#S23]
  it('S23 newlines are kept in an answer, in the model and in what the run is handed', () => {
    // Arrange
    const state = run(initialClarifyState('k1'), begin(), outcome(asked(3, 1, 'cap-reached')), edit('logo-kit.q1', 'Line one\r\nLine two\rLine three'));

    // Assert
    expect(state.fields[0]?.answer).toBe('Line one\nLine two\nLine three');
    expect(runAnswers(state)?.items[0]?.answer).toBe('Line one\nLine two\nLine three');
    expect(plainAnswer('a b c')).toBe('a\nb\nc');
  });

  // [spec:app-tools#S23]
  it('S23 control characters other than newline and tab are removed, and a tab becomes a space', () => {
    // Assert
    expect(plainAnswer('a\u0000b\u0007c\u001bd\u007fe')).toBe('abcde');
    expect(plainAnswer('a\tb')).toBe('a b');
    expect(plainAnswer('a‮b​cd')).toBe('abcd');
    expect(plainAnswer('keep\nthis')).toBe('keep\nthis');
  });

  // [spec:app-tools#S23]
  it('S23 an answer is cut at the limit', () => {
    // Assert
    expect(plainAnswer('x'.repeat(CLARIFY_ANSWER_MAX + 50))).toHaveLength(CLARIFY_ANSWER_MAX);
  });

  // [spec:app-tools#S23]
  it('S23 an answer holding <!-- or [DEVTEAM: is refused: flagged, and Start and Check again wait', () => {
    // Assert
    expect(hasMarker('see <!-- this')).toBe(true);
    expect(hasMarker('[devteam: x]')).toBe(true);
    expect(hasMarker('plain <b>text</b> [other]')).toBe(false);
    for (const text of ['<!-- hidden', 'x [DEVTEAM:run]']) {
      // Arrange
      const state = run(initialClarifyState('k1'), begin(), outcome(asked(1, 2)), edit('logo-kit.q2', text));

      // Assert
      expect(markerField(state)?.id).toBe('logo-kit.q2');
      expect(onStart(state, 'k1')).toBe('wait');
    }
    expect(markerField(run(initialClarifyState('k1'), begin(), outcome(asked(1, 1)), edit('logo-kit.q1', 'fine')))).toBeNull();
  });
});
