// @vitest-environment jsdom
/**
 * The "App language" control on the Preferences screen, and how it relates to the agents'
 * "Conversation language". It is written through `window.devteam.setAppLanguage`, never through
 * the CLI's preferences, and renders only when the launch lock is off.
 *
 * Contract for the implementation: a group titled "App" holds one native select labelled
 * "App language" (options `auto`, `en`, `pt-BR`); its texts live in app/src/shared/i18n/preferences.ts.
 * It reads the state from `useAppLanguage()` (app/src/renderer/i18n/LanguageProvider.tsx).
 */
import './setup.js';
import '@testing-library/jest-dom/vitest';

import { act, cleanup, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { LanguageProvider, useT } from '../../src/renderer/i18n/LanguageProvider.js';
import { ProjectSettings } from '../../src/renderer/screens/ProjectSettings.js';
import type { AppLanguageAnswer, AppLanguageState, DevteamBridge } from '../../src/shared/api.js';
import { environment, fakeBridge, installBridge, project } from './support.js';

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

function languageState(over: Partial<AppLanguageState> = {}): AppLanguageState {
  return { choice: 'auto', resolved: 'en', systemLanguage: 'en-US', regionalLocale: 'en-US', enabled: true, ...over };
}

/** Only where the label follows a change, or must be absent in both languages. */
const APP_LANGUAGE = /^(App language|Idioma do app)$/;

function Outside() {
  const t = useT();
  return <p data-testid="outside">{t('account.tab')}</p>;
}

function mount(state: AppLanguageState, answer?: (choice: string) => AppLanguageAnswer | Promise<AppLanguageAnswer>) {
  const listeners = new Set<(s: AppLanguageState) => void>();
  const emit = (next: AppLanguageState) => act(() => listeners.forEach((l) => l(next)));
  const setAppLanguage = vi.fn((choice: string) => {
    const next = languageState({ ...state, choice: choice as AppLanguageState['choice'], resolved: choice === 'auto' ? state.resolved : (choice as AppLanguageState['resolved']) });
    emit(next);
    return Promise.resolve(answer !== undefined ? answer(choice) : { ok: true as const, state: next });
  });
  const methods = {
    appLanguage: vi.fn(() => Promise.resolve(state)),
    setAppLanguage,
    onAppLanguageChanged: vi.fn((listener: (s: AppLanguageState) => void) => {
      listeners.add(listener);
      return () => listeners.delete(listener);
    }),
  };
  const bridge = Object.assign(fakeBridge(), methods) as unknown as DevteamBridge;
  installBridge(bridge);
  render(
    <LanguageProvider initial={state}>
      <Outside />
      <ProjectSettings project={project()} name="project-1" environment={environment()} active onBack={vi.fn()} onChanged={vi.fn()} onUnbound={vi.fn()} />
    </LanguageProvider>,
  );
  return { bridge, setAppLanguage, emit };
}

describe('hidden until Portuguese is enabled [spec:app-language-setting#S12]', () => {
  it('shows neither the App group nor the control while the launch lock is on', async () => {
    mount(languageState({ enabled: false }));
    await screen.findByLabelText('Conversation language');
    expect(screen.queryByLabelText(APP_LANGUAGE)).not.toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: 'App' })).not.toBeInTheDocument();
  });
});

describe('selector in Preferences [spec:app-language-setting#S1]', () => {
  it('shows an App group with App language offering exactly Auto, English and Português (Brasil)', async () => {
    mount(languageState());
    const select = await screen.findByLabelText('App language');
    expect(screen.getByRole('heading', { name: 'App' })).toBeInTheDocument();
    const options = within(select).getAllByRole('option');
    expect(options.map((o) => (o as HTMLOptionElement).value)).toEqual(['auto', 'en', 'pt-BR']);
    expect(options.map((o) => o.textContent)).toEqual(['Auto', 'English', 'Português (Brasil)']);
  });

  it('says in its help text that it changes the app screens, not the agents replies', async () => {
    mount(languageState());
    await screen.findByLabelText('App language');
    const help = screen.getAllByText(/screens/i).filter((el) => /agents/i.test(el.textContent ?? ''));
    expect(help.length).toBeGreaterThan(0);
  });
});

