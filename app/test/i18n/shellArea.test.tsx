// @vitest-environment jsdom
/**
 * The App shell and shared elements (TASK-013): the navigation menu, back navigation, save bar,
 * update banner, toasts, write buttons, error boundary, loading / problem / notice elements and
 * the Install CLI button live in the `shell` catalog module and show in Portuguese when the
 * resolved language is pt-BR.
 *
 * Stays as received (S9): CLI errors, hints and notices, the devteam command name, exit codes,
 * withheld reasons the CLI supplies, version numbers and project names. The app's own words are
 * translated, including the "not checked yet" reason `gateFor` and `WriteButton` build themselves.
 * The English literals are the area's text before the move (S11). The tests name no catalog key.
 *
 * Contract the tests assume: `gateFor(environment, commands, t)` takes the translator last.
 */
import '../renderer/setup.js';
import '@testing-library/jest-dom/vitest';

import { cleanup, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import type { ReactElement } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { Toaster } from '../../src/components/ui/sonner.js';
import { BackNav } from '../../src/renderer/BackNav.js';
import { gateFor } from '../../src/renderer/cards/gate.js';
import { ErrorBoundary } from '../../src/renderer/ErrorBoundary.js';
import { LanguageProvider } from '../../src/renderer/i18n/LanguageProvider.js';
import { setAppLanguageState } from '../../src/renderer/i18n/languageStore.js';
import { InstallCliButton } from '../../src/renderer/InstallCliButton.js';
import { NavMenu } from '../../src/renderer/NavMenu.js';
import { Loading, LoadingScreen, Notice, Problem } from '../../src/renderer/Problem.js';
import { SaveBar } from '../../src/renderer/SaveBar.js';
import { toastFailure } from '../../src/renderer/toasts.js';
import { runToolsInstall } from '../../src/renderer/toolsInstall.js';
import { UpdateBanner } from '../../src/renderer/UpdateBanner.js';
import { WriteButton } from '../../src/renderer/WriteButton.js';
import type { AppLanguageState, CliInstallResult, OperationResult, ToolsReport } from '../../src/shared/api.js';
import type { IntegratedUpdateSnapshot } from '../../src/shared/update.js';
import { createTranslator } from '../../src/shared/i18n/index.js';
import productNames from '../../src/shared/i18n/productNames.json';
import { en, ptBR } from '../../src/shared/i18n/shell.js';
import { environment, fail, fakeBridge, installBridge } from '../renderer/support.js';

afterEach(() => {
  cleanup();
  setAppLanguageState(null);
  vi.restoreAllMocks();
});

function languageState(resolved: 'en' | 'pt-BR'): AppLanguageState {
  return { choice: resolved, resolved, systemLanguage: resolved === 'en' ? 'en-US' : 'pt-BR', regionalLocale: 'en-US', enabled: true };
}

function inLanguage(resolved: 'en' | 'pt-BR', ui: ReactElement) {
  setAppLanguageState(languageState(resolved));
  return render(
    <LanguageProvider initial={languageState(resolved)} subscribe={() => () => undefined}>
      {ui}
      <Toaster />
    </LanguageProvider>,
  );
}

const body = () => document.body.textContent ?? '';
const NOT_CHECKED = 'the app has not finished checking its own preconditions';

describe('the shell catalog module [spec:app-interface-translation#S8]', () => {
  const keys = Object.keys(en) as (keyof typeof en)[];

  it('holds the shell text in English', () => {
    expect(keys.length).toBeGreaterThan(30);
    for (const key of keys) expect(typeof en[key]).toBe('string');
  });

  it('has a non-empty Portuguese value for every key', () => {
    const empty = keys.filter((key) => String(ptBR[key] ?? '').trim() === '');
    expect(keys.length).toBeGreaterThan(0);
    expect(empty).toEqual([]);
  });

  it('translates the text instead of copying the English', () => {
    expect(keys.length).toBeGreaterThan(0);
    const copied = keys.filter((key) => ptBR[key] === en[key] && /[a-z]{4}/i.test(en[key]) && !productNames.names.includes(en[key]));
    expect(copied.length / keys.length).toBeLessThan(0.1);
  });

  it('keeps the same placeholders in both languages', () => {
    const slots = (text: string) => (text.match(/\{[a-zA-Z]+\}/g) ?? []).sort();
    for (const key of keys) expect(slots(ptBR[key])).toEqual(slots(en[key]));
  });

  it('writes counts as separate singular and plural texts', () => {
    const plural = keys.filter((key) => /(One|Many)$/.test(key));
    expect(plural.length).toBeGreaterThan(0);
    for (const key of plural.filter((k) => k.endsWith('One'))) expect(keys).toContain(key.replace(/One$/, 'Many'));
  });
});

describe('terminology and tone [spec:app-interface-translation#S10]', () => {
  const pairs = (Object.keys(en) as (keyof typeof en)[]).map((key) => [key, en[key], ptBR[key]] as const);

  it('has Portuguese to check', () => {
    expect(pairs.length).toBeGreaterThan(0);
  });

  it('addresses the user as "você", never "tu"', () => {
    const informal = pairs.filter(([, , pt]) => /\b(tu|teu|tua|teus|tuas|contigo)\b/i.test(pt));
    expect(informal.map(([key]) => key)).toEqual([]);
  });

  it('keeps product names exactly as written', () => {
    const lost = pairs.filter(([, source, pt]) => productNames.names.some((name) => source.includes(name) && !pt.includes(name)));
    expect(lost.map(([key]) => key)).toEqual([]);
  });

  it('keeps the glossary terms in English', () => {
    const translated = pairs.filter(([, , pt]) => /\b(ramificação|mesclar|mesclagem|implantação|implantar|gancho|habilidades?|árvore de trabalho|extensões?)\b/i.test(pt));
    expect(translated.map(([key]) => key)).toEqual([]);
  });
});

describe('the area is enforced by the completeness check [spec:app-interface-translation#S10]', () => {
  it('lists no shell file in the baseline', () => {
    const baseline = JSON.parse(readFileSync(join(import.meta.dirname, '..', '..', 'i18n-baseline.json'), 'utf8')) as { areas: Record<string, string[]> };
    expect(baseline.areas.shell ?? []).toEqual([]);
  });
});

describe('the old English-only copy export is gone [spec:app-interface-translation#S8]', () => {
  it.each(['src/renderer/onboarding/copy.ts', 'src/renderer/newProject/copy.ts'])('%s no longer exports COPY', (file) => {
    const source = readFileSync(join(import.meta.dirname, '..', '..', file), 'utf8');
    expect(source).not.toMatch(/export const COPY\b/);
  });
});

describe('navigation and forms in Portuguese [spec:app-interface-translation#S8]', () => {
  it('names the way back in Portuguese and keeps the destination as given', () => {
    inLanguage('pt-BR', <BackNav to="Projects" onBack={vi.fn()} />);
    expect(screen.getByRole('button', { name: /Voltar.*Projects/ })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Back to/ })).not.toBeInTheDocument();
  });

  it('names the navigation menu items as given and its trigger in Portuguese when it has a translation', () => {
    inLanguage('pt-BR', <NavMenu items={[{ value: 'a', label: 'Alpha' }]} current="a" onSelect={vi.fn()} />);
    expect(screen.getByRole('button', { name: 'Menu' })).toBeInTheDocument();
  });

  it('shows the save bar in Portuguese', () => {
    inLanguage('pt-BR', <SaveBar dirtyCount={2} invalid={0} status="2 edits" saving={false} canSave withheld={null} onDiscard={vi.fn()} onSave={vi.fn()} />);
    expect(screen.getByRole('region', { name: /Alterações não salvas/ })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Salvar alterações/ })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Descartar' })).toBeInTheDocument();
    expect(body()).not.toMatch(/Discard|Save changes|Unsaved changes/);
  });

  it('shows the saving state and a withheld reason in Portuguese, the reason as received [spec:app-interface-translation#S9]', async () => {
    const user = userEvent.setup();
    inLanguage('pt-BR', <SaveBar dirtyCount={1} invalid={0} status="1 edit" saving={false} canSave={false} withheld="the CLI says no" onDiscard={vi.fn()} onSave={vi.fn()} />);
    await user.hover(screen.getByRole('button', { name: /Salvar alterações/ }));
    expect((await screen.findAllByText(/Bloqueado: the CLI says no/)).length).toBeGreaterThan(0);
  });

  it('shows the saving label in Portuguese', () => {
    inLanguage('pt-BR', <SaveBar dirtyCount={1} invalid={0} status="x" saving canSave={false} withheld={null} onDiscard={vi.fn()} onSave={vi.fn()} />);
    expect(screen.getAllByText(/Salvando/).length).toBeGreaterThan(0);
    expect(body()).not.toContain('Saving');
  });
});

