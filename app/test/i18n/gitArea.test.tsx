// @vitest-environment jsdom
/**
 * The Git and Docker area (TASK-009): its interface text lives in the `git` catalog module, shows
 * in Portuguese when the resolved language is pt-BR, keeps what the CLI sends as received, and
 * leaves English as it was.
 *
 * What the app writes itself (table headings, buttons, empty states, the cleanup confirmation,
 * relative times) is translated. Branch names, commit subjects, worktree paths, stack, container
 * and service names and the statuses the CLI sends (ADR-0081, ADR-0082, ADR-0084, ADR-0085) stay as
 * received. The English literals are the area's text before the move (S11). The tests name no
 * catalog key. A count is a `...One` and a `...Many` key.
 */
import '../renderer/setup.js';
import '@testing-library/jest-dom/vitest';

import { cleanup, render as renderScreen, screen, waitFor, within } from '@testing-library/react';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import type { ReactElement } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { BranchesPanel } from '../../src/renderer/git/BranchesPanel.js';
import { CleanupDialog } from '../../src/renderer/git/CleanupDialog.js';
import { relativeTime } from '../../src/renderer/git/format.js';
import { WorktreesPanel } from '../../src/renderer/git/WorktreesPanel.js';
import { LanguageProvider } from '../../src/renderer/i18n/LanguageProvider.js';
import { setAppLanguageState } from '../../src/renderer/i18n/languageStore.js';
import { ProjectDockerEnvironment } from '../../src/renderer/screens/ProjectDockerEnvironment.js';
import type { AppLanguageState, DockerEngine, DockerStack, DockerStatusAnswer, GitBranches, GitCleanup, GitWorktree } from '../../src/shared/api.js';
import { en, ptBR } from '../../src/shared/i18n/git.js';
import productNames from '../../src/shared/i18n/productNames.json';
import { fakeBridge, installBridge, ok, project } from '../renderer/support.js';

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
  return renderScreen(
    <LanguageProvider initial={languageState(resolved)} subscribe={() => () => undefined}>
      {ui}
    </LanguageProvider>,
  );
}

const local = (name: string) => ({ name, sha: 'a'.repeat(40), subject: `work on ${name}`, committed_at: '2026-11-30T12:00:00Z', upstream: null, ahead: null, behind: null, gone: false, worktree: null });
const BRANCHES = { available: true, reason: null, current: 'feat/a', detached: false, default_remote_head: 'origin/main', local: [local('feat/a'), local('main')], remote: [], fetched_at: null, truncated: false } as unknown as GitBranches;
const wt = (path: string, extra: Partial<GitWorktree> = {}): GitWorktree =>
  ({ path, display_path: path, branch: 'feat/a', head: 'a'.repeat(40), detached: false, main: false, locked: false, locked_reason: null, prunable: false, prunable_reason: null, devteam_task: false, dirty_count: 0, upstream: null, ahead: 0, behind: 0, ...extra });

const PREVIEW = {
  available: true,
  reason: null,
  applied: false,
  default_branch: 'main',
  digest: 'd1',
  branches: [],
  worktrees: [{ path: '/w/merged', display_path: '.worktrees/merged', branch: 'feat/merged', reason: 'stale', pr: null, keeps_branch: false }],
  remote: { integration: false, reason: null, branches: [] },
  skipped: [],
  unmerged_old: 0,
  docker: { checked: true, reason: null },
  idle_days: 14,
  old_days: 30,
  results: [],
  counts: { done: 0, skipped: 0, failed: 0 },
} as unknown as GitCleanup;

