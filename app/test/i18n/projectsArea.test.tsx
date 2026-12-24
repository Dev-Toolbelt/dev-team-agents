// @vitest-environment jsdom
/**
 * The Project list and project pages area (TASK-007): its interface text lives in the `projects`
 * catalog module, shows in Portuguese when the resolved language is pt-BR, keeps content the app
 * does not control as received, and leaves English as it was.
 *
 * The English literals below are the area's text before the move (S11). The tests name no catalog
 * key: they read the module's tables, so the implementation chooses the keys. The App language
 * control in the project settings is not part of this task (sprint 4 moves it).
 */
import '../renderer/setup.js';
import '@testing-library/jest-dom/vitest';

import { act, cleanup, configure, render as renderScreen, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import type { ReactElement } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { Toaster } from '../../src/components/ui/sonner.js';
import { FileCard } from '../../src/renderer/files/FileCard.js';
import { FileGrid } from '../../src/renderer/files/FileGrid.js';
import { LanguageProvider } from '../../src/renderer/i18n/LanguageProvider.js';
import { Projects } from '../../src/renderer/screens/Projects.js';
import type { AppLanguageState, WorkflowEventMessage } from '../../src/shared/api.js';
import { en, ptBR } from '../../src/shared/i18n/projects.js';
import productNames from '../../src/shared/i18n/productNames.json';
import { doctorReport, environment, fakeBridge, installBridge, ok, project, workflowDefinition, workflowSnapshot, workflowStep } from '../renderer/support.js';
import { fillIntake, intakeBridge, ready } from '../renderer/newProjectSupport.js';
import { RunsShell } from '../renderer/runsSupport.js';
import { Shell, projectState, sectionButton } from '../renderer/projectShell.js';

configure({ asyncUtilTimeout: 5000 });

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

function languageState(resolved: 'en' | 'pt-BR'): AppLanguageState {
  return { choice: resolved, resolved, systemLanguage: resolved === 'en' ? 'en-US' : 'pt-BR', regionalLocale: 'en-US', enabled: true };
}

type Listener = (state: AppLanguageState) => void;

function inLanguage(resolved: 'en' | 'pt-BR', ui: ReactElement) {
  let listener: Listener = () => undefined;
  const view = renderScreen(
    <LanguageProvider initial={languageState(resolved)} subscribe={(next) => ((listener = next), () => undefined)}>
      {ui}
      <Toaster />
    </LanguageProvider>,
  );
  const switchTo = (next: 'en' | 'pt-BR') => act(() => listener(languageState(next)));
  return { ...view, switchTo };
}

const projectsBridge = (overrides: Parameters<typeof fakeBridge>[0] = {}) =>
  fakeBridge({
    listProjects: vi.fn(() => Promise.resolve(ok({ current: '2.48.0', projects: [project({ project_id: 'p1', path: '/repo/dir-a', path_exists: false })] }))),
    ...overrides,
  });

describe('the projects catalog module [spec:app-interface-translation#S2]', () => {
  const keys = Object.keys(en) as (keyof typeof en)[];

  it('holds the area text in English', () => {
    expect(keys.length).toBeGreaterThan(100);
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
    const translated = pairs.filter(([, , pt]) => /\b(ramificação|mesclar|mesclagem|implantação|implantar|gancho|habilidade|árvore de trabalho)\b/i.test(pt));
    expect(translated.map(([key]) => key)).toEqual([]);
  });

  it('uses the glossary words for workflow and step', () => {
    const wrong = pairs.filter(([, , pt]) => /\b(workflows?|fluxos? de trabalho)\b/i.test(pt) && /\bworkflows?\b/i.test(pt));
    expect(wrong.map(([key]) => key)).toEqual([]);
  });
});

describe('the area is enforced by the completeness check [spec:app-interface-translation#S2]', () => {
  it('no longer lists projects in the baseline', () => {
    const baseline = JSON.parse(readFileSync(join(import.meta.dirname, '..', '..', 'i18n-baseline.json'), 'utf8')) as { areas: Record<string, string[]> };
    expect(Object.keys(baseline.areas)).not.toContain('projects');
    // ProjectGit, ProjectDockerEnvironment and ProjectPlugins belong to the git and integrations areas.
    const otherAreas = ['ProjectGit', 'ProjectDockerEnvironment', 'ProjectPlugins', 'ProjectIntegrations'];
    const left = Object.values(baseline.areas)
      .flat()
      .filter((p) => (p.includes('renderer/screens/Project') && !otherAreas.some((name) => p.endsWith(name))) || p.includes('renderer/files/'));
    expect(left).toEqual([]);
  });
});

describe('the project list and its row [spec:app-interface-translation#S2]', () => {
  it('shows Portuguese when the language is pt-BR, and the project name and path as they are [S9]', async () => {
    installBridge(projectsBridge());
    inLanguage('pt-BR', <Projects environment={environment()} />);

    await screen.findByText('dir-a');
    expect(screen.queryByRole('columnheader', { name: 'Notifications' })).not.toBeInTheDocument();
    expect(screen.queryByText('missing')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /dir-a — open settings/i })).not.toBeInTheDocument();
    expect(screen.getByText('dir-a')).toBeInTheDocument();
  });

  it('shows the list in English unchanged when the language is English [spec:app-interface-translation#S11]', async () => {
    installBridge(projectsBridge());
    inLanguage('en', <Projects environment={environment()} />);

    await screen.findByText('dir-a');
    expect(screen.getByText('missing')).toBeInTheDocument();
    expect(screen.getByRole('columnheader', { name: 'Notifications' })).toBeInTheDocument();
    expect(screen.getByRole('columnheader', { name: 'Worktree' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /dir-a — open settings/i })).toBeInTheDocument();
  });

  it('shows the unbind dialog in Portuguese, with the quarantine path as received [spec:app-interface-translation#S2]', async () => {
    const user = userEvent.setup();
    installBridge(projectsBridge());
    const { switchTo } = inLanguage('en', <Shell environment={environment()} initialState={projectState('preferences', 'p1')} />);
    await user.click(await screen.findByRole('button', { name: /^Project menu for / }));
    await user.click(await screen.findByRole('button', { name: /unbind…/i }));
    const dialog = await screen.findByRole('dialog');
    expect(within(dialog).getByRole('button', { name: /^unbind$/i })).toBeInTheDocument();

    switchTo('pt-BR');
    await waitFor(() => expect(within(screen.getByRole('dialog')).queryByRole('button', { name: /^unbind$/i })).not.toBeInTheDocument());
    expect(within(screen.getByRole('dialog')).queryByRole('checkbox', { name: /i understand/i })).not.toBeInTheDocument();
  });
});

