// @vitest-environment jsdom
import './setup.js';
import '@testing-library/jest-dom/vitest';

import { act, cleanup, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { AboutApp } from '../../src/renderer/about/AboutApp.js';
import { LanguageProvider } from '../../src/renderer/i18n/LanguageProvider.js';
import type { AppLanguageState } from '../../src/shared/api.js';
import type { AboutBridge, AboutFactsView, AboutUpdateState } from '../../src/shared/about.js';
import type { IntegratedUpdateSnapshot } from '../../src/shared/update.js';

afterEach(cleanup);

const lang = (resolved: 'en' | 'pt-BR'): AppLanguageState => ({
  choice: resolved === 'en' ? 'auto' : 'pt-BR', resolved, systemLanguage: resolved, regionalLocale: resolved, enabled: true,
});

const FACTS = {
  appVersion: '0.7.0', electronVersion: '44.5.1', packaged: true, codeSigned: true,
  cli: { state: 'found', path: '/usr/local/bin/devteam', source: 'Homebrew', storeVersion: '3.1.0', jsonContract: 2 },
  mutatingCommandsRun: [],
} as unknown as AboutFactsView;

function integrated(state: AboutUpdateState): IntegratedUpdateSnapshot {
  const phase = state.kind === 'downloading' ? 'downloading-cli' : state.kind === 'ready' ? 'ready-to-restart' : state.kind === 'unsupported' ? 'blocked' : state.kind;
  const version = 'version' in state ? state.version : '0.8.0';
  return {
    phase, automaticUpdates: true,
    versions: { app: { installed: '0.7.0', target: version }, cli: { installed: null, target: null }, core: { installed: null, target: null } },
    completed: [], retryable: state.kind === 'error',
    errorCode: state.kind === 'unsupported' ? 'update_trust_unavailable' : state.kind === 'error' ? state.message : null,
    progress: state.kind === 'downloading' && state.percent !== null
      ? { kind: 'determinate', transferred: state.percent, total: 100, percent: state.percent, bytesPerSecond: 1, etaSeconds: null }
      : { kind: 'indeterminate' },
  };
}

function setup(state: AboutUpdateState, options: { fail?: 'check' | 'download' | 'install' | 'service'; unsigned?: boolean } = {}) {
  let emitState: (s: IntegratedUpdateSnapshot) => void = () => undefined;
  let emitLanguage: (s: AppLanguageState) => void = () => undefined;
  const rejection = () => Promise.reject(new Error('x'));
  const bridge: AboutBridge = {
    integratedUpdate: {
      updateSnapshot: () => Promise.resolve(integrated(state)),
      checkForIntegratedUpdate: () => options.fail === 'check' ? rejection() : Promise.resolve(integrated(state)),
      retryIntegratedUpdate: () => Promise.resolve(integrated(state)),
      startIntegratedUpdate: () => options.fail === 'download' || options.fail === 'install' ? rejection() : Promise.resolve(integrated(state)),
      setAutomaticUpdates: () => Promise.resolve(integrated(state)),
      onIntegratedUpdateChanged: (next) => { emitState = next; return () => undefined; },
    },
    facts: () => (options.fail === 'service' ? rejection() : Promise.resolve({ ...FACTS, codeSigned: !options.unsigned })),
    updateState: () => Promise.resolve(state),
    checkForAppUpdate: () => (options.fail === 'check' ? rejection() : Promise.resolve(state)),
    downloadAppUpdate: () => (options.fail === 'download' ? rejection() : Promise.resolve(state)),
    installAppUpdate: () => (options.fail === 'install' ? rejection() : Promise.resolve(state)),
    openLink: vi.fn().mockResolvedValue(undefined),
    onUpdateState: () => () => undefined,
    appLanguage: () => Promise.resolve(lang('en')),
    onAppLanguageChanged: (next) => { emitLanguage = next; return () => undefined; },
  };
  const view = (initial: AppLanguageState) => render(
    <LanguageProvider initial={initial} subscribe={(l) => bridge.onAppLanguageChanged(l)}>
      <AboutApp bridge={bridge} />
    </LanguageProvider>,
  );
  return { bridge, view, emitState: (s: AboutUpdateState) => act(() => emitState(integrated(s))), emitLanguage: (s: AppLanguageState) => act(() => emitLanguage(s)) };
}

describe('About window texts [spec:app-native-surfaces-translation#S3]', () => {
  it('renders Portuguese under pt-BR and keeps version and Electron values as received', async () => {
    const { view } = setup({ kind: 'current', version: '0.7.0' });
    view(lang('pt-BR'));
    expect(await screen.findByText('O app está atualizado')).toBeVisible();
    expect(screen.getByText('A versão 0.7.0 é a mais nova versão assinada disponível.')).toBeVisible();
    expect(screen.getByText('Versão')).toBeVisible();
    expect(screen.getByText('Dev Team Agents 0.7.0')).toBeVisible();
    expect(screen.getByText('44.5.1')).toBeVisible();
    expect(screen.getByText('Empacotado e assinado')).toBeVisible();
    expect(screen.getByText('Build')).toBeVisible();
    expect(screen.getByText('Canal de atualização')).toBeVisible();
    expect(screen.getByRole('button', { name: 'Verificar de novo' })).toBeEnabled();
    expect(screen.getByRole('navigation', { name: 'Links sobre o app' })).toBeVisible();
    for (const name of ['Notas da versão', 'Agradecimentos', 'Privacidade']) expect(screen.getByRole('button', { name })).toBeVisible();
    expect(screen.getByText(`© ${new Date().getFullYear()} contribuidores do Dev Team Agents`)).toBeVisible();
    expect(screen.getByRole('heading', { level: 1, name: 'Sobre o Dev Team Agents' })).toBeInTheDocument();
  });

  it('shows the technical details in Portuguese with the path as received', async () => {
    const { view } = setup({ kind: 'current', version: '0.7.0' });
    view(lang('pt-BR'));
    await userEvent.setup().click(await screen.findByText('Detalhes técnicos'));
    expect(screen.getByText('Encontrada: /usr/local/bin/devteam')).toBeVisible();
    expect(screen.getByText('Resolução da CLI')).toBeVisible();
    expect(screen.getByText('Nenhuma nesta sessão')).toBeVisible();
    expect(screen.getByText('v2')).toBeVisible();
  });

  it('English is identical to today', async () => {
    const { view } = setup({ kind: 'current', version: '0.7.0' });
    view(lang('en'));
    expect(await screen.findByText('App is up to date')).toBeVisible();
    expect(screen.getByText('Packaged and signed')).toBeVisible();
    expect(screen.getByRole('button', { name: 'Check again' })).toBeEnabled();
    expect(screen.getByText(`© ${new Date().getFullYear()} Dev Team Agents contributors`)).toBeVisible();
    expect(screen.getByRole('navigation', { name: 'About links' })).toBeVisible();
  });
});

describe('About update states in Portuguese [spec:app-native-surfaces-translation#S3]', () => {
  it('translates each state while the actions keep working', async () => {
    const { view, emitState, bridge } = setup({ kind: 'current', version: '0.7.0' }, { unsigned: true });
    view(lang('pt-BR'));
    await screen.findByText('O app está atualizado');

    emitState({ kind: 'checking' });
    expect(screen.getByText('Verificando atualizações…')).toBeVisible();
    expect(screen.getByText('Procurando uma versão assinada mais nova do Dev Team Agents.')).toBeVisible();
    expect(screen.getByRole('button', { name: 'Aguarde' })).toBeDisabled();

    emitState({ kind: 'available', version: '0.8.0' });
    expect(screen.getByRole('heading', { name: 'A versão 0.8.0 está disponível' })).toBeVisible();
    expect(screen.getByRole('button', { name: 'Atualizar agora' })).toBeEnabled();

    emitState({ kind: 'downloading', version: '0.8.0', percent: 42 });
    expect(screen.getByRole('heading', { name: 'Baixando a versão 0.8.0' })).toBeVisible();
    expect(screen.getByText('42% baixado')).toBeVisible();
    emitState({ kind: 'downloading', version: '0.8.0', percent: null });
    expect(screen.getByText('Preparando a atualização assinada…')).toBeVisible();

    emitState({ kind: 'ready', version: '0.8.0' });
    expect(screen.getByRole('heading', { name: 'Atualização pronta' })).toBeVisible();
    expect(screen.getByText('Reinicie o Dev Team Agents para concluir a instalação.')).toBeVisible();
    expect(screen.getByRole('button', { name: 'Reiniciar e instalar' })).toBeEnabled();

    emitState({ kind: 'restarting' } as AboutUpdateState);
    expect(screen.getByText('Reiniciando para instalar a atualização…')).toBeVisible();

    emitState({ kind: 'unsupported', reason: 'unsigned', releaseUrl: 'https://example.test/r' });
    expect(screen.getByText('As atualizações automáticas não estão disponíveis')).toBeVisible();
    expect(screen.getByText('Esta build sem assinatura só pode ser atualizada manualmente pela página da versão.')).toBeVisible();
    await userEvent.setup().click(screen.getByRole('button', { name: 'Abrir a versão' }));
    expect(bridge.openLink).toHaveBeenCalledWith('release');
  });

  it('shows an updater error message as received, with a translated title and retry', async () => {
    const { view, emitState } = setup({ kind: 'current', version: '0.7.0' });
    view(lang('pt-BR'));
    await screen.findByText('O app está atualizado');
    emitState({ kind: 'error', message: 'ECONNRESET at 10.0.0.1', releaseUrl: 'https://example.test/r' });
    expect(screen.getByRole('heading', { name: 'Não foi possível verificar as atualizações' })).toBeVisible();
    expect(screen.getByText('ECONNRESET at 10.0.0.1')).toBeVisible();
    expect(screen.getByRole('button', { name: 'Tentar de novo' })).toBeEnabled();
  });

  it('translates the messages the window writes when a bridge call fails', async () => {
    const check = setup({ kind: 'current', version: '0.7.0' }, { fail: 'check' });
    check.view(lang('pt-BR'));
    expect(await screen.findByText('Não foi possível verificar as atualizações. Tente de novo.')).toBeVisible();
    cleanup();

    const download = setup({ kind: 'available', version: '0.8.0' }, { fail: 'download' });
    download.view(lang('pt-BR'));
    await userEvent.setup().click(await screen.findByRole('button', { name: 'Atualizar agora' }));
    expect(await screen.findByText('Não foi possível baixar a atualização. Tente de novo.')).toBeVisible();
    cleanup();

    const install = setup({ kind: 'ready', version: '0.8.0' }, { fail: 'install' });
    install.view(lang('pt-BR'));
    await userEvent.setup().click(await screen.findByRole('button', { name: 'Reiniciar e instalar' }));
    expect(await screen.findByText('Não foi possível iniciar o instalador. Tente de novo.')).toBeVisible();
    cleanup();

    const service = setup({ kind: 'current', version: '0.7.0' }, { fail: 'service' });
    service.view(lang('pt-BR'));
    expect(await screen.findByText('A janela Sobre não conseguiu acessar o serviço do app.')).toBeVisible();
  });

  it('keeps the English wording of the same failure', async () => {
    const check = setup({ kind: 'current', version: '0.7.0' }, { fail: 'check' });
    check.view(lang('en'));
    expect(await screen.findByText('Could not check for updates. Try again.')).toBeVisible();
  });
});

describe('About language change in place [spec:app-native-surfaces-translation#S7]', () => {
  it('switches the texts when the language event fires, without a reload, keeping the update state', async () => {
    const { view, emitState, emitLanguage } = setup({ kind: 'current', version: '0.7.0' });
    view(lang('en'));
    await screen.findByText('App is up to date');
    emitState({ kind: 'available', version: '0.8.0' });
    const heading = screen.getByRole('heading', { name: 'Version 0.8.0 is available' });

    emitLanguage(lang('pt-BR'));
    expect(screen.getByRole('heading', { name: 'A versão 0.8.0 está disponível' })).toBe(heading);
    expect(screen.getByRole('button', { name: 'Atualizar agora' })).toBeEnabled();
    expect(screen.getByText('Dev Team Agents 0.7.0')).toBeVisible();

    emitLanguage(lang('en'));
    expect(screen.getByRole('heading', { name: 'Version 0.8.0 is available' })).toBe(heading);
  });
});

describe('About local error follows a language change [spec:app-native-surfaces-translation#S7]', () => {
  it('re-translates a message the window wrote, and leaves updater text as received', async () => {
    const { view, emitState, emitLanguage } = setup({ kind: 'current', version: '0.7.0' }, { fail: 'check' });
    view(lang('en'));
    expect(await screen.findByText('Could not check for updates. Try again.')).toBeVisible();
    emitLanguage(lang('pt-BR'));
    expect(screen.getByText('Não foi possível verificar as atualizações. Tente de novo.')).toBeVisible();
    emitState({ kind: 'error', message: 'ECONNRESET at 10.0.0.1', releaseUrl: 'https://example.test/r' });
    emitLanguage(lang('en'));
    expect(screen.getByText('ECONNRESET at 10.0.0.1')).toBeVisible();
  });
});