const ENGINE: DockerEngine = { available: true, reason: null, product: 'docker-desktop', context: 'desktop-linux', endpoint: null, remote: false, server_version: '27.3', compose_version: '2.29' };
const stack = (): DockerStack => ({
  project: 'app',
  working_dir: '/p',
  worktree: null,
  isolated: false,
  orphan: false,
  shared_name: false,
  config_files: ['/p/compose.yaml'],
  services: [{ service: 'web', container: 'app-web-1', state: 'running', health: 'healthy', started_at: null, uptime_seconds: 125, ports: [] }],
});
const orphan = (): DockerStack => ({ ...stack(), project: 'old', working_dir: '/gone', worktree: '/gone', orphan: true, services: [] });
const answer = (stacks: DockerStack[], hasCompose = true, orphans: DockerStack[] = []): DockerStatusAnswer =>
  ({
    status: { engine: ENGINE, stacks, orphans, warnings: [] },
    project: { has_compose: hasCompose, files_source: hasCompose ? 'root' : 'none', mapped_files: [], mapping_error: null, candidates: [], files_in_use: [], root_file: null },
  }) as unknown as DockerStatusAnswer;

function mountDocker(language: 'en' | 'pt-BR', status: DockerStatusAnswer) {
  installBridge(fakeBridge({ dockerStatus: vi.fn(() => Promise.resolve(ok(status))) }));
  return inLanguage(language, <ProjectDockerEnvironment project={project()} active onRunningChange={vi.fn()} />);
}

