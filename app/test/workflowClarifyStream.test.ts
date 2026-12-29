/** The CLI's pre-run check stream, as the app bounds it (ADR-0120): one malformed question fails the whole result. */
import { describe, expect, it } from 'vitest';

import { argvProblem } from '../src/cli/operations.js';
import { clarifyArgs, parseClarifyEvent } from '../src/cli/workflowOperations.js';
import { clarifyOutcome } from '../src/main/workflowIpc.js';

const question = (overrides: Record<string, unknown> = {}) => ({ n: 1, id: 'logo-kit.q1', step: 'logo-kit', text: 'Which colors?', recommended: 'Blue', ...overrides });
const end = (overrides: Record<string, unknown> = {}) => ({ event: 'clarify-end', status: 'questions', round: 1, questions: [question()], ...overrides });

describe('the clarify stream parser', () => {
  // [spec:app-tools#S23]
  it('S23 reads a round with its numbered questions', () => {
    expect(parseClarifyEvent(end())).toMatchObject({ event: 'clarify-end', status: 'questions', round: 1, questions: [{ n: 1, id: 'logo-kit.q1', recommended: 'Blue' }] });
    expect(parseClarifyEvent(end({ questions: [question({ recommended: undefined })] }))).toMatchObject({ questions: [{ recommended: null }] });
  });

  // [spec:app-tools#S25]
  it('S25 a cap-reached result reports round 3, and a round past the cap is malformed', () => {
    expect(parseClarifyEvent(end({ status: 'cap-reached', round: 3 }))).toMatchObject({ status: 'cap-reached', round: 3 });
    expect(typeof parseClarifyEvent(end({ round: 4 }))).toBe('string');
    expect(typeof parseClarifyEvent(end({ round: -1 }))).toBe('string');
  });

  // [spec:app-tools#S26]
  it('S26 a malformed question fails the whole result and nothing of it is shown', () => {
    const bad: Record<string, unknown>[] = [
      { text: '' },
      { text: 'x'.repeat(301) },
      { text: 'bell\u0007' },
      { id: 'no-dot' },
      { id: 'other.q1' },
      { n: 0 },
      { n: 1.5 },
      { recommended: 'y'.repeat(201) },
      { recommended: 7 },
    ];
    for (const overrides of bad) {
      expect(typeof parseClarifyEvent(end({ questions: [question(), question({ n: 2, id: 'logo-kit.q2', ...overrides })] })), JSON.stringify(overrides)).toBe('string');
    }
    expect(typeof parseClarifyEvent(end({ questions: [question(), question()] }))).toBe('string');
    expect(typeof parseClarifyEvent(end({ questions: ['x'] }))).toBe('string');
    expect(typeof parseClarifyEvent(end({ questions: 'x' }))).toBe('string');
    expect(typeof parseClarifyEvent(end({ status: 'weird' }))).toBe('string');
  });

  // [spec:app-tools#S26]
  it('S26 keeps the failure message and a sign-in command that is one printable line', () => {
    expect(parseClarifyEvent({ event: 'clarify-end', status: 'failed', round: 0, message: 'Not signed in', signin: 'claude login' })).toMatchObject({ status: 'failed', signin: 'claude login' });
    expect(parseClarifyEvent({ event: 'clarify-end', status: 'failed', round: 0, signin: 'claude\nlogin' })).toMatchObject({ signin: null });
  });

  // [spec:app-tools#S22]
  it('S22 reads the start and activity lines and skips a kind it does not know', () => {
    expect(parseClarifyEvent({ event: 'clarify-start', tool: 'logo-kit', round: 1, cap: 3 })).toEqual({ event: 'clarify-start', tool: 'logo-kit', round: 1, cap: 3 });
    expect(parseClarifyEvent({ event: 'activity', message: 'Reading\u0007 files' })).toEqual({ event: 'activity', message: 'Reading  files' });
    expect(typeof parseClarifyEvent({ event: 'activity' })).toBe('string');
    expect(parseClarifyEvent({ event: 'future-thing' })).toBeNull();
  });

  // [spec:app-tools#S22]
  it('S22 the check argv is allow-listed with its own flags and an answers file', () => {
    const args = clarifyArgs({ workflow: 'logo-kit', path: '/p', provider: 'claude', inputs: [], answersFile: '/data/clarify-answers/a.json' });
    expect(args.slice(0, 3)).toEqual(['workflow', 'clarify', 'logo-kit']);
    expect(args).toEqual(expect.arrayContaining(['--answers-file', '/data/clarify-answers/a.json']));
    expect(argvProblem(args)).toBeNull();
    expect(argvProblem(['workflow', 'clarify', 'logo-kit', '--force'])).not.toBeNull();
  });
});

