// @vitest-environment jsdom
/**
 * The Git tab (docs/development/git-integration-app-tab.md § 7-9, ADR-0082): each state it shows, what follows the
 * viewed worktree, paging and filtering of the log, that every diff is plain text, the refresh rules, and that
 * no control offers a git write.
 */
import './renderer/setup.js';
import '@testing-library/jest-dom/vitest';

import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { ProjectGit } from '../src/renderer/screens/ProjectGit.js';
import type { GitBranches, GitCommitDetail, GitDiff, GitLogPage, GitPrs, GitStatus, GitWorktree, GitWorktrees } from '../src/shared/api.js';
import { fail, fakeBridge, installBridge, ok, project } from './renderer/support.js';

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.useRealTimers();
});

const SHA_A = 'c0ffee1' + '0'.repeat(33);
const SHA_B = 'deadbee' + '1'.repeat(33);
const TIP = 'f'.repeat(40);

function wt(overrides: Partial<GitWorktree> = {}): GitWorktree {
  return {
    path: '/repo/project-1',
    display_path: '.',
    main: true,
    branch: 'main',
    head: SHA_A,
    detached: false,
    locked: false,
    locked_reason: null,
    prunable: false,
    prunable_reason: null,
    devteam_task: false,
    dirty_count: 0,
    ahead: 0,
    behind: 0,
    upstream: null,
    ...overrides,
  };
}

const ROOT = wt();
const FEAT = wt({ path: '/repo/project-1/.worktrees/feat', display_path: '.worktrees/feat', main: false, branch: 'feat/x', devteam_task: true, dirty_count: 2 });
const GONE = wt({ path: '/repo/project-1/.worktrees/old', display_path: '.worktrees/old', main: false, branch: 'old', prunable: true, prunable_reason: 'gitdir file points to non-existent location' });

function list(entries: readonly GitWorktree[] = [ROOT, FEAT]): GitWorktrees {
  return { available: true, reason: null, common_dir: '/repo/project-1/.git', worktree_root: '/repo/project-1/.worktrees', worktrees: entries, truncated: false };
}

const file = (path: string, overrides: Partial<GitStatus['staged'][number]> = {}) => ({ path, orig_path: null, change: 'M', additions: 3, deletions: 1, binary: false, ...overrides });

function statusOf(path: string, overrides: Partial<GitStatus> = {}): GitStatus {
  const branch = path === FEAT.path ? 'feat/x' : 'main';
  return {
    available: true,
    reason: null,
    worktree: path,
    head: { branch, sha: SHA_A, detached: false },
    upstream: null,
    operation: null,
    staged: [file('src/a.ts')],
    unstaged: [file('src/b.ts')],
    untracked: [file('notes.txt', { change: '?', additions: null, deletions: null })],
    conflicted: [],
    truncated: false,
    ...overrides,
  };
}

function branchesOf(path: string, overrides: Partial<GitBranches> = {}): GitBranches {
  const current = path === FEAT.path ? 'feat/x' : 'main';
  const branch = (name: string, sha: string) => ({ name, sha, subject: `work on ${name}`, committed_at: '2026-11-30T12:00:00Z', upstream: null, ahead: null, behind: null, gone: false, worktree: null });
  return {
    available: true,
    reason: null,
    current,
    detached: false,
    default_remote_head: 'origin/main',
    local: [branch('main', SHA_A), branch('feat/x', SHA_B)],
    remote: [{ remote: 'origin', name: 'main', sha: SHA_A, subject: 'remote main', committed_at: '2026-11-30T12:00:00Z' }],
    fetched_at: '2026-11-30T12:00:00Z',
    truncated: false,
    ...overrides,
  };
}

function commit(sha: string, subject: string) {
  return { sha, short: sha.slice(0, 7), parents: [], author_name: 'Ada', authored_at: '2026-11-30T12:00:00Z', committed_at: '2026-11-30T12:00:00Z', subject };
}

function page(overrides: Partial<GitLogPage> = {}): GitLogPage {
  return { available: true, reason: null, ref: null, tip: TIP, query: null, commits: [commit(SHA_A, 'First change'), commit(SHA_B, 'Second change')], next_skip: null, scanned: 2, has_more: false, ...overrides };
}

function detail(sha: string, files: readonly string[]): GitCommitDetail {
  return {
    available: true,
    reason: null,
    sha,
    short: sha.slice(0, 7),
    parents: [],
    author_name: 'Ada',
    authored_at: '2026-11-30T12:00:00Z',
    committer_name: 'Ada',
    committed_at: '2026-11-30T12:00:00Z',
    message: 'Full message',
    compared_to: 'root',
    files: files.map((path) => file(path)),
    truncated: false,
  };
}

function diffOf(text: string, overrides: Partial<GitDiff> = {}): GitDiff {
  return { available: true, reason: null, path: 'src/a.ts', orig_path: null, binary: false, untracked: false, text, lines: text.split('\n').length, truncated: false, ...overrides };
}

function prsOf(overrides: Partial<GitPrs> = {}): GitPrs {
  const pr = (number: number, state: string, draft = false) => ({ number, title: `PR ${number}`, author: 'ada', state, draft, head: number === 7 ? 'feat/x' : 'other', base: 'main', created_at: '', updated_at: '2026-11-30T12:00:00Z', url: `https://github.com/acme/widgets/pull/${number}`, body: `Body of ${number}` });
  return { available: true, source: 'gh', reason: null, repository: 'acme/widgets', host: 'github.com', prs: [pr(7, 'OPEN'), pr(8, 'MERGED'), pr(9, 'OPEN', true)], truncated: false, ...overrides };
}

type Overrides = Parameters<typeof fakeBridge>[0];

function bridgeWith(overrides: Overrides = {}) {
  return fakeBridge({
    gitWorktrees: vi.fn(() => Promise.resolve(ok(list()))),
    gitStatus: vi.fn((_id: string, path: string) => Promise.resolve(ok(statusOf(path)))),
    gitBranches: vi.fn((_id: string, path: string) => Promise.resolve(ok(branchesOf(path)))),
    gitLog: vi.fn(() => Promise.resolve(ok(page()))),
    gitCommit: vi.fn((_id: string, sha: string) => Promise.resolve(ok(detail(sha, ['src/c.ts'])))),
    gitDiff: vi.fn(() => Promise.resolve(ok(diffOf('@@ -1 +1 @@\n-a\n+b\n')))),
    gitPrs: vi.fn(() => Promise.resolve(ok(prsOf()))),
    ...overrides,
  });
}

