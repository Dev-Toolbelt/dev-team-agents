/**
 * The lint rule that catches visible text written outside the catalog.
 *
 * Contract for the implementation (decided here, from docs/specs/app-translation-completeness.md):
 *   - rule module   : app/eslint-rules/no-untranslated-text.mjs (default export: the ESLint rule)
 *   - plugin module : app/eslint-rules/index.mjs (default export: { rules: { 'no-untranslated-text': rule } }),
 *                     registered in app/eslint.config.mjs under the plugin name `i18n`, severity `error`
 *   - rule option   : { baseline: Record<area, string[]> } - repo-relative path prefixes (from app/) per
 *                     not-yet-migrated area; a file under any listed prefix is not reported
 *   - baseline file : app/i18n-baseline.json - { "areas": { "<area>": ["<path prefix>", ...] } }, one area
 *                     per line, read by eslint.config.mjs and passed as the `baseline` option
 *   - message       : names the offending text (quoted) and the rule's report location is the text itself
 */
import { readFileSync, existsSync, readdirSync } from 'node:fs';
import { join } from 'node:path';
import { pathToFileURL } from 'node:url';

import { ESLint } from 'eslint';
import tseslint from 'typescript-eslint';
import { beforeAll, describe, expect, it } from 'vitest';

const APP_DIR = join(import.meta.dirname, '..', '..');
const RULE_ID = 'i18n/no-untranslated-text';

type Baseline = Record<string, string[]>;
let plugin: unknown;

beforeAll(async () => {
  const mod = (await import(pathToFileURL(join(APP_DIR, 'eslint-rules', 'index.mjs')).href)) as { default: unknown };
  plugin = mod.default;
});

async function lint(code: string, filePath: string, baseline: Baseline = {}) {
  const eslint = new ESLint({
    cwd: APP_DIR,
    overrideConfigFile: true,
    overrideConfig: [
      {
        files: ['**/*.ts', '**/*.tsx'],
        languageOptions: {
          parser: tseslint.parser,
          parserOptions: { ecmaFeatures: { jsx: true } },
        },
        plugins: { i18n: plugin as never },
        rules: { [RULE_ID]: ['error', { baseline }] },
      },
    ],
  });
  const [result] = await eslint.lintText(code, { filePath: join(APP_DIR, filePath) });
  return (result?.messages ?? []).filter((m) => m.ruleId === RULE_ID);
}

const RENDERER = 'src/renderer/somewhere/Panel.tsx';
const MAIN = 'src/main/somewhere.ts';

describe('visible text outside the catalog [spec:app-translation-completeness#S2]', () => {
  it('reports JSX text and names the text and its line', async () => {
    const found = await lint(`export const A = () => (\n  <p>\n    Save your changes\n  </p>\n);\n`, RENDERER);
    expect(found).toHaveLength(1);
    expect(found[0]?.message).toContain('Save your changes');
    expect(found[0]?.line).toBe(3);
  });

  it('reports a string literal in a visible JSX attribute', async () => {
    const found = await lint(`export const A = () => <button title="Close the panel" />;\n`, RENDERER);
    expect(found).toHaveLength(1);
    expect(found[0]?.message).toContain('Close the panel');
  });

  it('does not report text that comes from the catalog', async () => {
    const code = `export const A = () => { const t = useT(); return <button title={t('shell.close')}>{t('shell.save')}</button>; };\n`;
    expect(await lint(code, RENDERER)).toHaveLength(0);
  });

  it('does not report whitespace or text with no letters', async () => {
    expect(await lint(`export const A = () => <p>  {x}  /  {y} 12 </p>;\n`, RENDERER)).toHaveLength(0);
  });

  it.each([
    ['code', 'git checkout main'],
    ['pre', 'npm run lint'],
    ['kbd', 'Ctrl'],
  ])('does not report technical text inside <%s> [S9 exemption]', async (tag, text) => {
    expect(await lint(`export const A = () => <${tag}>${text}</${tag}>;\n`, RENDERER)).toHaveLength(0);
  });

  it('does not report content passed through expressions (agent output, user content, CLI messages) [S9 exemption]', async () => {
    const code = `export const A = (p: { output: string; error: string }) => <div><pre>{p.output}</pre><p>{p.error}</p></div>;\n`;
    expect(await lint(code, RENDERER)).toHaveLength(0);
  });

  it('does not report technical identifiers used as attributes [S9 exemption]', async () => {
    const code = `export const A = () => <input name="projectName" type="text" className="w-full" data-testid="name" />;\n`;
    expect(await lint(code, RENDERER)).toHaveLength(0);
  });

  it('does not report text in an area still listed in the baseline', async () => {
    const baseline = { onboarding: ['src/renderer/onboarding/'] };
    const code = `export const A = () => <h1>Welcome aboard</h1>;\n`;
    expect(await lint(code, 'src/renderer/onboarding/Welcome.tsx', baseline)).toHaveLength(0);
    expect(await lint(code, 'src/renderer/projects/Welcome.tsx', baseline)).toHaveLength(1);
  });

  it('reports again once the area leaves the baseline', async () => {
    const code = `export const A = () => <h1>Welcome aboard</h1>;\n`;
    expect(await lint(code, 'src/renderer/onboarding/Welcome.tsx', {})).toHaveLength(1);
  });
});

