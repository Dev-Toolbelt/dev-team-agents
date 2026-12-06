/**
 * More ways visible text reaches the screen outside the catalog, all of which the rule must see:
 * expression children, branches, templates, visible-text keys, toast helpers and more native calls.
 */
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { pathToFileURL } from 'node:url';

import { ESLint } from 'eslint';
import tseslint from 'typescript-eslint';
import { beforeAll, describe, expect, it } from 'vitest';

const APP_DIR = join(import.meta.dirname, '..', '..');
const RULE_ID = 'i18n/no-untranslated-text';
const RENDERER = 'src/renderer/somewhere/Panel.tsx';
const MAIN = 'src/main/somewhere.ts';
let plugin: unknown;

beforeAll(async () => {
  const mod = (await import(pathToFileURL(join(APP_DIR, 'eslint-rules', 'index.mjs')).href)) as { default: unknown };
  plugin = mod.default;
});

async function lint(code: string, filePath: string) {
  const eslint = new ESLint({
    cwd: APP_DIR,
    overrideConfigFile: true,
    overrideConfig: [
      {
        files: ['**/*.ts', '**/*.tsx'],
        languageOptions: { parser: tseslint.parser, parserOptions: { ecmaFeatures: { jsx: true } } },
        plugins: { i18n: plugin as never },
        rules: { [RULE_ID]: ['error', { baseline: {} }] },
      },
    ],
  });
  const [result] = await eslint.lintText(code, { filePath: join(APP_DIR, filePath) });
  return (result?.messages ?? []).filter((m) => m.ruleId === RULE_ID);
}

describe('text in JSX expressions [spec:app-translation-completeness#S2]', () => {
  it.each([
    ['a string literal child', `export const A = () => <p>{'Hello world'}</p>;`, 'Hello world'],
    ['a template literal child', 'export const A = () => <p>{`Hello world`}</p>;', 'Hello world'],
    ['a template literal with a value', 'export const A = (p: { n: number }) => <p>{`${p.n} files selected`}</p>;', 'files selected'],
    ['both ternary branches', `export const A = (p: { ok: boolean }) => <p>{p.ok ? 'Saved' : 'Failed'}</p>;`, 'Failed'],
    ['a logical branch', `export const A = (p: { ok: boolean }) => <p>{p.ok && 'All good'}</p>;`, 'All good'],
    ['a fallback after ||', `export const A = (p: { n?: string }) => <p>{p.n || 'Unnamed project'}</p>;`, 'Unnamed project'],
    ['a ternary in a visible attribute', `export const A = (p: { ok: boolean }) => <button title={p.ok ? 'Stop it' : 'Start it'} />;`, 'Start it'],
  ])('reports %s', async (_name, code, text) => {
    const found = await lint(`${code}\n`, RENDERER);
    expect(found.length).toBeGreaterThan(0);
    expect(found.map((m) => m.message).join('\n')).toContain(text);
  });

  it('still reports a dot followed by prose, which is not a file extension', async () => {
    expect(await lint(`export const A = () => <p>{'.Done saving'}</p>;\n`, RENDERER)).toHaveLength(1);
  });

  it('reports each branch of a ternary', async () => {
    const found = await lint(`export const A = (p: { ok: boolean }) => <p>{p.ok ? 'Saved' : 'Failed'}</p>;\n`, RENDERER);
    expect(found).toHaveLength(2);
  });

  it.each([
    `export const A = () => <p>{' '}</p>;`,
    `export const A = () => <p>{'/'}</p>;`,
    `export const A = () => <p>{'src/main/index.ts'}</p>;`,
    `export const A = () => <p>{'task_board'}</p>;`,
    `export const A = (p: { x: string }) => <p>{p.x}</p>;`,
    `export const A = (p: { x: string }) => <p>{p.x ? p.x : p.x}</p>;`,
    `export const A = () => <code>{'git status'}</code>;`,
    `export const A = () => <span>.zip</span>;`,
    `export const A = () => <span>{'.skill'}</span>;`,
  ])('does not report letterless text, paths, identifiers or expressions: %s', async (code) => {
    expect(await lint(`${code}\n`, RENDERER)).toHaveLength(0);
  });
});

