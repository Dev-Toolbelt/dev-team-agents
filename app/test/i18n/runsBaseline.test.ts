/**
 * The Runs area is translated, not baselined (spec app-run-center S58): app/i18n-baseline.json lists no path of it, and the
 * project's own lint config finds no visible text outside the catalog in the files of the feature.
 */
import { readFileSync } from 'node:fs';
import { join } from 'node:path';

import { ESLint } from 'eslint';
import { describe, expect, it } from 'vitest';

const APP_DIR = join(import.meta.dirname, '..', '..');
const FEATURE_FILES = [
  'src/renderer/runs',
  'src/renderer/newProject/RunScreen.tsx',
  'src/renderer/newProject/IntakeScreen.tsx',
  'src/renderer/tools/ToolIntakeScreen.tsx',
  'src/renderer/screens/ProjectRunOutputs.tsx',
  'src/renderer/screens/ProjectWorkspace.tsx',
  'src/renderer/screens/ProjectRow.tsx',
  'src/renderer/App.tsx',
  'src/main/workflowQueue.ts',
  'src/main/workflowSupervisor.ts',
  'src/main/workflowIpc.ts',
  'src/main/index.ts',
];

describe('the i18n baseline [spec:app-run-center#S60]', () => {
  const baseline = (JSON.parse(readFileSync(join(APP_DIR, 'i18n-baseline.json'), 'utf8')) as { areas: Record<string, string[]> }).areas;

  it('holds no path of the run surface, so none of it is exempt from the rule', () => {
    const prefixes = Object.values(baseline).flat();
    for (const file of FEATURE_FILES) {
      for (const prefix of prefixes) expect(file.startsWith(prefix) || prefix.startsWith(file), `${file} is covered by ${prefix}`).toBe(false);
    }
  });

  it('keeps every file of the feature free of untranslated visible text under the project lint config', async () => {
    const eslint = new ESLint({ cwd: APP_DIR });
    const results = await eslint.lintFiles(FEATURE_FILES.map((file) => join(APP_DIR, file)).map((file) => (file.endsWith('/runs') ? `${file}/**/*.{ts,tsx}` : file)));
    expect(results.length).toBeGreaterThan(10);
    const found = results.flatMap((result) => result.messages.filter((message) => message.ruleId === 'i18n/no-untranslated-text').map((message) => `${result.filePath}:${String(message.line)} ${message.message}`));
    expect(found).toEqual([]);
  });
});
