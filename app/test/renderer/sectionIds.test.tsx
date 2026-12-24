// @vitest-environment jsdom
/**
 * Kept-mounted tabs may show the same project (ADR-0124): two instances of each section, in two tab
 * scopes, must not repeat a DOM id, and every reference must land on an element.
 */
import './setup.js';
import '@testing-library/jest-dom/vitest';

import { readFileSync } from 'node:fs';

import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it } from 'vitest';
import type { ReactNode } from 'react';

import { CleanupDialog } from '../../src/renderer/git/CleanupDialog.js';
import { MapComposeDialog } from '../../src/renderer/docker/MapComposeDialog.js';
import { TabScope } from '../../src/renderer/navigation/tabScope.js';
import { ProjectCredentials } from '../../src/renderer/credentials/ProjectCredentials.js';
import { ProjectDockerEnvironment } from '../../src/renderer/screens/ProjectDockerEnvironment.js';
import { ProjectGit } from '../../src/renderer/screens/ProjectGit.js';
import { ProjectIntegrations } from '../../src/renderer/screens/ProjectIntegrations.js';
import { ProjectMetrics } from '../../src/renderer/screens/ProjectMetrics.js';
import { ProjectPlugins } from '../../src/renderer/screens/ProjectPlugins.js';
import { ProjectRunOutputs } from '../../src/renderer/screens/ProjectRunOutputs.js';
import type { DockerProject, DockerStack, GitCleanup, IntegrationView } from '../../src/shared/api.js';
import { asProjectMetrics } from '../../src/shared/projectMetrics.js';
import { credentialsView, environment, fakeBridge, installBridge, ok, pluginList, pluginView, project } from './support.js';

afterEach(cleanup);

const noop = () => undefined;

function twice(section: () => ReactNode) {
  return render(
    <>
      <TabScope tabId="a">{section()}</TabScope>
      <TabScope tabId="b">{section()}</TabScope>
    </>,
  );
}

function expectSoundIds() {
  const ids = [...document.querySelectorAll('[id]')].map((element) => element.id);
  expect(ids.filter((id, index) => ids.indexOf(id) !== index)).toEqual([]);
  const broken: string[] = [];
  for (const attribute of ['for', 'aria-labelledby', 'aria-describedby']) {
    for (const element of document.querySelectorAll(`[${attribute}]`)) {
      for (const id of (element.getAttribute(attribute) ?? '').split(/\s+/).filter(Boolean)) {
        if (document.getElementById(id) === null) broken.push(`${attribute}=${id}`);
      }
    }
  }
  expect(broken).toEqual([]);
}

/** Both instances' buttons, taken before the first modal hides the rest of the page. */
async function clickBoth(name: string | RegExp) {
  const buttons = await waitFor(() => {
    const found = screen.getAllByRole('button', { name });
    expect(found).toHaveLength(2);
    return found;
  });
  for (const button of buttons) fireEvent.click(button);
}

const STACK: DockerStack = {
  project: 'app',
  working_dir: '/p',
  worktree: null,
  isolated: false,
  orphan: false,
  shared_name: false,
  config_files: ['/p/compose.yaml'],
  services: [{ service: 'web', container: 'app-web-1', state: 'running', health: 'healthy', started_at: null, uptime_seconds: 125, ports: [] }],
};

const COMPOSE: DockerProject = {
  has_compose: true,
  files_source: 'root',
  mapped_files: [],
  mapping_error: null,
  candidates: ['compose.yaml'],
  files_in_use: ['compose.yaml'],
  root_file: 'compose.yaml',
};

const INTEGRATION: IntegrationView = {
  name: 'github',
  title: 'GitHub',
  description: 'Issues and pull requests.',
  homepage: null,
  auth: { kind: 'token', label: 'Personal access token', help: 'A token.', has_token: true, stale: false, backend: 'keychain' },
  fields: [
    { key: 'repository', scope: 'project', type: 'string', label: 'Repository', help: 'owner/name', required: false, default: null, placeholder: null, options: [], resource: null, visible_when: null, binds_token: false, prepare: false },
  ],
  account: {},
  project: { repository: 'acme/app' },
  project_problem: null,
  detected: {},
  connected: true,
  project_configured: true,
  status: { state: 'connected', checked_at: '2026-09-30T12:00:00Z', summary: 'Signed in', facts: [] },
};