describe('write buttons and gating [spec:app-interface-translation#S8]', () => {
  it('words the "not checked yet" reason in Portuguese before the environment arrives', () => {
    inLanguage('pt-BR', <WriteButton command="bind" environment={null}>Bind</WriteButton>);
    const button = screen.getByRole('button');
    expect(button).toBeDisabled();
    expect(button.getAttribute('aria-label')).toMatch(/bloqueado/i);
    expect(button.getAttribute('aria-label')).not.toContain(NOT_CHECKED);
  });

  it('keeps the reason the CLI supplies as received [spec:app-interface-translation#S9]', () => {
    const env = environment({ withheld: [{ command: 'bind', reason: 'a reason from the CLI' }] });
    inLanguage('pt-BR', <WriteButton command="bind" environment={env}>Bind</WriteButton>);
    expect(screen.getByRole('button').getAttribute('aria-label')).toContain('a reason from the CLI');
    expect(screen.getByRole('button').getAttribute('aria-label')).toMatch(/bloqueado/i);
  });

  it('gateFor words its own reason in Portuguese and passes the CLI reason through', () => {
    const t = createTranslator('pt-BR');
    const own = gateFor(null, ['bind'], t);
    expect(own.withheld && own.reason).toBeTruthy();
    expect(own.withheld && own.reason).not.toBe(NOT_CHECKED);
    const received = gateFor(environment({ withheld: [{ command: 'bind', reason: 'from the CLI' }] }), ['bind'], t);
    expect(received).toEqual({ withheld: true, reason: 'from the CLI' });
  });

  it('gateFor keeps the English reason in English [spec:app-interface-translation#S11]', () => {
    expect(gateFor(null, ['bind'], createTranslator('en'))).toEqual({ withheld: true, reason: NOT_CHECKED });
  });

  it('keeps the English withheld label unchanged [spec:app-interface-translation#S11]', () => {
    inLanguage('en', <WriteButton command="bind" environment={null}>Bind</WriteButton>);
    expect(screen.getByRole('button').getAttribute('aria-label')).toBe(`Bind — withheld: ${NOT_CHECKED}`);
  });
});

