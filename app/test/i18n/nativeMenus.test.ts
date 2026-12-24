/**
 * The application menu, the tray menu and the tray tooltip are built from the catalog and rebuilt
 * on a language change (S1, S2, S7). Contract: docs/specs/app-native-surfaces-translation-contract.md.
 *
 * Seams pinned here (new, pure and Electron-free so they can be tested):
 * - `src/main/menuTemplates.ts` exports `applicationMenuTemplate(t, { platform, appName, onAbout })`
 *   and `trayMenuTemplate(t, feed, { appName, onOpen, onOpenProject, onPause, onQuit })`; both return
 *   Electron menu templates built only from the translator `t`.
 * - `trayTooltip(appName, unread, paused, t?)` in `src/main/background.ts` takes the translator last
 *   (English when omitted).
 * - `registerAppLanguageIpc` deps accept `onLanguageChanged(state)`, called after the translator is
 *   refreshed and the change event is sent; a throwing callback never fails the answer.
 */
import { mkdtemp, readFile, rm } from 'node:fs/promises';
import { readFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';

import type * as I18n from '../../src/shared/i18n/index.js';

import { afterEach, beforeEach, describe, expect, it, onTestFinished, vi } from 'vitest';

import { createTranslator } from '../../src/shared/i18n/index.js';
import * as dialog from '../../src/shared/i18n/dialog.js';
import { trayTooltip } from '../../src/main/background.js';
import { applicationMenuTemplate, trayMenuTemplate } from '../../src/main/menuTemplates.js';

const ROOT = resolve(__dirname, '../..');
const en = createTranslator('en');
const pt = createTranslator('pt-BR');
const APP = 'Dev Team Agents';

interface Item { label?: string; role?: string; type?: string; enabled?: boolean; checked?: boolean; click?: (...a: unknown[]) => void; submenu?: Item[] }
const labels = (items: readonly Item[]): string[] => items.flatMap((i) => [i.label ?? '', ...labels(i.submenu ?? [])]).filter((l) => l !== '');

describe('application menu [spec:app-native-surfaces-translation#S1]', () => {
  const build = (t: typeof en, platform: NodeJS.Platform, onAbout = vi.fn()) =>
    applicationMenuTemplate(t, { platform, appName: APP, onAbout }) as Item[];

  it('macOS English is today\'s: the app menu holds About and the OS roles stay roles', () => {
    const menu = build(en, 'darwin');
    expect(menu[0]!.label).toBe(APP);
    expect(menu[0]!.submenu![0]!.label).toBe('About Dev Team Agents');
    expect(menu.slice(1).map((m) => m.role)).toEqual(['editMenu', 'viewMenu', 'windowMenu']);
  });

  it('Windows English is today\'s: default roles plus a Help menu holding About', () => {
    const menu = build(en, 'win32');
    expect(menu.slice(0, 4).map((m) => m.role)).toEqual(['fileMenu', 'editMenu', 'viewMenu', 'windowMenu']);
    expect(menu[4]).toMatchObject({ label: 'Help' });
    expect(menu[4]!.submenu![0]!.label).toBe('About Dev Team Agents');
  });

  it('pt-BR gives Portuguese labels, keeps the product name, and leaves role items without a label', () => {
    const win = build(pt, 'win32');
    expect(win[4]!.label).toBe('Ajuda');
    expect(win[4]!.submenu![0]!.label).toBe('Sobre o Dev Team Agents');
    for (const item of win.slice(0, 4)) expect(item.label).toBeUndefined();
    expect(labels(build(pt, 'darwin'))).toContain('Sobre o Dev Team Agents');
  });

  it.each(['win32', 'linux'] as const)('%s binds no Ctrl+W and keeps the other Window items', (platform) => {
    const menu = build(en, platform);
    const windowMenu = menu.find((m) => m.role === 'windowMenu')!;
    expect(windowMenu.submenu!.map((m) => m.role)).toEqual(['minimize', 'zoom', 'close']);
    expect(windowMenu.submenu![2]).toEqual({ role: 'close', accelerator: 'Alt+F4', registerAccelerator: false });
    // `fileMenu` is quit only off macOS; no other role menu brings a Close item.
    expect(menu.map((m) => m.role).filter(Boolean)).toEqual(['fileMenu', 'editMenu', 'viewMenu', 'windowMenu']);
    expect(JSON.stringify(menu)).not.toMatch(/(Ctrl|Control|CmdOrCtrl|CommandOrControl)\+W/i);
  });

  it('macOS has no item that would bind ⌘W', () => {
    const menu = build(en, 'darwin');
    const roles = (items: readonly Item[]): string[] => items.flatMap((i) => [i.role ?? '', ...roles(i.submenu ?? [])]);
    // On macOS the default `fileMenu` is Close; the default `windowMenu` holds none.
    expect(roles(menu)).not.toContain('fileMenu');
    expect(roles(menu)).not.toContain('close');
  });

  it('About still opens the About window', () => {
    const onAbout = vi.fn();
    build(pt, 'win32', onAbout)[4]!.submenu![0]!.click!();
    expect(onAbout).toHaveBeenCalledOnce();
  });
});

describe('tray menu [spec:app-native-surfaces-translation#S2]', () => {
  const handlers = () => ({ appName: APP, onOpen: vi.fn(), onOpenProject: vi.fn(), onPause: vi.fn(), onQuit: vi.fn() });
  const feed = (items: unknown[], paused = false) => ({ items, unread: items.length, paused }) as never;
  const item = { id: '1', projectId: 'p1', projectName: 'Acme', message: 'Build is green' };

  it('English is today\'s menu', () => {
    const menu = trayMenuTemplate(en, feed([item]), handlers()) as Item[];
    const entries = menu.filter((m) => m.type !== 'separator');
    expect(entries.map((m) => m.label)).toEqual(['Open Dev Team Agents', 'Recent notifications', 'Pause notifications', 'Quit Dev Team Agents']);
    expect(entries[1]!.submenu![0]!.label).toBe('Acme: Build is green');
  });

  it('pt-BR gives Portuguese for open, recent, empty state, pause and quit', () => {
    const empty = trayMenuTemplate(pt, feed([]), handlers()) as Item[];
    expect(labels(empty)).toEqual(['Abrir o Dev Team Agents', 'Notificações recentes', 'Nenhuma ainda', 'Pausar notificações', 'Sair do Dev Team Agents']);
    const recent = empty.find((m) => m.label === 'Notificações recentes')!;
    expect(recent.enabled).toBe(false);
    expect(recent.submenu![0]!.enabled).toBe(false);
  });

  it('keeps the notification text as received and the pause state and click wiring', () => {
    const h = handlers();
    const menu = trayMenuTemplate(pt, feed([item], true), h) as Item[];
    const recent = menu.find((m) => m.label === 'Notificações recentes')!;
    expect(recent.submenu![0]!.label).toContain('Build is green');
    recent.submenu![0]!.click!();
    expect(h.onOpenProject).toHaveBeenCalledWith('p1');
    const pause = menu.find((m) => m.label === 'Pausar notificações')!;
    expect(pause).toMatchObject({ type: 'checkbox', checked: true });
    menu.find((m) => m.label === 'Sair do Dev Team Agents')!.click!();
    expect(h.onQuit).toHaveBeenCalledOnce();
  });
});

describe('tray tooltip [spec:app-native-surfaces-translation#S2]', () => {
  it('stays identical in English, with or without the translator', () => {
    expect(trayTooltip(APP, 2, true)).toBe('Dev Team Agents — 2 new notifications — notifications paused');
    expect(trayTooltip(APP, 1, false, en)).toBe('Dev Team Agents — 1 new notification');
    expect(trayTooltip(APP, 0, false, en)).toBe('Dev Team Agents');
  });

  it('uses the catalog plurals and the paused text in Portuguese', () => {
    expect(trayTooltip(APP, 1, false, pt)).toBe('Dev Team Agents — 1 nova notificação');
    expect(trayTooltip(APP, 3, true, pt)).toBe('Dev Team Agents — 3 novas notificações — notificações pausadas');
  });
});

describe('rebuild on a language change [spec:app-native-surfaces-translation#S7]', () => {
  let dir: string;
  beforeEach(async () => { dir = await mkdtemp(join(tmpdir(), 'devteam-native-menus-')); });
  afterEach(async () => { await rm(dir, { recursive: true, force: true }); });

  type Handler = (...args: unknown[]) => unknown;
  async function load(onLanguageChanged: (state: unknown) => unknown) {
    vi.resetModules();
    const handlers = new Map<string, Handler>();
    vi.doMock('electron', () => ({
      ipcMain: { handle: (c: string, l: Handler) => handlers.set(c, l) },
      app: { getPreferredSystemLanguages: () => ['en-US'], getSystemLocale: () => 'en-US' },
      BrowserWindow: { getAllWindows: () => [] },
    }));
    vi.doMock('../../src/shared/i18n/index.js', async (orig) => ({ ...(await orig<typeof I18n>()), APP_LANGUAGE_ENABLED: true }));
    onTestFinished(() => { vi.doUnmock('electron'); vi.doUnmock('../../src/shared/i18n/index.js'); });
    const ipc = await import('../../src/main/appLanguageIpc.js');
    const trusted = { indexUrl: 'file:///app/dist/renderer/index.html', devServerOrigin: null };
    ipc.registerAppLanguageIpc({
      userDataDir: dir, trustedRenderer: trusted, trustedAboutRenderer: { indexUrl: 'file:///a/about.html', devServerOrigin: null },
      onLanguageChanged,
    } as never);
    const set = (choice: string) => Promise.resolve(handlers.get('devteam:set-app-language')!({ senderFrame: { url: trusted.indexUrl, parent: null } }, { choice })) as Promise<{ ok: boolean }>;
    return { ipc, set };
  }

  it('calls the callback with the new state once the translator already follows it, so no restart is needed', async () => {
    let seen: string | undefined;
    const ref: { ipc?: Awaited<ReturnType<typeof load>>['ipc'] } = {};
    const { ipc, set } = await load(async (state) => {
      seen = (await ref.ipc!.mainTranslator())('menu.help');
      expect((state as { resolved: string }).resolved).toBe('pt-BR');
    });
    ref.ipc = ipc;
    expect((await set('pt-BR')).ok).toBe(true);
    expect(seen).toBe('Ajuda');
  });

  it('does not call it for a refused change, and a throwing rebuild does not fail the save', async () => {
    const cb = vi.fn(() => { throw new Error('rebuild failed'); });
    const { set } = await load(cb);
    expect((await set('klingon')).ok).toBe(false);
    expect(cb).not.toHaveBeenCalled();
    expect((await set('pt-BR')).ok).toBe(true);
    expect(JSON.parse(await readFile(join(dir, 'settings.json'), 'utf8'))).toMatchObject({ appLanguage: 'pt-BR' });
  });
});

describe('index.ts keeps no native text of its own [spec:app-native-surfaces-translation#S1]', () => {
  const source = readFileSync(join(ROOT, 'src/main/index.ts'), 'utf8');

  it.each([
    'About ${DISPLAY_NAME}', 'Open ${DISPLAY_NAME}', 'Quit ${DISPLAY_NAME}', "'Recent notifications'", "'None yet'",
    "'Pause notifications'", "label: 'Help'",
  ])('has moved %s into the catalog', (literal) => {
    expect(source).not.toContain(literal);
  });

  it('rebuilds the menu and the tray from the change callback', () => {
    expect(source).toMatch(/onLanguageChanged/);
  });
});

describe('insights report failures follow the language [spec:app-native-surfaces-translation#S8]', () => {
  const source = readFileSync(join(ROOT, 'src/main/index.ts'), 'utf8');
  const literals = ['No devteam CLI was found.', 'That project id is not valid.', 'The trend dates are not valid.'];

  it.each(literals)('index.ts no longer holds "%s"', (literal) => {
    expect(source).not.toContain(literal);
  });

  it.each(literals)('the catalog holds "%s" in English and a different Portuguese text', (literal) => {
    const key = Object.keys(dialog.en).find((k) => (dialog.en as Record<string, string>)[k] === literal);
    expect(key, literal).toBeDefined();
    expect((dialog.ptBR as Record<string, string>)[key!]).toBeTruthy();
    expect((dialog.ptBR as Record<string, string>)[key!]).not.toBe(literal);
  });
});

describe('the baseline [spec:app-native-surfaces-translation#S1]', () => {
  it('no longer lists the menu and tray areas', () => {
    const baseline = JSON.parse(readFileSync(join(ROOT, 'i18n-baseline.json'), 'utf8')) as { areas: Record<string, unknown[]> };
    expect(baseline.areas['menu'] ?? []).toEqual([]);
    expect(baseline.areas['tray'] ?? []).toEqual([]);
  });
});
