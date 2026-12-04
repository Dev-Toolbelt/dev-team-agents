import { TriangleAlert } from 'lucide-react';
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';

import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert';
import { Button } from '@/components/ui/button';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import type { GitBranches, GitCleanup, GitCleanupPreviewAnswer, GitStatus, GitWorktree, GitWorktrees, OperationResult } from '../../shared/api.js';
import { useT } from '../i18n/LanguageProvider.js';
import { Loading, Problem } from '../Problem.js';
import { useOperation } from '../useOperation.js';
import { BranchesPanel } from './BranchesPanel.js';
import type { CleanupOffer } from './CleanupBanner.js';
import { CleanupDialog } from './CleanupDialog.js';
import { useDockerWorktrees } from './useDockerWorktrees.js';
import { ChangesPanel } from './ChangesPanel.js';
import { newGitCache } from './CommitFiles.js';
import { CommitsPanel } from './CommitsPanel.js';
import { changedFileCount, cleanupBannerText, cleanupReasonText, counted, displayPath, operationText, sameJson, shortSha, unavailableNotice, viewingLabel, worktreeStatusByPath } from './format.js';
import { PullRequestsPanel } from './PullRequestsPanel.js';
import { RefreshControls, RepoBar } from './RepoBar.js';
import { FileDiffIcon, GitBranchIcon, GitCommitIcon, GitPullRequestIcon, FileDirectoryIcon } from './octicons.js';
import { WorktreesPanel } from './WorktreesPanel.js';

/** How often the viewed worktree's status alone is read while the tab is on show. */
export const GIT_AUTO_REFRESH_MS = 10_000;

const SUB_TABS = ['commits', 'prs', 'changes', 'branches', 'worktrees'] as const;
type SubTab = (typeof SUB_TABS)[number];

/** The active sub-tab: orange 2 px indicator; the icon follows the text, in the AA orange of the theme (`--tab-active`). */
const TAB_CLASS = 'data-[state=active]:text-tab-active! group-data-[variant=line]/tabs-list:data-[state=active]:after:bg-primary!';

function isSubTab(value: string): value is SubTab {
  return (SUB_TABS as readonly string[]).includes(value);
}

function useDocumentVisible(): boolean {
  const [visible, setVisible] = useState(() => typeof document === 'undefined' || document.visibilityState !== 'hidden');
  useEffect(() => {
    const update = () => setVisible(document.visibilityState !== 'hidden');
    document.addEventListener('visibilitychange', update);
    return () => document.removeEventListener('visibilitychange', update);
  }, []);
  return visible;
}

function Count({ value }: { value: number | null }) {
  if (value === null || value === 0) return null;
  return <span className="text-xs tabular-nums text-muted-foreground">{value}</span>;
}

/**
 * The last good body of a keyed read. A body read for another worktree is `stale`: a caller that must never
 * show it as this one's ignores it, and one that keeps its own state across the switch dims it. A body equal
 * to the last one keeps the old object, so a poll that found nothing new re-renders nothing below it.
 */
function useLastGood<T>(path: string, data: T | null): { data: T | null; stale: boolean } {
  const [kept, setKept] = useState<{ path: string; data: T } | null>(null);
  // The deep comparison runs when a read settled (a new `data`), the path or the kept body changed, not on every render.
  const resolved = useMemo(() => (data !== null && kept !== null && kept.path === path && sameJson(kept.data, data) ? kept.data : data), [data, path, kept]);
  useEffect(() => {
    if (resolved !== null && (kept === null || kept.data !== resolved || kept.path !== path)) setKept({ path, data: resolved });
  }, [resolved, path, kept]);
  if (resolved !== null) return { data: resolved, stale: false };
  return kept === null ? { data: null, stale: false } : { data: kept.data, stale: kept.path !== path };
}

/**
 * Everything under the repo bar for one worktree: status and branches (read on activation, on Refresh and,
 * for status, every 10 s while the tab is on show), the five sub-tabs and their loaded data. The viewed
 * worktree is chosen by the parent; this component only reads.
 */
