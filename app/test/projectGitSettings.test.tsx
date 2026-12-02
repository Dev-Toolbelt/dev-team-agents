// @vitest-environment jsdom
/**
 * The Git tab after the Project settings round (ADR-0084): the sub-tab order and styling, rows that toggle as a
 * whole, pull request search and details, the cleanup banner and dialog, and the worktree Docker icon. The read-only
 * rules of the tab itself stay in `projectGit.test.tsx`.
 */
import './renderer/setup.js';
import '@testing-library/jest-dom/vitest';

import { cleanup, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { ProjectGit } from '../src/renderer/screens/ProjectGit.js';
import { ProjectSettings } from '../src/renderer/screens/ProjectSettings.js';
import type { GitBranches, GitCleanup, GitCommitDetail, GitLogPage, GitPrs, GitStatus, GitWorktree, GitWorktrees } from '../src/shared/api.js';
import { environment, fail, fakeBridge, installBridge, ok, project } from './renderer/support.js';

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const SHA_A = 'c0ffee1' + '0'.repeat(33);
const SHA_B = 'deadbee' + '1'.repeat(33);
const DIGEST = 'a'.repeat(64);

function wt(overrides: Partial<GitWorktree> = {}): GitWorktree {
  return { path: '/repo/project-1', display_path: '.', main: true, branch: 'main', head: SHA_A, detached: false, locked: false, locked_reason: null, prunable: false, prunable_reason: null, devteam_task: false, dirty_count: 0, ahead: 0, behind: 0, upstream: null, ...overrides };
}
const ROOT = wt();
const FEAT = wt({ path: '/repo/project-1/.worktrees/feat', display_path: '.worktrees/feat', main: false, branch: 'feat/x', devteam_task: true });
const OTHER = wt({ path: '/repo/project-1/.worktrees/plain', display_path: '.worktrees/plain', main: false, branch: 'plain' });
const list = (entries: readonly GitWorktree[] = [ROOT, FEAT, OTHER]): GitWorktrees => ({ available: true, reason: null, common_dir: '/repo/project-1/.git', worktree_root: '/repo/project-1/.worktrees', worktrees: entries, truncated: false });

const file = (path: string) => ({ path, orig_path: null, change: 'M', additions: 3, deletions: 1, binary: false });
const statusOf = (path: string): GitStatus => ({
  available: true, reason: null, worktree: path, head: { branch: 'main', sha: SHA_A, detached: false }, upstream: null, operation: null,
  staged: [file('src/a.ts')], unstaged: [file('src/b.ts')], untracked: [], conflicted: [], truncated: false,
});
const branchesOf = (): GitBranches => ({
  available: true, reason: null, current: 'main', detached: false, default_remote_head: 'origin/main',
  local: [{ name: 'main', sha: SHA_A, subject: 's', committed_at: '2026-11-30T12:00:00Z', upstream: null, ahead: null, behind: null, gone: false, worktree: null }],
  remote: [], fetched_at: null, truncated: false,
});
const commit = (sha: string, subject: string) => ({ sha, short: sha.slice(0, 7), parents: [], author_name: 'Ada', authored_at: '2026-11-30T12:00:00Z', committed_at: '2026-11-30T12:00:00Z', subject });
const page = (): GitLogPage => ({ available: true, reason: null, ref: null, tip: 'f'.repeat(40), query: null, commits: [commit(SHA_A, 'First change'), commit(SHA_B, 'Second change')], next_skip: null, scanned: 2, has_more: false });
const detail = (sha: string): GitCommitDetail => ({ available: true, reason: null, sha, short: sha.slice(0, 7), parents: [], author_name: 'Ada', authored_at: '', committer_name: 'Ada', committed_at: '', message: 'm', compared_to: 'root', files: [file('src/c.ts')], truncated: false });

const PR_BODY = 'Fixes the **parser**.\n\n<script>alert(1)</script>\n\n[click me](https://evil.example/x)\n\n![tracker](https://evil.example/t.png)\n\n<img src="https://evil.example/p.png">';
function prsOf(): GitPrs {
  const pr = (number: number, title: string, body: string, head: string) => ({ number, title, author: 'ada', state: 'OPEN', draft: false, head, base: 'main', created_at: '2026-11-01T00:00:00Z', updated_at: '2026-11-30T12:00:00Z', url: `https://github.com/acme/widgets/pull/${number}`, body });
  return { available: true, source: 'gh', reason: null, repository: 'acme/widgets', host: 'github.com', truncated: false, prs: [pr(7, 'Speed up the Parser', PR_BODY, 'feat/x'), pr(8, 'Rename helpers', 'Touches the Lexer only', 'chore/rename'), pr(9, 'Docs', '', 'docs/up')] };
}

function cleanupBody(overrides: Partial<GitCleanup> = {}): GitCleanup {
  return {
    available: true, reason: null, applied: false, default_branch: 'main', digest: DIGEST,
    branches: [
      { name: 'feat/done', sha: 'c'.repeat(40), committed_at: '2026-10-01T00:00:00Z', reason: 'merged', pr: null },
      { name: 'feat/pr', sha: 'd'.repeat(40), committed_at: '2026-10-02T00:00:00Z', reason: 'pr_merged', pr: 12 },
    ],
    worktrees: [
      { path: '/repo/project-1/.worktrees/stale', display_path: '.worktrees/stale', branch: 'feat/done', reason: 'stale', pr: null },
      { path: '/repo/project-1/.worktrees/gone-a', display_path: '.worktrees/gone-a', branch: null, reason: 'prunable', pr: null },
      { path: '/repo/project-1/.worktrees/gone-b', display_path: '.worktrees/gone-b', branch: null, reason: 'prunable', pr: null },
    ],
    remote: { integration: true, reason: null, repository: 'acme/widgets', branches: [{ name: 'feat/done', sha: 'c'.repeat(40), pr: 3, deletable: true, reason: null }, { name: 'feat/locked', sha: 'e'.repeat(40), pr: null, deletable: false, reason: 'protected' }] },
    skipped: [{ kind: 'branch', name: 'feat/wip', reason: 'unmerged', detail: 'has commits that are not merged', detail_paths: [], detail_note: null }, { kind: 'worktree', name: '.worktrees/busy', reason: 'dirty', detail: null, detail_paths: [], detail_note: null }],
    unmerged_old: 2, docker: { checked: true, reason: null }, idle_days: 7, old_days: 90, results: [], counts: { done: 0, skipped: 0, failed: 0 },
    ...overrides,
  } as unknown as GitCleanup; // the CLI's wire body: older fields are absent on purpose
}

function bridgeWith(overrides: Parameters<typeof fakeBridge>[0] = {}) {
  return fakeBridge({
    gitWorktrees: vi.fn(() => Promise.resolve(ok(list()))),
    gitStatus: vi.fn((_id: string, path: string) => Promise.resolve(ok(statusOf(path)))),
    gitBranches: vi.fn(() => Promise.resolve(ok(branchesOf()))),
    gitLog: vi.fn(() => Promise.resolve(ok(page()))),
    gitCommit: vi.fn((_id: string, sha: string) => Promise.resolve(ok(detail(sha)))),
    gitDiff: vi.fn(() => Promise.resolve(ok({ available: true, reason: null, path: 'src/a.ts', orig_path: null, binary: false, untracked: false, text: '@@ -1 +1 @@\n-a\n+b\n', lines: 3, truncated: false }))),
    gitPrs: vi.fn(() => Promise.resolve(ok(prsOf()))),
    ...overrides,
  });
}

async function open(overrides: Parameters<typeof fakeBridge>[0] = {}, props: { onOpenDocker?: (path: string) => void } = {}) {
  const user = userEvent.setup();
  const bridge = bridgeWith(overrides);
  installBridge(bridge);
  render(<ProjectGit project={project()} active {...props} />);
  await screen.findByRole('tab', { name: /^Files Changed/ });
  return { bridge, user };
}
const tab = (name: RegExp) => screen.getByRole('tab', { name });
/** Panels of visited sub-tabs stay mounted and are hidden by a Tailwind class jsdom does not apply, so a query is scoped to the active one. */
const panel = () => within(document.querySelector<HTMLElement>('[role="tabpanel"][data-state="active"]')!);

describe('Git basics', () => {
  it('labels the picker Worktree, with no longer wording left', async () => {
    await open();
    expect(screen.getByRole('combobox', { name: 'Worktree' })).toBeInTheDocument();
    expect(screen.queryByText('Worktree to view')).not.toBeInTheDocument();
  });

  it('orders the sub-tabs Commits, Pull Requests, Files Changed, Branches, Worktrees and opens on Commits', async () => {
    await open();
    expect(screen.getAllByRole('tab').map((element) => element.textContent?.replace(/\d+$/, ''))).toEqual(['Commits', 'Pull Requests', 'Files Changed', 'Branches', 'Worktrees']);
    expect(tab(/^Commits/)).toHaveAttribute('aria-selected', 'true');
  });

  it('styles the active tab with --tab-active and the others without it', async () => {
    const { user } = await open();
    const active = tab(/^Commits/);
    expect(active).toHaveAttribute('data-state', 'active');
    expect(active).toHaveClass('data-[state=active]:text-tab-active!');
    expect(tab(/^Branches/)).toHaveAttribute('data-state', 'inactive');
    await user.click(tab(/^Branches/));
    expect(tab(/^Branches/)).toHaveAttribute('data-state', 'active');
    expect(tab(/^Commits/)).toHaveAttribute('data-state', 'inactive');
  });

  it('no longer prints the hint above the worktree list', async () => {
    const { user } = await open();
    await user.click(tab(/^Worktrees/));
    await screen.findAllByRole('button', { name: /^View worktree/ });
    expect(screen.queryByText(/Pick a worktree to see its branch/)).not.toBeInTheDocument();
  });
});

describe('rows toggle as a whole', () => {
  it('toggles a Files Changed row from anywhere in it and from Enter and Space, with aria-expanded', async () => {
    const { user } = await open();
    await user.click(tab(/^Files Changed/));
    const row = await screen.findByRole('button', { name: 'View diff of src/a.ts' });
    expect(row).toHaveAttribute('aria-expanded', 'false');

    await user.click(within(row).getByText('a.ts'));
    expect(screen.getByRole('button', { name: 'Hide diff of src/a.ts' })).toHaveAttribute('aria-expanded', 'true');

    screen.getByRole('button', { name: 'Hide diff of src/a.ts' }).focus();
    await user.keyboard('{Enter}');
    expect(screen.getByRole('button', { name: 'View diff of src/a.ts' })).toHaveAttribute('aria-expanded', 'false');
    await user.keyboard(' ');
    expect(screen.getByRole('button', { name: 'Hide diff of src/a.ts' })).toHaveAttribute('aria-expanded', 'true');
  });

  it('shows no visible "View diff" button text on any file row, only the accessible name', async () => {
    const { user } = await open();
    await user.click(tab(/^Files Changed/));
    const row = await screen.findByRole('button', { name: 'View diff of src/a.ts' });
    expect(row).not.toHaveTextContent(/view diff/i);
    expect(screen.queryByText(/view diff/i)).not.toBeInTheDocument();
  });

  it('toggles a Commits row by click and by Enter and Space, with an overlay that covers the whole row', async () => {
    const { bridge, user } = await open();
    await screen.findByText('First change');
    const toggle = screen.getByRole('button', { name: /^Show details of c0ffee1/ });
    expect(toggle).toHaveAttribute('aria-expanded', 'false');
    expect(toggle).toHaveClass('after:absolute', 'after:inset-0');
    expect(toggle.parentElement).toHaveClass('relative');

    await user.click(toggle);
    expect(screen.getByRole('button', { name: /^Hide details of c0ffee1/ })).toHaveAttribute('aria-expanded', 'true');
    await screen.findByRole('button', { name: 'View diff of src/c.ts' });
    expect(bridge.gitCommit).toHaveBeenCalledWith('proj-1', SHA_A);

    screen.getByRole('button', { name: /^Hide details of c0ffee1/ }).focus();
    await user.keyboard('{Enter}');
    expect(screen.getByRole('button', { name: /^Show details of c0ffee1/ })).toHaveAttribute('aria-expanded', 'false');
    await user.keyboard(' ');
    expect(screen.getByRole('button', { name: /^Hide details of c0ffee1/ })).toHaveAttribute('aria-expanded', 'true');
  });

  it('copies the hash without toggling the row', async () => {
    const { user } = await open();
    await screen.findByText('First change');
    const writeText = vi.spyOn(navigator.clipboard, 'writeText').mockResolvedValue();
    await user.click(screen.getByRole('button', { name: 'Copy hash c0ffee1' }));
    expect(writeText).toHaveBeenCalledWith('c0ffee1');
    expect(screen.getByRole('button', { name: /^Show details of c0ffee1/ })).toHaveAttribute('aria-expanded', 'false');
  });
});

describe('pull requests', () => {
  async function openPrs(overrides: Parameters<typeof fakeBridge>[0] = {}) {
    const made = await open(overrides);
    await made.user.click(tab(/^Pull Requests/));
    await screen.findByRole('button', { name: 'Open pull request #7 in browser' });
    return made;
  }
  const rowOf = (number: number) => screen.getByRole('row', { name: new RegExp(`^Pull request #${number}:`) });

  it('searches title and description, case-insensitively', async () => {
    const { user } = await openPrs();
    const search = screen.getByPlaceholderText('Search title and description');
    await user.type(search, 'PARSER');
    expect(rowOf(7)).toBeInTheDocument();
    expect(screen.queryByRole('row', { name: /^Pull request #8:/ })).not.toBeInTheDocument();
    await user.clear(search);
    await user.type(search, 'lexer');
    expect(rowOf(8)).toBeInTheDocument();
    expect(screen.queryByRole('row', { name: /^Pull request #7:/ })).not.toBeInTheDocument();
    await user.clear(search);
    await user.type(search, 'nothing like this');
    expect(screen.getByText('No pull request matches the search.')).toBeInTheDocument();
  });

  it('shows the head and the base as badges in the list', async () => {
    await openPrs();
    const row = rowOf(7);
    expect(within(row).getByText('feat/x')).toHaveAttribute('data-slot', 'badge');
    expect(within(row).getByText('main')).toHaveAttribute('data-slot', 'badge');
  });

  it('opens the details on a row click and on Enter, and keeps the GitHub link from opening them', async () => {
    const { bridge, user } = await openPrs();
    await user.click(within(rowOf(8)).getByText('Rename helpers'));
    const dialog = await screen.findByRole('dialog', { name: /#8 Rename helpers/ });
    expect(within(dialog).getByText('Touches the Lexer only')).toBeInTheDocument();
    await user.keyboard('{Escape}');
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());

    rowOf(9).focus();
    await user.keyboard('{Enter}');
    expect(await screen.findByRole('dialog', { name: /#9 Docs/ })).toBeInTheDocument();
    expect(screen.getByText('This pull request has no description.')).toBeInTheDocument();
    await user.keyboard('{Escape}');
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());

    await user.click(screen.getByRole('button', { name: 'Open pull request #7 in browser' }));
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(bridge.gitOpenPr).toHaveBeenCalledWith('proj-1', 7);
  });

  it('shows head and base badges in the dialog and renders the description without HTML, links or images', async () => {
    const { user } = await openPrs();
    await user.click(within(rowOf(7)).getByText('Speed up the Parser'));
    const dialog = await screen.findByRole('dialog', { name: /#7 Speed up the Parser/ });
    expect(within(dialog).getByText('feat/x')).toHaveAttribute('data-slot', 'badge');
    expect(within(dialog).getByText('main')).toHaveAttribute('data-slot', 'badge');
    expect(within(dialog).getByText('parser').tagName).toBe('STRONG');
    expect(within(dialog).getByText('click me')).toBeInTheDocument();
    expect(dialog.querySelector('a')).toBeNull();
    expect(dialog.querySelector('img')).toBeNull();
    expect(dialog.querySelector('script')).toBeNull();
    expect(dialog.textContent).not.toContain('alert(1)');
    expect(dialog.textContent).not.toContain('evil.example');
  });

  it('opens the pull request on GitHub through the bridge, by number', async () => {
    const { bridge, user } = await openPrs();
    await user.click(within(rowOf(7)).getByText('Speed up the Parser'));
    await user.click(within(await screen.findByRole('dialog')).getByRole('button', { name: 'Open on GitHub' }));
    expect(bridge.gitOpenPr).toHaveBeenCalledWith('proj-1', 7);
  });
});

describe('the cleanup banner and dialog', () => {
  const preview = (body: GitCleanup) => vi.fn(() => Promise.resolve(ok({ supported: true as const, cleanup: body })));

  async function openCleanup(body: GitCleanup = cleanupBody(), overrides: Parameters<typeof fakeBridge>[0] = {}) {
    const made = await open({ gitCleanupPreview: preview(body), ...overrides });
    await made.user.click(tab(/^Branches/));
    await made.user.click(await waitFor(() => panel().getByRole('button', { name: 'Clean up…' })));
    const dialog = await screen.findByRole('dialog', { name: 'Clean up branches and worktrees' });
    return { ...made, dialog };
  }
  const confirm = (dialog: HTMLElement) => within(dialog).getByRole('checkbox', { name: /I understand/ });
  const deleteButton = (dialog: HTMLElement) => within(dialog).getByRole('button', { name: /^Delete \d+/ });

  it('hides the banner when the CLI does not know the command', async () => {
    const { user } = await open({ gitCleanupPreview: vi.fn(() => Promise.resolve(ok({ supported: false as const }))) });
    await user.click(tab(/^Branches/));
    await waitFor(() => expect(vi.mocked(window.devteam.gitCleanupPreview)).toHaveBeenCalled());
    expect(screen.queryByRole('button', { name: 'Clean up…' })).not.toBeInTheDocument();
    await user.click(tab(/^Worktrees/));
    await screen.findAllByRole('button', { name: /^View worktree/ });
    expect(screen.queryByRole('button', { name: 'Clean up…' })).not.toBeInTheDocument();
  });

  it('says how many branches, and the unmerged-old and read-only notes, in the Branches banner', async () => {
    const { user } = await open({ gitCleanupPreview: preview(cleanupBody({ remote: { integration: false, reason: 'no_integration', repository: null, branches: [] } })) });
    await user.click(tab(/^Branches/));
    const banner = await waitFor(() => panel().getByRole('status'));
    expect(banner).toHaveTextContent('2 branches can be cleaned up');
    expect(banner).toHaveTextContent('2 more branches are older than 90 days and still hold unmerged work. They are never offered.');
    expect(banner).toHaveTextContent(/Remote branches are read-only here/);
    await user.click(tab(/^Worktrees/));
    expect(await waitFor(() => panel().getByText('3 worktrees can be cleaned up'))).toBeInTheDocument();
  });

  it('lists exactly the preview: local, deletable remote, prunable as one unit, and what was skipped with its reason', async () => {
    const { dialog } = await openCleanup();
    const local = within(dialog).getByRole('region', { name: /Local branches/ });
    expect(within(local).getAllByRole('checkbox').map((box) => box.getAttribute('id'))).toEqual(['cleanup-b-feat/done', 'cleanup-b-feat/pr']);
    expect(local).toHaveTextContent('merged into the default branch');
    expect(local).toHaveTextContent('its pull request was merged (#12)');

    const worktrees = within(dialog).getByRole('region', { name: 'Worktrees' });
    expect(within(worktrees).getAllByRole('checkbox')).toHaveLength(2);
    expect(worktrees).toHaveTextContent('2 worktree records whose folder is gone');
    expect(worktrees).toHaveTextContent('.worktrees/gone-a, .worktrees/gone-b');
    expect(worktrees).toHaveTextContent('.worktrees/stale');

    const remote = within(dialog).getByRole('region', { name: 'Remote branches' });
    expect(within(remote).getAllByRole('checkbox')).toHaveLength(1);
    expect(remote).toHaveTextContent('origin/feat/done');
    expect(remote).not.toHaveTextContent('feat/locked');

    const skipped = within(dialog).getByRole('region', { name: 'Left alone' });
    expect(skipped).toHaveTextContent('feat/wip: has commits that are not merged');
    expect(skipped).toHaveTextContent('.worktrees/busy');
    expect(skipped).toHaveTextContent('2 branches older than 90 days still hold unmerged work and are never offered.');
  });

  it('says the remote section is read-only, with its reason, and offers no remote item', async () => {
    const { dialog } = await openCleanup(cleanupBody({ remote: { integration: false, reason: 'no_integration', repository: null, branches: [{ name: 'feat/done', sha: 'c'.repeat(40), pr: null, deletable: true, reason: null }] } }));
    const remote = within(dialog).getByRole('region', { name: 'Remote branches' });
    expect(within(remote).queryAllByRole('checkbox')).toHaveLength(0);
    expect(remote).toHaveTextContent(/^Remote branchesRead-only: /);
  });

  it('keeps Delete disabled until the confirmation box is ticked', async () => {
    const { bridge, user, dialog } = await openCleanup();
    expect(deleteButton(dialog)).toBeDisabled();
    expect(deleteButton(dialog)).toHaveTextContent('Delete 5');
    await user.click(deleteButton(dialog));
    expect(bridge.gitCleanupApply).not.toHaveBeenCalled();
    await user.click(confirm(dialog));
    expect(deleteButton(dialog)).toBeEnabled();
    await user.click(confirm(dialog));
    expect(deleteButton(dialog)).toBeDisabled();
  });

  it('sends only what is still ticked, with the preview digest, and nothing for an untouched remote', async () => {
    const applied = cleanupBody({ applied: true, results: [{ kind: 'branch', name: 'feat/done', status: 'done', reason: null, detail: null }], counts: { done: 1, skipped: 0, failed: 0 } });
    const { bridge, user, dialog } = await openCleanup(cleanupBody(), { gitCleanupApply: vi.fn(() => Promise.resolve(ok(applied))) });
    await user.click(within(dialog).getByRole('checkbox', { name: /^feat\/pr/ }));
    await user.click(within(dialog).getByRole('checkbox', { name: /2 worktree records/ }));
    await user.click(confirm(dialog));
    await user.click(deleteButton(dialog));
    expect(bridge.gitCleanupApply).toHaveBeenCalledTimes(1);
    expect(bridge.gitCleanupApply).toHaveBeenCalledWith('proj-1', { digest: DIGEST, branches: ['feat/done'], worktrees: ['/repo/project-1/.worktrees/stale'], remote: [] });
  });

  it('sends the prunable worktrees together and a remote branch only when it was ticked', async () => {
    const applied = cleanupBody({ applied: true });
    const { bridge, user, dialog } = await openCleanup(cleanupBody(), { gitCleanupApply: vi.fn(() => Promise.resolve(ok(applied))) });
    await user.click(within(dialog).getByRole('checkbox', { name: /^origin\/feat\/done/ }));
    await user.click(confirm(dialog));
    await user.click(deleteButton(dialog));
    expect(bridge.gitCleanupApply).toHaveBeenCalledWith('proj-1', {
      digest: DIGEST,
      branches: ['feat/done', 'feat/pr'],
      worktrees: ['/repo/project-1/.worktrees/stale', '/repo/project-1/.worktrees/gone-a', '/repo/project-1/.worktrees/gone-b'],
      remote: ['feat/done'],
    });
  });

  it('shows each item\'s result, then reads the preview again', async () => {
    const applied = cleanupBody({
      applied: true,
      results: [
        { kind: 'branch', name: 'feat/done', status: 'done', reason: null, detail: null },
        { kind: 'branch', name: 'feat/pr', status: 'skipped', reason: 'unmerged', detail: null },
        { kind: 'remote', name: 'feat/done', status: 'failed', reason: null, detail: 'GitHub answered 403' },
      ],
      counts: { done: 1, skipped: 1, failed: 1 },
    });
    const gitCleanupPreview = preview(cleanupBody());
    const { user, dialog, bridge } = await openCleanup(cleanupBody(), { gitCleanupPreview, gitCleanupApply: vi.fn(() => Promise.resolve(ok(applied))) });
    const before = vi.mocked(bridge.gitCleanupPreview).mock.calls.length;
    await user.click(confirm(dialog));
    await user.click(deleteButton(dialog));
    const results = await within(dialog).findByRole('region', { name: 'Cleanup results' });
    expect(results).toHaveTextContent('1 done, 1 skipped, 1 failed');
    const items = within(results).getAllByRole('listitem').map((item) => item.textContent);
    expect(items[0]).toBe('Deletedbranchfeat/done');
    expect(items[1]).toContain('Skippedbranchfeat/pr');
    expect(items[1]).toContain('unmerged');
    expect(items[2]).toContain('Failedremotefeat/done');
    expect(items[2]).toContain('GitHub answered 403');
    await waitFor(() => expect(vi.mocked(bridge.gitCleanupPreview).mock.calls.length).toBeGreaterThan(before));
  });

  it('shows a refused apply as a problem and closes with Close', async () => {
    const { user, dialog } = await openCleanup(cleanupBody(), { gitCleanupApply: vi.fn(() => Promise.resolve(fail('That cleanup was not run. Review the preview again.', { kind: 'refused' }))) });
    await user.click(confirm(dialog));
    await user.click(deleteButton(dialog));
    expect(await within(dialog).findByText('That cleanup was not run. Review the preview again.')).toBeInTheDocument();
    await user.click(within(dialog).getAllByRole('button', { name: 'Close' })[0]!);
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
  });
});

describe('the worktree Docker icon', () => {
  const stacks = (worktree: string | null) => ok({
    status: {
      engine: { available: true, reason: null, product: 'docker-desktop', context: 'desktop-linux', endpoint: null, remote: false, server_version: '27', compose_version: '2' },
      stacks: worktree === null ? [] : [{ project: 'feat', working_dir: worktree, worktree, isolated: true, orphan: false, shared_name: false, config_files: [`${worktree}/compose.yaml`], services: [] }],
      orphans: [],
      warnings: [],
    },
    project: { has_compose: true, files_source: 'root' as const, mapped_files: [], mapping_error: null, candidates: [], files_in_use: [], root_file: null },
  });

  it('is shown only for a worktree whose path matches the worktree of a stack', async () => {
    const onOpenDocker = vi.fn();
    const { user } = await open({ dockerStatus: vi.fn(() => Promise.resolve(stacks(`${FEAT.path}/`))) }, { onOpenDocker });
    await user.click(tab(/^Worktrees/));
    const icon = await screen.findByRole('button', { name: /^Show the Docker stack of/ });
    expect(screen.getAllByRole('button', { name: /^Show the Docker stack of/ })).toHaveLength(1);
    expect(icon).toHaveAccessibleName('Show the Docker stack of .worktrees/feat');
    await user.click(icon);
    expect(onOpenDocker).toHaveBeenCalledWith(FEAT.path);
  });

  it('is absent when no stack belongs to a worktree, or Docker cannot be read', async () => {
    const { user } = await open({ dockerStatus: vi.fn(() => Promise.resolve(stacks(null))) }, { onOpenDocker: vi.fn() });
    await user.click(tab(/^Worktrees/));
    await screen.findAllByRole('button', { name: /^View worktree/ });
    expect(screen.queryByRole('button', { name: /^Show the Docker stack of/ })).not.toBeInTheDocument();
  });

  it('switches the project screen to the Docker tab and focuses that worktree\'s group', async () => {
    const scroll = vi.fn();
    window.HTMLElement.prototype.scrollIntoView = scroll;
    const bridge = bridgeWith({ dockerStatus: vi.fn(() => Promise.resolve(stacks(FEAT.path))) });
    installBridge(bridge);
    const user = userEvent.setup();
    render(<ProjectSettings project={project()} name="project-1" environment={environment()} active onBack={vi.fn()} onChanged={vi.fn()} onUnbound={vi.fn()} />);
    await user.click(screen.getByRole('tab', { name: 'Git' }));
    await user.click(await screen.findByRole('tab', { name: /^Worktrees/ }));
    await user.click(await screen.findByRole('button', { name: 'Show the Docker stack of .worktrees/feat' }));
    expect(screen.getByRole('tab', { name: 'Docker' })).toHaveAttribute('aria-selected', 'true');
    const group = await screen.findByRole('region', { name: /Isolated worktree/ });
    await waitFor(() => expect(group).toHaveAttribute('data-highlighted', 'true'));
    expect(group).toHaveTextContent('.worktrees/feat');
    expect(scroll).toHaveBeenCalled();
    await waitFor(() => expect(within(group).getByRole('heading', { level: 4 })).toHaveFocus());
  });
});
