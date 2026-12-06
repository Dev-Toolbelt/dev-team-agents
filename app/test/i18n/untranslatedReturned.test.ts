/**
 * The lint rule also reports text a function returns (TASK-023, D-027).
 *
 * Contract for the implementation:
 *   - a string literal or template literal returned from a function whose name ends in `Problem`,
 *     `Message` or `Error` is reported (function declaration, or a function or arrow expression
 *     assigned to such a name)
 *   - rule option  : { baseline, programmerErrors } where programmerErrors is
 *                    Array<{ file: string, function: string, reason: string }>, `file` repo-relative to app/
 *   - allowlist file: app/i18n-programmer-errors.json - { "functions": [{ "file", "function", "reason" }] },
 *                    read by eslint.config.mjs and passed as the `programmerErrors` option
 *   - a listed function is not reported; an entry whose function is absent from its file is reported
 */
import { existsSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { pathToFileURL } from 'node:url';

import { ESLint } from 'eslint';
import tseslint from 'typescript-eslint';
import { beforeAll, describe, expect, it } from 'vitest';

const APP_DIR = join(import.meta.dirname, '..', '..');
const RULE_ID = 'i18n/no-untranslated-text';
const SHARED = 'src/shared/somewhere.ts';

interface Entry { file: string; function: string; reason: string }
let plugin: unknown;

beforeAll(async () => {
  const mod = (await import(pathToFileURL(join(APP_DIR, 'eslint-rules', 'index.mjs')).href)) as { default: unknown };
  plugin = mod.default;
});

async function lint(code: string, programmerErrors: Entry[] = [], filePath = SHARED) {
  const eslint = new ESLint({
    cwd: APP_DIR,
    overrideConfigFile: true,
    overrideConfig: [
      {
        files: ['**/*.ts', '**/*.tsx'],
        languageOptions: { parser: tseslint.parser, parserOptions: { ecmaFeatures: { jsx: true } } },
        plugins: { i18n: plugin as never },
        rules: { [RULE_ID]: ['error', { baseline: {}, programmerErrors }] },
      },
    ],
  });
  const [result] = await eslint.lintText(code, { filePath: join(APP_DIR, filePath) });
  return (result?.messages ?? []).filter((m) => m.ruleId === RULE_ID);
}

const SUFFIXES = ['Problem', 'Message', 'Error'] as const;

describe('a returned literal in a ...Problem, ...Message or ...Error function is reported [spec:app-translation-completeness#S3]', () => {
  it.each(SUFFIXES)('a string literal returned from a function declaration named name%s', async (suffix) => {
    const found = await lint(`export function name${suffix}(n: string) { if (n === '') return 'A project needs a name.'; return null; }\n`);
    expect(found).toHaveLength(1);
    expect(found[0]?.message).toContain('A project needs a name.');
  });

  it.each(SUFFIXES)('a template literal returned from a function declaration named name%s', async (suffix) => {
    const found = await lint('export function name' + suffix + '(max: number) { return `A name is at most ${max} characters.`; }\n');
    expect(found).toHaveLength(1);
    expect(found[0]?.message).toContain('A name is at most');
  });

  it.each(SUFFIXES)('a function expression assigned to name%s', async (suffix) => {
    const found = await lint(`export const name${suffix} = function (n: string) { return 'Something went wrong here.'; };\n`);
    expect(found).toHaveLength(1);
  });

  it.each(SUFFIXES)('an arrow function assigned to name%s, block body and expression body', async (suffix) => {
    const block = await lint(`export const name${suffix} = (n: string) => { return 'Something went wrong here.'; };\n`);
    expect(block).toHaveLength(1);
    const expression = await lint(`export const name${suffix} = (n: string) => 'Something went wrong here.';\n`);
    expect(expression).toHaveLength(1);
  });

  it('reports every returned literal of one function', async () => {
    const found = await lint(`export function nameProblem(n: string) { if (!n) return 'Name is missing.'; if (n.length > 9) return 'Name is too long.'; return null; }\n`);
    expect(found).toHaveLength(2);
  });
});

describe('what the returned-text check leaves alone [spec:app-translation-completeness#S3]', () => {
  it('does not report a returned catalog call', async () => {
    expect(await lint(`export function nameProblem(t: (k: string) => string) { return t('projects.name.empty'); }\n`)).toHaveLength(0);
  });

  it('does not report a returned variable or a null', async () => {
    expect(await lint(`export function nameProblem(reason: string) { if (!reason) return null; return reason; }\n`)).toHaveLength(0);
  });

  it('does not report a function with another name', async () => {
    expect(await lint(`export function describeName(n: string) { return 'A project needs a name.'; }\nexport const label = () => 'A project needs a name.';\n`)).toHaveLength(0);
  });

  it('does not report a function whose name only contains the word in the middle', async () => {
    expect(await lint(`export function messageBuilder() { return 'Built a message here.'; }\n`)).toHaveLength(0);
  });

  it('reports a one-word lowercase literal returned from a ...Problem function', async () => {
    const found = await lint(`export function nameProblem(n: string) { if (!n) return 'unavailable'; return null; }\n`);
    expect(found).toHaveLength(1);
    expect(found[0]?.message).toContain('unavailable');
  });

  it('does not report a letterless returned literal', async () => {
    expect(await lint(`export function nameProblem() { return '12 / 34'; }\n`)).toHaveLength(0);
  });
});

describe('the programmer-error allowlist [spec:app-translation-completeness#S5]', () => {
  const entry: Entry = { file: SHARED, function: 'shapeProblem', reason: 'guards malformed IPC data, never user input' };
  const code = `export function shapeProblem(value: unknown) { if (typeof value !== 'object') return 'the folders are not an object'; return null; }\n`;

  it('does not report a function listed for that file', async () => {
    expect(await lint(code, [entry])).toHaveLength(0);
  });

  it('reports the same function when it is listed for another file only', async () => {
    expect(await lint(code, [{ ...entry, file: 'src/shared/other.ts' }])).toHaveLength(1);
  });

  it('reports a stale entry whose function no longer exists in that file', async () => {
    const found = await lint(`export function otherProblem() { return null; }\n`, [entry]);
    expect(found).toHaveLength(1);
    expect(found[0]?.message).toContain('shapeProblem');
  });

  it('does not report a stale entry of another file', async () => {
    expect(await lint(`export function otherProblem() { return null; }\n`, [{ ...entry, file: 'src/shared/other.ts' }])).toHaveLength(0);
  });

  it('accepts an allowlisted arrow or function expression', async () => {
    const arrow = `export const shapeProblem = (v: unknown) => 'not an object';\n`;
    expect(await lint(arrow, [entry])).toHaveLength(0);
  });
});

describe('the committed allowlist file [spec:app-translation-completeness#S5]', () => {
  it('is app/i18n-programmer-errors.json, one entry per function with file, function and reason', () => {
    const parsed = JSON.parse(readFileSync(join(APP_DIR, 'i18n-programmer-errors.json'), 'utf8')) as { functions: Entry[] };
    expect(Array.isArray(parsed.functions)).toBe(true);
    for (const item of parsed.functions) {
      expect(typeof item.file).toBe('string');
      expect(typeof item.function).toBe('string');
      expect(item.reason.trim().length).toBeGreaterThan(0);
    }
  });

  it('is passed to the rule by eslint.config.mjs beside the baseline', () => {
    const config = readFileSync(join(APP_DIR, 'eslint.config.mjs'), 'utf8');
    expect(config).toContain('i18n-programmer-errors.json');
    expect(config).toMatch(/programmerErrors/);
  });

  it('names an existing file that still declares each listed function, apart from what is linted [spec:app-translation-completeness#S5]', () => {
    const parsed = JSON.parse(readFileSync(join(APP_DIR, 'i18n-programmer-errors.json'), 'utf8')) as { functions: Entry[] };
    for (const item of parsed.functions) {
      const path = join(APP_DIR, item.file);
      expect(existsSync(path), `${item.file} exists`).toBe(true);
      const name = item.function.replace(/[$]/g, '\\$&');
      const declared = new RegExp(`function\\s+${name}\\b|\\b(?:const|let|var)\\s+${name}\\b[^=\\n]*=\\s*(?:async\\s*)?(?:function\\b|\\(|\\w+\\s*=>)`);
      expect(declared.test(readFileSync(path, 'utf8')), `${item.file} declares ${item.function}`).toBe(true);
    }
  });

  it('gives every entry its own reason', () => {
    const parsed = JSON.parse(readFileSync(join(APP_DIR, 'i18n-programmer-errors.json'), 'utf8')) as { functions: Entry[] };
    const reasons = parsed.functions.map((item) => item.reason);
    expect(new Set(reasons).size).toBe(reasons.length);
  });
});
