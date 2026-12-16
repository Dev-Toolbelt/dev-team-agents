import { describe, expect, it } from 'vitest';

import type { ToolRecord, ToolsReport } from '../src/shared/api.js';
import { createTranslator } from '../src/shared/i18n/index.js';
import { addToPathText, folderName, pathNoticeCount, summarizeTools } from '../src/shared/toolsSummary.js';

const tool = (name: string, status: ToolRecord['status'], reason: string | null = null): ToolRecord => ({
  name,
  version: null,
  purpose: '',
  status,
  method: null,
  path: null,
  reason,
});
const report = (tools: ToolRecord[], extra: Partial<ToolsReport> = {}): ToolsReport => ({
  bin_dir: '/b',
  platform: 'linux',
  skipped_all: null,
  on_path: true,
  tools,
  ...extra,
});

describe('summarizeTools (ADR-0060)', () => {
  it('is quiet when everything was already there, or the install was switched off', () => {
    expect(summarizeTools(report([tool('jq', 'present')]))).toEqual({ kind: 'quiet' });
    expect(summarizeTools(report([], { skipped_all: 'DEVTEAM_SKIP_TOOLS=1' }))).toEqual({ kind: 'quiet' });
  });

  it('names what was installed, and the PATH fix when the bin directory is off it', () => {
    expect(summarizeTools(report([tool('jq', 'installed'), tool('rg', 'installed')]))).toEqual({
      kind: 'installed',
      title: 'Installed helper tools: jq, rg.',
    });
    expect(summarizeTools(report([tool('jq', 'installed')], { on_path: false }))).toMatchObject({
      kind: 'installed',
      title: 'Installed helper tools: jq. Add the b folder to your PATH to use this tool.',
    });
  });

  it('reports a failure with its reason even when other tools were installed', () => {
    const outcome = summarizeTools(report([tool('jq', 'installed'), tool('semgrep', 'failed', 'offline')]));
    expect(outcome).toEqual({
      kind: 'problem',
      title: '1 helper tool could not be installed',
      detail: 'semgrep (failed): offline',
    });
  });

  it('reports skipped tools as a problem too', () => {
    expect(summarizeTools(report([tool('a', 'skipped', 'no asset'), tool('b', 'skipped')]))).toMatchObject({
      kind: 'problem',
      title: '2 helper tools were skipped',
    });
  });
});

describe('the PATH notice', () => {
  it.each([
    ['/home/u/.local/bin', 'bin'],
    ['/home/u/.local/bin/', 'bin'],
    ['C:\\Users\\u\\AppData\\Local\\devteam\\bin', 'bin'],
    ['C:\\tools\\', 'tools'],
    ['bin', 'bin'],
    ['/', '/'],
  ])('names only the folder of %s', (dir, name) => {
    expect(folderName(dir)).toBe(name);
  });

  it('is worded for one tool or several, in both languages, and never shows the full path', () => {
    const en = createTranslator('en');
    const pt = createTranslator('pt-BR');
    expect(addToPathText(en, '/home/u/.local/bin', 1)).toBe('Add the bin folder to your PATH to use this tool.');
    expect(addToPathText(en, '/home/u/.local/bin', 2)).toBe('Add the bin folder to your PATH to use these tools.');
    expect(addToPathText(pt, '/home/u/.local/bin', 1)).toBe('Adicione a pasta bin ao seu PATH para usar esta ferramenta.');
    expect(addToPathText(pt, '/home/u/.local/bin', 3)).toBe('Adicione a pasta bin ao seu PATH para usar estas ferramentas.');
    expect(addToPathText(en, '/home/u/.local/bin', 2)).not.toContain('.local');
  });

  it.each([null, ''])('carries no notice and no directory to copy when bin_dir is %j', (bin_dir) => {
    expect(summarizeTools(report([tool('jq', 'installed')], { on_path: false, bin_dir }))).toEqual({ kind: 'installed', title: 'Installed helper tools: jq.' });
  });

  it('counts what the install put in the bin directory, at least one', () => {
    expect(pathNoticeCount(report([tool('jq', 'installed'), tool('rg', 'present'), tool('x', 'failed')]))).toBe(2);
    expect(pathNoticeCount(report([]))).toBe(1);
    expect(summarizeTools(report([tool('jq', 'installed'), tool('rg', 'installed')], { on_path: false }))).toEqual({
      kind: 'installed',
      title: 'Installed helper tools: jq, rg. Add the b folder to your PATH to use these tools.',
      binDir: '/b',
    });
  });
});