describe('the git catalog module [spec:app-interface-translation#S4]', () => {
  const keys = Object.keys(en) as (keyof typeof en)[];

  it('holds the area text in English', () => {
    expect(keys.length).toBeGreaterThan(80);
    for (const key of keys) expect(typeof en[key]).toBe('string');
  });

  it('has a non-empty Portuguese value for every key', () => {
    expect(keys.length).toBeGreaterThan(0);
    expect(keys.filter((key) => String(ptBR[key] ?? '').trim() === '')).toEqual([]);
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

  it('writes each count as a One and a Many key', () => {
    const ones = keys.filter((key) => key.endsWith('One'));
    expect(ones.length).toBeGreaterThan(0);
    for (const key of ones) expect(keys).toContain(key.replace(/One$/, 'Many'));
  });
});

describe('terminology and tone [spec:app-interface-translation#S10]', () => {
  const pairs = (Object.keys(en) as (keyof typeof en)[]).map((key) => [key, en[key], ptBR[key]] as const);

  it('has Portuguese to check', () => {
    expect(pairs.length).toBeGreaterThan(0);
  });

  it('addresses the user as "você", never "tu"', () => {
    expect(pairs.filter(([, , pt]) => /\b(tu|teu|tua|teus|tuas|contigo)\b/i.test(pt)).map(([key]) => key)).toEqual([]);
  });

  it('keeps product names exactly as written', () => {
    expect(pairs.filter(([, source, pt]) => productNames.names.some((name) => source.includes(name) && !pt.includes(name))).map(([key]) => key)).toEqual([]);
  });

  it('keeps the glossary terms in English', () => {
    const translated = pairs.filter(([, , pt]) => /\b(ramificação|ramificações|mesclar|mesclagem|implantação|implantar|gancho|habilidade|árvore de trabalho|árvores de trabalho|solicitação de pull|solicitação de mesclagem)\b/i.test(pt));
    expect(translated.map(([key]) => key)).toEqual([]);
  });
});

describe('the area is enforced by the completeness check [spec:app-interface-translation#S4]', () => {
  it('no longer lists git in the baseline', () => {
    const baseline = JSON.parse(readFileSync(join(import.meta.dirname, '..', '..', 'i18n-baseline.json'), 'utf8')) as { areas: Record<string, string[]> };
    expect(Object.keys(baseline.areas)).not.toContain('git');
    expect(Object.values(baseline.areas).flat().filter((p) => /renderer\/(git\/|docker\/|screens\/(ProjectGit|ProjectDockerEnvironment))/.test(p))).toEqual([]);
  });
});

describe('the branches and worktrees panels [spec:app-interface-translation#S4]', () => {
  it('shows the headings, filter and badge in Portuguese, and branch names and subjects as received [S9]', () => {
    inLanguage('pt-BR', <BranchesPanel branches={BRANCHES} defaultBranch="main" onOpenRef={() => undefined} worktreeName={() => ''} />);
    expect(screen.getByText('work on main')).toBeInTheDocument();
    expect(document.body.textContent).toContain('feat/a');
    expect(screen.queryByLabelText('Filter branches')).not.toBeInTheDocument();
    expect(screen.queryByRole('table', { name: 'Local branches' })).not.toBeInTheDocument();
    expect(screen.queryByText('Default')).not.toBeInTheDocument();
    expect(screen.queryByRole('columnheader', { name: 'Last commit' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Show commits of main' })).not.toBeInTheDocument();
    expect(screen.getAllByRole('columnheader').length).toBeGreaterThan(2);
  });

  it('shows the worktrees table in Portuguese, with the paths and branch as received [S9]', () => {
    inLanguage('pt-BR', <WorktreesPanel worktrees={[wt('/r', { main: true }), wt('/r/a')]} viewedPath="/r" projectName="shop" truncated onView={() => undefined} />);
    expect(document.body.textContent).toContain('feat/a');
    expect(document.body.textContent).toContain('/r/a');
    expect(screen.queryByRole('table', { name: 'Worktrees of shop' })).not.toBeInTheDocument();
    expect(screen.queryByText('Main checkout')).not.toBeInTheDocument();
    expect(screen.queryByText('Only the first 100 worktrees are listed.')).not.toBeInTheDocument();
    expect(screen.queryByRole('columnheader', { name: 'Working tree' })).not.toBeInTheDocument();
    expect(screen.getByRole('table')).toBeInTheDocument();
  });

  it('shows the same panels in English unchanged [spec:app-interface-translation#S11]', () => {
    inLanguage('en', <BranchesPanel branches={BRANCHES} defaultBranch="main" onOpenRef={() => undefined} worktreeName={() => ''} />);
    expect(screen.getByLabelText('Filter branches')).toBeInTheDocument();
    expect(screen.getByRole('table', { name: 'Local branches' })).toBeInTheDocument();
    expect(screen.getByText('Default')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Show commits of main' })).toBeInTheDocument();
    cleanup();
    inLanguage('en', <WorktreesPanel worktrees={[wt('/r', { main: true })]} viewedPath="/r" projectName="shop" truncated onView={() => undefined} />);
    expect(screen.getByRole('table', { name: 'Worktrees of shop' })).toBeInTheDocument();
    expect(screen.getByText('Main checkout')).toBeInTheDocument();
    expect(screen.getByText('Only the first 100 worktrees are listed.')).toBeInTheDocument();
  });
});

describe('the cleanup preview and its confirmation [spec:app-interface-translation#S4]', () => {
  const draw = (language: 'en' | 'pt-BR', body: GitCleanup = PREVIEW) =>
    inLanguage(language, <CleanupDialog open cleanup={body} projectId="p" onApplied={() => undefined} onClose={() => undefined} />);

  it('asks for the confirmation in Portuguese and keeps worktree paths and branches as received [S9]', () => {
    draw('pt-BR');
    expect(document.body.textContent).toContain('.worktrees/merged');
    expect(document.body.textContent).toContain('feat/merged');
    expect(screen.queryByRole('heading', { name: 'Clean up branches and worktrees' })).not.toBeInTheDocument();
    expect(screen.queryByText(/I understand that/)).not.toBeInTheDocument();
    expect(screen.queryByText(/Only work that is merged is offered/)).not.toBeInTheDocument();
    expect(screen.queryByText(/Left alone|Remote branches|Local branches/)).not.toBeInTheDocument();
    const dialog = screen.getByRole('dialog');
    expect(within(dialog).queryByRole('button', { name: 'Cancel' })).not.toBeInTheDocument();
    expect(within(dialog).getAllByRole('button').length).toBeGreaterThan(1);
  });

  it('says in Portuguese that ignored files will be deleted', () => {
    draw('pt-BR', { ...PREVIEW, worktrees: [{ ...PREVIEW.worktrees[0], ignored_files: [], ignored_count: 5 }] } as unknown as GitCleanup);
    expect(screen.queryByText(/ignored files will be deleted/)).not.toBeInTheDocument();
    expect(document.body.textContent).toMatch(/(^|\D)5(\D|$)/);
  });

  it('keeps the English dialog unchanged [spec:app-interface-translation#S11]', () => {
    draw('en');
    expect(screen.getByRole('heading', { name: 'Clean up branches and worktrees' })).toBeInTheDocument();
    expect(screen.getByText(/Only work that is merged is offered/)).toBeInTheDocument();
    expect(screen.getByText(/I understand that this item will be deleted/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Cancel' })).toBeInTheDocument();
  });
});

describe('relative times [spec:app-interface-translation#S4]', () => {
  const now = Date.parse('2026-12-04T12:00:00Z');

  it('says "agora" and counts hours in Portuguese, not English', () => {
    setAppLanguageState(languageState('pt-BR'));
    expect(relativeTime('2026-12-04T11:59:40Z', now)).toMatch(/agora/i);
    const hours = relativeTime('2026-12-04T10:00:00Z', now);
    expect(hours).toMatch(/há/);
    expect(hours).not.toMatch(/ago/);
  });

  it('keeps the dash for a value that is not a date', () => {
    setAppLanguageState(languageState('pt-BR'));
    expect(relativeTime(null, now)).toBe('—');
    expect(relativeTime('not a date', now)).toBe('—');
  });

  it('keeps the English wording unchanged [spec:app-interface-translation#S11]', () => {
    setAppLanguageState(languageState('en'));
    expect(relativeTime('2026-12-04T11:59:40Z', now)).toBe('just now');
    expect(relativeTime('2026-12-04T10:00:00Z', now)).toMatch(/2 hr\. ago/);
  });
});

describe('the Docker environment [spec:app-interface-translation#S4]', () => {
  it('shows the empty state in Portuguese', async () => {
    mountDocker('pt-BR', answer([], true));
    await waitFor(() => expect(document.querySelectorAll('h1,h2,h3').length).toBeGreaterThan(0));
    expect(screen.queryByText('No stack exists for this project')).not.toBeInTheDocument();
    // "Stacks" is a kept-English term (GLOSSARY.md), so the heading is the catalog's Portuguese text, whatever it is.
    expect(screen.getByRole('heading', { name: ptBR['git.docker.screen.stacks'] })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /^Up this project's stack/ })).not.toBeInTheDocument();
  });

  it('says in Portuguese that the project does not use Docker', async () => {
    mountDocker('pt-BR', answer([], false));
    await waitFor(() => expect(document.querySelectorAll('h1,h2,h3').length).toBeGreaterThan(0));
    expect(screen.queryByRole('heading', { name: "This project doesn't use Docker" })).not.toBeInTheDocument();
  });

  it('shows the stack, container, service and the statuses the CLI sent as received, and the actions in Portuguese [S9]', async () => {
    mountDocker('pt-BR', answer([stack()], true, [orphan()]));
    expect(await screen.findByText('app-web-1')).toBeInTheDocument();
    expect(screen.getByText('app')).toBeInTheDocument();
    expect(screen.getByText('web')).toBeInTheDocument();
    expect(screen.getByText('running')).toBeInTheDocument();
    expect(screen.getByText('healthy')).toBeInTheDocument();
    expect(screen.queryByText('This checkout')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /^Stop/ })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /^Clean orphans/ })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /^Down app/ })).not.toBeInTheDocument();
  });

  it('shows the same environment in English unchanged [spec:app-interface-translation#S11]', async () => {
    mountDocker('en', answer([stack()], true, [orphan()]));
    expect(await screen.findByRole('heading', { name: 'Stacks' })).toBeInTheDocument();
    expect(screen.getByText('This checkout')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /^Stop/ })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /^Clean orphans/ })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /^Down app/ })).toBeInTheDocument();
  });

  it('says in English that no stack exists [spec:app-interface-translation#S11]', async () => {
    mountDocker('en', answer([], true));
    expect(await screen.findByText('No stack exists for this project')).toBeInTheDocument();
  });
});
