/**
 * The About window's title follows the app language and an open window is retitled on a change
 * (S3, S7). Contract: docs/specs/app-native-surfaces-translation-contract.md.
 *
 * Seams pinned here:
 * - AboutWindowDependencies gains translate: () => Translate, called when the title is built.
 * - AboutWindow.retitle() sets the open window's title from translate(); a no-op when none is open.
 * - src/main/index.ts passes translate: currentMainTranslator and calls aboutWindow?.retitle()
 *   from the language-change callback.
 */
import { readFileSync } from 'node:fs';
import { join, resolve } from 'node:path';

import { describe, expect, it, vi } from 'vitest';

import { AboutWindow, type AboutWindowDependencies } from '../../src/main/aboutWindow.js';
import { createTranslator, type Translate } from '../../src/shared/i18n/index.js';

const ROOT = resolve(__dirname, '../..');

function fakeWindow() {
  const handlers: Record<string, () => void> = {};
  return {
    setTitle: vi.fn(),
    isDestroyed: vi.fn(() => false),
    show: vi.fn(), focus: vi.fn(),
    once: vi.fn((e: string, h: () => void) => { handlers[e] = h; }),
    on: vi.fn((e: string, h: () => void) => { handlers[e] = h; }),
    loadURL: vi.fn().mockResolvedValue(undefined),
    webContents: { send: vi.fn() },
    handlers,
  };
}

function build(translate: () => Translate) {
  const win = fakeWindow();
  const createWindow = vi.fn((options: { title?: string }) => { void options; return win as never; });
  const deps = {
    createWindow, harden: vi.fn(), target: {} as never, preload: '/p.js', indexUrl: 'file:///about.html',
    packaged: true, check: vi.fn().mockResolvedValue({ kind: 'checking' }), translate,
  } as unknown as AboutWindowDependencies;
  return { win, createWindow, about: new AboutWindow(deps) };
}

describe('About window title [spec:app-native-surfaces-translation#S3]', () => {
  it('English is today\'s title', () => {
    const { about, createWindow } = build(() => createTranslator('en'));
    about.open();
    expect(createWindow.mock.calls[0]![0].title).toBe('About Dev Team Agents');
  });

  it('opens with the Portuguese title under pt-BR', () => {
    const { about, createWindow } = build(() => createTranslator('pt-BR'));
    about.open();
    expect(createWindow.mock.calls[0]![0].title).toBe('Sobre o Dev Team Agents');
  });

  it('keeps the update flow: send forwards the updater state untouched', () => {
    const { about, win } = build(() => createTranslator('pt-BR'));
    about.open();
    about.send({ kind: 'error', message: 'raw text', releaseUrl: 'https://example.test/r' });
    expect(win.webContents.send).toHaveBeenCalledWith(expect.any(String), { kind: 'error', message: 'raw text', releaseUrl: 'https://example.test/r' });
  });
});

describe('About window retitle on a language change [spec:app-native-surfaces-translation#S7]', () => {
  it('retitles the open window in place, both ways, without recreating it', () => {
    let t = createTranslator('en');
    const { about, win, createWindow } = build(() => t);
    about.open();
    t = createTranslator('pt-BR');
    about.retitle();
    expect(win.setTitle).toHaveBeenLastCalledWith('Sobre o Dev Team Agents');
    t = createTranslator('en');
    about.retitle();
    expect(win.setTitle).toHaveBeenLastCalledWith('About Dev Team Agents');
    expect(createWindow).toHaveBeenCalledTimes(1);
  });

  it('does nothing when no window is open or it was closed', () => {
    const { about, win } = build(() => createTranslator('pt-BR'));
    expect(() => about.retitle()).not.toThrow();
    about.open();
    win.handlers['closed']!();
    about.retitle();
    expect(win.setTitle).not.toHaveBeenCalled();
  });

  it('is wired to the language change in the main process', () => {
    const source = readFileSync(join(ROOT, 'src/main/index.ts'), 'utf8');
    expect(source).toMatch(/aboutWindow\??\.retitle\(\)/);
    expect(source).toMatch(/translate:\s*currentMainTranslator/);
  });
});

describe('the baseline [spec:app-native-surfaces-translation#S3]', () => {
  it('no longer lists the about area', () => {
    const baseline = JSON.parse(readFileSync(join(ROOT, 'i18n-baseline.json'), 'utf8')) as { areas: Record<string, unknown[]> };
    expect(baseline.areas['about'] ?? []).toEqual([]);
  });
});