describe('visible-text keys in objects [spec:app-translation-completeness#S2]', () => {
  it.each(['label', 'help', 'title', 'description', 'message', 'placeholder', 'hint', 'detail', 'note'])(
    'reports a literal %s in the renderer and in the main process',
    async (key) => {
      const code = `export const x = { ${key}: 'Choose a folder' };\n`;
      expect(await lint(code, RENDERER)).toHaveLength(1);
      expect(await lint(code, MAIN)).toHaveLength(1);
    },
  );

  it('reports a template value and ternary values', async () => {
    const code = 'export const x = (ok: boolean) => ({ label: `Open folder`, help: ok ? "It works" : "It broke" });\n';
    expect(await lint(code, RENDERER)).toHaveLength(3);
  });

  it('does not report catalog calls, technical keys, identifiers or paths', async () => {
    const code = [
      `export const x = { label: t('shell.save'), id: 'save-button', kind: 'Primary action', file: 'a b' };`,
      `export const y = { title: 'main.tsx', description: 'src/main/index.ts', message: 'task_board' };`,
    ].join('\n');
    expect(await lint(`${code}\n`, RENDERER)).toHaveLength(0);
  });

  it('leaves shared code alone, which holds no screen text by itself', async () => {
    expect(await lint(`export const x = { label: 'Choose a folder' };\n`, 'src/shared/rules.ts')).toHaveLength(0);
  });
});

describe('toast helpers [spec:app-translation-completeness#S2]', () => {
  it.each([
    `toastResult(result, 'Folder added');`,
    `toastPartialFailure('Some folders failed', undefined);`,
    `toastAnswer(answer, 'Saved', 'Could not save');`,
    `toastInfo('Nothing to resume');`,
    `toast.success('Folder added');`,
  ])('reports a literal text argument: %s', async (code) => {
    expect((await lint(`${code}\n`, RENDERER)).length).toBeGreaterThan(0);
  });

  it('does not report catalog texts or a result object', async () => {
    const code = `toastResult(result, t('shell.saved'));\ntoastFailure(result, 'task-link');\n`;
    expect(await lint(`${code}\n`, RENDERER)).toHaveLength(0);
  });
});

describe('more native surfaces [spec:app-translation-completeness#S2]', () => {
  it.each([
    `tray.setToolTip('dev team is idle');`,
    `win.setTitle('Preferences window');`,
    `menu.append(new MenuItem({ label: 'Show everything' }));`,
    `electron.dialog.showMessageBox(win, { message: 'Discard changes?' });`,
    `dialog.showErrorBox('Something broke', 'It will not start');`,
  ])('reports: %s', async (code) => {
    expect((await lint(`${code}\n`, MAIN)).length).toBeGreaterThan(0);
  });

  it('does not report catalog texts or the product name', async () => {
    const code = `tray.setToolTip(tr('tray.tooltip'));\nwin.setTitle('dev-team-agents');\nelectron.dialog.showOpenDialog({ title: tr('dialog.pick') });\n`;
    expect(await lint(code, MAIN)).toHaveLength(0);
  });
});

describe('product names are never reported [spec:app-translation-completeness#S4]', () => {
  const names = (JSON.parse(readFileSync(join(APP_DIR, 'src/shared/i18n/productNames.json'), 'utf8')) as { names: string[] }).names;

  it('lists dev-team-agents and the names from the glossary', () => {
    const glossary = readFileSync(join(APP_DIR, 'src/shared/i18n/GLOSSARY.md'), 'utf8');
    expect(names).toContain('dev-team-agents');
    for (const name of names) expect(glossary).toContain(name);
  });

  it.each(names)('does not report <p>%s</p>', async (name) => {
    expect(await lint(`export const A = () => <p>${name}</p>;\n`, RENDERER)).toHaveLength(0);
  });

  it('still reports a sentence that contains a product name', async () => {
    expect(await lint(`export const A = () => <p>Open dev-team-agents now</p>;\n`, RENDERER)).toHaveLength(1);
  });
});