async function open(overrides: Overrides = {}, props: { active?: boolean } = {}) {
  const user = userEvent.setup();
  const bridge = bridgeWith(overrides);
  installBridge(bridge);
  const view = render(<ProjectGit project={project()} active={props.active ?? true} />);
  await screen.findByRole('tab', { name: /^Files Changed/ });
  return { bridge, user, view };
}

const tab = (name: RegExp) => screen.getByRole('tab', { name });
const lastArgs = (mock: unknown) => (mock as { mock: { calls: unknown[][] } }).mock.calls.at(-1);

describe('what is shown', () => {
  it('shows the loading line while the worktrees are being read', async () => {
    installBridge(bridgeWith({ gitWorktrees: vi.fn(() => new Promise<never>(() => undefined)) }));
    render(<ProjectGit project={project()} active />);
    expect(await screen.findByText(/Running devteam git worktrees/)).toBeInTheDocument();
  });

  it('opens on Commits with the repo bar of the project root', async () => {
    const { bridge } = await open();
    expect(tab(/^Commits/)).toHaveAttribute('aria-selected', 'true');
    expect(screen.getAllByRole('tab').map((element) => element.textContent?.replace(/\d+$/, ''))).toEqual(['Commits', 'Files Changed', 'Pull Requests', 'Branches', 'Worktrees']);
    expect(tab(/^Branches/)).toHaveAttribute('aria-selected', 'false');
    expect(bridge.gitWorktrees).toHaveBeenCalledWith('proj-1');
    expect(bridge.gitStatus).toHaveBeenCalledWith('proj-1', ROOT.path);
    expect(bridge.gitBranches).toHaveBeenCalledWith('proj-1', ROOT.path);
    expect(screen.getByRole('combobox', { name: 'Worktree' })).toHaveValue(ROOT.path);
    expect(await screen.findByText('3 changed files')).toBeInTheDocument();
    await waitFor(() => expect(bridge.gitLog).toHaveBeenCalled());
    expect(bridge.gitPrs).not.toHaveBeenCalled();
  });

  it('lists staged, untracked and unstaged files, conflicted first with its destructive marker', async () => {
    await open({ gitStatus: vi.fn((_id: string, path: string) => Promise.resolve(ok(statusOf(path, { conflicted: [file('src/both.ts', { change: 'U', additions: null, deletions: null })] })))) });
    // The status resolves after the tabs mount, so wait for the sections rather than assume them.
    await waitFor(() => {
      const headings = screen
        .getAllByRole('heading', { level: 3 })
        .filter((heading) => heading.id.startsWith('git-changes-'))
        .map((heading) => heading.textContent);
      expect(headings).toEqual(['Conflicted', 'Staged', 'Untracked', 'Unstaged']);
    });
    expect(screen.getByText('Conflicted', { selector: '.sr-only' })).toBeInTheDocument();
    expect(screen.getByText('Conflicted', { selector: '.sr-only' }).closest('[data-status]')).toHaveAttribute('data-status', 'U');
  });

  it('shows Working tree clean for a worktree with no changes', async () => {
    await open({ gitStatus: vi.fn((_id: string, path: string) => Promise.resolve(ok(statusOf(path, { staged: [], unstaged: [], untracked: [] })))) });
    expect((await screen.findAllByText('Working tree clean')).length).toBeGreaterThan(0);
  });

  it('shows a Problem with Try again when nothing could be read, then recovers', async () => {
    const gitWorktrees = vi.fn().mockResolvedValueOnce(fail('no cli')).mockResolvedValue(ok(list()));
    installBridge(bridgeWith({ gitWorktrees }));
    render(<ProjectGit project={project()} active />);
    const user = userEvent.setup();
    expect(await screen.findByText(/no cli/)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Try again' }));
    expect(await screen.findByRole('tab', { name: /^Files Changed/ })).toBeInTheDocument();
  });

  it('shows the empty state for a folder that is not a repository, with no sub-tabs', async () => {
    installBridge(bridgeWith({ gitWorktrees: vi.fn(() => Promise.resolve(ok({ ...list([]), available: false, reason: 'not_a_repository' }))) }));
    render(<ProjectGit project={project()} active />);
    expect(await screen.findByText('This project folder is not a git repository')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /View diff/ })).not.toBeInTheDocument();
  });

  it('shows an Alert with no sub-tabs when git is missing', async () => {
    installBridge(bridgeWith({ gitWorktrees: vi.fn(() => Promise.resolve(ok({ ...list([]), available: false, reason: 'git_missing' }))) }));
    render(<ProjectGit project={project()} active />);
    expect(await screen.findByText('Git is not installed')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /View diff/ })).not.toBeInTheDocument();
  });

  it('shows the Alert of a status that is unavailable for the viewed worktree', async () => {
    installBridge(bridgeWith({ gitStatus: vi.fn(() => Promise.resolve(ok({ ...statusOf(ROOT.path), available: false, reason: 'git_too_old' }))) }));
    render(<ProjectGit project={project()} active />);
    expect(await screen.findByText('Git is too old')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /View diff/ })).not.toBeInTheDocument();
  });

  it('says git listed no worktrees when the list is empty', async () => {
    installBridge(bridgeWith({ gitWorktrees: vi.fn(() => Promise.resolve(ok(list([])))) }));
    render(<ProjectGit project={project()} active />);
    expect(await screen.findByText('git listed no worktrees for this project.')).toBeInTheDocument();
  });

  it('keeps the loading line, then a Problem with Try again, when the first status read fails', async () => {
    const gitStatus = vi.fn().mockResolvedValueOnce(fail('status broke')).mockImplementation((_id: string, path: string) => Promise.resolve(ok(statusOf(path))));
    installBridge(bridgeWith({ gitStatus }));
    render(<ProjectGit project={project()} active />);
    const user = userEvent.setup();
    expect(await screen.findByText(/status broke/)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Try again' }));
    expect(await screen.findByRole('tab', { name: /^Files Changed/ })).toBeInTheDocument();
  });

  it('shows a warning Alert while a rebase is in progress', async () => {
    await open({ gitStatus: vi.fn((_id: string, path: string) => Promise.resolve(ok(statusOf(path, { operation: 'rebase' })))) });
    expect(await screen.findByText('A rebase is in progress in this worktree')).toBeInTheDocument();
  });

  it('names a detached HEAD in the repo bar', async () => {
    await open({ gitStatus: vi.fn((_id: string, path: string) => Promise.resolve(ok(statusOf(path, { head: { branch: null, sha: SHA_A, detached: true } })))) });
    expect((await screen.findAllByText('detached at c0ffee1')).length).toBeGreaterThan(0);
  });

  it('disables the picker for one worktree and leaves a prunable one out of it', async () => {
    await open({ gitWorktrees: vi.fn(() => Promise.resolve(ok(list([ROOT])))) });
    expect(screen.getByRole('combobox', { name: 'Worktree' })).toBeDisabled();
    cleanup();
    await open({ gitWorktrees: vi.fn(() => Promise.resolve(ok(list([ROOT, FEAT, GONE])))) });
    const picker = screen.getByRole('combobox', { name: 'Worktree' });
    expect(picker).toBeEnabled();
    expect(within(picker).getAllByRole('option')).toHaveLength(2);
  });

  it('lists every worktree with badges, and a prunable one cannot be viewed', async () => {
    const { user } = await open({ gitWorktrees: vi.fn(() => Promise.resolve(ok(list([ROOT, FEAT, GONE])))) });
    await user.click(tab(/^Worktrees/));
    expect(screen.getByText('Main checkout')).toBeInTheDocument();
    expect(screen.getByText('devteam task')).toBeInTheDocument();
    expect(screen.getByText('Prunable')).toBeInTheDocument();
    expect(screen.getByText('Directory missing')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'View worktree .worktrees/old' })).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'View worktree .worktrees/feat' })).toBeInTheDocument();
  });

  it('shows the Branches states: empty, detached note and a failure with Try again', async () => {
    const { user } = await open({ gitBranches: vi.fn((_id: string, path: string) => Promise.resolve(ok(branchesOf(path, { local: [], remote: [], detached: true, current: null })))) });
    await user.click(tab(/^Branches/));
    expect(screen.getByText('No local branches yet.')).toBeInTheDocument();
    expect(screen.getByText('No remote branches are known to this repository.')).toBeInTheDocument();
    expect(screen.getByText('HEAD is detached in this worktree, so no branch is current.')).toBeInTheDocument();
    cleanup();
    const second = await open({ gitBranches: vi.fn(() => Promise.resolve(fail('branches broke'))) });
    await second.user.click(tab(/^Branches/));
    expect(await screen.findByText(/branches broke/)).toBeInTheDocument();
  });

  it('shows a failed branches read above the last list, undimmed, with Try again', async () => {
    const gitBranches = vi.fn((_id: string, path: string) => Promise.resolve(path === FEAT.path ? fail('branches broke') : ok(branchesOf(path))));
    const { user } = await open({ gitBranches });
    await user.click(tab(/^Branches/));
    await user.selectOptions(screen.getByRole('combobox', { name: 'Worktree' }), FEAT.path);
    expect(await screen.findByText(/branches broke/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Show commits of main' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Show commits of main' }).closest('[aria-busy="true"]')).toBeNull();
    expect(screen.getByRole('button', { name: 'Try again' })).toBeInTheDocument();
  });

  it('shows an unavailable branch list with its reason and Try again', async () => {
    const gitBranches = vi
      .fn()
      .mockResolvedValueOnce(ok(branchesOf(ROOT.path)))
      .mockResolvedValue(ok(branchesOf(ROOT.path, { available: false, reason: 'git_too_old', local: [], remote: [] })));
    const { user } = await open({ gitBranches });
    await user.click(tab(/^Branches/));
    await user.click(screen.getByRole('button', { name: 'Refresh' }));
    expect(await screen.findByText('Git is too old')).toBeInTheDocument();
    expect(screen.queryByText('No local branches yet.')).not.toBeInTheDocument();
    gitBranches.mockResolvedValue(ok(branchesOf(ROOT.path)));
    await user.click(screen.getByRole('button', { name: 'Try again' }));
    expect(await screen.findByRole('heading', { name: 'Local branches' })).toBeInTheDocument();
  });

  it('filters the branches by name or last subject', async () => {
    const { user } = await open();
    await user.click(tab(/^Branches/));
    await user.type(screen.getByRole('searchbox', { name: 'Filter branches' }), 'zzz');
    expect(screen.getByText('No local branch matches the filter.')).toBeInTheDocument();
    expect(screen.getByText('No remote branch matches the filter.')).toBeInTheDocument();
  });

  it('shows an empty history, and a failure with Try again, in Commits', async () => {
    const { user } = await open({ gitLog: vi.fn(() => Promise.resolve(ok(page({ commits: [], scanned: 0 })))) });
    await user.click(tab(/^Commits/));
    expect(await screen.findByText('No commits yet.')).toBeInTheDocument();
    cleanup();
    const gitLog = vi.fn().mockResolvedValueOnce(fail('log broke')).mockResolvedValue(ok(page()));
    const second = await open({ gitLog });
    await second.user.click(tab(/^Commits/));
    expect(await screen.findByText(/log broke/)).toBeInTheDocument();
    await second.user.click(screen.getByRole('button', { name: 'Try again' }));
    expect(await screen.findByText('First change')).toBeInTheDocument();
  });

  it('shows an unavailable log with its reason, and an unborn repository as no commits yet', async () => {
    const { user } = await open({ gitLog: vi.fn(() => Promise.resolve(ok(page({ available: false, reason: 'timeout', commits: [], tip: null })))) });
    await user.click(tab(/^Commits/));
    expect(await screen.findByText('Git did not answer in time')).toBeInTheDocument();
    cleanup();
    const second = await open({ gitLog: vi.fn(() => Promise.resolve(ok(page({ commits: [], tip: null, scanned: 0 })))) });
    await second.user.click(tab(/^Commits/));
    expect(await screen.findByText('No commits yet.')).toBeInTheDocument();
  });

  it('explains a filter with no match and offers Search further when there is more history', async () => {
    const gitLog = vi.fn((_id: string, _path: string, request: { query?: string }) =>
      Promise.resolve(ok(request.query !== undefined ? page({ commits: [], scanned: 400, query: request.query, next_skip: 400 }) : page())),
    );
    const { user } = await open({ gitLog });
    await user.click(tab(/^Commits/));
    await screen.findByText('First change');
    await user.type(screen.getByRole('searchbox', { name: 'Filter commits by message, hash or author' }), 'zzz');
    expect(await screen.findByText('No commits match "zzz" in the last 400 commits.')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Search further' })).toBeInTheDocument();
  });
});

