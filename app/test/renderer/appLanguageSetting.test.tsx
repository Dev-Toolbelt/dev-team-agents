// @vitest-environment jsdom
/**
 * The "App language" control on the app-level Settings screen (D-020), and how it relates to the
 * agents' "Conversation language" on a project's Preferences tab. It is written through
 * `window.devteam.setAppLanguage` as soon as it is chosen, never through the CLI's preferences, and
 * the menu item and the control render only when the launch lock is off.
 *
 * Contract for the implementation: a "Settings" item in the header menu (beside Catalog and Global
 * Skills) opens a screen, reachable with no project, with a group titled "App" holding one native
 * select labelled "App language" (options `auto`, `en`, `pt-BR`). It reads the state from
 * `useAppLanguage()` (app/src/renderer/i18n/LanguageProvider.tsx).
 */
import './setup.js';
import '@testing-library/jest-dom/vitest';

import { act, cleanup, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { LanguageProvider, useT } from '../../src/renderer/i18n/LanguageProvider.js';
import { App } from '../../src/renderer/App.js';
import { Settings } from '../../src/renderer/screens/Settings.js';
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

function bridgeFor(state: AppLanguageState, answer?: (choice: string) => AppLanguageAnswer | Promise<AppLanguageAnswer>) {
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
  return { bridge, setAppLanguage, emit };
}

/** The whole app, with no project added, and the Settings screen opened from the header menu. */
async function mountSettings(state: AppLanguageState, answer?: (choice: string) => AppLanguageAnswer | Promise<AppLanguageAnswer>) {
  const made = bridgeFor(state, answer);
  render(
    <LanguageProvider initial={state}>
      <Outside />
      <App />
    </LanguageProvider>,
  );
  const user = userEvent.setup();
  await user.click(await screen.findByRole('button', { name: 'Menu' }));
  await user.click(await screen.findByRole('menuitem', { name: /^(Settings|Configurações)$/ }));
  return { ...made, user };
}

/** A project's Preferences tab, where Conversation language lives. */
function mountPreferences(state: AppLanguageState) {
  const made = bridgeFor(state);
  render(
    <LanguageProvider initial={state}>
      <ProjectSettings project={project()} name="project-1" environment={environment()} active onBack={vi.fn()} onChanged={vi.fn()} onUnbound={vi.fn()} />
    </LanguageProvider>,
  );
  return made;
}

describe('hidden until Portuguese is enabled [spec:app-language-setting#S12]', () => {
  it('shows neither the Settings menu item nor the control while the launch lock is on', async () => {
    bridgeFor(languageState({ enabled: false }));
    render(
      <LanguageProvider initial={languageState({ enabled: false })}>
        <App />
      </LanguageProvider>,
    );
    await userEvent.setup().click(await screen.findByRole('button', { name: 'Menu' }));
    expect(await screen.findByRole('menuitem', { name: 'Catalog' })).toBeInTheDocument();
    expect(screen.getByRole('menuitem', { name: 'Global Skills' })).toBeInTheDocument();
    expect(screen.queryByRole('menuitem', { name: /^(Settings|Configurações)$/ })).not.toBeInTheDocument();
    expect(screen.queryByLabelText(APP_LANGUAGE)).not.toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: 'App' })).not.toBeInTheDocument();
  });

  it('renders no App language control on the Settings screen itself', () => {
    const state = languageState({ enabled: false });
    bridgeFor(state);
    render(
      <LanguageProvider initial={state}>
        <Settings />
      </LanguageProvider>,
    );
    expect(screen.queryByLabelText(APP_LANGUAGE)).not.toBeInTheDocument();
  });

  it('keeps the Conversation language help as it was before this scope while locked', async () => {
    mountPreferences(languageState({ enabled: false }));
    await screen.findByLabelText('Conversation language');
    expect(screen.getByText('The language agents use when talking to you. Documentation stays in English.')).toBeInTheDocument();
    expect(screen.queryByText(/set in Settings/)).not.toBeInTheDocument();
  });
});

