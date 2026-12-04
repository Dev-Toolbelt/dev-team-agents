/**
 * The native catalog areas (menu, tray, About, notification) hold today's English literals and
 * a Portuguese text for each. Catalog-only: the surfaces are wired in later tasks.
 * Contract: docs/specs/app-native-surfaces-translation-contract.md (§ Catalog areas, notificationText).
 */
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';

import { createTranslator, type MessageKey } from '../../src/shared/i18n/index.js';
import * as about from '../../src/shared/i18n/about.js';
import * as menu from '../../src/shared/i18n/menu.js';
import * as notification from '../../src/shared/i18n/notification.js';
import * as tray from '../../src/shared/i18n/tray.js';

const productNames: readonly string[] = (
  JSON.parse(readFileSync(resolve(__dirname, '../../src/shared/i18n/productNames.json'), 'utf8')) as { names: string[] }
).names;
/** Single-word technical labels the glossary has no Portuguese for. */
const KEPT_ENGLISH = ['Electron', 'Build'];

const AREAS = { menu, tray, about, notification } as const;
const KNOWN_NOTIFICATION_CODES = [
  'update.available', 'update.applied', 'context.critical', 'context.warning', 'layout.upgrade_available',
  'session.uncommitted', 'tip.daily', 'docs.session_summary_stale', 'health_check.never', 'session.waiting',
  'tasks.pr_created', 'tasks.session_done', 'tasks.review_findings', 'tasks.session_abandoned',
];
const ALLOWED_NOTIFICATION_FIELDS = ['projectName', 'level'];

const placeholders = (text: string): string[] => [...text.matchAll(/\{(\w+)\}/g)].map((m) => m[1]!).sort();
const productText = (text: string): string => text.replace(/\{app\}/g, 'Dev Team Agents');
const enValues = (area: { en: Record<string, string> }): string[] => Object.values(area.en).map(productText);

describe('native catalog Portuguese is filled [spec:app-native-surfaces-translation#S1]', () => {
  for (const [name, area] of Object.entries(AREAS)) {
    describe(name, () => {
      const entries = Object.entries(area.en) as [string, string][];
      const ptBR = area.ptBR as Record<string, string>;

      it('has English texts', () => {
        expect(entries.length).toBeGreaterThan(0);
      });

      it.each(entries)('%s: ptBR is non-empty, keeps placeholders, and differs from en unless it is a kept name', (key, en) => {
        const pt = ptBR[key];
        expect(pt, key + ' has no Portuguese').toBeTruthy();
        expect(placeholders(pt!)).toEqual(placeholders(en));
        const bare = en.replace(/\{\w+\}/g, '').trim();
        const kept = bare === '' || productNames.includes(bare) || KEPT_ENGLISH.includes(bare);
        if (!kept) expect(pt).not.toBe(en);
      });

      it.each(entries)('%s: translates to Portuguese in pt-BR and to English in en', (key, en) => {
        const vars = { app: 'Dev Team Agents', count: 2, projectName: 'Acme', level: 'info', version: '1.2.3', path: '/bin/x', year: 2026, percent: 42 };
        expect(createTranslator('pt-BR')(key as MessageKey, vars)).toBe(ptBR[key]!.replace(/\{(\w+)\}/g, (_m, n: string) => String(vars[n as keyof typeof vars])));
        expect(createTranslator('en')(key as MessageKey, vars)).toBe(en.replace(/\{(\w+)\}/g, (_m, n: string) => String(vars[n as keyof typeof vars])));
      });
    });
  }
});

describe('application menu keeps today\'s English [spec:app-native-surfaces-translation#S1]', () => {
  it('pins the app-defined items', () => {
    expect(menu.en['menu.about']).toBe('About {app}');
    expect(menu.en['menu.help']).toBe('Help');
  });
  it('shows About in Portuguese with the product name kept', () => {
    expect(createTranslator('pt-BR')('menu.about', { app: 'Dev Team Agents' })).toMatch(/Dev Team Agents/);
    expect(createTranslator('pt-BR')('menu.about', { app: 'Dev Team Agents' })).not.toMatch(/^About/);
  });
});