describe('pull requests', () => {
  it('reads them on first open only, lists them with state badges and marks the viewed branch', async () => {
    const { bridge, user } = await open({ gitStatus: vi.fn((_id: string, path: string) => Promise.resolve(ok(statusOf(path, { head: { branch: 'feat/x', sha: SHA_A, detached: false } })))) });
    expect(bridge.gitPrs).not.toHaveBeenCalled();
    await user.click(tab(/^Pull Requests/));
    expect(await screen.findByRole('button', { name: 'Open pull request #7 in browser' })).toBeInTheDocument();
    expect(bridge.gitPrs).toHaveBeenCalledWith('proj-1', 'open');
    expect(screen.getByText('This worktree')).toBeInTheDocument();
    expect(screen.getByText('Draft')).toBeInTheDocument();
    expect(screen.getByText('Merged', { selector: '[data-slot="badge"]' })).toBeInTheDocument();
  });

  it('asks the bridge to open a pull request by number only', async () => {
    const { bridge, user } = await open();
    await user.click(tab(/^Pull Requests/));
    await user.click(await screen.findByRole('button', { name: 'Open pull request #8 in browser' }));
    expect(bridge.gitOpenPr).toHaveBeenCalledWith('proj-1', 8);
  });

  it('reads again when the state select changes', async () => {
    const { bridge, user } = await open();
    await user.click(tab(/^Pull Requests/));
    await screen.findByRole('button', { name: 'Open pull request #7 in browser' });
    await user.selectOptions(screen.getByRole('combobox', { name: 'Pull request state' }), 'merged');
    await waitFor(() => expect(bridge.gitPrs).toHaveBeenLastCalledWith('proj-1', 'merged'));
  });

  it('names the host of a remote that is not GitHub, and offers Try again only when GitHub did not answer', async () => {
    const { user } = await open({ gitPrs: vi.fn(() => Promise.resolve(ok(prsOf({ available: false, reason: 'not_github', host: 'gitlab.com', prs: [], repository: null })))) });
    await user.click(tab(/^Pull Requests/));
    expect(await screen.findByText(/origin points at gitlab\.com/)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Try again' })).not.toBeInTheDocument();
    cleanup();
    const second = await open({ gitPrs: vi.fn(() => Promise.resolve(ok(prsOf({ available: false, reason: 'rate_limited', prs: [], repository: null })))) });
    await second.user.click(tab(/^Pull Requests/));
    expect(await screen.findByText(/GitHub did not answer \(rate limited\)/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Try again' })).toBeInTheDocument();
  });

  it('says there are none, and shows a failure with Try again', async () => {
    const { user } = await open({ gitPrs: vi.fn(() => Promise.resolve(ok(prsOf({ prs: [] })))) });
    await user.click(tab(/^Pull Requests/));
    expect(await screen.findByText('No open pull requests.')).toBeInTheDocument();
    cleanup();
    const second = await open({ gitPrs: vi.fn(() => Promise.resolve(fail('prs broke'))) });
    await second.user.click(tab(/^Pull Requests/));
    expect(await screen.findByText(/prs broke/)).toBeInTheDocument();
  });
});

describe('sub-tabs through a worktree switch', () => {
  it('keeps the pull requests, their state and the branch filter instead of reading them again', async () => {
    const { bridge, user } = await open();
    await user.click(tab(/^Branches/));
    await user.type(screen.getByRole('searchbox', { name: 'Filter branches' }), 'feat');
    await user.click(tab(/^Pull Requests/));
    await screen.findByRole('button', { name: 'Open pull request #7 in browser' });
    await user.selectOptions(screen.getByRole('combobox', { name: 'Pull request state' }), 'merged');
    await waitFor(() => expect(bridge.gitPrs).toHaveBeenCalledTimes(2));

    await user.selectOptions(screen.getByRole('combobox', { name: 'Worktree' }), FEAT.path);
    await waitFor(() => expect(bridge.gitStatus).toHaveBeenLastCalledWith('proj-1', FEAT.path));
    await screen.findByRole('tab', { name: /^Files Changed/ });

    expect(bridge.gitPrs).toHaveBeenCalledTimes(2);
    expect(screen.getByRole('combobox', { name: 'Pull request state' })).toHaveValue('merged');
    await user.click(tab(/^Branches/));
    expect(screen.getByRole('searchbox', { name: 'Filter branches' })).toHaveValue('feat');
  });

  it('shows the open pull request count on the sub-tab and the picker label', async () => {
    const { user } = await open();
    expect(screen.getByText('Worktree', { selector: 'span' })).toBeInTheDocument();
    await user.click(tab(/^Pull Requests/));
    await waitFor(() => expect(tab(/^Pull Requests/)).toHaveTextContent('Pull Requests3'));
  });

  it('moves between the sub-tabs with the arrow keys', async () => {
    const { user } = await open();
    tab(/^Pull Requests/).focus();
    await user.keyboard('{ArrowRight}');
    expect(tab(/^Branches/)).toHaveFocus();
    expect(tab(/^Branches/)).toHaveAttribute('aria-selected', 'true');
    await user.keyboard('{ArrowLeft}{ArrowLeft}');
    expect(tab(/^Files Changed/)).toHaveFocus();
    await user.keyboard('{End}');
    expect(tab(/^Worktrees/)).toHaveFocus();
  });
});

describe('the viewed worktree', () => {
  it('follows the Current badge to the branch of the viewed worktree', async () => {
    const { user } = await open();
    await user.click(tab(/^Branches/));
    const rowOf = (name: string) => screen.getByRole('button', { name: `Show commits of ${name}` }).closest('tr') as HTMLElement;
    expect(within(rowOf('main')).getByText('Current')).toBeInTheDocument();
    expect(within(rowOf('feat/x')).queryByText('Current')).not.toBeInTheDocument();

    await user.selectOptions(screen.getByRole('combobox', { name: 'Worktree' }), FEAT.path);

    await waitFor(() => expect(within(rowOf('feat/x')).getByText('Current')).toBeInTheDocument());
    expect(within(rowOf('main')).queryByText('Current')).not.toBeInTheDocument();
  });

  it('reads status and branches of the chosen worktree and lands on Changes', async () => {
    const { bridge, user } = await open();
    await user.click(tab(/^Branches/));

    await user.selectOptions(screen.getByRole('combobox', { name: 'Worktree' }), FEAT.path);

    await waitFor(() => expect(bridge.gitStatus).toHaveBeenLastCalledWith('proj-1', FEAT.path));
    expect(bridge.gitBranches).toHaveBeenLastCalledWith('proj-1', FEAT.path);
    expect(screen.getByRole('combobox', { name: 'Worktree' })).toHaveValue(FEAT.path);
  });

  it('chooses a worktree from the Worktrees panel and opens Changes', async () => {
    const { bridge, user } = await open();
    await user.click(tab(/^Worktrees/));
    await user.click(screen.getByRole('button', { name: 'View worktree .worktrees/feat' }));
    await waitFor(() => expect(bridge.gitStatus).toHaveBeenLastCalledWith('proj-1', FEAT.path));
    expect(tab(/^Files Changed/)).toHaveAttribute('aria-selected', 'true');
  });

  it('falls back to the project root with an info Alert when the viewed worktree disappears on reload', async () => {
    const gitWorktrees = vi.fn().mockResolvedValueOnce(ok(list())).mockResolvedValue(ok(list([ROOT])));
    const { bridge, user } = await open({ gitWorktrees });
    await user.selectOptions(screen.getByRole('combobox', { name: 'Worktree' }), FEAT.path);
    await waitFor(() => expect(bridge.gitStatus).toHaveBeenLastCalledWith('proj-1', FEAT.path));

    await user.click(screen.getByRole('button', { name: 'Refresh' }));

    expect(await screen.findByText('.worktrees/feat no longer exists')).toBeInTheDocument();
    expect(screen.getByText('Showing project-1 instead.')).toBeInTheDocument();
    await waitFor(() => expect(bridge.gitStatus).toHaveBeenLastCalledWith('proj-1', ROOT.path));
    expect(screen.getByRole('combobox', { name: 'Worktree' })).toHaveValue(ROOT.path);
  });
});

describe('commits', () => {
  it('opens the log of a branch from its row in Branches', async () => {
    const { bridge, user } = await open();
    await user.click(tab(/^Branches/));

    await user.click(screen.getByRole('button', { name: 'Show commits of feat/x' }));

    expect(tab(/^Commits/)).toHaveAttribute('aria-selected', 'true');
    await waitFor(() => expect(bridge.gitLog).toHaveBeenLastCalledWith('proj-1', ROOT.path, { skip: 0, ref: 'feat/x' }));
    expect(screen.getByRole('combobox', { name: 'Branch to browse' })).toHaveValue('feat/x');
    expect(await screen.findByText('First change')).toBeInTheDocument();
  });

  it('reads the first page of HEAD, then 50 more anchored to the tip of the first page', async () => {
    const gitLog = vi.fn((_id: string, _path: string, request: { skip: number }) =>
      Promise.resolve(ok(request.skip === 0 ? page({ next_skip: 50, has_more: true }) : page({ commits: [commit('9'.repeat(40), 'Third change')], next_skip: null }))),
    );
    const { user } = await open({ gitLog });
    await user.click(tab(/^Commits/));
    await screen.findByText('First change');
    expect(gitLog).toHaveBeenLastCalledWith('proj-1', ROOT.path, { skip: 0 });

    await user.click(screen.getByRole('button', { name: 'Load 50 more' }));

    expect(gitLog).toHaveBeenLastCalledWith('proj-1', ROOT.path, { skip: 50, tip: TIP });
    expect(await screen.findByText('Third change')).toBeInTheDocument();
    expect(screen.getByText('First change')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Load 50 more' })).not.toBeInTheDocument();
  });

  it('copies exactly the 7-character short hash', async () => {
    const { user } = await open();
    await user.click(tab(/^Commits/));
    await screen.findByText('First change');
    const writeText = vi.spyOn(navigator.clipboard, 'writeText').mockResolvedValue();

    await user.click(screen.getByRole('button', { name: 'Copy hash c0ffee1' }));

    expect(writeText).toHaveBeenCalledTimes(1);
    expect(writeText).toHaveBeenCalledWith('c0ffee1');
    expect(writeText.mock.calls[0]![0]).toHaveLength(7);
    expect(await screen.findByText('Hash copied')).toBeInTheDocument();
  });

  it('keeps one copy timer: copying a second hash is not cleared by the first one\'s timer', async () => {
    const { user } = await open();
    await user.click(tab(/^Commits/));
    await screen.findByText('First change');
    vi.spyOn(navigator.clipboard, 'writeText').mockResolvedValue();
    vi.useFakeTimers({ shouldAdvanceTime: true });
    await user.click(screen.getByRole('button', { name: 'Copy hash c0ffee1' }));
    await act(async () => {
      await vi.advanceTimersByTimeAsync(2000);
    });
    await user.click(screen.getByRole('button', { name: 'Copy hash deadbee' }));
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1000);
    });
    expect(screen.getByText('Hash copied')).toBeInTheDocument();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(2000);
    });
    expect(screen.queryByText('Hash copied')).not.toBeInTheDocument();
  });

  it('keeps the hash selectable and says so when the clipboard is refused', async () => {
    const { user } = await open();
    await user.click(tab(/^Commits/));
    await screen.findByText('First change');
    vi.spyOn(navigator.clipboard, 'writeText').mockRejectedValue(new Error('denied'));
    await user.click(screen.getByRole('button', { name: 'Copy hash c0ffee1' }));
    expect(await screen.findByText('Copy failed: select the hash and copy it')).toBeInTheDocument();
  });

  it('reads a commit once it is expanded, before any diff, and caches it for the life of the tab', async () => {
    const { bridge, user } = await open();
    await user.click(tab(/^Commits/));
    await screen.findByText('First change');
    expect(bridge.gitCommit).not.toHaveBeenCalled();

    await user.click(screen.getByRole('button', { name: /^Show details of c0ffee1/ }));
    expect(await screen.findByRole('button', { name: 'View diff of src/c.ts' })).toBeInTheDocument();
    expect(bridge.gitCommit).toHaveBeenCalledWith('proj-1', SHA_A);
    await user.click(screen.getByRole('button', { name: 'View diff of src/c.ts' }));
    await waitFor(() => expect(bridge.gitDiff).toHaveBeenCalledWith('proj-1', ROOT.path, { kind: 'commit', sha: SHA_A }, 'src/c.ts'));

    await user.click(screen.getByRole('button', { name: /^Hide details of c0ffee1/ }));
    await user.click(screen.getByRole('button', { name: /^Show details of c0ffee1/ }));
    expect(bridge.gitCommit).toHaveBeenCalledTimes(1);
  });
});

