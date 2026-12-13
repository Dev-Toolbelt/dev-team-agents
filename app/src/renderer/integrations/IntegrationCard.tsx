import { useEffect, useId, useMemo, useState } from 'react';
import { CheckCircle2, CircleAlert, Info } from 'lucide-react';

import { Button } from '@/components/ui/button';
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { Hint } from '@/components/ui/tooltip';
import type { EnvironmentReport, IntegrationTestResult, IntegrationView, OperationResult, ProjectId } from '../../shared/api.js';
import { Badge } from '@/components/ui/badge';
import { cn } from '@/lib/utils';
import { gateFor } from '../cards/gate.js';
import { StatusFacts } from '../cards/StatusFacts.js';
import { Problem } from '../Problem.js';
import { SaveBar } from '../SaveBar.js';
import { unreachable, useAction } from '../useOperation.js';
import { INTEGRATION_COMMANDS } from '../writeActionGating.js';
import { FieldRow } from './FieldRow.js';
import { IntegrationDialog } from './IntegrationDialog.js';
import { IntegrationLogo } from './IntegrationLogo.js';
import { changedValues, fieldStates, standingOf, type FieldDrafts } from './model.js';
import { TokenInput } from './TokenInput.js';
import { formatMoment, regionalLocale } from '../i18n/format.js';
import { useT } from '../i18n/LanguageProvider.js';
import { Slot } from '../git/Slot.js';

export type IntegrationMode = 'account' | 'project';

/** What the card last saved, kept as a fact so it reads in the language shown now. */
type Saved = { readonly kind: 'settings' } | { readonly kind: 'project'; readonly count: number } | { readonly kind: 'prepared' } | { readonly kind: 'disconnected' };

type Failure = Extract<OperationResult<never>, { ok: false }>;

function preparationPaths(details: Failure['details']): readonly string[] {
  const paths = details?.['paths'];
  if (!Array.isArray(paths)) return [];
  return paths
    .filter((path): path is string => typeof path === 'string' && path.length > 0 && path.length <= 240 && Array.from(path).every((character) => character.charCodeAt(0) >= 0x20))
    .slice(0, 5);
}

function PreparationProblem({ problem }: { problem: Failure }) {
  const t = useT();
  const paths = preparationPaths(problem.details);
  const advice = problem.reason === 'dirty_worktree'
    ? t('integrations.card.prepareConflictDirty')
    : problem.reason === 'path_collision'
      ? t('integrations.card.prepareConflictPath')
      : problem.reason === 'diverged'
        ? t('integrations.card.prepareConflictDiverged')
        : problem.reason === 'origin_mismatch'
          ? t('integrations.card.prepareConflictOrigin')
          : null;
  return (
    <div className="space-y-2">
      <Problem problem={problem} />
      {advice !== null ? <p className="text-sm text-muted-foreground">{advice}</p> : null}
      {paths.length > 0 ? (
        <div className="text-sm text-muted-foreground">
          <p>{t('integrations.card.prepareConflictPaths')}</p>
          <ul className="list-inside list-disc font-mono text-xs">
            {paths.map((path) => <li key={path}>{path}</li>)}
          </ul>
        </div>
      ) : null}
    </div>
  );
}
/** A project save is a run of config writes; it stops at the first failure and says which keys landed. */
interface WriteOutcome {
  readonly applied: readonly string[];
  readonly prepared: boolean;
  readonly view: IntegrationView | null;
  readonly failed: { readonly key: string; readonly problem: Failure } | null;
}

/**
 * The account facts a project's readout keeps, by integration: the ones that say who is
 * signed in. Token scopes, rate limits and the site belong to the account screen.
 */
const PROJECT_ACCOUNT_FACTS: Readonly<Record<string, readonly string[]>> = {
  cloudflare: ['Token owner', 'Account ID'],
  github: ['Name'],
  jira: ['Account', 'Email'],
};