describe('selector in the Settings screen [spec:app-language-setting#S1]', () => {
  it('opens from the menu with no project and shows an App group with exactly Auto, English and Português (Brasil)', async () => {
    await mountSettings(languageState());
    const select = await screen.findByLabelText('App language');
    expect(screen.getByRole('heading', { name: 'App' })).toBeInTheDocument();
    const options = within(select).getAllByRole('option');
    expect(options.map((o) => (o as HTMLOptionElement).value)).toEqual(['auto', 'en', 'pt-BR']);
    expect(options.map((o) => o.textContent)).toEqual(['Auto', 'English', 'Português (Brasil)']);
  });

  it('lists Settings in the menu next to Catalog and Global Skills', async () => {
    bridgeFor(languageState());
    render(
      <LanguageProvider initial={languageState()}>
        <App />
      </LanguageProvider>,
    );
    await userEvent.setup().click(await screen.findByRole('button', { name: 'Menu' }));
    const names = (await screen.findAllByRole('menuitem')).map((i) => i.textContent);
    expect(names).toEqual(expect.arrayContaining(['Catalog', 'Global Skills', 'Settings']));
  });

  it('says in its help text that it changes the app screens, not the agents replies', async () => {
    await mountSettings(languageState());
    await screen.findByLabelText('App language');
    const help = screen.getAllByText(/screens/i).filter((el) => /agents/i.test(el.textContent ?? ''));
    expect(help.length).toBeGreaterThan(0);
  });

  it('saves as soon as it is chosen, with no save bar', async () => {
    const { setAppLanguage, user } = await mountSettings(languageState());
    await user.selectOptions(await screen.findByLabelText('App language'), 'pt-BR');
    expect(setAppLanguage).toHaveBeenCalledWith('pt-BR');
    expect(screen.queryByRole('button', { name: /^(Save|Salvar)/ })).not.toBeInTheDocument();
  });

  it('no longer appears in a project Preferences tab', async () => {
    mountPreferences(languageState());
    await screen.findByLabelText('Conversation language');
    expect(screen.queryByLabelText(APP_LANGUAGE)).not.toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: 'App' })).not.toBeInTheDocument();
  });
});

describe('first run defaults to Auto [spec:app-language-setting#S2]', () => {
  it('shows Auto when no language was ever chosen', async () => {
    await mountSettings(languageState({ choice: 'auto' }));
    expect(await screen.findByLabelText('App language')).toHaveValue('auto');
  });

  it('shows the saved choice otherwise', async () => {
    await mountSettings(languageState({ choice: 'pt-BR', resolved: 'pt-BR' }));
    expect(await screen.findByLabelText('Idioma do app')).toHaveValue('pt-BR');
  });
});

describe('choosing an option [spec:app-language-setting#S5] [spec:app-language-setting#S6]', () => {
  it('writes through setAppLanguage and every view switches to the new language', async () => {
    const { setAppLanguage, user } = await mountSettings(languageState({ choice: 'auto', resolved: 'en', systemLanguage: 'en-US' }));
    const select = await screen.findByLabelText('App language');
    expect(screen.getByTestId('outside')).toHaveTextContent('Account');
    await user.selectOptions(select, 'pt-BR');
    expect(setAppLanguage).toHaveBeenCalledWith('pt-BR');
    expect(screen.getByTestId('outside')).toHaveTextContent('Conta');
    expect(screen.getByLabelText(APP_LANGUAGE)).toHaveValue('pt-BR');
  });

  it('English wins on a Portuguese computer', async () => {
    const { setAppLanguage, user } = await mountSettings(languageState({ choice: 'auto', resolved: 'pt-BR', systemLanguage: 'pt-BR' }));
    await user.selectOptions(await screen.findByLabelText('Idioma do app'), 'en');
    expect(setAppLanguage).toHaveBeenCalledWith('en');
    expect(screen.getByTestId('outside')).toHaveTextContent('Account');
  });

  it('puts the choice back and says why when the write is refused', async () => {
    const { user } = await mountSettings(languageState({ choice: 'auto' }), () => ({ ok: false, message: 'The language could not be saved. Nothing was changed.' }));
    await user.selectOptions(await screen.findByLabelText('App language'), 'en');
    expect(await screen.findByText('The language could not be saved. Nothing was changed.')).toBeInTheDocument();
    expect(screen.getByLabelText('App language')).toHaveValue('auto');
  });
});

describe('independent of Conversation language [spec:app-language-setting#S11]', () => {
  it('shows the S11 Conversation language help only once unlocked [spec:app-language-setting#S12]', async () => {
    mountPreferences(languageState({ enabled: true }));
    await screen.findByLabelText('Conversation language');
    expect(screen.getByText(/set in Settings/)).toBeInTheDocument();
  });


  it('the App language help names Conversation language and says it is set in each project Preferences', async () => {
    await mountSettings(languageState());
    await screen.findByLabelText('App language');
    const help = screen.getAllByText(/Conversation language/).filter((el) => /Preferences/.test(el.textContent ?? ''));
    expect(help.length).toBeGreaterThan(0);
  });

  it('the Conversation language help names App language and says it is set in Settings', async () => {
    mountPreferences(languageState());
    await screen.findByLabelText('Conversation language');
    const help = screen.getAllByText(/App language/).filter((el) => /Settings/.test(el.textContent ?? ''));
    expect(help.length).toBeGreaterThan(0);
  });

  it('changing App language leaves the CLI preferences alone', async () => {
    const { bridge, user } = await mountSettings(languageState());
    await user.selectOptions(await screen.findByLabelText('App language'), 'pt-BR');
    expect(bridge.updateProjectPreferences).not.toHaveBeenCalled();
  });

  it('changing Conversation language does not touch App language', async () => {
    const { setAppLanguage } = mountPreferences(languageState({ choice: 'en' }));
    await userEvent.setup().selectOptions(await screen.findByLabelText('Conversation language'), 'pt-BR');
    expect(setAppLanguage).not.toHaveBeenCalled();
  });
});