describe('the error boundary, loading, problem and notice [spec:app-interface-translation#S8]', () => {
  function Boom(): ReactElement {
    throw new Error('render exploded');
  }

  it('shows the fallback in Portuguese with the error message as received [spec:app-interface-translation#S9]', () => {
    vi.spyOn(console, 'error').mockImplementation(() => undefined);
    inLanguage('pt-BR', <ErrorBoundary label="A tela de Skills"><Boom /></ErrorBoundary>);
    expect(screen.getByText(/inesperado/)).toBeInTheDocument();
    expect(screen.getByText('render exploded')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Tentar novamente' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Recarregar/ })).toBeInTheDocument();
    expect(body()).not.toMatch(/unexpected error|Try again|Reload the window/);
  });

  it('words the default fallback subject in Portuguese too', () => {
    vi.spyOn(console, 'error').mockImplementation(() => undefined);
    inLanguage('pt-BR', <ErrorBoundary><Boom /></ErrorBoundary>);
    expect(body()).not.toContain('This part of the app');
    expect(body()).toMatch(/inesperado/);
  });

  it('keeps the English fallback unchanged [spec:app-interface-translation#S11]', () => {
    vi.spyOn(console, 'error').mockImplementation(() => undefined);
    inLanguage('en', <ErrorBoundary label="The Skills screen"><Boom /></ErrorBoundary>);
    expect(screen.getByText('The Skills screen hit an unexpected error')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Try again' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Reload the window' })).toBeInTheDocument();
  });

  it('words Loading and LoadingScreen in Portuguese, the command name as given', () => {
    inLanguage('pt-BR', <><Loading what="devteam status" /><LoadingScreen what="Catalog" /></>);
    expect(body()).toMatch(/Executando.*devteam status/);
    expect(body()).toMatch(/Carregando.*Catalog/);
    expect(body()).not.toMatch(/Running|Loading Catalog/);
  });

  it('keeps the English loading text unchanged [spec:app-interface-translation#S11]', () => {
    inLanguage('en', <><Loading what="devteam status" /><LoadingScreen what="Catalog" /></>);
    expect(screen.getByText('Running devteam status…')).toBeInTheDocument();
    expect(screen.getByText('Loading Catalog…')).toBeInTheDocument();
  });

  it('shows the notice heading in Portuguese and the CLI notice as received [spec:app-interface-translation#S9]', () => {
    inLanguage('pt-BR', <Notice result={{ ok: true, notice: 'warning from stderr' }} />);
    expect(screen.getByText('warning from stderr')).toBeInTheDocument();
    expect(body()).not.toContain('The command succeeded and reported this');
    expect(body()).toMatch(/comando/);
  });

  it('shows a problem under a Portuguese title with the CLI message, hint and command as received [spec:app-interface-translation#S9]', () => {
    const problem = fail('cli said no', { kind: 'conflict', hint: 'Run `devteam bind`.', exitCode: 3 });
    inLanguage('pt-BR', <Problem problem={problem} />);
    expect(screen.getByText('cli said no')).toBeInTheDocument();
    expect(screen.getByText('Run `devteam bind`.')).toBeInTheDocument();
    expect(body()).not.toContain('The CLI refused the request');
    expect(body()).toContain('exit 3');
  });

  it('keeps the English problem title unchanged [spec:app-interface-translation#S11]', () => {
    inLanguage('en', <Problem problem={fail('x', { kind: 'conflict' })} />);
    expect(screen.getByText('The CLI refused the request')).toBeInTheDocument();
  });
});