/** A timestamp in the reader's locale; the ISO value stays machine-readable in the element. */
function CheckedAt({ iso }: { iso: string }) {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return <time dateTime={iso}>{iso}</time>;
  return (
    <time dateTime={iso} title={iso}>
      {formatMoment(date, regionalLocale(), { dateStyle: 'medium', timeStyle: 'short' })}
    </time>
  );
}

const GOOD = 'flex items-center gap-2 rounded-md border border-green-600 bg-green-50 px-3 py-2 text-sm text-green-900 dark:border-green-500 dark:bg-green-950 dark:text-green-200';
const BAD = 'flex items-center gap-2 rounded-md border border-amber-500/60 px-3 py-2 text-sm text-amber-800 dark:text-amber-300';

/**
 * One integration, drawn from its `IntegrationView` alone — nothing here knows an integration
 * by name. `account` mode is the top-level tab: the write-only token, account fields, Test
 * connection and Disconnect. `project` mode is the project tab: the account standing read-only
 * and the project-scope fields, each written with `integration config set/unset`.
 *
 * Edits are staged in drafts and written only by this card's Save. Every write answers with the
 * updated view, which goes back to the screen through `onView`; nothing re-reads the list.
 */
export function IntegrationCard({
  mode,
  projectId,
  view,
  environment,
  onView,
  onDirtyChange,
  onRunningChange,
  open,
  onOpenChange,
  onConnectAccount,
}: {
  mode: IntegrationMode;
  projectId: ProjectId | null;
  view: IntegrationView;
  environment: EnvironmentReport | null;
  onView: (view: IntegrationView) => void;
  onDirtyChange: (name: string, count: number) => void;
  onRunningChange: (name: string, count: number) => void;
  open: boolean;
  onOpenChange: (name: string, open: boolean) => void;
  /** Project mode: take the person to the account tab to connect. */
  onConnectAccount?: (() => void) | undefined;
}) {
  const t = useT();
  const uid = useId();
  const name = view.name;
  const isAccount = mode === 'account';
  const [drafts, setDrafts] = useState<FieldDrafts>({});
  const [token, setToken] = useState('');
  const [replacing, setReplacing] = useState(false);
  const [confirmDisconnect, setConfirmDisconnect] = useState(false);
  const [lastTest, setLastTest] = useState<IntegrationTestResult | null>(null);
  const [saved, setSaved] = useState<Saved | null>(null);
  const [warning, setWarning] = useState<string | null>(null);
  const [partial, setPartial] = useState<WriteOutcome['failed']>(null);

  const connector = useAction(
    (fields: Record<string, string>, secret: string | null) => window.devteam.integrationConnect(name, fields, secret, projectId),
  );
  const tester = useAction(() => window.devteam.integrationTest(name, projectId));
  const disconnector = useAction(() => window.devteam.integrationDisconnect(name, false));
  const prepareIntegration = (key: string, value: string) =>
    window.devteam.integrationPrepare?.(name, key, value, projectId) ?? Promise.resolve(unreachable(new Error('integration prepare is unavailable')));
  const preparer = useAction(prepareIntegration);
  const writer = useAction(async (changes: Record<string, string>): Promise<WriteOutcome> => {
    let last: IntegrationView | null = null;
    const applied: string[] = [];
    let prepared = false;
    const preparable = new Set(view.fields.filter((field) => field.prepare).map((field) => field.key));
    const orderedChanges = Object.entries(changes).sort(([left], [right]) => Number(preparable.has(right)) - Number(preparable.has(left)));
    for (const [key, value] of orderedChanges) {
      const result = await (value !== '' && preparable.has(key)
        ? prepareIntegration(key, value)
        : value === ''
          ? window.devteam.integrationConfigUnset(name, key, projectId)
          : window.devteam.integrationConfigSet(name, key, value, projectId)
      ).catch(unreachable);
      if (!result.ok) return { applied, prepared, view: last, failed: { key, problem: result } };
      last = result.data.integration;
      applied.push(key);
      prepared ||= value !== '' && preparable.has(key);
    }
    return { applied, prepared, view: last, failed: null };
  });

  const states = useMemo(() => fieldStates(view, mode, drafts, t), [view, mode, drafts, t]);
  const changes = useMemo(() => changedValues(states), [states]);
  const changedCount = Object.keys(changes).length;
  const tokenTyped = isAccount && token !== '';
  const dirtyCount = changedCount + (tokenTyped ? 1 : 0);
  const invalid = states.filter((state) => state.error !== null).length;
  const hasPreparationChange = !isAccount && states.some((state) => state.field.prepare && state.field.key in changes && changes[state.field.key] !== '');
  const hasLegacyRepositoryChange = !isAccount && states.some(
    (state) => state.field.key === 'repository' && state.field.prepare === undefined && state.field.key in changes && changes[state.field.key] !== '',
  );

  useEffect(() => {
    onDirtyChange(name, dirtyCount);
    return () => onDirtyChange(name, 0);
  }, [name, dirtyCount, onDirtyChange]);

  const preparing = preparer.state.phase === 'pending' || (writer.state.phase === 'pending' && hasPreparationChange);
  const saving = connector.state.phase === 'pending' || writer.state.phase === 'pending' || preparing;
  const testing = tester.state.phase === 'pending';
  const disconnecting = disconnector.state.phase === 'pending';
  const running = saving || testing || disconnecting;
  useEffect(() => {
    onRunningChange(name, running ? 1 : 0);
    return () => onRunningChange(name, 0);
  }, [name, running, onRunningChange]);

  const preparedField = !isAccount && dirtyCount === 0 ? states.find((state) => state.field.prepare && state.display.trim() !== '') : undefined;
  const legacyRepositoryField = !isAccount && dirtyCount === 0 ? states.find((state) => state.field.key === 'repository' && state.field.prepare === undefined && state.display.trim() !== '') : undefined;
  const prepareGate = gateFor(environment, [INTEGRATION_COMMANDS.prepare], t);
  const saveGate = hasLegacyRepositoryChange
    ? { withheld: true as const, reason: t('integrations.card.prepareDescriptorRequired') }
    : gateFor(
    environment,
    isAccount
      ? [INTEGRATION_COMMANDS.connect]
      : hasPreparationChange
        ? [INTEGRATION_COMMANDS.prepare, INTEGRATION_COMMANDS.configSet, INTEGRATION_COMMANDS.configUnset]
        : [INTEGRATION_COMMANDS.configSet, INTEGRATION_COMMANDS.configUnset],
      t,
    );
  const testGate = gateFor(environment, [INTEGRATION_COMMANDS.test], t);
  const disconnectGate = gateFor(environment, [INTEGRATION_COMMANDS.disconnect], t);

  // The stored token is bound to the origin of the field(s) the descriptor marks `binds_token`:
  // changing one, or an origin that already changed under it, means the old token must not
  // travel to the new address. Other account fields save without it, as on the CLI.
  const staleToken = view.auth.stale;
  const bindingChanged = states.some((state) => state.field.binds_token && state.field.key in changes);
  const retypeToken = isAccount && view.auth.has_token && !tokenTyped && (staleToken || bindingChanged);
  const needsToken = isAccount && !view.auth.has_token && !tokenTyped;
  const projectUnbound = !isAccount && view.project === null;
  const projectAccountUnavailable = !isAccount && (!view.connected || staleToken);
  const projectAccountReason = projectAccountUnavailable
    ? t(staleToken ? 'integrations.card.notConnectedStale' : 'integrations.card.notConnected', { title: view.title })
    : null;
  const canSave = dirtyCount > 0 && invalid === 0 && !needsToken && !retypeToken && !saveGate.withheld && (!hasPreparationChange || !projectAccountUnavailable) && !running && !projectUnbound;
  const canPrepare = preparedField !== undefined && !prepareGate.withheld && !projectAccountUnavailable && !running && !projectUnbound;
  const prepareWithheldReason = projectAccountReason ?? (prepareGate.withheld ? t('integrations.common.withheld', { reason: prepareGate.reason }) : null);
  const partialPreparation = partial !== null && view.fields.some((field) => field.key === partial.key && field.prepare);
  const status =
    invalid > 0
      ? t(invalid === 1 ? 'integrations.common.statusInvalidOne' : 'integrations.common.statusInvalidMany', { count: invalid })
      : needsToken
        ? t('integrations.card.needsToken')
        : retypeToken
          ? t('integrations.card.retypeToken')
          : dirtyCount > 0
            ? t(dirtyCount === 1 ? 'integrations.common.unsavedOne' : 'integrations.common.unsavedMany', { count: dirtyCount })
            : '';

  const lastSave = isAccount ? (connector.state.phase === 'done' ? connector.state.result : null) : null;
  const lastTestRun = tester.state.phase === 'done' ? tester.state.result : null;
  const lastDisconnect = disconnector.state.phase === 'done' ? disconnector.state.result : null;

  function reportTest(result: IntegrationTestResult) {
    setLastTest(result);
  }

  async function save() {
    if (!canSave) return;
    setSaved(null);
    setWarning(null);
    setPartial(null);
    setLastTest(null);
    if (isAccount) {
      // The token leaves state the moment it is submitted, whether or not the write succeeds.
      const secret = tokenTyped ? token : null;
      setToken('');
      setReplacing(false);
      const result = await connector.run(changes, secret);
      if (!result.ok) return;
      setDrafts({});
      onView(result.data.integration);
      reportTest(result.data.test);
      setSaved({ kind: 'settings' });
      setWarning(result.data.warning);
      return;
    }
    const outcome = await writer.run(changes);
    if (outcome.view !== null) onView(outcome.view);
    setDrafts((previous) => Object.fromEntries(Object.entries(previous).filter(([key]) => !outcome.applied.includes(key))));
    if (outcome.failed !== null) setPartial(outcome.failed);
    else setSaved(outcome.prepared ? { kind: 'prepared' } : { kind: 'project', count: outcome.applied.length });
  }

  async function test() {
    setSaved(null);
    setLastTest(null);
    const result = await tester.run();
    if (!result.ok) return;
    onView(result.data.integration);
    reportTest(result.data.test);
  }

  async function prepare() {
    if (!canPrepare || preparedField === undefined) return;
    setSaved(null);
    setPartial(null);
    const result = await preparer.run(preparedField.field.key, preparedField.display.trim());
    if (!result.ok) return;
    onView(result.data.integration);
    setSaved({ kind: 'prepared' });
  }

  async function disconnect() {
    setConfirmDisconnect(false);
    setSaved(null);
    setLastTest(null);
    const result = await disconnector.run();
    if (!result.ok) return;
    setToken('');
    setReplacing(false);
    onView(result.data.integration);
    setSaved({ kind: 'disconnected' });
  }

  function discard() {
    setDrafts({});
    setToken('');
    setReplacing(false);
    setPartial(null);
    setSaved(null);
  }

  const reasonFor = (gate: ReturnType<typeof gateFor>) => (gate.withheld ? t('integrations.common.withheld', { reason: gate.reason }) : null);
  const testReason =
    reasonFor(testGate) ??
    (!view.auth.has_token ? t('integrations.card.connectFirst') : dirtyCount > 0 ? t('integrations.common.saveOrDiscard') : null);
  const removeReason = reasonFor(disconnectGate) ?? (dirtyCount > 0 ? t('integrations.common.saveOrDiscard') : null);
  const standing = standingOf(view, t);
  const savedText =
    saved === null
      ? null
      : saved.kind === 'settings'
        ? t('integrations.card.settingsSaved')
        : saved.kind === 'project'
          ? t(saved.count === 1 ? 'integrations.common.projectSavedOne' : 'integrations.common.projectSavedMany', { count: saved.count })
          : saved.kind === 'prepared'
            ? t('integrations.card.projectPrepared')
          : t('integrations.card.disconnected', { title: view.title });
  const shownResult = lastTest;
  const accountReadout = view.status.checked_at !== null || view.status.facts.length > 0 || view.status.summary !== '';
  // In a project, the account is only identified, not managed: the summary ("Signed in as …")
  // and the facts that name the person, on one line. An integration this map does not know
  // keeps every fact rather than losing one silently.
  const projectFacts = PROJECT_ACCOUNT_FACTS[name];
  const shownFacts =
    isAccount || projectFacts === undefined ? view.status.facts : view.status.facts.filter((fact) => projectFacts.includes(fact.label));
  const settingsNotes = projectUnbound || (!isAccount && view.project_problem !== null);

  const notices = (
    <p aria-live="polite" className="sr-only">
      {preparing ? t('integrations.card.preparingLive') : saving ? t('integrations.card.savingLive') : testing ? t('integrations.card.testingLive') : disconnecting ? t('integrations.card.disconnectingLive') : status}
    </p>
  );

  const testButton = (
    <Button variant="outline" size="sm" disabled={testReason !== null || running} onClick={() => void test()}>
      {testing ? t('integrations.card.testing') : t('integrations.card.test')}
    </Button>
  );
  const disconnectButton = (
    <Button
      variant="outline"
      size="sm"
      disabled={removeReason !== null || !view.auth.has_token || running}
      onClick={() => setConfirmDisconnect(true)}
    >
      {t('integrations.card.disconnect')}
    </Button>
  );

  return (
    <li data-integration={name} className="min-w-0">
      <section aria-labelledby={`${uid}-title`} className="relative flex h-full flex-col gap-3 rounded-xl border bg-card p-4 text-card-foreground shadow-sm transition-colors hover:bg-muted/50 has-[button:focus-visible]:ring-[3px] has-[button:focus-visible]:ring-ring/50">
        <div className="flex items-start justify-between gap-2">
          <span className="flex size-10 shrink-0 items-center justify-center rounded-lg border bg-muted/40">
            <IntegrationLogo name={name} />
          </span>
          <Badge variant={standing.variant} className={cn('font-normal', standing.className)}>
            {standing.label}
          </Badge>
        </div>
        <div className="min-w-0 space-y-1">
          <h3 id={`${uid}-title`} className="font-semibold">
            <button
              type="button"
              className="text-left outline-none after:absolute after:inset-0 after:rounded-xl after:content-['']"
              aria-haspopup="dialog"
              aria-label={t('integrations.card.openSettings', { title: view.title })}
              onClick={() => onOpenChange(name, true)}
            >
              {view.title}
            </button>
          </h3>
          <p className="line-clamp-3 text-sm text-muted-foreground">{view.description}</p>
        </div>
        {notices}
      </section>
      <IntegrationDialog
        open={open}
        onClose={() => onOpenChange(name, false)}
        title={view.title}
        icon={<IntegrationLogo name={name} />}
        description={view.description}
        standing={standing}
        dirtyCount={dirtyCount}
        running={running}
        onDiscard={discard}
      >
      <div className="space-y-2 border-t px-5 py-4">
        <h4 className="text-sm font-medium">{isAccount ? t('integrations.card.connection') : t('integrations.card.account')}</h4>
        {accountReadout ? (
          <StatusFacts
            summary={view.status.summary}
            facts={shownFacts}
            inline={!isAccount}
            summaryTone={!isAccount && view.status.state === 'connected' && !staleToken ? 'positive' : null}
          />
        ) : null}
        {isAccount && view.status.checked_at !== null ? (
          <p className="text-xs text-muted-foreground">
            <Slot text={t('integrations.card.lastChecked')} slots={{ time: <CheckedAt iso={view.status.checked_at} /> }} />
          </p>
        ) : null}
        {isAccount && staleToken ? (
          <div className={BAD} role="status">
            <CircleAlert className="size-4 shrink-0" aria-hidden="true" />
            <span>{t('integrations.card.staleAddress')}</span>
          </div>
        ) : null}
        {isAccount ? (
          <p className="flex items-start gap-2 text-xs text-muted-foreground">
            <Info className="mt-0.5 size-3.5 shrink-0" aria-hidden="true" />
            <span>{t('integrations.card.appliesToAll')}</span>
          </p>
        ) : null}
        {!isAccount && (!view.connected || staleToken) ? (
          <div className={BAD} role="status">
            <CircleAlert className="size-4 shrink-0" aria-hidden="true" />
            <span className="flex-1">
              {t(staleToken ? 'integrations.card.notConnectedStale' : 'integrations.card.notConnected', { title: view.title })}
            </span>
            {onConnectAccount !== undefined ? (
              <Button variant="outline" size="sm" onClick={onConnectAccount}>
                {t('integrations.card.openIntegrations')}
              </Button>
            ) : null}
          </div>
        ) : null}
        {isAccount && shownResult !== null ? (
          <div role="status" className={shownResult.ok ? GOOD : BAD}>
            {shownResult.ok ? <CheckCircle2 className="size-4 shrink-0" aria-hidden="true" /> : <CircleAlert className="size-4 shrink-0" aria-hidden="true" />}
            {shownResult.summary}
          </div>
        ) : null}
        {lastTestRun !== null && !lastTestRun.ok ? <Problem problem={lastTestRun} /> : null}
        {lastDisconnect !== null && !lastDisconnect.ok ? <Problem problem={lastDisconnect} /> : null}
        {isAccount && testGate.withheld ? (
          <p className="text-xs text-muted-foreground">{t('integrations.card.testUnavailable', { reason: testGate.reason })}</p>
        ) : null}
      </div>

      <div className="border-t">
        {isAccount || settingsNotes ? (
          <div className="px-5 pt-4">
            {isAccount ? <h4 className="text-sm font-medium">{t('integrations.card.accountSettings')}</h4> : null}
            {projectUnbound ? <p className="pt-1 text-xs text-muted-foreground">{t('integrations.card.notBound')}</p> : null}
            {!isAccount && view.project_problem !== null ? (
              <div className={`${BAD} mt-2`} role="status">
                <CircleAlert className="size-4 shrink-0" aria-hidden="true" />
                <span>{t('integrations.card.projectProblem', { problem: view.project_problem })}</span>
              </div>
            ) : null}
          </div>
        ) : null}
        <fieldset disabled={running} aria-busy={saving} className="min-w-0 divide-y px-5">
          <legend className="sr-only">
            {t(isAccount ? 'integrations.card.legendAccount' : 'integrations.card.legendProject', { title: view.title })}
          </legend>
          {isAccount ? (
            <TokenInput
              id={`${uid}-token`}
              auth={view.auth}
              value={token}
              replacing={replacing}
              disabled={running}
              onChange={setToken}
              onReplace={() => setReplacing(true)}
              onCancelReplace={() => {
                setToken('');
                setReplacing(false);
              }}
              onRemove={() => setConfirmDisconnect(true)}
              removeDisabledReason={removeReason}
            />
          ) : null}
          {states.map((state) => (
            <FieldRow
              key={state.field.key}
              idPrefix={`${uid}-f`}
              state={state}
              disabled={running || projectUnbound}
              detected={isAccount ? undefined : view.detected[state.field.key]}
              loadOptions={isAccount ? undefined : (kind) => window.devteam.integrationResources(name, kind, projectId)}
              loadDisabledReason={projectAccountUnavailable ? t('integrations.card.connectAccountFirst') : null}
              onDraft={(value) => {
                setSaved(null);
                setDrafts((previous) => ({ ...previous, [state.field.key]: value }));
              }}
              stacked={!isAccount}
              onUndo={() => setDrafts((previous) => Object.fromEntries(Object.entries(previous).filter(([key]) => key !== state.field.key)))}
            />
          ))}
        </fieldset>
        <div className="space-y-2 px-5 pb-2">
          {savedText !== null ? (
            <div role="status" className={GOOD}>
              <CheckCircle2 className="size-4 shrink-0" aria-hidden="true" />
              {savedText}
            </div>
          ) : null}
          {warning !== null ? (
            <div role="alert" className={BAD}>
              <CircleAlert className="size-4 shrink-0" aria-hidden="true" />
              {warning}
            </div>
          ) : null}
          {lastSave !== null && !lastSave.ok ? <Problem problem={lastSave} /> : null}
          {partial !== null ? (
            <div className="space-y-2">
              <p className="text-sm">
                <Slot text={t('integrations.common.partialUnsaved')} slots={{ key: <span className="font-medium">{partial.key}</span> }} />
              </p>
              {partialPreparation ? <PreparationProblem problem={partial.problem} /> : <Problem problem={partial.problem} />}
            </div>
          ) : null}
          {preparer.state.phase === 'done' && !preparer.state.result.ok ? <PreparationProblem problem={preparer.state.result} /> : null}
        </div>
        {!isAccount && preparedField !== undefined ? (
          <div className="flex items-center justify-end px-5 pb-3">
            {prepareWithheldReason !== null ? (
              <Hint content={prepareWithheldReason}>
                <span className="inline-flex">
                  <Button variant="outline" size="sm" disabled>
                    {t('integrations.card.prepareProject')}
                  </Button>
                </span>
              </Hint>
            ) : (
              <Button variant="outline" size="sm" disabled={!canPrepare} onClick={() => void prepare()}>
                {preparing ? t('integrations.card.preparing') : t('integrations.card.prepareProject')}
              </Button>
            )}
          </div>
        ) : null}
        {!isAccount && legacyRepositoryField !== undefined ? (
          <div className="flex items-center justify-end px-5 pb-3">
            <Hint content={t('integrations.card.prepareDescriptorRequired')}>
              <span className="inline-flex">
                <Button variant="outline" size="sm" disabled>
                  {t('integrations.card.prepareProject')}
                </Button>
              </span>
            </Hint>
          </div>
        ) : null}
        <SaveBar
          inline
          sticky
          shortcut={false}
          label={t('integrations.common.unsavedLabel', { title: view.title })}
          dirtyCount={dirtyCount}
          invalid={invalid}
          status={status}
          saving={saving}
          {...(hasPreparationChange ? { savingLabel: t('integrations.card.preparing') } : {})}
          canSave={canSave}
          withheld={projectAccountReason ?? (saveGate.withheld ? saveGate.reason : null)}
          onDiscard={discard}
          onSave={() => void save()}
        />
      </div>

      {isAccount ? (
        <div className="flex flex-wrap items-center gap-2 border-t px-5 py-3">
          {testReason !== null ? (
            <Hint content={testReason}>
              <span className="inline-flex">{testButton}</span>
            </Hint>
          ) : (
            testButton
          )}
          {removeReason !== null && view.auth.has_token ? (
            <Hint content={removeReason}>
              <span className="inline-flex">{disconnectButton}</span>
            </Hint>
          ) : (
            disconnectButton
          )}
        </div>
      ) : null}

      <Dialog open={confirmDisconnect} onOpenChange={setConfirmDisconnect}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{t('integrations.card.disconnectTitle', { title: view.title })}</DialogTitle>
            <DialogDescription>
              {t('integrations.card.disconnectBody')}
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="outline" onClick={() => setConfirmDisconnect(false)}>
              {t('integrations.card.keepConnected')}
            </Button>
            <Button variant="destructive" onClick={() => void disconnect()}>
              {t('integrations.card.disconnect')}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
      </IntegrationDialog>
    </li>
  );
}