describe("the session's explanation of a failed check", () => {
  const failed = (overrides: Record<string, unknown> = {}) => ({ event: 'clarify-end', status: 'failed', round: 1, questions: [], message: 'The check failed', ...overrides });
  const exited = { kind: 'exited', stderr: '' };
  const outcomeOf = (value: Record<string, unknown>) => clarifyOutcome(parseClarifyEvent(value) as Parameters<typeof clarifyOutcome>[0], false, false, exited, null);

  it('carries `answer` through the parser to the outcome, markup untouched', () => {
    const answer = '<b>no</b> [link](https://example.com)';
    expect(parseClarifyEvent(failed({ answer }))).toMatchObject({ answer });
    expect(outcomeOf(failed({ answer }))).toEqual({ status: 'failed', message: 'The check failed', signin: null, answer });
  });

  it('leaves the outcome as before without one, and ignores a wrong type or a blank one', () => {
    for (const overrides of [{}, { answer: 7 }, { answer: null }, { answer: ['x'] }, { answer: { text: 'x' } }, { answer: ' \n ' }]) {
      expect(outcomeOf(failed(overrides))).toStrictEqual({ status: 'failed', message: 'The check failed', signin: null });
    }
  });

  it('caps it at 1000 code points and keeps it to one line', () => {
    expect(parseClarifyEvent(failed({ answer: 'x'.repeat(1000) }))).toMatchObject({ answer: 'x'.repeat(1000) });
    expect(parseClarifyEvent(failed({ answer: 'x'.repeat(5000) }))).toMatchObject({ answer: 'x'.repeat(999) + '…' });
    expect(parseClarifyEvent(failed({ answer: '😀'.repeat(1000) }))).toMatchObject({ answer: '😀'.repeat(1000) });
    expect(parseClarifyEvent(failed({ answer: 'one\ntwo\u202Ethree' }))).toMatchObject({ answer: 'one two three' });
    expect(parseClarifyEvent(failed({ answer: 'one\u2028two\u2029three' }))).toMatchObject({ answer: 'one two three' });
  });
});

describe('how a check comes out', () => {
  const exited = { kind: 'exited', stderr: '' };
  const parsed = (value: Record<string, unknown>) => parseClarifyEvent(value) as Parameters<typeof clarifyOutcome>[0];

  // [spec:app-tools#S25]
  it('S25 a cap-reached result with questions is handed over with round 3', () => {
    expect(clarifyOutcome(parsed(end({ status: 'cap-reached', round: 3 })), false, false, exited, null)).toMatchObject({ status: 'cap-reached', round: 3, questions: [{ id: 'logo-kit.q1' }] });
  });

  // [spec:app-tools#S26]
  it('S26 a round that has questions and lists none fails instead of showing an empty list', () => {
    expect(clarifyOutcome(parsed(end({ questions: [] })), false, false, exited, null)).toMatchObject({ status: 'failed' });
  });

  // [spec:app-tools#S26]
  it('S26 an unreadable stream or a missing result fails; a cancel the user asked for is cancelled', () => {
    expect(clarifyOutcome(null, true, false, exited, null)).toMatchObject({ status: 'failed' });
    expect(clarifyOutcome(null, false, false, exited, null)).toMatchObject({ status: 'failed' });
    expect(clarifyOutcome(null, false, true, exited, null)).toEqual({ status: 'cancelled' });
    expect(clarifyOutcome(parsed({ event: 'clarify-end', status: 'clear', round: 1 }), false, false, exited, null)).toEqual({ status: 'clear', round: 1 });
  });
});
