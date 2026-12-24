import { FolderGit2, Info, TriangleAlert } from 'lucide-react';
import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';

import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert';
import { Button } from '@/components/ui/button';
import type { GitWorktree, GitWorktrees, ProjectRecord } from '../../shared/api.js';
import { displayPath, NOT_A_REPOSITORY, sameJson, unavailableNotice } from '../git/format.js';
import { GitWorkspace } from '../git/GitWorkspace.js';
import { RefreshControls } from '../git/RepoBar.js';
import { useT } from '../i18n/LanguageProvider.js';
import { PageLayout } from '../PageLayout.js';
import { Loading, Problem } from '../Problem.js';
import { useOperation } from '../useOperation.js';
import { basename } from './ProjectRow.js';

/**
 * The Git tab of one project's screen (docs/development/git-integration-app-tab.md, ADR-0082): a read-only view of
 * the project's worktrees, branches, pull requests, changes and commits. It reads through `devteam git` and has no
 * control that writes to the repository. The viewed worktree is kept here, in memory, for the life of the screen.
 */
export function ProjectGit({
  project,
  active,
  onOpenDocker,
}: {
  project: ProjectRecord;
  /** This tab is shown and so is the project screen. */
  active: boolean;
  /** Switches to the Docker tab, focused on this worktree's stack group. */
  onOpenDocker?: ((worktreePath: string) => void) | undefined;
}) {
  const t = useT();
  const projectId = project.project_id;
  const projectName = basename(project.path);
  const { state, refreshing, reload } = useOperation(() => window.devteam.gitWorktrees(projectId), [projectId]);
  const [viewedPath, setViewedPath] = useState<string | null>(null);
  const [gone, setGone] = useState<string | null>(null);
  const [updatedAt, setUpdatedAt] = useState<Date | null>(null);
  const [manual, setManual] = useState(false);
  const viewedLabel = useRef<string | null>(null);

  // The last good list, kept while a read is in flight or failed; an equal list keeps the old object.
  const [kept, setKept] = useState<GitWorktrees | null>(null);
  const incoming = state.phase === 'done' && state.result.ok ? state.result.data : null;
  // Compared when a read settles or the kept list changes, not on every render.
  const answer = useMemo(() => (incoming !== null ? (kept !== null && sameJson(kept, incoming) ? kept : incoming) : kept), [incoming, kept]);
  useEffect(() => {
    if (answer !== null && answer !== kept) setKept(answer);
  }, [answer, kept]);
  const failure = state.phase === 'done' && !state.result.ok ? state.result : null;

  // The root is the registered folder (`display_path` is "."); a viewed worktree that is gone or prunable falls back to it.
  const list = answer !== null && answer.available ? answer.worktrees : [];
  const root = list.find((worktree) => worktree.display_path === '.') ?? list[0] ?? null;
  const chosen = viewedPath !== null ? list.find((worktree) => worktree.path === viewedPath && !worktree.prunable) : undefined;
  const viewed = chosen ?? root;

  useEffect(() => {
    if (viewedPath === null || answer === null || !answer.available) return;
    const stillThere = answer.worktrees.some((worktree) => worktree.path === viewedPath && !worktree.prunable);
    if (stillThere) return;
    setGone(viewedLabel.current ?? viewedPath);
    setViewedPath(null);
  }, [answer, viewedPath]);

  const seenState = useRef(state);
  useEffect(() => {
    if (seenState.current === state) return;
    seenState.current = state;
    if (state.phase === 'done' && state.result.ok) setUpdatedAt(new Date());
    if (state.phase === 'done') setManual(false);
  }, [state]);

  const view = useCallback(
    (worktree: GitWorktree) => {
      viewedLabel.current = displayPath(worktree.display_path, projectName);
      setViewedPath(worktree.display_path === '.' ? null : worktree.path);
      setGone(null);
    },
    [projectName],
  );

  const reloadRef = useRef(reload);
  useEffect(() => {
    reloadRef.current = reload;
  });
  const reloadWorktrees = useCallback(() => reloadRef.current(), []);

  // The workspace reloads the list itself when the tab returns; every other state (failure, not a repository,
  // unavailable, no worktrees) has no workspace to do it, so it is done here.
  const workspaceShown = answer !== null && answer.available && viewed !== null;
  const wasActive = useRef(active);
  useEffect(() => {
    if (active && !wasActive.current && !workspaceShown) reloadRef.current();
    wasActive.current = active;
  }, [active, workspaceShown]);

  function refreshNow() {
    setManual(true);
    setGone(null);
    reload();
  }

  const page = (body: ReactNode, actions?: ReactNode) => (
    <PageLayout trail={[{ label: t('nav.section.git') }]} actions={actions}>
      {body}
    </PageLayout>
  );

  if (answer === null) {
    if (state.phase === 'loading') return page(<Loading what="devteam git worktrees" />);
    if (failure !== null) {
      return page(
        <div className="space-y-4">
          <Problem problem={failure} />
          <Button variant="outline" size="sm" onClick={reload}>
            {t('git.tryAgain')}
          </Button>
        </div>,
      );
    }
    return page(null);
  }

  // The workspace has its own refresh in the repository bar; the states without it get one in the header.
  const refresh = <RefreshControls updatedAt={updatedAt} busy={manual && refreshing} announce="" onRefresh={refreshNow} />;
  const problem =
    failure !== null ? (
      <div className="space-y-2">
        <Problem problem={failure} />
        <Button variant="outline" size="sm" onClick={refreshNow}>
          {t('git.tryAgain')}
        </Button>
      </div>
    ) : null;

  if (!answer.available) {
    if (answer.reason === NOT_A_REPOSITORY) {
      return page(
        <div className="space-y-4">
          {problem}
          <div className="flex flex-col items-center gap-2 rounded-xl border border-dashed py-10 text-center">
            <FolderGit2 className="size-6 text-muted-foreground" aria-hidden="true" />
            <p className="text-sm font-medium">{t('git.project.notRepo')}</p>
            <p className="max-w-md text-sm text-muted-foreground">{t('git.project.notRepoBody')}</p>
          </div>
        </div>,
        refresh,
      );
    }
    const notice = unavailableNotice(answer.reason, t);
    return page(
      <div className="space-y-4">
        {problem}
        <Alert className="border-warning text-foreground">
          <TriangleAlert />
          <AlertTitle>{notice.title}</AlertTitle>
          <AlertDescription>{notice.body}</AlertDescription>
        </Alert>
      </div>,
      refresh,
    );
  }

  if (viewed === null) {
    return page(
      <div className="space-y-4">
        {problem}
        <div className="rounded-xl border border-dashed py-10 text-center text-sm text-muted-foreground">{t('git.project.noWorktrees')}</div>
      </div>,
      refresh,
    );
  }

  return page(
    <div className="space-y-4">
      {problem}
      {gone !== null ? (
        <Alert role="status">
          <Info />
          <AlertTitle>{t('git.project.gone', { name: gone })}</AlertTitle>
          <AlertDescription>{t('git.project.showingInstead', { project: projectName })}</AlertDescription>
        </Alert>
      ) : null}
      <GitWorkspace
        projectId={projectId}
        projectName={projectName}
        list={answer}
        viewed={viewed}
        onView={view}
        onReloadWorktrees={reloadWorktrees}
        active={active}
        paused={failure !== null}
        onOpenDocker={onOpenDocker}
      />
    </div>,
  );
}