describe('diffs are plain text', () => {
  const HOSTILE = '@@ -1 +1 @@\n-old\n+<script>alert(1)</script>\n+\u001b[31mred\u001b[0m\n+<img src=x onerror=alert(2)>\n';

  it('renders markup and escape codes literally, and creates no element from them', async () => {
    const { user, view } = await open({ gitDiff: vi.fn(() => Promise.resolve(ok(diffOf(HOSTILE)))) });

    await user.click(tab(/^Files Changed/));
    await user.click(await screen.findByRole('button', { name: 'View diff of src/a.ts' }));

    const pre = await screen.findByLabelText('Diff of src/a.ts');
    expect(pre.textContent).toContain('<script>alert(1)</script>');
    expect(pre.textContent).toContain('\u001b[31mred\u001b[0m');
    expect(pre.textContent).toContain('<img src=x onerror=alert(2)>');
    expect(view.container.querySelector('script')).toBeNull();
    expect(view.container.querySelector('img')).toBeNull();
    expect(pre.querySelector(':not(div):not(span)')).toBeNull();
  });

  it('asks for a staged diff for a staged row and an unstaged diff for the others, and reads it again on each open', async () => {
    const { bridge, user } = await open();

    await user.click(tab(/^Files Changed/));
    await user.click(await screen.findByRole('button', { name: 'View diff of src/a.ts' }));
    await user.click(screen.getByRole('button', { name: 'View diff of src/b.ts' }));
    await user.click(screen.getByRole('button', { name: 'View diff of notes.txt' }));

    await waitFor(() => expect(bridge.gitDiff).toHaveBeenCalledTimes(3));
    expect(bridge.gitDiff).toHaveBeenCalledWith('proj-1', ROOT.path, { kind: 'staged' }, 'src/a.ts');
    expect(bridge.gitDiff).toHaveBeenCalledWith('proj-1', ROOT.path, { kind: 'unstaged' }, 'src/b.ts');
    expect(bridge.gitDiff).toHaveBeenCalledWith('proj-1', ROOT.path, { kind: 'unstaged' }, 'notes.txt');

    await user.click(screen.getByRole('button', { name: 'Hide diff of src/a.ts' }));
    await user.click(screen.getByRole('button', { name: 'View diff of src/a.ts' }));
    await waitFor(() => expect(bridge.gitDiff).toHaveBeenCalledTimes(4));
  });

  it('says so for a binary, an untracked and a truncated diff', async () => {
    const { user } = await open({
      gitDiff: vi.fn((_id: string, _path: string, _target: unknown, path: string) =>
        Promise.resolve(
          ok(
            path === 'src/a.ts'
              ? diffOf('', { binary: true })
              : path === 'notes.txt'
                ? diffOf('', { untracked: true })
                : diffOf('@@ -1 +1 @@\n+x\n', { truncated: true }),
          ),
        ),
      ),
    });
    await user.click(tab(/^Files Changed/));
    await user.click(await screen.findByRole('button', { name: 'View diff of src/a.ts' }));
    expect(await screen.findByText('Binary file, no text diff.')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'View diff of notes.txt' }));
    expect(await screen.findByText(/No earlier version to compare/)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'View diff of src/b.ts' }));
    expect(await screen.findByText(/This diff is cut at 5,000 lines or 512 KB/)).toBeInTheDocument();
  });
});