describe('native surfaces outside the catalog [spec:app-translation-completeness#S2]', () => {
  it('reports a literal menu label', async () => {
    const found = await lint(`Menu.buildFromTemplate([{ label: 'Quit the app', click: () => {} }]);\n`, MAIN);
    expect(found).toHaveLength(1);
    expect(found[0]?.message).toContain('Quit the app');
  });

  it('reports a literal label in a nested submenu', async () => {
    const code = `Menu.buildFromTemplate([{ label: tr('menu.help'), submenu: [{ label: 'Docs' }] }]);\n`;
    const found = await lint(code, MAIN);
    expect(found).toHaveLength(1);
    expect(found[0]?.message).toContain('Docs');
  });

  it('reports a literal notification title and body', async () => {
    const found = await lint(`new Notification({ title: 'Task finished', body: 'All done' }).show();\n`, MAIN);
    expect(found.map((m) => m.message).join('\n')).toMatch(/Task finished[\s\S]*All done|All done[\s\S]*Task finished/);
    expect(found).toHaveLength(2);
  });

  it.each([
    `dialog.showMessageBox(win, { message: 'Discard changes?', buttons: [tr('dialog.ok')] });`,
    `dialog.showMessageBoxSync({ title: 'Heads up', message: tr('dialog.m') });`,
    `dialog.showErrorBox('Something broke', tr('dialog.m'));`,
    `dialog.showOpenDialog({ title: 'Pick a folder' });`,
  ])('reports a literal dialog text: %s', async (code) => {
    expect(await lint(`${code}\n`, MAIN)).toHaveLength(1);
  });

  it('does not report catalog calls, identifiers, or option values that are not text', async () => {
    const code = [
      `Menu.buildFromTemplate([{ label: tr('menu.help'), role: 'quit', type: 'separator', id: 'app-quit' }]);`,
      `new Notification({ title: tr('notification.done'), body: output, silent: true });`,
      `dialog.showOpenDialog({ title: tr('dialog.pick'), properties: ['openDirectory'] });`,
    ].join('\n');
    expect(await lint(`${code}\n`, MAIN)).toHaveLength(0);
  });

  it('does not report a native area still listed in the baseline', async () => {
    const baseline = { tray: ['src/main/tray'] };
    const code = `Menu.buildFromTemplate([{ label: 'Open window' }]);\n`;
    expect(await lint(code, 'src/main/tray.ts', baseline)).toHaveLength(0);
  });
});

describe('the rule runs in the app lint [spec:app-translation-completeness#S2]', () => {
  it('is on as an error for app sources', async () => {
    const eslint = new ESLint({ cwd: APP_DIR });
    const config = (await eslint.calculateConfigForFile(join(APP_DIR, RENDERER))) as {
      rules?: Record<string, unknown>;
    };
    const setting = config.rules?.[RULE_ID] as unknown[] | undefined;
    expect(setting?.[0]).toBe(2);
  });

  it('is not applied to tests, whose strings are not interface text', async () => {
    const eslint = new ESLint({ cwd: APP_DIR });
    const config = (await eslint.calculateConfigForFile(join(APP_DIR, 'test/i18n/x.test.ts'))) as {
      rules?: Record<string, unknown>;
    };
    const setting = config.rules?.[RULE_ID] as unknown[] | undefined;
    expect(setting === undefined || setting[0] === 0).toBe(true);
  });
});

describe('baseline of areas not migrated yet [spec:app-translation-completeness#S3]', () => {
  const file = join(APP_DIR, 'i18n-baseline.json');
  const areas = readdirSync(join(APP_DIR, 'src/shared/i18n'))
    .filter((f) => f.endsWith('.ts') && f !== 'index.ts')
    .map((f) => f.replace(/\.ts$/, ''));

  it('exists as one JSON entry per area, each on its own line, so tasks never touch the same lines', () => {
    expect(existsSync(file)).toBe(true);
    const text = readFileSync(file, 'utf8');
    const parsed = JSON.parse(text) as { areas: Baseline };
    const names = Object.keys(parsed.areas);
    const entryLines = text.split('\n').filter((l) => /^\s*"[\w-]+"\s*:\s*\[/.test(l));
    expect(entryLines).toHaveLength(names.length);
    for (const line of entryLines) expect(line).toMatch(/\]\s*,?\s*$/);
  });

  it('names only catalog areas and path prefixes that exist', () => {
    const parsed = JSON.parse(readFileSync(file, 'utf8')) as { areas: Baseline };
    for (const [area, prefixes] of Object.entries(parsed.areas)) {
      expect(areas, `unknown area ${area}`).toContain(area);
      expect(prefixes.length).toBeGreaterThan(0);
      for (const p of prefixes) {
        const dir = p.endsWith('/') ? p : p.replace(/\/?$/, '');
        const hit = existsSync(join(APP_DIR, dir)) || ['.ts', '.tsx'].some((e) => existsSync(join(APP_DIR, dir + e)));
        expect(hit, `${area}: ${p} does not exist`).toBe(true);
      }
    }
  });
});
