/**
 * The pre-run check's answers on their way to the CLI (ADR-0120).
 *
 * The answers are the user's free text and may hold a client's data, so they travel in a file only
 * the app's own user can read, in the app's data directory, never in argv or the environment. Main
 * writes it right before it spawns the CLI and deletes it once the CLI's first line arrives or the
 * child exits, whichever is first. A file a crash left behind is swept at the next write.
 *
 * Imports nothing from `electron`.
 */

import { randomUUID } from 'node:crypto';
import { mkdir, readdir, rm, stat, writeFile } from 'node:fs/promises';
import { join } from 'node:path';

import type { ToolClarifyAnswers, ToolClarifyItem } from '../shared/api.js';
import {
  CLARIFY_ANSWER_MAX,
  CLARIFY_ITEM_ID,
  CLARIFY_ITEMS_MAX,
  CLARIFY_QUESTION_MAX,
  CLARIFY_RECOMMENDED_MAX,
  CLARIFY_ROUND_CAP,
  hasMarker,
  isPlainText,
  plainAnswer,
} from '../shared/clarify.js';

/** The name of the folder, inside the app's data directory, that holds the files while a call is starting. */
export const CLARIFY_ANSWERS_DIR = 'clarify-answers';
/** A file this old is not one a live call is waiting on: the CLI's first line comes in seconds. */
export const CLARIFY_ANSWERS_STALE_MS = 60 * 60 * 1000;

function isRecord(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === 'object' && !Array.isArray(value);
}

/**
 * The answers of a request, rebuilt from `unknown`: `undefined` when there are none, `null` when
 * what arrived is not valid, otherwise the checked copy. The CLI applies the same limits again.
 */
export function parseClarifyAnswers(raw: unknown): ToolClarifyAnswers | undefined | null {
  if (raw === undefined || raw === null) return undefined;
  if (!isRecord(raw)) return null;
  const { round, items } = raw;
  if (typeof round !== 'number' || !Number.isInteger(round) || round < 0 || round > CLARIFY_ROUND_CAP) return null;
  if (!Array.isArray(items) || items.length > CLARIFY_ITEMS_MAX) return null;
  const seen = new Set<string>();
  const kept: ToolClarifyItem[] = [];
  for (const entry of items as unknown[]) {
    if (!isRecord(entry)) return null;
    const { id, step, question, recommended, answer } = entry;
    if (typeof id !== 'string' || !CLARIFY_ITEM_ID.test(id) || seen.has(id)) return null;
    if (typeof step !== 'string' || !id.startsWith(step + '.')) return null;
    if (!isPlainText(question, CLARIFY_QUESTION_MAX)) return null;
    if (recommended !== null && !isPlainText(recommended, CLARIFY_RECOMMENDED_MAX)) return null;
    if (answer !== null && (typeof answer !== 'string' || answer.length > CLARIFY_ANSWER_MAX || plainAnswer(answer) !== answer || hasMarker(answer))) return null;
    seen.add(id);
    kept.push({ id, step, question, recommended: recommended === null ? null : recommended, answer: answer === null ? null : answer });
  }
  return { round, items: kept };
}

/** Writes the answers file (schema 1, mode 0600, never replacing a file) and returns its absolute path. */
export async function writeAnswersFile(dir: string, answers: ToolClarifyAnswers, now: () => number = Date.now): Promise<string> {
  await mkdir(dir, { recursive: true, mode: 0o700 });
  await sweepAnswersDir(dir, now);
  const path = join(dir, `answers-${randomUUID()}.json`);
  await writeFile(path, JSON.stringify({ schema: 1, round: answers.round, items: answers.items }), { flag: 'wx', mode: 0o600 });
  return path;
}

/** Deletes an answers file; a file already gone is not an error. */
export async function removeAnswersFile(path: string): Promise<void> {
  await rm(path, { force: true }).catch(() => undefined);
}

/** Removes the files an earlier crash left: those older than `CLARIFY_ANSWERS_STALE_MS`. */
export async function sweepAnswersDir(dir: string, now: () => number = Date.now): Promise<void> {
  const names = await readdir(dir).catch(() => [] as string[]);
  for (const name of names) {
    if (!/^answers-[0-9a-f-]{36}\.json$/.test(name)) continue;
    const path = join(dir, name);
    const info = await stat(path).catch(() => null);
    if (info !== null && now() - info.mtimeMs > CLARIFY_ANSWERS_STALE_MS) await removeAnswersFile(path);
  }
}