describe('first run defaults to Auto [spec:app-language-setting#S2]', () => {
  it('shows Auto when no language was ever chosen', async () => {
    mount(languageState({ choice: 'auto' }));
    expect(await screen.findByLabelText('App language')).toHaveValue('auto');
  });

  it('shows the saved choice otherwise', async () => {
    mount(languageState({ choice: 'pt-BR', resolved: 'pt-BR' }));
    expect(await screen.findByLabelText('Idioma do app')).toHaveValue('pt-BR');
  });
});

describe('choosing an option [spec:app-language-setting#S5] [spec:app-language-setting#S6]', () => {
  it('writes through setAppLanguage and every view switches to the new language', async () => {
    const { setAppLanguage } = mount(languageState({ choice: 'auto', resolved: 'en', systemLanguage: 'en-US' }));
    const select = await screen.findByLabelText('App language');
    expect(screen.getByTestId('outside')).toHaveTextContent('Account');
    await userEvent.setup().selectOptions(select, 'pt-BR');
    expect(setAppLanguage).toHaveBeenCalledWith('pt-BR');
    expect(screen.getByTestId('outside')).toHaveTextContent('Conta');
    expect(screen.getByLabelText(APP_LANGUAGE)).toHaveValue('pt-BR');
  });

  it('English wins on a Portuguese computer', async () => {
    const { setAppLanguage } = mount(languageState({ choice: 'auto', resolved: 'pt-BR', systemLanguage: 'pt-BR' }));
    await userEvent.setup().selectOptions(await screen.findByLabelText('Idioma do app'), 'en');
    expect(setAppLanguage).toHaveBeenCalledWith('en');
    expect(screen.getByTestId('outside')).toHaveTextContent('Account');
  });

  it('keeps the unsaved edit of another setting on the same screen', async () => {
    mount(languageState());
    const user = userEvent.setup();
    await user.selectOptions(await screen.findByLabelText('Conversation language'), 'es');
    await user.selectOptions(screen.getByLabelText('App language'), 'pt-BR');
    expect(screen.getByLabelText('Conversation language')).toHaveValue('es');
  });

  it('puts the choice back and says why when the write is refused', async () => {
    mount(languageState({ choice: 'auto' }), () => ({ ok: false, message: 'The language could not be saved. Nothing was changed.' }));
    await userEvent.setup().selectOptions(await screen.findByLabelText('App language'), 'en');
    expect(await screen.findByText('The language could not be saved. Nothing was changed.')).toBeInTheDocument();
    expect(screen.getByLabelText('App language')).toHaveValue('auto');
  });
});

describe('independent of Conversation language [spec:app-language-setting#S11]', () => {
  it('labels the two settings apart', async () => {
    mount(languageState());
    expect(await screen.findByLabelText('App language')).not.toBe(screen.getByLabelText('Conversation language'));
  });

  it('changing App language leaves Conversation language and the CLI preferences alone', async () => {
    const { bridge } = mount(languageState());
    const conversation = await screen.findByLabelText('Conversation language');
    const before = (conversation as HTMLSelectElement).value;
    await userEvent.setup().selectOptions(screen.getByLabelText('App language'), 'pt-BR');
    expect(screen.getByLabelText('Conversation language')).toHaveValue(before);
    expect(bridge.updateProjectPreferences).not.toHaveBeenCalled();
  });

  it('changing Conversation language does not touch App language', async () => {
    const { setAppLanguage } = mount(languageState({ choice: 'en' }));
    await userEvent.setup().selectOptions(await screen.findByLabelText('Conversation language'), 'pt-BR');
    expect(setAppLanguage).not.toHaveBeenCalled();
    expect(screen.getByLabelText('App language')).toHaveValue('en');
  });
});
