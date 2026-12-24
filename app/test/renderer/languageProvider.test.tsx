// @vitest-environment jsdom
/**
 * The renderer's language provider: every view reads the current language, and re-renders in
 * place when it changes.
 *
 * Contract for the implementation (names decided here from the contract's Renderer section):
 *   - app/src/renderer/i18n/LanguageProvider.tsx exports `LanguageProvider({ initial, children })`,
 *     `useT(): Translate` and `useAppLanguage(): AppLanguageState`. The provider holds `initial`
 *     and replaces it with the payload of each `window.devteam.onAppLanguageChanged` event; it
 *     unsubscribes on unmount. It renders its children in place (no remount, no key change).
 *   - app/src/renderer/i18n/boot.ts exports `readInitialLanguage(): Promise<AppLanguageState>`,
 *     which each renderer entry awaits before its first render
 *   - app/src/renderer/i18n/languageStore.ts exports `getAppLanguageState(): AppLanguageState | null`
 *     (the provider's current state for non-hook code; `null` while no provider is mounted).
 *     `account/strings.ts` `currentTranslator()` / `currentLocale()` read
 *     `legacyAreaLanguage(getAppLanguageState())`, and fall back to `navigator.language`
 *     when it is `null`
 */
import './setup.js';
import '@testing-library/jest-dom/vitest';

import { act, cleanup, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useState } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { currentLocale, currentTranslator, useAccountTranslator } from '../../src/renderer/account/strings.js';
import { LanguageProvider, useAppLanguage, useT } from '../../src/renderer/i18n/LanguageProvider.js';
import { readInitialLanguage } from '../../src/renderer/i18n/boot.js';
import { setAppLanguageState } from '../../src/renderer/i18n/languageStore.js';
import type { AppLanguageState, DevteamBridge } from '../../src/shared/api.js';
import { fakeBridge, installBridge } from './support.js';

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

function languageState(over: Partial<AppLanguageState> = {}): AppLanguageState {
  return { choice: 'auto', resolved: 'en', systemLanguage: 'en-US', regionalLocale: 'en-US', enabled: true, ...over };
}

/** A bridge whose change event the test can fire. */
function languageBridge(initial: AppLanguageState) {
  const listeners = new Set<(s: AppLanguageState) => void>();
  const unsubscribe = vi.fn();
  const methods = {
    appLanguage: vi.fn(() => Promise.resolve(initial)),
    setAppLanguage: vi.fn(),
    onAppLanguageChanged: vi.fn((listener: (s: AppLanguageState) => void) => {
      listeners.add(listener);
      return () => {
        unsubscribe();
        listeners.delete(listener);
      };
    }),
  };
  const bridge = Object.assign(fakeBridge(), methods) as unknown as DevteamBridge;
  installBridge(bridge);
  const emit = (next: AppLanguageState) => act(() => listeners.forEach((l) => l(next)));
  return { methods, emit, unsubscribe, listeners };
}

function Probe() {
  const t = useT();
  const state = useAppLanguage();
  return (
    <div>
      <span data-testid="tab">{t('nav.section.account')}</span>
      <span data-testid="resolved">{state.resolved}</span>
    </div>
  );
}

function Form() {
  const t = useT();
  const [draft, setDraft] = useState('');
  return (
    <form>
      <label>
        {t('nav.section.account')}
        <input value={draft} onChange={(e) => setDraft(e.target.value)} aria-label="draft" />
      </label>
    </form>
  );
}

describe('initial language is read before the first render [spec:app-language-setting#S3]', () => {
  it('readInitialLanguage returns the state the main process holds', async () => {
    const wanted = languageState({ resolved: 'pt-BR', systemLanguage: 'pt-BR' });
    languageBridge(wanted);
    await expect(readInitialLanguage()).resolves.toEqual(wanted);
  });

  it('the very first paint is already in Portuguese on a Portuguese computer, never English first', () => {
    languageBridge(languageState());
    render(
      <LanguageProvider initial={languageState({ resolved: 'pt-BR', systemLanguage: 'pt-BR' })}>
        <Probe />
      </LanguageProvider>,
    );
    expect(screen.getByTestId('tab')).toHaveTextContent('Conta');
  });

  it('is in English for any other computer language [spec:app-language-setting#S4]', () => {
    languageBridge(languageState());
    render(
      <LanguageProvider initial={languageState({ resolved: 'en', systemLanguage: 'fr-FR' })}>
        <Probe />
      </LanguageProvider>,
    );
    expect(screen.getByTestId('tab')).toHaveTextContent('Account');
  });
});