describe('toasts [spec:app-interface-translation#S8]', () => {
  it('titles a failed operation in Portuguese with the CLI message as received [spec:app-interface-translation#S9]', async () => {
    inLanguage('pt-BR', <></>);
    toastFailure(fail('raw cli message', { kind: 'conflict' }), 'toast-1');
    expect(await screen.findByText('raw cli message')).toBeInTheDocument();
    expect(body()).not.toContain('The CLI refused the request');
  });

  it('says the helper tools are installing in Portuguese', async () => {
    installBridge(fakeBridge({ installTools: vi.fn((): Promise<OperationResult<ToolsReport>> => new Promise(() => undefined)) }));
    inLanguage('pt-BR', <></>);
    void runToolsInstall();
    expect(await screen.findByText(/ferramentas/i)).toBeInTheDocument();
    expect(body()).not.toContain('Installing helper tools');
  });

  it('keeps the English installing toast unchanged [spec:app-interface-translation#S11]', async () => {
    installBridge(fakeBridge({ installTools: vi.fn((): Promise<OperationResult<ToolsReport>> => new Promise(() => undefined)) }));
    inLanguage('en', <></>);
    void runToolsInstall();
    expect(await screen.findByText('Installing helper tools — this can take a few minutes')).toBeInTheDocument();
  });
});