const CLEANUP = {
  available: true,
  reason: null,
  applied: false,
  default_branch: 'main',
  digest: 'd1',
  branches: [{ name: 'old', reason: 'merged', pr: null, committed_at: '2026-11-30T12:00:00Z', worktree: null }],
  worktrees: [
    { path: '/w/gone', display_path: '.worktrees/gone', branch: 'gone', reason: 'prunable', pr: null, keeps_branch: false },
    { path: '/w/merged', display_path: '.worktrees/merged', branch: 'merged', reason: 'stale', pr: null, keeps_branch: false },
  ],
  remote: { integration: true, reason: null, branches: [{ name: 'old', deletable: true, pr: 1 }] },
  skipped: [{ kind: 'branch', name: 'main', reason: 'default', detail: null }],
  unmerged_old: 0,
  docker: { checked: true, reason: null },
  idle_days: 14,
  old_days: 30,
  results: [],
  counts: { done: 0, skipped: 0, failed: 0 },
} as unknown as GitCleanup;

const file = (path: string) => ({ path, orig_path: null, change: 'M', additions: 1, deletions: 0, binary: false });

describe('two tabs of one project share no id', () => {
  it('Metrics', async () => {
    const metrics = asProjectMetrics(JSON.parse(readFileSync('../tests/fixtures/project-cost-metrics.json', 'utf8')) as Record<string, unknown>);
    if (typeof metrics === 'string') throw new Error(metrics);
    installBridge(fakeBridge({ projectMetrics: () => Promise.resolve(ok(metrics)) }));
    twice(() => <ProjectMetrics projectId="proj-1" active />);
    await waitFor(() => expect(screen.getAllByLabelText('From (UTC)')).toHaveLength(2));
    expectSoundIds();
  });

  it('Library', () => {
    installBridge(fakeBridge());
    const outputs = {
      count: 1,
      groups: [
        {
          workflow: 'logo-kit',
          kind: 'tool' as const,
          title: 'Logo Kit',
          run_id: 'run-7',
          finished_at: 1_790_000_000,
          items: [{ step: 'logo-kit', key: 'notes', title: 'notes', path: 'brand/notes.md', type: 'file' as const, kind: 'text' as const, exists: true }],
        },
      ],
    };
    twice(() => <ProjectRunOutputs project={project()} state={{ phase: 'ready', outputs, runs: new Map() }} active revision={0} focus={null} />);
    expect(screen.getAllByRole('heading', { level: 2, name: 'Library' })).toHaveLength(2);
    expectSoundIds();
  });

  it('Git, on each of its views', async () => {
    const user = userEvent.setup();
    const root = { path: '/repo/project-1', display_path: '.', main: true, branch: 'main', head: 'a'.repeat(40), detached: false, locked: false, locked_reason: null, prunable: false, prunable_reason: null, devteam_task: false, dirty_count: 2, ahead: 0, behind: 0, upstream: null };
    const branch = { name: 'main', sha: 'a'.repeat(40), subject: 'work', committed_at: '2026-11-30T12:00:00Z', upstream: null, ahead: null, behind: null, gone: false, worktree: null };
    installBridge(
      fakeBridge({
        gitWorktrees: () => Promise.resolve(ok({ available: true as const, reason: null, common_dir: '/repo/project-1/.git', worktree_root: '/repo/project-1/.worktrees', worktrees: [root], truncated: false })),
        gitStatus: () =>
          Promise.resolve(
            ok({ available: true as const, reason: null, worktree: root.path, head: { branch: 'main', sha: root.head, detached: false }, upstream: null, operation: null, staged: [file('src/a.ts')], unstaged: [file('src/b.ts')], untracked: [], conflicted: [], truncated: false }),
          ),
        gitBranches: () => Promise.resolve(ok({ available: true as const, reason: null, current: 'main', detached: false, default_remote_head: null, local: [branch], remote: [], fetched_at: null, truncated: false })),
        gitLog: () => Promise.resolve(ok({ available: true as const, reason: null, ref: null, tip: 'a'.repeat(40), query: null, commits: [], next_skip: null, scanned: 0, has_more: false })),
        gitPrs: () => Promise.resolve(ok({ available: true as const, source: 'gh' as const, reason: null, repository: 'acme/app', host: 'github.com', prs: [], truncated: false })),
      }),
    );
    twice(() => <ProjectGit project={project()} active />);
    for (const view of [/^Files Changed/, /^Branches/]) {
      const tabs = await waitFor(() => {
        const found = screen.getAllByRole('tab', { name: view });
        expect(found).toHaveLength(2);
        return found;
      });
      for (const tab of tabs) await user.click(tab);
      const heading = view.source.includes('Branches') ? /Local/ : /^Staged/;
      await waitFor(() => expect(screen.getAllByRole('heading', { level: 3, name: heading })).toHaveLength(2));
      expectSoundIds();
    }
  });

  it('Git cleanup dialog', () => {
    render(
      <>
        {['a', 'b'].map((tabId) => (
          <TabScope key={tabId} tabId={tabId}>
            <CleanupDialog open cleanup={CLEANUP} projectId="proj-1" onApplied={noop} onClose={noop} />
          </TabScope>
        ))}
      </>,
    );
    expect(document.querySelectorAll('label[for]').length).toBeGreaterThanOrEqual(8);
    expectSoundIds();
  });

  it('Docker, with the logs panel open', async () => {
    const stacks = [STACK, { ...STACK, project: 'wt', worktree: '/repo/project-1/.worktrees/feat' }];
    installBridge(
      fakeBridge({
        dockerStatus: () =>
          Promise.resolve(
            ok({
              status: {
                engine: { available: true, reason: null, product: 'docker-desktop', context: 'desktop-linux', endpoint: null, remote: false, server_version: '27.3', compose_version: '2.29' },
                stacks,
                orphans: [{ ...STACK, project: 'old', orphan: true, worktree: '/gone/old' }],
                warnings: [],
              },
              project: COMPOSE,
            }),
          ),
        dockerLogs: () => new Promise<never>(() => undefined),
        dockerUsage: () => new Promise<never>(() => undefined),
      }),
    );
    twice(() => <ProjectDockerEnvironment project={project()} active onRunningChange={noop} />);
    await clickBoth('Show logs for web');
    await waitFor(() => expect(screen.getAllByRole('combobox')).toHaveLength(4));
    expectSoundIds();
  });

  it('Docker compose mapping dialog', () => {
    installBridge(fakeBridge());
    render(
      <>
        {['a', 'b'].map((tabId) => (
          <TabScope key={tabId} tabId={tabId}>
            <MapComposeDialog open projectId="proj-1" compose={COMPOSE} onSaved={noop} onClose={noop} />
          </TabScope>
        ))}
      </>,
    );
    expect(document.querySelectorAll('label[for]')).toHaveLength(4);
    expectSoundIds();
  });

  it('Plugins, with a card open', async () => {
    installBridge(fakeBridge({ projectPlugins: () => Promise.resolve(ok(pluginList([pluginView({ enabled: true, category: { id: 'code', label: 'Code intelligence' } })]))) }));
    twice(() => <ProjectPlugins project={project()} environment={environment()} onDirtyChange={noop} onRunningChange={noop} />);
    await waitFor(() => expect(screen.getAllByRole('heading', { level: 3, name: 'Code intelligence' })).toHaveLength(2));
    await clickBoth('View details for Indexer');
    await waitFor(() => expect(screen.getAllByText('Propose source paths.')).toHaveLength(2));
    expectSoundIds();
  });

  it('Integrations, with a card open', async () => {
    installBridge(fakeBridge({ integrationList: () => Promise.resolve(ok({ project_id: 'proj-1', integrations: [INTEGRATION] })) }));
    twice(() => <ProjectIntegrations project={project()} environment={environment()} onDirtyChange={noop} onRunningChange={noop} />);
    await clickBoth('Open GitHub settings');
    await waitFor(() => expect(screen.getAllByText('owner/name')).toHaveLength(2));
    expectSoundIds();
  });

  it('Credentials, with the rename dialog open', async () => {
    installBridge(
      fakeBridge({
        credentialsLocalShow: () => Promise.resolve(ok(credentialsView({ data: { svc: { url: 'https://x.test', token: 'plain', $secrets: ['token'] } } }))),
      }),
    );
    twice(() => <ProjectCredentials project={project()} environment={environment()} onDirtyChange={noop} onRunningChange={noop} />);
    await waitFor(() => expect(screen.getAllByRole('button', { name: 'Reorder svc › url' })).toHaveLength(2));
    expectSoundIds();
    await clickBoth('Rename svc › url');
    await waitFor(() => expect(screen.getAllByLabelText('New name')).toHaveLength(2));
    expectSoundIds();
  });
});