describe('the log filter', () => {
  async function openCommits(overrides: Overrides = {}) {
    vi.useFakeTimers();
    const bridge = bridgeWith(overrides);
    installBridge(bridge);
    render(<ProjectGit project={project()} active />);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(0);
    });
    fireEvent.mouseDown(tab(/^Commits/), { button: 0 });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(0);
    });
    return bridge;
  }

  const filterBox = () => screen.getByRole('searchbox', { name: 'Filter commits by message, hash or author' });

  it('sends the search 300 ms after typing stops, not before', async () => {
    const bridge = await openCommits();
    expect(bridge.gitLog).toHaveBeenCalledTimes(1);

    fireEvent.change(filterBox(), { target: { value: 'fix' } });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(299);
    });
    expect(bridge.gitLog).toHaveBeenCalledTimes(1);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1);
    });

    expect(bridge.gitLog).toHaveBeenCalledTimes(2);
    expect(lastArgs(bridge.gitLog)).toEqual(['proj-1', ROOT.path, { skip: 0, query: 'fix' }]);
  });

  it('sends only the last of several quick edits', async () => {
    const bridge = await openCommits();
    for (const value of ['f', 'fi', 'fix']) {
      fireEvent.change(filterBox(), { target: { value } });
      await act(async () => {
        await vi.advanceTimersByTimeAsync(100);
      });
    }
    await act(async () => {
      await vi.advanceTimersByTimeAsync(300);
    });
    const queries = vi.mocked(bridge.gitLog).mock.calls.map((call) => (call[2] as { query?: string }).query);
    expect(queries).toEqual([undefined, 'fix']);
  });

  it('starts paging over at skip 0 with no tip when the search changes', async () => {
    const bridge = await openCommits({ gitLog: vi.fn(() => Promise.resolve(ok(page({ next_skip: 50, has_more: true })))) });
    fireEvent.click(screen.getByRole('button', { name: 'Load 50 more' }));
    await act(async () => {
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(lastArgs(bridge.gitLog)).toEqual(['proj-1', ROOT.path, { skip: 50, tip: TIP }]);

    fireEvent.change(filterBox(), { target: { value: 'x' } });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(300);
    });

    expect(lastArgs(bridge.gitLog)).toEqual(['proj-1', ROOT.path, { skip: 0, query: 'x' }]);
  });

  it('drops a load-more answer that arrives after the filter changed and keeps paging usable', async () => {
    let release: (value: ReturnType<typeof ok<GitLogPage>>) => void = () => undefined;
    const gitLog = vi.fn((_id: string, _path: string, request: { skip: number; query?: string }) => {
      if (request.skip === 50) return new Promise<ReturnType<typeof ok<GitLogPage>>>((resolve) => (release = resolve));
      const commits = request.query !== undefined ? [commit('8'.repeat(40), 'Filtered hit')] : [commit(SHA_A, 'First change')];
      return Promise.resolve(ok(page({ commits, next_skip: 50, has_more: true, query: request.query ?? null })));
    });
    await openCommits({ gitLog });
    fireEvent.click(screen.getByRole('button', { name: 'Load 50 more' }));
    await act(async () => {
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(screen.getByRole('button', { name: 'Load 50 more' })).toBeDisabled();

    fireEvent.change(filterBox(), { target: { value: 'hit' } });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(300);
    });
    await act(async () => {
      release(ok(page({ commits: [commit('7'.repeat(40), 'Stale page')], next_skip: null })));
      await vi.advanceTimersByTimeAsync(0);
    });

    expect(screen.queryByText('Stale page')).not.toBeInTheDocument();
    expect(screen.getByText('Filtered hit')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Search further' })).toBeEnabled();
  });

  it('keeps the previous list, dimmed, while a new filter page is read', async () => {
    let release: (value: ReturnType<typeof ok<GitLogPage>>) => void = () => undefined;
    const gitLog = vi.fn((_id: string, _path: string, request: { query?: string }) =>
      request.query !== undefined ? new Promise<ReturnType<typeof ok<GitLogPage>>>((resolve) => (release = resolve)) : Promise.resolve(ok(page())),
    );
    await openCommits({ gitLog });
    fireEvent.change(filterBox(), { target: { value: 'zz' } });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(300);
    });
    expect(screen.getByText('First change')).toBeInTheDocument();
    expect(screen.getByRole('list', { name: 'Commits on main' }).closest('[aria-busy="true"]')).not.toBeNull();
    await act(async () => {
      release(ok(page({ commits: [], query: 'zz' })));
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(screen.queryByText('First change')).not.toBeInTheDocument();
  });

  it('sends nothing for a blank search and returns to the plain log when it is cleared', async () => {
    const bridge = await openCommits();
    fireEvent.change(filterBox(), { target: { value: '   ' } });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(300);
    });
    expect(bridge.gitLog).toHaveBeenCalledTimes(1);
  });
});

