/**
 * `validate-builder-config.mjs` run as a process, the way CI runs it: the real
 * `electron-builder.yml` must pass, and a key electron-builder's schema does not know
 * (the root `zip:` that failed the 0.8.0 release) must fail naming that key.
 */
import { spawnSync } from 'node:child_process';
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

import { afterEach, beforeEach, describe, expect, it } from 'vitest';

const script = fileURLToPath(new URL('../scripts/validate-builder-config.mjs', import.meta.url));
const realConfig = fileURLToPath(new URL('../electron-builder.yml', import.meta.url));

let dir: string;

beforeEach(() => {
  dir = mkdtempSync(join(tmpdir(), 'builder-config-'));
});

afterEach(() => {
  rmSync(dir, { recursive: true, force: true });
});

const run = (...args: string[]) => spawnSync(process.execPath, [script, ...args], { encoding: 'utf8' });

describe('validate-builder-config', () => {
  it('accepts the real electron-builder.yml', () => {
    const result = run();
    expect(result.status, result.stderr).toBe(0);
  });

  it('rejects a root-level zip key and names it', () => {
    const copy = join(dir, 'electron-builder.yml');
    writeFileSync(copy, `${readFileSync(realConfig, 'utf8')}\nzip:\n  artifactName: x\n`);
    const result = run(copy);
    expect(result.status, result.stderr).toBe(1);
    expect(result.stderr).toContain("'zip'");
  });

  it('rejects an empty file as not a mapping', () => {
    const copy = join(dir, 'empty.yml');
    writeFileSync(copy, '');
    const result = run(copy);
    expect(result.status, result.stderr).toBe(1);
    expect(result.stderr).toContain('is not a YAML mapping');
  });

  it('refuses a config with extends', () => {
    const copy = join(dir, 'extends.yml');
    writeFileSync(copy, 'extends: base\n');
    const result = run(copy);
    expect(result.status, result.stderr).toBe(1);
    expect(result.stderr).toContain('validates the raw file only');
  });
});
