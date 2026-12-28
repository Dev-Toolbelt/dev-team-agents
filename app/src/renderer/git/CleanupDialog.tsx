import { Loader2, Trash2 } from 'lucide-react';
import { useEffect, useState, type ReactNode } from 'react';

import { Button } from '@/components/ui/button';
import { Checkbox } from '@/components/ui/checkbox';
import { Dialog, DialogBody, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import type { GitCleanup, GitCleanupWorktree, OperationResult } from '../../shared/api.js';
import { useAppLanguage, useT } from '../i18n/LanguageProvider.js';
import type { Translate } from '../../shared/i18n/index.js';
import { useScopedId } from '../navigation/tabScope.js';
import { Problem } from '../Problem.js';
import { useAction } from '../useOperation.js';
import { cleanupReasonText, counted, normalizeWorktreePath, relativeTime } from './format.js';
import { Slot } from './Slot.js';

type Applied = OperationResult<GitCleanup>;

function Row({ id, checked, onChange, label, detail, disabled = false, extra }: { id: string; checked: boolean; onChange: (next: boolean) => void; label: string; detail: string; disabled?: boolean; extra?: ReactNode }) {
  return (
    <li className="flex items-start gap-2">
      <Checkbox id={id} checked={checked} disabled={disabled} onCheckedChange={(next) => onChange(next === true)} className="mt-0.5" />
      <label htmlFor={id} className="min-w-0 text-sm">
        <span className="break-all font-mono">{label}</span>
        <span className="block text-xs text-muted-foreground">{detail}</span>
        {extra}
      </label>
    </li>
  );
}

function toggled(set: ReadonlySet<string>, key: string, on: boolean): ReadonlySet<string> {
  const next = new Set(set);
  if (on) next.add(key);
  else next.delete(key);
  return next;
}

/** The branches offered for deletion that are checked out in `worktree`: they leave with it. */
export function linkedBranchNames(cleanup: GitCleanup, worktree: string): string[] {
  const key = normalizeWorktreePath(worktree);
  return cleanup.branches.filter((branch) => branch.worktree != null && normalizeWorktreePath(branch.worktree) === key).map((branch) => branch.name);
}

/** What `git cleanup` deletes along with a worktree besides its tracked files: ignored files and nested repositories. */
function IgnoredFiles({ worktree }: { worktree: GitCleanupWorktree }) {
  const t = useT();
  const files = worktree.ignored_files ?? [];
  const nested = worktree.ignored_nested_repos ?? [];
  const count = worktree.ignored_count ?? 0;
  const more = Math.max(count - files.length, 0);
  let ignored: ReactNode = null;
  if (files.length > 0) {
    const tail = more > 0 ? t('git.cleanup.ignoredMore', { more }) : worktree.ignored_truncated === true ? t('git.cleanup.ignoredAndMore') : '';
    ignored = (
      <Slot
        text={t('git.cleanup.ignoredLead')}
        slots={{
          files: (
            <>
              <span className="break-all font-mono">{files.join(', ')}</span>
              {tail !== '' ? ` ${tail}` : ''}
            </>
          ),
        }}
      />
    );
  } else if (worktree.ignored_truncated === true) {
    ignored = t('git.cleanup.ignoredUnlisted');
  } else if (count > 0) {
    ignored = counted(t, 'git.cleanup.ignoredCountOne', 'git.cleanup.ignoredCountMany', count);
  }
  if (ignored === null && nested.length === 0) return null;
  return (
    <span className="mt-0.5 block text-xs text-muted-foreground">
      {ignored}
      {nested.length > 0 ? (
        <span className="block">
          <Slot text={t('git.cleanup.nestedLead')} slots={{ repos: <span className="break-all font-mono">{nested.join(', ')}</span> }} />
        </span>
      ) : null}
    </span>
  );
}

/** A merged pull request skips the idle wait, so its text makes no claim about idle days. */
function staleText(worktree: GitCleanupWorktree, days: number, t: Translate): string {
  if (worktree.pr !== null) return t(worktree.keeps_branch ? 'git.cleanup.staleKeepsPr' : 'git.cleanup.staleMergedPr', { pr: worktree.pr });
  return t(worktree.keeps_branch ? 'git.cleanup.staleKeeps' : 'git.cleanup.staleMerged', { days });
}

function Results({ applied }: { applied: GitCleanup }) {
  const t = useT();
  return (
    <section aria-label={t('git.cleanup.resultsLabel')} className="space-y-2">
      <p role="status" className="text-sm font-medium">
        {t('git.cleanup.resultsCount', { done: applied.counts.done, skipped: applied.counts.skipped, failed: applied.counts.failed })}
      </p>
      <ul className="space-y-1 text-sm">
        {applied.results.map((result) => (
          <li key={`${result.kind}:${result.name}`} className="flex flex-wrap gap-x-2">
            <span className="font-medium">{t(result.status === 'done' ? 'git.cleanup.result.done' : result.status === 'skipped' ? 'git.cleanup.result.skipped' : 'git.cleanup.result.failed')}</span>
            <span className="text-muted-foreground">{result.kind}</span>
            <span className="break-all font-mono">{result.name}</span>
            {result.status !== 'done' && (result.reason !== null || result.detail !== null) ? (
              <span className="break-all text-xs text-muted-foreground">
                {cleanupReasonText(result.reason, t)}
                {result.detail !== null ? <> {result.detail}</> : null}
              </span>
            ) : null}
          </li>
        ))}
      </ul>
    </section>
  );
}

function Done({ applied, onClose }: { applied: Applied; onClose: () => void }) {
  const t = useT();
  return (
    <>
      <DialogBody className="space-y-3">
        {applied.ok ? <Results applied={applied.data} /> : <Problem problem={applied} />}
        <p className="text-xs text-muted-foreground">{t('git.cleanup.listsReread')}</p>
      </DialogBody>
      <DialogFooter>
        <Button onClick={onClose}>{t('git.close')}</Button>
      </DialogFooter>
    </>
  );
}

function Body({ cleanup, projectId, onApplied, onClose, onBusy }: { cleanup: GitCleanup; projectId: string; onApplied: (result: Applied) => void; onClose: () => void; onBusy: (busy: boolean) => void }) {
  const t = useT();
  const scoped = useScopedId();
  const language = useAppLanguage().resolved;
  const prunable = cleanup.worktrees.filter((worktree) => worktree.reason === 'prunable');
  const stale = cleanup.worktrees.filter((worktree) => worktree.reason === 'stale');
  const deletable = cleanup.remote.integration ? cleanup.remote.branches.filter((branch) => branch.deletable) : [];
  const initialWorktrees = new Set(stale.filter((worktree) => !worktree.keeps_branch).map((worktree) => worktree.path));
  // A branch checked out in a worktree leaves only with that worktree, so it starts selected only when its worktree does.
  const [branches, setBranches] = useState<ReadonlySet<string>>(() => new Set(cleanup.branches.filter((branch) => branch.worktree == null || [...initialWorktrees].some((path) => normalizeWorktreePath(path) === normalizeWorktreePath(branch.worktree ?? ''))).map((branch) => branch.name)));
  const [worktrees, setWorktrees] = useState<ReadonlySet<string>>(() => initialWorktrees);
  const [pruneAll, setPruneAll] = useState(prunable.length > 0);
  const [remote, setRemote] = useState<ReadonlySet<string>>(() => new Set<string>());
  const [confirmed, setConfirmed] = useState(false);
  const apply = useAction(() =>
    window.devteam.gitCleanupApply(projectId, {
      digest: cleanup.digest,
      branches: [...branches],
      worktrees: [...worktrees, ...(pruneAll ? prunable.map((worktree) => worktree.path) : [])],
      remote: [...remote],
    }),
  );
  const selectWorktree = (path: string, on: boolean) => {
    setWorktrees((current) => toggled(current, path, on));
    setBranches((current) => linkedBranchNames(cleanup, path).reduce((next, name) => toggled(next, name, on), current));
  };
  const total = branches.size + worktrees.size + (pruneAll ? prunable.length : 0) + remote.size;
  const pending = apply.state.phase === 'pending';
  // Escape, the backdrop and the X must not close the dialog over a running apply, or its per-item results are lost.
  useEffect(() => {
    onBusy(pending);
    return () => onBusy(false);
  }, [pending, onBusy]);

  async function run() {
    const result = await apply.run();
    onApplied(result);
  }

  const remoteNote = cleanup.remote.integration ? null : cleanupReasonText(cleanup.remote.reason, t);
  return (
    <>
      <DialogBody className="space-y-4">
        {cleanup.branches.length > 0 ? (
          <section aria-labelledby={scoped('cleanup-branches')} className="space-y-2">
            <h3 id={scoped('cleanup-branches')} className="text-sm font-semibold">
              {t('git.cleanup.localSelected', { count: branches.size })}
            </h3>
            <ul className="space-y-2">
              {cleanup.branches.map((branch) => (
                <Row
                  key={branch.name}
                  id={scoped(`cleanup-b-${branch.name}`)}
                  checked={branches.has(branch.name)}
                  onChange={(on) => setBranches((current) => toggled(current, branch.name, on))}
                  label={branch.name}
                  disabled={branch.worktree != null && ![...worktrees].some((path) => normalizeWorktreePath(path) === normalizeWorktreePath(branch.worktree ?? ''))}
                  detail={`${t('git.cleanup.branchDetail', { reason: cleanupReasonText(branch.reason, t), pr: branch.pr !== null ? ` (#${branch.pr})` : '', when: relativeTime(branch.committed_at, Date.now(), language) })}${branch.worktree != null ? ` · ${t('git.cleanup.checkedOut')}` : ''}`}
                />
              ))}
            </ul>
          </section>
        ) : null}

        {cleanup.worktrees.length > 0 ? (
          <section aria-labelledby={scoped('cleanup-worktrees')} className="space-y-2">
            <h3 id={scoped('cleanup-worktrees')} className="text-sm font-semibold">
              {t('git.cleanup.worktrees')}
            </h3>
            <ul className="space-y-2">
              {prunable.length > 0 ? (
                <Row
                  id={scoped('cleanup-w-prune')}
                  checked={pruneAll}
                  onChange={setPruneAll}
                  label={counted(t, 'git.cleanup.pruneOne', 'git.cleanup.pruneMany', prunable.length)}
                  detail={t('git.cleanup.pruneDetail', { paths: prunable.map((worktree) => worktree.display_path).join(', ') })}
                />
              ) : null}
              {stale.map((worktree) => (
                <Row
                  key={worktree.path}
                  id={scoped(`cleanup-w-${worktree.path}`)}
                  checked={worktrees.has(worktree.path)}
                  onChange={(on) => selectWorktree(worktree.path, on)}
                  label={worktree.display_path}
                  detail={`${worktree.branch ?? t('git.detached')} · ${staleText(worktree, cleanup.idle_days, t)}`}
                  extra={<IgnoredFiles worktree={worktree} />}
                />
              ))}
            </ul>
          </section>
        ) : null}

        <section aria-labelledby={scoped('cleanup-remote')} className="space-y-2">
          <h3 id={scoped('cleanup-remote')} className="text-sm font-semibold">
            {t('git.branches.remote')}
          </h3>
          {deletable.length > 0 ? (
            <ul className="space-y-2">
              {deletable.map((branch) => (
                <Row
                  key={branch.name}
                  id={scoped(`cleanup-r-${branch.name}`)}
                  checked={remote.has(branch.name)}
                  onChange={(on) => setRemote((current) => toggled(current, branch.name, on))}
                  label={`origin/${branch.name}`}
                  detail={branch.pr !== null ? t('git.cleanup.remoteDetailPr', { pr: branch.pr }) : t('git.cleanup.remoteDetail')}
                />
              ))}
            </ul>
          ) : (
            <p className="text-xs text-muted-foreground">{remoteNote !== null && remoteNote !== '' ? t('git.cleanup.remoteReadOnly', { reason: remoteNote }) : t('git.cleanup.remoteNone')}</p>
          )}
        </section>

        {cleanup.skipped.length > 0 || cleanup.unmerged_old > 0 ? (
          <section aria-labelledby={scoped('cleanup-skipped')} className="space-y-1">
            <h3 id={scoped('cleanup-skipped')} className="text-sm font-semibold">
              {t('git.cleanup.leftAlone')}
            </h3>
            <ul className="space-y-0.5 text-xs text-muted-foreground">
              {cleanup.skipped.map((item) => (
                <li key={`${item.kind}:${item.name}`}>
                  <span className="break-all font-mono">{item.name}</span>: {cleanupReasonText(item.reason, t)}
                  {item.detail !== null ? <> {item.detail}</> : null}
                </li>
              ))}
              {cleanup.unmerged_old > 0 ? (
                <li>
                  {counted(t, 'git.cleanup.oldUnmergedOne', 'git.cleanup.oldUnmergedMany', cleanup.unmerged_old, { days: cleanup.old_days })}
                </li>
              ) : null}
            </ul>
          </section>
        ) : null}
      </DialogBody>
      <DialogFooter className="items-center sm:justify-between">
        <label className="flex items-center gap-2 text-sm">
          <Checkbox checked={confirmed} onCheckedChange={(next) => setConfirmed(next === true)} />
          {total === 1 ? t('git.cleanup.confirmOne') : t('git.cleanup.confirmMany', { count: total })}
        </label>
        <div className="flex gap-2">
          <Button variant="outline" onClick={onClose} disabled={pending}>
            {t('git.cancel')}
          </Button>
          <Button variant="destructive" disabled={!confirmed || total === 0 || pending} onClick={() => void run()}>
            {pending ? <Loader2 className="animate-spin" aria-hidden="true" /> : <Trash2 aria-hidden="true" />}
            {pending ? t('git.cleanup.deleting') : t('git.cleanup.delete', { count: total })}
          </Button>
        </div>
      </DialogFooter>
    </>
  );
}

/**
 * The cleanup preview and its apply (ADR-0084). It lists exactly what a delete will remove, keeps the destructive
 * button disabled until the confirmation box is ticked, and shows each item's result before the lists are read again.
 */
export function CleanupDialog({ open, cleanup, projectId, onApplied, onClose }: { open: boolean; cleanup: GitCleanup | null; projectId: string; onApplied: () => void; onClose: () => void }) {
  const t = useT();
  const [applied, setApplied] = useState<Applied | null>(null);
  const [busy, setBusy] = useState(false);
  const close = () => {
    setApplied(null);
    onClose();
  };
  return (
    <Dialog open={open} onOpenChange={(next) => (next || busy ? undefined : close())}>
      <DialogContent className="sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle>{t('git.cleanup.title')}</DialogTitle>
          <DialogDescription>{t('git.cleanup.description')}</DialogDescription>
        </DialogHeader>
        {applied !== null ? (
          <Done applied={applied} onClose={close} />
        ) : cleanup !== null ? (
          <Body
            key={cleanup.digest}
            cleanup={cleanup}
            projectId={projectId}
            onApplied={(result) => {
              setApplied(result);
              onApplied();
            }}
            onClose={close}
            onBusy={setBusy}
          />
        ) : null}
      </DialogContent>
    </Dialog>
  );
}
