import { existsSync, readFileSync, readdirSync } from 'node:fs';
import { join } from 'node:path';

import { describe, expect, it } from 'vitest';

import { linkLabelKey } from '../src/renderer/plugins/linkLabel.js';
import { en, ptBR } from '../src/shared/i18n/integrations.js';

const PLUGINS_DIR = join(import.meta.dirname, '..', '..', 'plugins');

const links = readdirSync(PLUGINS_DIR)
  .map((name) => join(PLUGINS_DIR, name, 'plugin.json'))
  .filter((file) => existsSync(file))
  .flatMap((file) => (JSON.parse(readFileSync(file, 'utf8')) as { links?: readonly { label: string }[] }).links ?? []);

describe('the link labels of the shipped plugin manifests', () => {
  it('are found', () => {
    expect(links.length).toBeGreaterThan(0);
  });

  it.each(links.map((link) => link.label))('%s has an English and a Portuguese text', (label) => {
    const key = linkLabelKey(label);
    expect((en as Readonly<Record<string, string>>)[key]).toBeTruthy();
    expect((ptBR as Readonly<Record<string, string>>)[key]).toBeTruthy();
  });
});