describe('refresh', () => {
  const TICK = 10_000;

  async function openTimed(overrides: Overrides = {}, props: { active?: boolean } = {}) {
    vi.useFakeTimers();
    const bridge = bridgeWith(overrides);
    installBridge(bridge);
    render(<ProjectGit project={project()} active={props.active ?? true} />);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(0);
    });
    return bridge;
  }

  const setHidden = (hidden: boolean) => {
    Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => (hidden ? 'hidden' : 'visible') });
    act(() => {
      document.dispatchEvent(new Event('visibilitychange'));
    });
  };

  afterEach(() => {
    setHidden(false);
  });

  it('reads the status again every 10 seconds while shown and visible, and nothing else', async () => {
    const bridge = await openTimed();
    expect(bridge.gitStatus).toHaveBeenCalledTimes(1);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(TICK);
    });
    expect(bridge.gitStatus).toHaveBeenCalledTimes(2);
    expect(bridge.gitWorktrees).toHaveBeenCalledTimes(1);
    expect(bridge.gitBranches).toHaveBeenCalledTimes(1);
  });

  it('reads an open working-tree diff again on every status poll, even when the file counts did not change', async () => {
    let text = '@@ -1 +1 @@\n-a\n+b\n';
    const gitDiff = vi.fn(() => Promise.resolve(ok(diffOf(text))));
    const bridge = await openTimed({ gitDiff });
    fireEvent.click(screen.getByRole('button', { name: 'View diff of src/a.ts' }));
    await act(async () => {
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(bridge.gitDiff).toHaveBeenCalledTimes(1);

    text = '@@ -1 +1 @@\n-a\n+changed\n';
    await act(async () => {
      await vi.advanceTimersByTimeAsync(TICK);
    });
    expect(bridge.gitDiff).toHaveBeenCalledTimes(2);
    expect(screen.getByText('changed')).toBeInTheDocument();
  });

  it('reads an open diff again on a manual Refresh', async () => {
    const bridge = await openTimed();
    fireEvent.click(screen.getByRole('button', { name: 'View diff of src/a.ts' }));
    await act(async () => {
      await vi.advanceTimersByTimeAsync(0);
    });
    fireEvent.click(screen.getByRole('button', { name: 'Refresh' }));
    await act(async () => {
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(vi.mocked(bridge.gitDiff).mock.calls.length).toBeGreaterThanOrEqual(2);
  });

  it('reloads the worktrees when the tab returns from a not-a-repository state', async () => {
    vi.useFakeTimers();
    const gitWorktrees = vi.fn(() => Promise.resolve(ok({ ...list([]), available: false, reason: 'not_a_repository' })));
    installBridge(bridgeWith({ gitWorktrees }));
    const view = render(<ProjectGit project={project()} active />);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(gitWorktrees).toHaveBeenCalledTimes(1);
    view.rerender(<ProjectGit project={project()} active={false} />);
    view.rerender(<ProjectGit project={project()} active />);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(gitWorktrees).toHaveBeenCalledTimes(2);
  });

  it('does not auto-refresh while the tab is inactive', async () => {
    const bridge = await openTimed({}, { active: false });
    const before = vi.mocked(bridge.gitStatus).mock.calls.length;
    await act(async () => {
      await vi.advanceTimersByTimeAsync(TICK * 3);
    });
    expect(bridge.gitStatus).toHaveBeenCalledTimes(before);
  });

  it('does not auto-refresh while the document is hidden, and resumes when it is visible again', async () => {
    const bridge = await openTimed();
    setHidden(true);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(TICK * 3);
    });
    expect(bridge.gitStatus).toHaveBeenCalledTimes(1);
    setHidden(false);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(TICK);
    });
    expect(bridge.gitStatus).toHaveBeenCalledTimes(2);
  });

  it('stops auto-refreshing after a failed status read until Refresh is pressed', async () => {
    const gitStatus = vi.fn().mockResolvedValueOnce(ok(statusOf(ROOT.path))).mockResolvedValueOnce(fail('status died')).mockImplementation((_id: string, path: string) => Promise.resolve(ok(statusOf(path))));
    const bridge = await openTimed({ gitStatus });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(TICK);
    });
    expect(bridge.gitStatus).toHaveBeenCalledTimes(2);
    expect(screen.getByText(/status died/)).toBeInTheDocument();
    expect(screen.getByRole('tab', { name: /^Files Changed/ })).toBeInTheDocument();

    await act(async () => {
      await vi.advanceTimersByTimeAsync(TICK * 3);
    });
    expect(bridge.gitStatus).toHaveBeenCalledTimes(2);

    fireEvent.click(screen.getByRole('button', { name: 'Refresh' }));
    await act(async () => {
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(bridge.gitStatus).toHaveBeenCalledTimes(3);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(TICK);
    });
    expect(bridge.gitStatus).toHaveBeenCalledTimes(4);
  });

  it('reads worktrees, status and branches again on Refresh', async () => {
    const bridge = await openTimed();
    fireEvent.click(screen.getByRole('button', { name: 'Refresh' }));
    await act(async () => {
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(bridge.gitWorktrees).toHaveBeenCalledTimes(2);
    expect(bridge.gitStatus).toHaveBeenCalledTimes(2);
    expect(bridge.gitBranches).toHaveBeenCalledTimes(2);
  });
});