describe('an explicit choice wins [spec:app-language-setting#S5]', () => {
  it('shows what the state resolved to, whatever the computer language', () => {
    languageBridge(languageState());
    render(
      <LanguageProvider initial={languageState({ choice: 'en', resolved: 'en', systemLanguage: 'pt-BR' })}>
        <Probe />
      </LanguageProvider>,
    );
    expect(screen.getByTestId('tab')).toHaveTextContent('Account');
  });
});

describe('change applies in place [spec:app-language-setting#S6]', () => {
  it('re-renders on the change event', () => {
    const { emit } = languageBridge(languageState());
    render(
      <LanguageProvider initial={languageState()}>
        <Probe />
      </LanguageProvider>,
    );
    expect(screen.getByTestId('tab')).toHaveTextContent('Account');
    emit(languageState({ choice: 'pt-BR', resolved: 'pt-BR' }));
    expect(screen.getByTestId('tab')).toHaveTextContent('Conta');
    expect(screen.getByTestId('resolved')).toHaveTextContent('pt-BR');
  });

  it('keeps unsaved input on screen: the same input element, the same typed value', async () => {
    const { emit } = languageBridge(languageState());
    render(
      <LanguageProvider initial={languageState()}>
        <Form />
      </LanguageProvider>,
    );
    const input = screen.getByLabelText('draft');
    await userEvent.setup().type(input, 'half-written text');
    emit(languageState({ choice: 'pt-BR', resolved: 'pt-BR' }));
    expect(screen.getByLabelText('draft')).toBe(input);
    expect(screen.getByLabelText('draft')).toHaveValue('half-written text');
    expect(screen.getByText('Conta')).toBeInTheDocument();
  });

  it('stops listening when it unmounts', () => {
    const { unsubscribe, listeners } = languageBridge(languageState());
    const view = render(
      <LanguageProvider initial={languageState()}>
        <Probe />
      </LanguageProvider>,
    );
    expect(listeners.size).toBe(1);
    view.unmount();
    expect(unsubscribe).toHaveBeenCalledTimes(1);
    expect(listeners.size).toBe(0);
  });
});

describe('Account follows the computer language while locked and the setting once enabled', () => {
  it('[S12] locked: a Portuguese computer keeps the Account area in Portuguese whatever the state resolved to', () => {
    languageBridge(languageState());
    render(
      <LanguageProvider initial={languageState({ enabled: false, resolved: 'en', systemLanguage: 'pt-BR' })}>
        <Probe />
      </LanguageProvider>,
    );
    expect(currentLocale()).toBe('pt-BR');
    expect(currentTranslator()('account.loading')).toBe('Verificando sua conta…');
    // the new areas stay English while locked
    expect(screen.getByTestId('tab')).toHaveTextContent('Account');
  });

  it('[S10] enabled: the Account area follows the App language, not the computer language', () => {
    languageBridge(languageState());
    render(
      <LanguageProvider initial={languageState({ enabled: true, choice: 'en', resolved: 'en', systemLanguage: 'pt-BR' })}>
        <Probe />
      </LanguageProvider>,
    );
    expect(currentLocale()).toBe('en');
    expect(currentTranslator()('account.loading')).toBe('Checking your account…');
  });

  it('[S10] follows a change event too', () => {
    const { emit } = languageBridge(languageState());
    render(
      <LanguageProvider initial={languageState({ enabled: true, systemLanguage: 'en-US' })}>
        <Probe />
      </LanguageProvider>,
    );
    emit(languageState({ enabled: true, choice: 'pt-BR', resolved: 'pt-BR', systemLanguage: 'en-US' }));
    expect(currentTranslator()('account.loading')).toBe('Verificando sua conta…');
  });
});

describe('the account hook follows the context value, not the module store [spec:app-language-setting#S10]', () => {
  function AccountProbe() {
    const t = useAccountTranslator();
    return <span data-testid="account">{t('account.loading')}</span>;
  }

  it('re-renders with the new language and ignores what the store holds', () => {
    const { emit } = languageBridge(languageState());
    render(
      <LanguageProvider initial={languageState({ enabled: true, choice: 'en', resolved: 'en', systemLanguage: 'pt-BR' })}>
        <AccountProbe />
      </LanguageProvider>,
    );
    expect(screen.getByTestId('account')).toHaveTextContent('Checking your account…');
    act(() => setAppLanguageState(languageState({ enabled: true, resolved: 'pt-BR' })));
    emit(languageState({ enabled: true, choice: 'pt-BR', resolved: 'pt-BR', systemLanguage: 'pt-BR' }));
    expect(screen.getByTestId('account')).toHaveTextContent('Verificando sua conta…');
  });

  it('keeps the computer language outside any provider', () => {
    vi.stubGlobal('navigator', { language: 'pt-BR' });
    render(<AccountProbe />);
    expect(screen.getByTestId('account')).toHaveTextContent('Verificando sua conta…');
    vi.unstubAllGlobals();
  });
});