export function GitWorkspace({
  projectId,
  projectName,
  list,
  viewed,
  onView,
  onReloadWorktrees,
  active,
  paused,
  onOpenDocker,
}: {
  projectId: string;
  projectName: string;
  list: GitWorktrees;
  viewed: GitWorktree;
  onView: (worktree: GitWorktree) => void;
  onReloadWorktrees: () => void;
  active: boolean;
  /** The worktree list itself failed: no timer reads until the person presses Refresh. */
  paused: boolean;
  /** Switches the project screen to the Docker tab, focused on this worktree's group. */
  onOpenDocker?: ((worktreePath: string) => void) | undefined;
}) {
  const t = useT();
  // The status effect below settles after a read, so it words its announcement with the translator of the latest render.
  const latestT = useRef(t);
  useLayoutEffect(() => {
    latestT.current = t;
  });
  const path = viewed.path;
  const statusOp = useOperation(() => window.devteam.gitStatus(projectId, path), [projectId, path]);
  const branchesOp = useOperation(() => window.devteam.gitBranches(projectId, path), [projectId, path]);
  const [visited, setVisited] = useState<ReadonlySet<SubTab>>(new Set<SubTab>(['commits']));
  // The cleanup preview is slow (it asks GitHub, up to 120 s), so it is read when Branches or Worktrees is first visited and
  // on Refresh, never with the first load. `supported: false` is also what the not-yet-read placeholder says: no control.
  const cleanupWanted = visited.has('branches') || visited.has('worktrees');
  const cleanupOp = useOperation(
    (): Promise<OperationResult<GitCleanupPreviewAnswer>> =>
      cleanupWanted
        ? window.devteam.gitCleanupPreview(projectId)
        : Promise.resolve({ ok: true, outcome: 'success', data: { supported: false }, command: 'git cleanup', durationMs: 0 }),
    [projectId, cleanupWanted],
  );
  const cleanupAnswer = cleanupOp.state.phase === 'done' && cleanupOp.state.result.ok ? cleanupOp.state.result.data : null;
  const cleanup = cleanupAnswer !== null && cleanupAnswer.supported && cleanupAnswer.cleanup.available ? cleanupAnswer.cleanup : null;
  // The badges keep the last good preview while the next one is read (it can take minutes); a finished preview that says
  // nothing is available clears them.
  const lastCleanup = useLastGood<GitCleanup>(projectId, cleanup);
  const badgeSource = cleanup ?? (cleanupOp.state.phase === 'done' ? null : lastCleanup.data);
  const cleanupStatus = useMemo(() => (badgeSource === null ? undefined : worktreeStatusByPath(badgeSource.worktree_status)), [badgeSource]);
  const [cleanupOpen, setCleanupOpen] = useState(false);
  const lastStatus = useLastGood<GitStatus>(path, statusOp.state.phase === 'done' && statusOp.state.result.ok ? statusOp.state.result.data : null);
  const lastBranches = useLastGood<GitBranches>(path, branchesOp.state.phase === 'done' && branchesOp.state.result.ok ? branchesOp.state.result.data : null);
  // Status is this worktree's alone; the branch list is the repository's, so it stays on show (dimmed) while the next one is read.
  const status = lastStatus.stale ? null : lastStatus.data;
  const branches = lastBranches.data;
  const statusFailure = statusOp.state.phase === 'done' && !statusOp.state.result.ok ? statusOp.state.result : null;
  const branchesFailure = branchesOp.state.phase === 'done' && !branchesOp.state.result.ok ? branchesOp.state.result : null;
  const branchesStale = lastBranches.stale && branchesFailure === null;

  const [sub, setSub] = useState<SubTab>('commits');
  const [commitRef, setCommitRef] = useState<string | null>(null);
  const [refreshToken, setRefreshToken] = useState(0);
  const [updatedAt, setUpdatedAt] = useState<Date | null>(null);
  const [manual, setManual] = useState(false);
  const [announce, setAnnounce] = useState('');
  const [prCount, setPrCount] = useState<number | null>(null);
  const [statusReads, setStatusReads] = useState(0);
  const cache = useRef(newGitCache());
  const visible = useDocumentVisible();

  const statusReload = useRef(statusOp.reload);
  const branchesReload = useRef(branchesOp.reload);
  const worktreesReload = useRef(onReloadWorktrees);
  const cleanupReload = useRef(cleanupOp.reload);
  useEffect(() => {
    statusReload.current = statusOp.reload;
    branchesReload.current = branchesOp.reload;
    worktreesReload.current = onReloadWorktrees;
    cleanupReload.current = cleanupOp.reload;
  });

  const reloadAll = useCallback(() => {
    worktreesReload.current();
    statusReload.current();
    branchesReload.current();
  }, []);
  const reloadCleanup = useCallback(() => cleanupReload.current(), []);

  // Every time the tab becomes the active one again: worktrees, status and branches.
  const wasActive = useRef(active);
  useEffect(() => {
    if (active && !wasActive.current) reloadAll();
    wasActive.current = active;
  }, [active, reloadAll]);

  // "Updated HH:MM:SS" and the manual-refresh announcement, once a status read settles with data.
  const seenState = useRef(statusOp.state);
  useEffect(() => {
    if (seenState.current === statusOp.state) return;
    seenState.current = statusOp.state;
    if (statusOp.state.phase === 'done' && statusOp.state.result.ok) {
      setUpdatedAt(new Date());
      setStatusReads((count) => count + 1);
      if (manual) setAnnounce(latestT.current('git.workspace.statusUpdated'));
    }
    if (statusOp.state.phase === 'done') setManual(false);
  }, [statusOp.state, manual]);

  // A moved HEAD means the branch list and the commits are stale too: one branches read, not a timer of its own.
  const head = useRef<{ path: string; sha: string } | null>(null);
  const headSha = status?.head.sha ?? null;
  useEffect(() => {
    if (headSha === null) return;
    const before = head.current;
    head.current = { path, sha: headSha };
    if (before !== null && before.path === path && before.sha !== headSha) branchesReload.current();
  }, [path, headSha]);

  // Auto-refresh: status only, while shown and visible, never over a read in flight or an earlier failure.
  const autoRefresh = active && visible && !paused && !statusOp.refreshing && statusFailure === null && status !== null;
  useEffect(() => {
    if (!autoRefresh) return undefined;
    const timer = window.setInterval(() => statusReload.current(), GIT_AUTO_REFRESH_MS);
    return () => window.clearInterval(timer);
  }, [autoRefresh]);

  function refreshNow() {
    setAnnounce('');
    setManual(true);
    setRefreshToken((token) => token + 1);
    reloadAll();
    reloadCleanup();
  }

  function show(next: SubTab) {
    setSub(next);
    setVisited((previous) => (previous.has(next) ? previous : new Set(previous).add(next)));
  }

  function view(worktree: GitWorktree, openChanges: boolean) {
    setCommitRef(null);
    setAnnounce(viewingLabel(worktree, projectName, t));
    if (worktree.path !== path) onView(worktree);
    if (openChanges) show('changes');
  }

  const dockerPaths = useDockerWorktrees(projectId, active && visited.has('worktrees'), refreshToken);
  const note = (kind: 'branches' | 'worktrees'): readonly string[] => {
    if (cleanup === null || kind === 'worktrees') return [];
    const lines: string[] = [];
    if (cleanup.unmerged_old > 0) lines.push(counted(t, 'git.cleanup.noteOldOne', 'git.cleanup.noteOldMany', cleanup.unmerged_old, { days: cleanup.old_days }));
    if (!cleanup.remote.integration && cleanup.remote.reason !== null) lines.push(t('git.cleanup.noteRemote', { reason: cleanupReasonText(cleanup.remote.reason, t) }));
    return lines;
  };
  const offer = (kind: 'branches' | 'worktrees'): CleanupOffer | undefined => {
    if (cleanup === null) return undefined;
    const title = cleanupBannerText(kind, kind === 'branches' ? cleanup.branches.length + (cleanup.remote.integration ? cleanup.remote.branches.filter((branch) => branch.deletable).length : 0) : cleanup.worktrees.length, t);
    return title === null ? undefined : { kind, title, notes: note(kind), onOpen: () => setCleanupOpen(true) };
  };
  const controls = <RefreshControls updatedAt={updatedAt} busy={manual && statusOp.refreshing} announce={announce} onRefresh={refreshNow} />;
  const bar = (
    <RepoBar worktrees={list.worktrees} viewedPath={path} projectName={projectName} status={status} onView={(worktree) => view(worktree, false)} controls={controls} />
  );

  const headLabel =
    status === null ? 'HEAD' : status.head.detached || status.head.branch === null ? t('git.detachedAt', { sha: shortSha(status.head.sha) }) : status.head.branch;
  const branchCount = branches !== null ? branches.local.length + branches.remote.length : null;
  const remoteHead = branches === null ? null : branches.default_remote_head;
  const defaultBranch = remoteHead !== null ? remoteHead.replace(/^[^/]+\//, '') : null;
  const nameOf = (worktreePath: string) => {
    const found = list.worktrees.find((worktree) => worktree.path === worktreePath);
    return found !== undefined ? displayPath(found.display_path, projectName) : worktreePath;
  };
  const retry = (
    <Button variant="outline" size="sm" onClick={refreshNow}>
      {t('git.tryAgain')}
    </Button>
  );

  // Only what depends on this worktree's status is gated on it: the sub-tabs stay mounted through a switch,
  // so the pull requests, the branch filter and the open commit rows are not read or lost again.
  let changes: React.ReactNode;
  if (status === null) {
    changes =
      statusFailure !== null ? (
        <div className="space-y-2">
          <Problem problem={statusFailure} />
          {retry}
        </div>
      ) : (
        <Loading what="devteam git status" />
      );
  } else if (!status.available) {
    const notice = unavailableNotice(status.reason, t);
    changes = (
      <Alert className="border-warning text-foreground">
        <TriangleAlert />
        <AlertTitle>{notice.title}</AlertTitle>
        <AlertDescription>{notice.body}</AlertDescription>
      </Alert>
    );
  } else {
    changes = <ChangesPanel projectId={projectId} worktree={path} status={status} version={`${statusReads}:${refreshToken}`} />;
  }
  const usable = status !== null && status.available ? status : null;

  return (
    <div className="space-y-4">
      {bar}

      {status !== null && statusFailure !== null ? (
        <div className="space-y-2">
          <Problem problem={statusFailure} />
          {retry}
        </div>
      ) : null}

      {usable !== null && usable.operation !== null ? (
        <Alert className="border-warning text-foreground" role="status">
          <TriangleAlert />
          <AlertTitle>{operationText(usable.operation, t)}</AlertTitle>
          <AlertDescription>{t('git.workspace.operationBody')}</AlertDescription>
        </Alert>
      ) : null}

      <Tabs
        value={sub}
        onValueChange={(next) => {
          if (isSubTab(next)) show(next);
        }}
      >
        <TabsList variant="line" aria-label={t('git.workspace.sections')}>
          <TabsTrigger value="commits" className={TAB_CLASS}>
            <GitCommitIcon />
            {t('git.workspace.tab.commits')}
          </TabsTrigger>
          <TabsTrigger value="changes" className={TAB_CLASS}>
            <FileDiffIcon />
            {t('git.workspace.tab.changes')}
            <Count value={usable !== null ? changedFileCount(usable) : null} />
          </TabsTrigger>
          <TabsTrigger value="prs" className={TAB_CLASS}>
            <GitPullRequestIcon />
            {t('git.workspace.tab.prs')}
            <Count value={prCount} />
          </TabsTrigger>
          <TabsTrigger value="branches" className={TAB_CLASS}>
            <GitBranchIcon />
            {t('git.workspace.tab.branches')}
            <Count value={branchCount} />
          </TabsTrigger>
          <TabsTrigger value="worktrees" className={TAB_CLASS}>
            <FileDirectoryIcon />
            {t('git.workspace.tab.worktrees')}
            <Count value={list.worktrees.length} />
          </TabsTrigger>
        </TabsList>

        <TabsContent value="branches" forceMount className="mt-3 data-[state=inactive]:hidden">
          {branchesFailure !== null ? (
            <div className="mb-3 space-y-2">
              <Problem problem={branchesFailure} />
              <Button variant="outline" size="sm" onClick={branchesOp.reload}>
                {t('git.tryAgain')}
              </Button>
            </div>
          ) : null}
          {branches === null ? (
            branchesFailure === null ? (
              <Loading what="devteam git branches" />
            ) : null
          ) : !branches.available ? (
            <div className="space-y-2">
              <Alert className="border-warning text-foreground">
                <TriangleAlert />
                <AlertTitle>{unavailableNotice(branches.reason, t).title}</AlertTitle>
                <AlertDescription>{unavailableNotice(branches.reason, t).body}</AlertDescription>
              </Alert>
              <Button variant="outline" size="sm" onClick={branchesOp.reload}>
                {t('git.tryAgain')}
              </Button>
            </div>
          ) : (
            <div aria-busy={branchesStale} className={branchesStale ? 'opacity-60' : undefined}>
              <BranchesPanel
                branches={branches}
                defaultBranch={defaultBranch}
                worktreeName={nameOf}
                cleanup={offer('branches')}
                onOpenRef={(ref) => {
                  setCommitRef(ref);
                  show('commits');
                }}
              />
            </div>
          )}
        </TabsContent>

        {visited.has('prs') ? (
          <TabsContent value="prs" forceMount className="mt-3 data-[state=inactive]:hidden">
            <PullRequestsPanel
              projectId={projectId}
              active={active && sub === 'prs'}
              refreshToken={refreshToken}
              viewedBranch={usable !== null ? usable.head.branch : null}
              onCount={setPrCount}
            />
          </TabsContent>
        ) : null}

        <TabsContent value="changes" forceMount className="mt-3 data-[state=inactive]:hidden">
          {changes}
        </TabsContent>

        {visited.has('commits') ? (
          <TabsContent value="commits" forceMount className="mt-3 data-[state=inactive]:hidden">
            <CommitsPanel
              key={path}
              projectId={projectId}
              worktree={path}
              gitRef={commitRef}
              onRef={setCommitRef}
              branches={branches}
              headSha={usable !== null ? usable.head.sha : null}
              headLabel={headLabel}
              active={active && sub === 'commits'}
              refreshToken={refreshToken}
              cache={cache.current}
            />
          </TabsContent>
        ) : null}

        <TabsContent value="worktrees" forceMount className="mt-3 data-[state=inactive]:hidden">
          <WorktreesPanel worktrees={list.worktrees} viewedPath={path} projectName={projectName} truncated={list.truncated}
            onView={(worktree) => view(worktree, true)}
            cleanup={offer('worktrees')}
            cleanupStatus={cleanupStatus}
            idleDays={badgeSource?.idle_days}
            dockerPaths={dockerPaths}
            onOpenDocker={onOpenDocker}
          />
        </TabsContent>
      </Tabs>

      <CleanupDialog
        open={cleanupOpen}
        cleanup={cleanup}
        projectId={projectId}
        onApplied={() => {
          reloadAll();
          reloadCleanup();
        }}
        onClose={() => setCleanupOpen(false)}
      />
    </div>
  );
}