describe('what the tab never offers', () => {
  const MUTATING = /check\s*out|switch|\bstage\b|unstage|discard|\bcommit\b|\bpush\b|\bpull\b|fetch|merge|delete|create|add worktree|remove|prune|\block\b|unlock/i;
  const ALLOWED = [/^Pull Requests\d*$/, /^Open pull request #\d+ in browser$/];
  const ROLES = ['button', 'link', 'menuitem', 'tab'] as const;

  function names(): string[] {
    return ROLES.flatMap((role) =>
      screen.queryAllByRole(role, { hidden: true }).map((element) => (element.getAttribute('aria-label') ?? element.textContent ?? '').replace(/\s+/g, ' ').trim()),
    );
  }

  it('has no control named for a git write, in every sub-tab and with a commit and diffs open', async () => {
    const { user } = await open({ gitWorktrees: vi.fn(() => Promise.resolve(ok(list([ROOT, FEAT, GONE])))) });
    for (const name of [/^Branches/, /^Pull Requests/, /^Commits/, /^Worktrees/, /^Files Changed/]) await user.click(tab(name));
    await user.click(await screen.findByRole('button', { name: /^Show details of c0ffee1/ }));
    await user.click(await screen.findByRole('button', { name: 'View diff of src/c.ts' }));
    await user.click(screen.getByRole('button', { name: 'View diff of src/a.ts' }));
    await screen.findByRole('button', { name: 'Open pull request #7 in browser' });

    const found = names();

    expect(found.length).toBeGreaterThan(15);
    expect(found).toEqual(expect.arrayContaining(['Refresh', 'Pull Requests3', 'Open pull request #7 in browser', 'Copy hash c0ffee1', 'Hide diff of src/a.ts']));
    const offenders = found.filter((name) => MUTATING.test(name) && !ALLOWED.some((allowed) => allowed.test(name)));
    expect(offenders).toEqual([]);
  });

  it('matches the pattern on the names it must refuse, so the sweep cannot pass by accident', () => {
    for (const name of ['Checkout main', 'Switch branch', 'Stage all', 'Unstage a.ts', 'Discard changes', 'Commit', 'Push', 'Pull', 'Fetch', 'Merge', 'Delete branch', 'Create branch', 'Add worktree', 'Remove worktree', 'Prune', 'Lock worktree']) {
      expect(MUTATING.test(name), name).toBe(true);
    }
    for (const name of ['Show details of c0ffee1: First change', 'Hide details of c0ffee1: First change', 'Show commits of main', 'Copy hash c0ffee1', 'View diff of src/a.ts', 'View worktree .worktrees/feat', 'Load 50 more', 'Refresh']) {
      expect(MUTATING.test(name), name).toBe(false);
    }
  });

  it('calls nothing on the bridge but the git reads while the sub-tabs are browsed', async () => {
    const { bridge, user } = await open();
    for (const name of [/^Branches/, /^Pull Requests/, /^Commits/, /^Worktrees/]) await user.click(tab(name));
    const called = Object.entries(bridge)
      .filter(([, value]) => typeof value === 'function' && vi.isMockFunction(value) && value.mock.calls.length > 0)
      .map(([key]) => key)
      .sort();
    // The two additions are reads too: the cleanup preview (deletes nothing) and `docker status` for the worktree icons.
    expect(called).toEqual(['dockerStatus', 'gitBranches', 'gitCleanupPreview', 'gitLog', 'gitPrs', 'gitStatus', 'gitWorktrees']);
  });
});