describe('the update banner [spec:app-interface-translation#S8]', () => {
  const snapshot = (phase: IntegratedUpdateSnapshot['phase'] = 'available'): IntegratedUpdateSnapshot => ({
    phase, automaticUpdates: true,
    versions: { app: { installed: '2.1.0', target: '2.2.0' }, cli: { installed: '1.0.0', target: null }, core: { installed: '1.0.0', target: null } },
    completed: [], progress: { kind: 'indeterminate' }, errorCode: null, retryable: false,
  });
  const bridgeFor = (next: IntegratedUpdateSnapshot) => fakeBridge({
    integratedUpdate: {
      updateSnapshot: vi.fn(() => Promise.resolve(next)),
      checkForIntegratedUpdate: vi.fn(() => Promise.resolve(next)),
      startIntegratedUpdate: vi.fn(() => Promise.resolve(next)),
      retryIntegratedUpdate: vi.fn(() => Promise.resolve(next)),
      setAutomaticUpdates: vi.fn((automaticUpdates: boolean) => Promise.resolve({ ...next, automaticUpdates })),
      onIntegratedUpdateChanged: vi.fn(() => () => undefined),
    },
  });

  it('offers the update in Portuguese through the integrated coordinator', async () => {
    const bridge = bridgeFor(snapshot());
    installBridge(bridge);
    inLanguage('pt-BR', <UpdateBanner environment={environment()} checkNonce={0} />);
    const dialog = await screen.findByRole('dialog');
    expect(within(dialog).getByText('Suas ferramentas estão ficando melhores.')).toBeInTheDocument();
    expect(within(dialog).getByRole('region', { name: 'Há uma atualização disponível' })).toBeInTheDocument();
    expect(within(dialog).getByRole('button', { name: 'Atualizar agora' })).toBeInTheDocument();
    expect(body()).not.toMatch(/Your tools are getting better|An update is available|Update now/);
    expect(bridge.integratedUpdate.updateSnapshot).toHaveBeenCalledOnce();
  });

  it('keeps the English banner unchanged [spec:app-interface-translation#S11]', async () => {
    installBridge(bridgeFor(snapshot()));
    inLanguage('en', <UpdateBanner environment={environment()} checkNonce={0} />);
    const dialog = await screen.findByRole('dialog');
    expect(within(dialog).getByText('Your tools are getting better.')).toBeInTheDocument();
    expect(within(dialog).getByRole('button', { name: 'Update now' })).toBeInTheDocument();
  });

  it('reports the result in Portuguese with translated component names', async () => {
    const user = userEvent.setup();
    const bridge = bridgeFor(snapshot());
    bridge.integratedUpdate.startIntegratedUpdate = vi.fn(() => Promise.resolve({
      ...snapshot('partial'), retryable: true, completed: ['cli', 'core'] as const,
    }));
    installBridge(bridge);
    inLanguage('pt-BR', <UpdateBanner environment={environment()} checkNonce={0} />);
    await user.click(await screen.findByRole('button', { name: 'Atualizar agora' }));
    await waitFor(() => expect(body()).toMatch(/Concluído: CLI, núcleo compartilhado/));
    expect(bridge.integratedUpdate.startIntegratedUpdate).toHaveBeenCalledOnce();
    expect(body()).not.toMatch(/Completed:|shared core/);
  });
});

describe('the Install CLI button [spec:app-interface-translation#S8]', () => {
  it('follows pt-BR for the button, the working state and the follow-up sentence', async () => {
    const user = userEvent.setup();
    let finish: (value: CliInstallResult) => void = () => undefined;
    installBridge(fakeBridge({ installCli: vi.fn(() => new Promise<CliInstallResult>((resolve) => (finish = resolve))) }));
    inLanguage('pt-BR', <InstallCliButton onInstalled={vi.fn()} />);
    await user.click(screen.getByRole('button', { name: 'Instalar a CLI' }));
    expect(await screen.findByRole('button', { name: 'Instalando a CLI…' })).toBeDisabled();
    finish({ outcome: 'installed', message: 'Installed 2.1.0.' });
    expect(await screen.findByText(/Installed 2\.1\.0\..*O app ainda não a encontrou/)).toBeInTheDocument();
  });

  it('shows the command with a Portuguese copy button, the command as received [spec:app-interface-translation#S9]', async () => {
    const user = userEvent.setup();
    installBridge(fakeBridge({ installCli: vi.fn((): Promise<CliInstallResult> => Promise.resolve({ outcome: 'failed', message: 'No Homebrew.', command: 'brew install x/y' })) }));
    inLanguage('pt-BR', <InstallCliButton onInstalled={vi.fn()} />);
    await user.click(screen.getByRole('button', { name: 'Instalar a CLI' }));
    expect(await screen.findByText('brew install x/y')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Copiar comando' })).toBeInTheDocument();
  });

  it('words the could-not-start failure in Portuguese', async () => {
    const user = userEvent.setup();
    installBridge(fakeBridge({ installCli: vi.fn(() => Promise.reject(new Error('ipc down'))) }));
    inLanguage('pt-BR', <InstallCliButton onInstalled={vi.fn()} />);
    await user.click(screen.getByRole('button', { name: 'Instalar a CLI' }));
    expect(await screen.findByText(/ipc down/)).toBeInTheDocument();
    expect(body()).not.toContain('could not be started');
  });

  it('keeps the English button unchanged [spec:app-interface-translation#S11]', () => {
    installBridge(fakeBridge());
    inLanguage('en', <InstallCliButton onInstalled={vi.fn()} />);
    expect(screen.getByRole('button', { name: 'Install the CLI' })).toBeInTheDocument();
  });
});
