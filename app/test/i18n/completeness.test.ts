/**
 * A Portuguese table that lacks a key must not compile, and the shipped tables must be complete.
 * The check is the type system: `ptBR` is typed from the `en` keys in each area module.
 */
/// <reference types="vite/client" />
import { existsSync, readFileSync, readdirSync } from 'node:fs';
import { join } from 'node:path';

import ts from 'typescript';
import { describe, expect, it } from 'vitest';

import * as catalogIndex from '../../src/shared/i18n/index.js';

const I18N_DIR = join(import.meta.dirname, '..', '..', 'src', 'shared', 'i18n');
const MODULES = import.meta.glob('../../src/shared/i18n/*.ts');
const AREAS = readdirSync(I18N_DIR)
  .filter((f) => f.endsWith('.ts') && f !== 'index.ts')
  .map((f) => f.replace(/\.ts$/, ''));

/** TypeScript reports and requests files with forward slashes on every OS; `join` gives backslashes on Windows. */
const normalize = (f: string): string => f.replace(/\\/g, '/');

function diagnosticsFor(rawFile: string, source: string): string[] {
  const file = normalize(rawFile);
  const options: ts.CompilerOptions = {
    strict: true,
    noEmit: true,
    skipLibCheck: true,
    target: ts.ScriptTarget.ES2022,
    module: ts.ModuleKind.ESNext,
    moduleResolution: ts.ModuleResolutionKind.Bundler,
    types: [],
  };
  const host = ts.createCompilerHost(options);
  const read = host.readFile.bind(host);
  const exists = host.fileExists.bind(host);
  const getSource = host.getSourceFile.bind(host);
  host.readFile = (f) => (normalize(f) === file ? source : read(f));
  host.fileExists = (f) => normalize(f) === file || exists(f);
  host.getSourceFile = (f, lang, onError, shouldCreate) =>
    normalize(f) === file ? ts.createSourceFile(f, source, lang) : getSource(f, lang, onError, shouldCreate);
  const program = ts.createProgram([file], options, host);
  return ts
    .getPreEmitDiagnostics(program)
    .filter((d) => d.file !== undefined && normalize(d.file.fileName) === file)
    .map((d) => ts.flattenDiagnosticMessageText(d.messageText, '\n'));
}

const PROBE = 'zz.probe';

/** Adds an English text that has no Portuguese version, which is the state S1 describes. */
function withEnglishOnlyKey(source: string): string {
  const empty = 'export const en = {} as const;';
  if (source.includes(empty)) {
    return source.replace(empty, "export const en = { '" + PROBE + "': 'Probe' } as const;");
  }
  const open = 'export const en = {\n';
  return source.replace(open, open + "  '" + PROBE + "': 'Probe',\n");
}

describe('missing Portuguese text fails [spec:app-translation-completeness#S1]', () => {
  it('finds the area modules to check', () => {
    expect(AREAS.length).toBeGreaterThanOrEqual(14);
    expect(AREAS).toContain('account');
    expect(AREAS).toContain('navigation');
  });

  it.each(AREAS)('%s: is registered in the translator', async (area) => {
    const mod = (await MODULES['../../src/shared/i18n/' + area + '.ts']?.()) as { en: Record<string, string> };
    const translate = catalogIndex.createTranslator('en');
    const missing = Object.keys(mod.en).filter((key) => translate(key as catalogIndex.MessageKey) === catalogIndex.MISSING_TEXT);
    expect(missing).toEqual([]);
  });

  it.each(AREAS)('%s: an English text with no Portuguese version does not type-check, and the error names it', (area) => {
    const file = join(I18N_DIR, `${area}.ts`);
    const source = readFileSync(file, 'utf8');
    const mutated = withEnglishOnlyKey(source);
    expect(mutated).not.toBe(source);
    expect(diagnosticsFor(file, mutated).join('\n')).toContain(PROBE);
  });
});

describe('complete translations pass [spec:app-translation-completeness#S3]', () => {
  it.each(AREAS)('%s: type-checks as shipped', (area) => {
    const file = join(I18N_DIR, `${area}.ts`);
    expect(diagnosticsFor(file, readFileSync(file, 'utf8'))).toEqual([]);
  });

  it.each(AREAS)('%s: ptBR has exactly the en keys', async (area) => {
    const mod = (await MODULES['../../src/shared/i18n/' + area + '.ts']?.()) as {
      en: Record<string, string>;
      ptBR: Record<string, string>;
    };
    expect(Object.keys(mod.ptBR).sort()).toEqual(Object.keys(mod.en).sort());
  });

  it('exposes the translator from the catalog entry', () => {
    expect(typeof catalogIndex.createTranslator).toBe('function');
  });
});

describe('glossary next to the translations [spec:app-translation-completeness#S4]', () => {
  const file = join(I18N_DIR, 'GLOSSARY.md');

  it('exists beside the catalog modules', () => {
    expect(existsSync(file)).toBe(true);
  });

  it('lists the "você" form, the terms kept in English and the product names never translated', () => {
    const text = readFileSync(file, 'utf8');
    expect(text).toMatch(/^#{1,3}\s+.*(form of address|tone).*$/im);
    expect(text).toMatch(/você/);
    expect(text).toMatch(/^#{1,3}\s+.*kept in English.*$/im);
    expect(text).toMatch(/^#{1,3}\s+.*product names.*$/im);
    expect(text).toMatch(/dev-team-agents/);
    const keptInEnglish = /kept in English[\s\S]*?(?=^#{1,3}\s|$(?![\s\S]))/im.exec(text)?.[0] ?? '';
    expect((keptInEnglish.match(/^\s*[-*|]\s*\S+/gm) ?? []).length).toBeGreaterThanOrEqual(3);
  });
});