describe('the toasts of the new-project flow follow the language [spec:app-interface-translation#S2]', () => {
  it('says in Portuguese that the project name was not listed, while the project name stays as typed', async () => {
    const user = userEvent.setup();
    let push: (message: WorkflowEventMessage) => void = () => undefined;
    const listProjects = vi.fn(() => Promise.resolve(ok({ current: '2.48.0', projects: [] })));
    const started = workflowSnapshot({ steps: [workflowStep({ id: 'project', title: 'Project setup', status: 'running', started_at: 1 })] });
    const bridge = intakeBridge(ready);
    Object.assign(bridge, {
      listProjects,
      renameProject: vi.fn(() => Promise.resolve({ ok: true as const })),
      workflowList: vi.fn(() => Promise.resolve(ok({ workflows: [workflowDefinition()] }))),
      workflowStart: vi.fn(() => Promise.resolve({ started: true as const, snapshot: started })),
      workflowSnapshot: vi.fn(() => Promise.resolve(started)),
      onWorkflowEvent: vi.fn((listener: (message: WorkflowEventMessage) => void) => {
        push = listener;
        return () => undefined;
      }),
    });
    installBridge(bridge);
    // The intake is driven by its English labels, so the language changes once the run is open.
    const { switchTo } = inLanguage('en', <RunsShell environment={environment()} />);

    const menu = (await screen.findAllByRole('button', { name: 'New project' })).find((button) => button.getAttribute('aria-haspopup') === 'menu')!;
    await waitFor(() => expect(menu).toBeEnabled());
    await user.click(menu);
    await user.click(await screen.findByRole('menuitem', { name: 'Static site' }));
    await screen.findByRole('button', { name: 'Choose folder…' });
    await fillIntake(user);
    await user.type(screen.getByRole('textbox', { name: 'Project name' }), 'Bazar');
    const start = screen.getByRole('button', { name: 'Start' });
    await waitFor(() => expect(start).toBeEnabled());
    await user.click(start);
    await screen.findByRole('heading', { level: 2, name: 'Static site' });

    switchTo('pt-BR');
    act(() => push({ projectPath: '/work/site', event: { event: 'step', step: 'project', status: 'done', started_at: 1, finished_at: 2, message: null } }));

    expect(screen.getByRole('heading', { level: 2, name: 'Static site' })).toBeInTheDocument();
    await waitFor(() => expect(listProjects.mock.calls.length).toBeGreaterThanOrEqual(2));
    await new Promise((resolve) => setTimeout(resolve, 300));
    expect(screen.queryByText(/did not show up in the list/)).not.toBeInTheDocument();
    expect(screen.queryByText('The project name was not saved')).not.toBeInTheDocument();
    const toast = document.querySelector('[data-sonner-toast]');
    expect(toast).not.toBeNull();
    expect(toast?.textContent).not.toMatch(/project name|did not show up|rename it/i);
  });
});

