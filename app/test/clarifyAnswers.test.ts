/** The pre-run check's answers on their way to the CLI: validation, the 0600 file, its removal and the sweep (ADR-0120). */
import { mkdtemp, readFile, readdir, rm, stat, utimes, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

import { afterEach, beforeEach, describe, expect, it } from 'vitest';

import {
  CLARIFY_ANSWERS_DIR,
  CLARIFY_ANSWERS_STALE_MS,
  parseClarifyAnswers,
  removeAnswersFile,
  sweepAnswersDir,
  writeAnswersFile,
} from '../src/main/clarifyAnswers.js';
import type { ToolClarifyAnswers } from '../src/shared/api.js';

let root: string;
let dir: string;
beforeEach(async () => {
  root = await mkdtemp(join(tmpdir(), 'devteam-clarify-answers-'));
  dir = join(root, CLARIFY_ANSWERS_DIR);
});
afterEach(async () => {
  await rm(root, { recursive: true, force: true });
});

const entry = (overrides: Record<string, unknown> = {}) => ({
  id: 'logo-kit.q1',
  step: 'logo-kit',
  question: 'Which colors?',
  recommended: 'Blue',
  answer: 'Green',
  ...overrides,
});
const answers = (items: unknown[] = [entry()], round: unknown = 1) => ({ round, items });

describe('what main accepts as answers', () => {
  // [spec:app-tools#S22]
  it('S22 no answers is not an error: undefined and null both mean none', () => {
    expect(parseClarifyAnswers(undefined)).toBeUndefined();
    expect(parseClarifyAnswers(null)).toBeUndefined();
  });

  // [spec:app-tools#S25]
  it('S25 a null answer (an open question at the cap) and a typed one both pass', () => {
    expect(parseClarifyAnswers(answers([entry({ answer: null }), entry({ id: 'logo-kit.q2', answer: 'x' })], 3))).toMatchObject({
      round: 3,
      items: [{ answer: null }, { answer: 'x' }],
    });
  });

  // [spec:app-tools#S23]
  it('S23 an answer with newlines passes; one with <!--, [DEVTEAM:, a tab, a lone surrogate or another control character is refused', () => {
    expect(parseClarifyAnswers(answers([entry({ answer: 'a\nb' })]))).not.toBeNull();
    for (const answer of ['<!-- x', 'y [DEVTEAM:run]', 'a\tb', 'a\u0000b', 'a\rb', 'a‮b', 'a\ud800b']) {
      expect(parseClarifyAnswers(answers([entry({ answer })])), JSON.stringify(answer)).toBeNull();
    }
    expect(parseClarifyAnswers(answers([entry({ answer: 'x'.repeat(1001) })]))).toBeNull();
  });

  // [spec:app-tools#S22]
  it('S22 a malformed request is refused: round, ids, step, duplicates, size', () => {
    expect(parseClarifyAnswers('x')).toBeNull();
    expect(parseClarifyAnswers(answers([entry()], 4))).toBeNull();
    expect(parseClarifyAnswers(answers([entry()], 1.5))).toBeNull();
    expect(parseClarifyAnswers(answers([entry({ id: 'no-dot' })]))).toBeNull();
    expect(parseClarifyAnswers(answers([entry({ step: 'other' })]))).toBeNull();
    expect(parseClarifyAnswers(answers([entry(), entry()]))).toBeNull();
    expect(parseClarifyAnswers(answers([entry({ question: 'bad\u0000' })]))).toBeNull();
    expect(parseClarifyAnswers(answers(Array.from({ length: 31 }, (_, index) => entry({ id: `logo-kit.q${index}` }))))).toBeNull();
  });
});

describe('what main accepts as a question and a recommendation', () => {
  // [spec:app-tools#S23]
  it('S23 are one plain line: a line feed, a line separator, a marker or a lone surrogate is refused, as the CLI refuses them', () => {
    for (const bad of ['two\nlines', 'two\u2028lines', 'see <!-- here', 'see [DEVTEAM:x]', 'lone\ud800', 'bidi\u202e']) {
      expect(parseClarifyAnswers(answers([entry({ question: bad })])), `question ${JSON.stringify(bad)}`).toBeNull();
      expect(parseClarifyAnswers(answers([entry({ recommended: bad })])), `recommended ${JSON.stringify(bad)}`).toBeNull();
    }
    expect(parseClarifyAnswers(answers([entry({ question: 'Which \u{1F600} blue?', recommended: null })]))).not.toBeNull();
  });
});

describe('the answers file', () => {
  // [spec:app-tools#S22]
  it('S22 holds schema 1 with the round and items, in the answers directory, readable only by its user', async () => {
    // Arrange
    const given: ToolClarifyAnswers = { round: 2, items: [{ id: 'logo-kit.q1', step: 'logo-kit', question: 'Q?', recommended: null, answer: 'Line\nbreak' }] };

    // Act
    const path = await writeAnswersFile(dir, given);

    // Assert
    expect(path.startsWith(dir)).toBe(true);
    expect(JSON.parse(await readFile(path, 'utf8'))).toEqual({ schema: 1, round: 2, items: given.items });
    if (process.platform !== 'win32') expect((await stat(path)).mode & 0o777).toBe(0o600);
    if (process.platform !== 'win32') expect((await stat(dir)).mode & 0o777).toBe(0o700);
  });

  // [spec:app-tools#S22]
  it('S22 every write is a new file, and removing one that is gone is not an error', async () => {
    // Act
    const first = await writeAnswersFile(dir, { round: 1, items: [] });
    const second = await writeAnswersFile(dir, { round: 1, items: [] });
    await removeAnswersFile(first);

    // Assert
    expect(second).not.toBe(first);
    expect(await readdir(dir)).toEqual([expect.stringContaining('answers-')]);
    await expect(removeAnswersFile(first)).resolves.toBeUndefined();
  });

  // [spec:app-tools#S22]
  it('S22 a file older than the stale age is swept at the next write; a fresh one and other files stay', async () => {
    // Arrange
    const old = await writeAnswersFile(dir, { round: 1, items: [] });
    const fresh = await writeAnswersFile(dir, { round: 1, items: [] });
    const other = join(dir, 'notes.txt');
    await writeFile(other, 'keep');
    const longAgo = new Date(Date.now() - CLARIFY_ANSWERS_STALE_MS - 60_000);
    await utimes(old, longAgo, longAgo);
    await utimes(other, longAgo, longAgo);

    // Act
    const next = await writeAnswersFile(dir, { round: 2, items: [] });

    // Assert
    const names = await readdir(dir);
    expect(names).not.toContain(old.slice(dir.length + 1));
    expect(names).toEqual(expect.arrayContaining([fresh.slice(dir.length + 1), next.slice(dir.length + 1), 'notes.txt']));
  });

  // [spec:app-tools#S22]
  it('S22 sweeping a directory that does not exist is quiet', async () => {
    await expect(sweepAnswersDir(join(root, 'missing'))).resolves.toBeUndefined();
  });
});
