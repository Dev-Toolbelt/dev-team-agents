import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { FileWarning, KeyRound, RefreshCw, ShieldCheck } from 'lucide-react';

import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert';
import { Button } from '@/components/ui/button';
import { Dialog, DialogBody, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import {
  CREDENTIALS_ALREADY_EXISTS,
  CREDENTIALS_HASH_CONFLICT,
  CREDENTIALS_INSECURE_IN_PRODUCTION,
  CREDENTIALS_MAX_SECURE_POINTERS,
  CREDENTIALS_PLAINTEXT_IN_PRODUCTION,
  CREDENTIALS_SAVED_UNREADABLE,
  type CredentialsLocalView,
  type CredentialsPatchOp,
  type CredentialsPlaintextSecret,
  type EnvironmentReport,
  type OperationResult,
  type ProjectRecord,
} from '../../shared/api.js';
import { createTranslator, type MessageKey, type Translate } from '../../shared/i18n/index.js';
import { useT } from '../i18n/LanguageProvider.js';
import { Loading, Problem } from '../Problem.js';
import { SaveBar } from '../SaveBar.js';
import { toastFailure, toastPartialFailure, toastResult } from '../toasts.js';
import { useOnActivate } from '../useOnDeactivate.js';
import { pathUnderRoot } from '../pathDisplay.js';
import { unreachable } from '../useOperation.js';
import { WriteButton } from '../WriteButton.js';
import { CREDENTIALS_COMMANDS, isWithheld } from '../writeActionGating.js';
import { CredentialsEditor } from './CredentialsEditor.js';
import {
  MAX_OPS,
  applyOps,
  forgetSecretWrite,
  forgetSecretWritesUnder,
  opsFor,
  pendingSecretPointers,
  plaintextSecrets,
  pointerOf,
  record,
  valueAt,
  type Edit,
} from './document.js';

type Failure = Extract<OperationResult<never>, { ok: false }>;

/** Why a save is refused because the file moved under the form; the one failure that has its own words. */
export function isHashConflict(failure: Failure): boolean {
  return failure.kind === 'conflict' && failure.reason === CREDENTIALS_HASH_CONFLICT;
}

const REFUSAL_KEYS: Readonly<Record<string, { title: MessageKey; body: MessageKey }>> = {
  [CREDENTIALS_PLAINTEXT_IN_PRODUCTION]: { title: 'integrations.cred.refusal.plaintext.title', body: 'integrations.cred.refusal.plaintext.body' },
  [CREDENTIALS_INSECURE_IN_PRODUCTION]: { title: 'integrations.cred.refusal.insecure.title', body: 'integrations.cred.refusal.insecure.body' },
  'tracked-file': { title: 'integrations.cred.refusal.tracked.title', body: 'integrations.cred.refusal.tracked.body' },
  'tracked-file-unknown': { title: 'integrations.cred.refusal.trackedUnknown.title', body: 'integrations.cred.refusal.trackedUnknown.body' },
  'invalid-ref': { title: 'integrations.cred.refusal.invalidRef.title', body: 'integrations.cred.refusal.invalidRef.body' },
  'value-too-large': { title: 'integrations.cred.refusal.tooLarge.title', body: 'integrations.cred.refusal.tooLarge.body' },
  'invalid-secret-value': { title: 'integrations.cred.refusal.invalidValue.title', body: 'integrations.cred.refusal.invalidValue.body' },
};

/** The words for a refusal that has its own reason (ADR-0053), or `null`. */
export function productionRefusal(failure: Failure, t: Translate = createTranslator('en')): { title: string; body: string } | null {
  const keys = failure.reason !== undefined ? REFUSAL_KEYS[failure.reason] : undefined;
  return keys !== undefined ? { title: t(keys.title), body: t(keys.body) } : null;
}

/** A confirmation the user must give before plaintext secrets move out of the file. */
interface SecureRequest {
  /** Exactly what is sent: the pointers the listing named, or the one field asked about. */
  readonly found: readonly CredentialsPlaintextSecret[];
}

/**
 * The Credentials tab of one project's screen (ADR-0024 § 5): the project's local credentials
 * file as a form. The file is the source of truth and a developer may still edit it by hand, so
 * the form reloads when the tab is shown and a save sends only the leaves that changed, with the
 * hash it loaded, so a stale form cannot overwrite a hand edit.
 */
export function ProjectCredentials({
  project,
  environment,
  onDirtyChange,
  onRunningChange,
  active = true,
}: {
  project: ProjectRecord;
  environment: EnvironmentReport | null;
  onDirtyChange: (count: number) => void;
  onRunningChange: (count: number) => void;
  /** Whether this tab is the one showing; the file is re-read each time it becomes so. */
  active?: boolean;
}) {
  const t = useT();
  // Async paths (toasts after a write) read the translator current when they finish, not when they began.
  const latestT = useRef(t);
  useLayoutEffect(() => {
    latestT.current = t;
  }, [t]);
  const projectId = project.project_id;
  const [view, setView] = useState<CredentialsLocalView | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadFailure, setLoadFailure] = useState<Failure | null>(null);
  // Edits since the file was loaded, as `cred local patch` ops in the order they were made.
  const [ops, setOps] = useState<readonly CredentialsPatchOp[]>([]);
  // Fields holding text that is not a valid value yet (a number field with letters), by pointer.
  const [problems, setProblems] = useState<Readonly<Record<string, string>>>({});
  const [saving, setSaving] = useState(false);
  const [creating, setCreating] = useState(false);
  const [saveFailure, setSaveFailure] = useState<Failure | null>(null);
  // The file moved under the form: nothing can be saved against this hash until it is re-read.
  const [stale, setStale] = useState(false);
  const [confirmReload, setConfirmReload] = useState(false);
  const [secureRequest, setSecureRequest] = useState<SecureRequest | null>(null);
  const [securing, setSecuring] = useState(false);
  const [secureNote, setSecureNote] = useState<number | null>(null);
  const [secureFailure, setSecureFailure] = useState<Failure | null>(null);
  const request = useRef(0);
  const changesNow = useRef(0);
  const copying = useRef(false);

  /** `discard`: the user chose to drop unsaved edits, so nothing typed meanwhile is kept either. */
  const load = useCallback(async (discard = false) => {
    const mine = ++request.current;
    const changesAtStart = discard ? Number.POSITIVE_INFINITY : changesNow.current;
    setLoading(true);
    const result = await window.devteam.credentialsLocalShow(projectId).catch(unreachable);
    if (mine !== request.current) return;
    setLoading(false);
    if (result.ok) {
      // Something was typed while the file was being read: keep the view those edits were
      // made against, so the hash they are saved with is the one they were diffed from.
      if (changesNow.current > changesAtStart) return;
      setView(result.data);
      setLoadFailure(null);
      clearEdits();
      setSaveFailure(null);
      setStale(false);
    } else {
      setLoadFailure(result);
    }
  }, [projectId]);

  useEffect(() => {
    void load();
  }, [load]);

  const data = view !== null && view.valid ? view.data : null;
  const doc = useMemo(() => (data !== null ? applyOps(data, ops) : null), [data, ops]);
  const report = { ops, problems, changes: ops.length };

  function clearEdits(): void {
    setOps([]);
    setProblems({});
  }

  const onEdit = useCallback(
    (edit: Edit) => {
      if (data === null) return;
      // Functional: two edits in one event (add a field, then mark it secret) each see the first.
      setOps((previous) => {
        if (edit.kind !== 'remove') return record(previous, ...opsFor(applyOps(data, previous), edit));
        // Removing a field that only exists as an unsaved secret: forget that write, there is nothing on disk to unset.
        const kept = forgetSecretWritesUnder(previous, pointerOf(edit.path));
        if (kept.length === previous.length) return record(previous, ...opsFor(applyOps(data, previous), edit));
        return valueAt(applyOps(data, kept), edit.path) === undefined ? kept : record(kept, ...opsFor(applyOps(data, kept), edit));
      });
    },
    [data],
  );
  const onProblem = useCallback((pointer: string, problem: string | null) => {
    setProblems((previous) => {
      if (problem === null) {
        if (!(pointer in previous)) return previous;
        return Object.fromEntries(Object.entries(previous).filter(([key]) => key !== pointer));
      }
      return previous[pointer] === problem ? previous : { ...previous, [pointer]: problem };
    });
  }, []);

  // Re-read the file when the tab comes back, unless that would discard something typed.
  useOnActivate(active, () => {
    if (report.changes === 0 && !saving && !creating) void load();
  });

  /** Reload on request: through the discard confirmation whenever there is something to lose. */
  function requestReload(): void {
    if (report.changes > 0) setConfirmReload(true);
    else void load(true);
  }

  changesNow.current = report.changes;
  useEffect(() => {
    onDirtyChange(report.changes);
  }, [report.changes, onDirtyChange]);
  const running = saving || creating ? 1 : 0;
  useEffect(() => {
    onRunningChange(running);
  }, [running, onRunningChange]);

  /** A write supersedes any read still in flight: its answer would overwrite the newer view and hash. */
  function supersedeLoads(): void {
    request.current += 1;
    setLoading(false);
  }

  async function create() {
    supersedeLoads();
    setCreating(true);
    setSaveFailure(null);
    const result = await window.devteam.credentialsLocalInit(projectId).catch(unreachable);
    setCreating(false);
    if (result.ok) {
      setView(result.data);
      setLoadFailure(null);
      toastResult(result, latestT.current('integrations.cred.toastCreated'), 'credentials-create');
    } else if (result.kind === 'conflict' && result.reason === CREDENTIALS_ALREADY_EXISTS) {
      await load();
    } else {
      setSaveFailure(result);
    }
  }

  async function save() {
    if (view === null || view.hash === null || report.ops.length === 0 || stale) return;
    supersedeLoads();
    setSaving(true);
    setSaveFailure(null);
    const result = await window.devteam.credentialsLocalPatch(projectId, view.hash, [...report.ops]).catch(unreachable);
    setSaving(false);
    if (result.ok) {
      setView(result.data);
      clearEdits();
      toastResult(result, latestT.current('integrations.cred.toastSaved'), 'credentials-save');
    } else if (result.kind === 'contract-breach' && result.reason === CREDENTIALS_SAVED_UNREADABLE) {
      // The write went through; only the answer was lost. Re-read rather than show a failed save.
      clearEdits();
      toastPartialFailure(latestT.current('integrations.cred.toastSavedUnreadable'), latestT.current('integrations.cred.toastReloaded'));
      await load();
    } else {
      if (isHashConflict(result)) setStale(true);
      setSaveFailure(result);
    }
  }

  /**
   * Copy one hidden value (ADR-0046). The main process puts it on the clipboard; this answer
   * carries only when it is cleared. Not offered over unsaved edits: a renamed or moved field's
   * pointer would no longer match the file the hash names.
   */
  async function copySecret(pointer: string): Promise<boolean> {
    // One copy at a time across the tab: the clipboard holds one value, and a second copy
    // racing the first would leave which one is on it to chance.
    if (view === null || view.hash === null || stale || copying.current) return false;
    copying.current = true;
    const result = await window.devteam
      .credentialsLocalCopySecret(projectId, view.hash, pointer)
      .catch(unreachable)
      .finally(() => {
        copying.current = false;
      });
    if (result.ok) {
      toastResult(result, latestT.current('integrations.cred.toastCopied', { seconds: result.data.clearsInSeconds }), 'credentials-copy');
      return true;
    }
    if (isHashConflict(result)) setStale(true);
    const refusal = productionRefusal(result, latestT.current);
    toastFailure(refusal !== null ? { ...result, message: `${refusal.title}. ${refusal.body}` } : result, 'credentials-copy');
    return false;
  }
  const copyBlocked =
    stale ? t('integrations.cred.copyStale') : report.changes > 0 ? t('integrations.cred.copyDirty') : null;

  /** List what would move (the CLI is the judge of what looks secret), then ask. Nothing moves yet. */
  async function reviewPlaintext(): Promise<void> {
    if (secureBlocked !== null || securing) return;
    setSecuring(true);
    setSecureFailure(null);
    setSecureNote(null);
    const result = await window.devteam.credentialsLocalSecureList(projectId).catch(unreachable);
    setSecuring(false);
    if (!result.ok) {
      setSecureFailure(result);
      return;
    }
    if (result.data.secrets.length === 0) {
      toastResult(result, latestT.current('integrations.cred.toastNoPlaintext'), 'credentials-secure');
      return;
    }
    if (result.data.secrets.length > CREDENTIALS_MAX_SECURE_POINTERS) {
      setSecureNote(result.data.secrets.length);
      return;
    }
    setSecureRequest({ found: result.data.secrets });
  }

  /** One field's "Secure now": the confirmation names just that field. */
  function secureOne(pointer: string): void {
    if (secureBlocked !== null) return;
    setSecureFailure(null);
    setSecureNote(null);
    setSecureRequest({ found: plaintext.filter((entry) => entry.pointer === pointer) });
  }

  function closeSecure(): void {
    setSecureRequest(null);
    setSecureFailure(null);
  }

  async function applySecure(): Promise<void> {
    if (secureRequest === null || secureRequest.found.length === 0 || secureGate.withheld) return;
    supersedeLoads();
    setSecuring(true);
    setSecureFailure(null);
    const result = await window.devteam
      .credentialsLocalSecureApply(projectId, secureRequest.found.map((entry) => entry.pointer))
      .catch(unreachable);
    setSecuring(false);
    if (result.ok) {
      setSecureRequest(null);
      setSecureNote(null);
      toastResult(result, latestT.current('integrations.cred.toastMoved'), 'credentials-secure');
      await load();
    } else {
      setSecureFailure(result);
    }
  }

  const gate = environment === null
    ? { withheld: true as const, reason: t('integrations.common.gateNotChecked') }
    : isWithheld(environment.withheld, CREDENTIALS_COMMANDS.patch);
  const plaintext = useMemo(() => (doc !== null ? plaintextSecrets(doc) : []), [doc]);
  const secureGate = environment === null
    ? { withheld: true as const, reason: t('integrations.common.gateNotChecked') }
    : isWithheld(environment.withheld, CREDENTIALS_COMMANDS.secure);
  const secureBlocked = secureGate.withheld
    ? t('integrations.cred.secureUnavailable', { reason: secureGate.reason })
    : stale
      ? t('integrations.cred.secureStale')
      : report.changes > 0
        ? t('integrations.cred.secureDirty')
        : null;
  const pendingSecrets = useMemo(() => pendingSecretPointers(ops), [ops]);
  const onForget = useCallback((pointer: string) => setOps((previous) => forgetSecretWrite(previous, pointer)), []);
  const saveRefusal = saveFailure !== null ? productionRefusal(saveFailure, t) : null;
  const secureRefusal = secureFailure !== null ? productionRefusal(secureFailure, t) : null;
  const hasProblems = Object.keys(report.problems).length > 0;
  const busy = saving || creating;
  const reloading = loading && view !== null;
  const status = hasProblems
    ? t(Object.keys(report.problems).length === 1 ? 'integrations.common.statusInvalidOne' : 'integrations.common.statusInvalidMany', {
        count: Object.keys(report.problems).length,
      })
    : report.changes > MAX_OPS
      ? t('integrations.cred.tooManyChanges', { count: report.changes, max: MAX_OPS })
      : t(report.changes === 1 ? 'integrations.cred.changesOne' : 'integrations.cred.changesMany', { count: report.changes });

  const header = (
    <div className="flex flex-wrap items-start justify-between gap-3">
      <div className="min-w-0 space-y-1">
        <h3 className="flex items-center gap-2 text-base font-semibold">
          <KeyRound className="size-4" aria-hidden="true" />
          {t('integrations.cred.headerTitle')}
        </h3>
        <p className="text-sm text-muted-foreground">{t('integrations.cred.headerBody')}</p>
        {view !== null ? <p className="break-all font-mono text-xs text-muted-foreground">{pathUnderRoot(view.path, project.path, '.dev-team-agents/credentials.local.json')}</p> : null}
      </div>
      <Button
        variant="outline"
        size="sm"
        disabled={loading || busy}
        onClick={requestReload}
      >
        <RefreshCw className={loading ? 'animate-spin motion-reduce:animate-none' : undefined} aria-hidden="true" />
        {t('integrations.common.reload')}
      </Button>
    </div>
  );

  if (view === null) {
    return (
      <div className="space-y-4">
        {header}
        {loading ? <Loading what="cred local show" /> : loadFailure !== null ? <Problem problem={loadFailure} /> : null}
      </div>
    );
  }

  return (
    <div className="space-y-4">
      {header}
      {loadFailure !== null ? <Problem problem={loadFailure} /> : null}

      {!view.exists ? (
        <div className="space-y-3 rounded-xl border border-dashed p-6">
          <p className="text-sm font-medium">{t('integrations.cred.noFile')}</p>
          <p className="text-sm text-muted-foreground">{t('integrations.cred.noFileBody')}</p>
          <WriteButton command={CREDENTIALS_COMMANDS.init} environment={environment} disabled={busy} onClick={() => void create()}>
            {creating ? t('integrations.cred.creating') : t('integrations.cred.create')}
          </WriteButton>
        </div>
      ) : !view.valid ? (
        <Alert variant="destructive">
          <FileWarning />
          <AlertTitle>{t('integrations.cred.invalidJson')}</AlertTitle>
          <AlertDescription>
            <p>
              {view.error?.message ?? t('integrations.cred.parseFallback')}
              {view.error?.line != null
                ? ` ${
                    view.error.column != null
                      ? t('integrations.cred.parseLineColumn', { line: view.error.line, column: view.error.column })
                      : t('integrations.cred.parseLine', { line: view.error.line })
                  }`
                : ''}
              . {t('integrations.cred.parseFix')}
            </p>
          </AlertDescription>
        </Alert>
      ) : (
        <>
          <p role="status" aria-live="polite" className="sr-only">
            {report.changes > 0 ? status : ''}
          </p>
          {plaintext.length > 0 ? (
            <Alert role="group" aria-label={t('integrations.cred.plaintextGroup')} variant={plaintext.some((entry) => entry.production) ? 'destructive' : 'default'}>
              <ShieldCheck />
              <AlertTitle>
                {t(plaintext.length === 1 ? 'integrations.cred.plaintextTitleOne' : 'integrations.cred.plaintextTitleMany', { count: plaintext.length })}
              </AlertTitle>
              <AlertDescription>
                <p>{t(plaintext.some((entry) => entry.production) ? 'integrations.cred.plaintextBodyProd' : 'integrations.cred.plaintextBody')}</p>
                <Button
                  variant="outline"
                  size="sm"
                  className="mt-2"
                  disabled={securing || busy || reloading || secureBlocked !== null}
                  aria-describedby={secureBlocked !== null ? 'credentials-secure-why' : undefined}
                  onClick={() => void reviewPlaintext()}
                >
                  {securing ? t('integrations.cred.checking') : t('integrations.cred.securePlaintext')}
                </Button>
                {secureBlocked !== null ? (
                  <p id="credentials-secure-why" className="mt-1 text-xs text-muted-foreground">
                    {secureBlocked}
                  </p>
                ) : null}
              </AlertDescription>
            </Alert>
          ) : null}
          {secureNote !== null ? (
            <Alert variant="destructive">
              <FileWarning />
              <AlertTitle>{t('integrations.cred.tooManyTitle')}</AlertTitle>
              <AlertDescription>
                <p>{t('integrations.cred.secureTooMany', { count: secureNote, max: CREDENTIALS_MAX_SECURE_POINTERS })}</p>
              </AlertDescription>
            </Alert>
          ) : null}
          {secureFailure !== null && secureRequest === null ? <Problem problem={secureFailure} /> : null}
          <fieldset disabled={reloading || stale} className="m-0 min-w-0 border-0 p-0" aria-busy={reloading || undefined}>
            {doc !== null ? (
              <CredentialsEditor
                doc={doc}
                disabled={busy || reloading || stale}
                onEdit={onEdit}
                onProblem={onProblem}
                onCopySecret={copySecret}
                copyBlocked={copyBlocked}
                onSecureNow={secureOne}
                secureBlocked={secureBlocked}
                pending={pendingSecrets}
                onForget={onForget}
              />
            ) : null}
          </fieldset>
        </>
      )}

      {saveFailure !== null ? (
        isHashConflict(saveFailure) ? (
          <Alert variant="destructive">
            <FileWarning />
            <AlertTitle>{t('integrations.cred.changedTitle')}</AlertTitle>
            <AlertDescription>
              <p>{t('integrations.cred.changedBody')}</p>
              <Button variant="outline" size="sm" className="mt-2" disabled={loading} onClick={requestReload}>
                {t('integrations.common.reload')}
              </Button>
            </AlertDescription>
          </Alert>
        ) : saveFailure.kind === 'conflict' && saveFailure.reason === undefined ? (
          <Alert variant="destructive">
            <FileWarning />
            <AlertTitle>{t('integrations.cred.busyTitle')}</AlertTitle>
            <AlertDescription>
              <p>{t('integrations.cred.busyBody')}</p>
            </AlertDescription>
          </Alert>
        ) : saveRefusal !== null ? (
          <Alert variant="destructive">
            <FileWarning />
            <AlertTitle>{saveRefusal.title}</AlertTitle>
            <AlertDescription>
              <p>{saveRefusal.body} {t('integrations.cred.editsKept')}</p>
            </AlertDescription>
          </Alert>
        ) : (
          <Problem problem={saveFailure} />
        )
      ) : null}

      {view.valid ? (
        <SaveBar
          dirtyCount={report.changes}
          invalid={Object.keys(report.problems).length}
          status={status}
          saving={saving}
          canSave={!saving && !reloading && !stale && report.ops.length > 0 && report.ops.length <= MAX_OPS && !hasProblems && !gate.withheld}
          withheld={gate.withheld ? gate.reason : stale ? t('integrations.cred.staleWithheld') : null}
          shortcut={false}
          label={t('integrations.cred.unsavedLabel')}
          onDiscard={() => {
            clearEdits();
            if (!stale) setSaveFailure(null);
          }}
          onSave={() => void save()}
        />
      ) : null}

      <Dialog open={secureRequest !== null} onOpenChange={(open) => (open || securing ? undefined : closeSecure())}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>
              {t(secureRequest?.found.length === 1 ? 'integrations.cred.moveOutTitleOne' : 'integrations.cred.moveOutTitleMany', {
                count: secureRequest?.found.length ?? 0,
              })}
            </DialogTitle>
            <DialogDescription>
              {t('integrations.cred.moveOutBody')}
            </DialogDescription>
          </DialogHeader>

          <DialogBody className="space-y-4">
            <ul className="space-y-1 text-sm" role="list">
              {secureRequest?.found.map((entry) => (
                <li key={entry.pointer} className="flex items-center justify-between gap-2">
                  <span className="break-all font-mono">{entry.pointer}</span>
                  {entry.production ? <span className="text-xs text-destructive">{t('integrations.cred.production')}</span> : null}
                </li>
              ))}
            </ul>
            {secureFailure !== null ? (
              secureRefusal !== null ? (
                <Alert variant="destructive">
                  <FileWarning />
                  <AlertTitle>{secureRefusal.title}</AlertTitle>
                  <AlertDescription>
                    <p>{secureRefusal.body} {t('integrations.cred.fileUnchanged')}</p>
                  </AlertDescription>
                </Alert>
              ) : (
                <Problem problem={secureFailure} />
              )
            ) : null}
          </DialogBody>

          <DialogFooter>
            <Button variant="outline" disabled={securing} onClick={closeSecure}>
              {t('integrations.cred.cancel')}
            </Button>
            <Button disabled={securing || secureGate.withheld} onClick={() => void applySecure()}>
              {securing ? t('integrations.cred.moving') : t('integrations.cred.moveOut')}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <Dialog open={confirmReload} onOpenChange={setConfirmReload}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{t('integrations.cred.discardReloadTitle')}</DialogTitle>
            <DialogDescription>
              {t(report.changes === 1 ? 'integrations.cred.discardReloadOne' : 'integrations.cred.discardReloadMany', { count: report.changes })}
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="outline" onClick={() => setConfirmReload(false)}>
              {t('integrations.common.keepEditing')}
            </Button>
            <Button
              variant="destructive"
              onClick={() => {
                setConfirmReload(false);
                clearEdits();
                void load(true);
              }}
            >
              {t('integrations.cred.discardReload')}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