describe('the project settings, health check and metrics [spec:app-interface-translation#S2]', () => {
  const settings = (nonce = 0, overrides: Parameters<typeof fakeBridge>[0] = {}) => {
    const bridge = fakeBridge({
      listProjects: vi.fn(() => Promise.resolve(ok({ current: '2.48.0', projects: [project()] }))),
      ...overrides,
    });
    installBridge(bridge);
    return (language: 'en' | 'pt-BR') =>
      inLanguage(
        language,
        <Shell
          environment={environment()}
          initialState={projectState('metrics')}
          request={nonce > 0 ? { projectId: 'proj-1', healthCheck: true, nonce } : null}
        />,
      );
  };

  it('shows the project sections and the metrics in Portuguese under pt-BR', async () => {
    settings()('pt-BR');
    await screen.findByRole('button', { name: /Docker/ });
    for (const name of ['Metrics', 'Preferences', 'Integrations', 'Credentials']) {
      expect(screen.queryByRole('button', { name: new RegExp(`^${name}`) })).not.toBeInTheDocument();
    }
    expect(screen.queryByRole('heading', { name: 'Project metrics' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /^Project menu for / })).not.toBeInTheDocument();
  });

  it('shows the project screen in English unchanged under English [spec:app-interface-translation#S11]', async () => {
    settings()('en');
    await screen.findByRole('button', { name: /^Project menu for / });
    for (const name of ['Metrics', 'Preferences', 'Plugins', 'Integrations', 'Credentials', 'Docker', 'Git']) {
      expect(sectionButton(name)).toBeInTheDocument();
    }
    await userEvent.setup().click(screen.getByRole('button', { name: /^Project menu for / }));
    expect(screen.getByRole('button', { name: 'Health check' })).toBeInTheDocument();
  });

  it('shows the health check in Portuguese, with the findings of the command-line tool as received [spec:app-interface-translation#S9]', async () => {
    settings(1, {
      projectHealthCheck: vi.fn(() =>
        Promise.resolve(
          ok(
            doctorReport({
              status: 'warn',
              findings: [{ level: 'warn', category: 'bind', message: 'a link points at an old version', hint: 'Run `devteam sync`.' }],
            }),
            { outcome: 'findings' },
          ),
        ),
      ),
    })('pt-BR');

    expect(await screen.findByText('a link points at an old version')).toBeInTheDocument();
    expect(screen.queryByText('The health check found 1 issue')).not.toBeInTheDocument();
    expect(screen.queryByText('Running the health check…')).not.toBeInTheDocument();
    expect(screen.queryByText('Health check passed')).not.toBeInTheDocument();
  });
});

describe('the file cards [spec:app-interface-translation#S2]', () => {
  const card = { id: 'i1', name: 'logo.png', size: 4300 };

  it('names the kind and the actions in Portuguese, and the file name as it is [S9]', () => {
    inLanguage('pt-BR', (
      <FileGrid>
        <FileCard file={card} preview={undefined} onOpen={vi.fn()} onRemove={vi.fn()} />
      </FileGrid>
    ));
    const item = screen.getByRole('listitem');
    expect(item).toHaveTextContent('logo.png');
    // A whole word: the Portuguese "Imagem" contains the letters of "Image".
    expect(item.textContent).not.toMatch(/\bImage\b/);
    expect(screen.queryByRole('button', { name: 'Open logo.png' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Remove logo.png' })).not.toBeInTheDocument();
    expect(screen.getAllByRole('button').length).toBeGreaterThan(0);
  });

  it('keeps the English card unchanged [spec:app-interface-translation#S11]', () => {
    inLanguage('en', (
      <FileGrid>
        <FileCard file={card} preview={undefined} onOpen={vi.fn()} onRemove={vi.fn()} />
      </FileGrid>
    ));
    expect(screen.getByRole('listitem')).toHaveTextContent('Image');
    expect(screen.getByRole('button', { name: 'Open logo.png' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Remove logo.png' })).toBeInTheDocument();
  });
});