describe('tray menu keeps today\'s English [spec:app-native-surfaces-translation#S2]', () => {
  it('pins the five items', () => {
    expect(tray.en).toMatchObject({
      'tray.open': 'Open {app}',
      'tray.recent': 'Recent notifications',
      'tray.none': 'None yet',
      'tray.pause': 'Pause notifications',
      'tray.quit': 'Quit {app}',
    });
  });
  it('holds the tooltip text: one and many unread, and paused', () => {
    const values = enValues(tray);
    expect(values).toContain('{count} new notification');
    expect(values).toContain('{count} new notifications');
    expect(values).toContain('notifications paused');
  });
  it('translates each item to Portuguese', () => {
    const t = createTranslator('pt-BR');
    for (const key of ['tray.open', 'tray.recent', 'tray.none', 'tray.pause', 'tray.quit'] as const) {
      expect(t(key, { app: 'X' })).not.toBe(createTranslator('en')(key, { app: 'X' }));
    }
  });
});

describe('About window texts keep today\'s English [spec:app-native-surfaces-translation#S3]', () => {
  const literals = [
    'About Dev Team Agents', 'About links', 'Version', 'Application', 'Electron', 'Build', 'Update channel',
    'Signed application releases', 'Packaged and signed', 'Packaged beta', 'Development', 'Technical details',
    'CLI resolution', 'CLI source', 'Harness/store version', 'JSON contract', 'Write actions',
    'None in this session', 'Unavailable', 'Not installed', 'Not resolved', 'Release notes', 'Acknowledgments',
    'Privacy', 'Checking for updates…', 'Looking for a newer signed version of Dev Team Agents.',
    'App is up to date', 'Update now', 'Downloading…', 'Restart and install', 'Try again', 'Check again',
    'Open release', 'Please wait', 'Update ready', 'Restart Dev Team Agents to finish installation.',
    'Restarting to install update…', 'The app will close and reopen automatically.',
    'Preparing the signed update…', 'Could not check for updates', 'Could not check for updates. Try again.',
    'Could not download the update. Try again.', 'Could not start the installer. Try again.',
    'The About window could not reach the application service.', 'Automatic updates are unavailable',
    'Update now downloads the signed update, then restarts the app to finish installation.',
    'Automatic updates are unavailable in a development build.',
    'This unsigned build can only be updated manually from its release page.',
    'Automatic updates are not available on this platform.',
    'No signed application release is available yet.',
  ];
  it.each(literals)('has the English text "%s"', (literal) => {
    expect(enValues(about)).toContain(literal);
  });
  it('shows version-bearing texts with the version as a variable, not catalog text', () => {
    const t = createTranslator('pt-BR');
    const withVersion = Object.keys(about.en).filter((k) => /\{version\}/.test((about.en as Record<string, string>)[k]!));
    expect(withVersion.length).toBeGreaterThan(0);
    for (const key of withVersion) expect(t(key as MessageKey, { version: '9.9.9' })).toContain('9.9.9');
  });
});

describe('notification codes built from structured fields [spec:app-native-surfaces-translation#S5]', () => {
  const entries = Object.entries(notification.en) as [string, string][];

  it('has at least one code with a full text in both languages', () => {
    expect(entries.length).toBeGreaterThan(0);
  });
  it.each(entries)('%s: is notification.<known code> and interpolates only projectName and level', (key, en) => {
    expect(key.startsWith('notification.')).toBe(true);
    expect(KNOWN_NOTIFICATION_CODES).toContain(key.slice('notification.'.length));
    for (const name of placeholders(en)) expect(ALLOWED_NOTIFICATION_FIELDS).toContain(name);
  });
  it.each(entries)('%s: Portuguese keeps the project name when the text carries it', (key, en) => {
    const vars = { projectName: 'Acme', level: 'warning' };
    const pt = createTranslator('pt-BR')(key as MessageKey, vars);
    expect(pt).not.toBe(createTranslator('en')(key as MessageKey, vars));
    if (en.includes('{projectName}')) expect(pt).toContain('Acme');
  });
});
