import { useCallback, useEffect, useId, useMemo, useRef, useState } from 'react';
import { AlertTriangle, CheckCircle2, ExternalLink, GitBranch, Info, Loader2 } from 'lucide-react';

import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Switch } from '@/components/ui/switch';
import { Hint } from '@/components/ui/tooltip';
import { Dialog, DialogBody, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import type {
  EnvironmentReport,
  PluginConfigProblem,
  PluginConfigUpdateReport,
  PluginReconciliation,
  PluginRequirement,
  PluginView,
  ToolsReport,
  ProjectRecord,
} from '../../shared/api.js';
import { createTranslator, type Translate } from '../../shared/i18n/index.js';
import { addToPathText, offPathBinDir, pathNoticeCount } from '../../shared/toolsSummary.js';
import { Slot } from '../git/Slot.js';
import { translatedLinkLabel } from './linkLabel.js';
import { useT } from '../i18n/LanguageProvider.js';
import { Problem } from '../Problem.js';
import { SaveBar } from '../SaveBar.js';
import { useAction } from '../useOperation.js';
import { PLUGIN_COMMANDS, GLOBAL_PLUGIN_COMMANDS } from '../writeActionGating.js';
import type { Standing } from '../cards/CardShell.js';
import { gateFor } from '../cards/gate.js';
import { StatusFacts } from '../cards/StatusFacts.js';
import { ActionRow, type ProposalNotice } from './ActionRow.js';
import { ConfigField } from './ConfigField.js';
import { draftBatch, fieldDraftState, proposalToDrafts, type Drafts } from './drafts.js';

/** The one badge a card leads with. Missing requirements outrank everything: nothing else can be acted on. */
export function standingOf(plugin: PluginView, t: Translate = createTranslator('en')): Standing {
  if (!plugin.ready) return { label: t('integrations.plugin.standingMissing'), variant: 'destructive' };
  if (!plugin.enabled) return { label: t('integrations.plugin.standingDisabled'), variant: 'secondary' };
  if (!plugin.configured) {
    return { label: t('integrations.plugin.standingNeedsSetup'), variant: 'outline', className: 'border-amber-500/60 text-amber-800 dark:text-amber-300' };
  }
  return { label: t('integrations.plugin.standingEnabled'), variant: 'outline', className: 'border-green-600 text-green-800 dark:text-green-300' };
}

/**
 * One plugin, drawn from its `PluginView` alone: standing, requirements, the enable switch,
 * a config form from `config_fields`, the status facts, and a button per action. Nothing in
 * here knows a plugin by name.
 *
 * Config edits are staged in `drafts` and written only by this card's Save, in one batch.
 * An `output: "config"` action fills the same drafts — it proposes, a person saves.
 */
export function PluginCard({
  projectId,
  scope = 'project',
  plugin,
  environment,
  refreshing,
  reloadFailed,
  listVersion,
  onChanged,
  onDirtyChange,
  onRunningChange,
  open,
  onOpenChange,
  lockedReason,
}: {
  projectId: ProjectRecord['project_id'] | null;
  /** Global plugins are configured once on this machine and apply to every bound project. */
  scope?: 'project' | 'global';
  plugin: PluginView;
  environment: EnvironmentReport | null;
  /** The list is being re-read; see the reload effect below. */
  refreshing: boolean;
  /** The last re-read of the list failed; the card is still drawn from the previous list. */
  reloadFailed: boolean;
  /** Bumped each time a re-read of the list finishes, whether it succeeded or not. */
  listVersion: number;
  /** A write landed (or an action ran) — re-read the list. */
  onChanged: () => void;
  onDirtyChange: (name: string, count: number) => void;
  onRunningChange: (name: string, count: number) => void;
  /** Whether the details are shown; owned by the screen so it survives list reloads. */
  open: boolean;
  onOpenChange: (name: string, open: boolean) => void;
  /** Why the card cannot collapse right now (unsaved edits, a running action), or null. */
  lockedReason: string | null;
}) {
  const t = useT();
  const uid = useId();
  const [installVersion, setInstallVersion] = useState<number | null>(null);
  const [reconciliation, setReconciliation] = useState<PluginReconciliation | null>(null);
  const [reconciliationChoice, setReconciliationChoice] = useState<boolean | null>(null);
  const titleId = `${uid}-title`;
  const [drafts, setDrafts] = useState<Drafts>({});
  const [awaiting, setAwaiting] = useState<{ written: ReadonlySet<string>; snapshot: Drafts; before: PluginView; version: number } | null>(null);
  const [saved, setSaved] = useState<PluginConfigUpdateReport | null>(null);
  const [toggleNote, setToggleNote] = useState<'seeded' | 'on' | 'off' | null>(null);
  const [installNotice, setInstallNotice] = useState<RequirementInstallResult | null>(null);
  // What the last install was asked for (undefined: the plugin-level one), so a retry repeats it.
  const [attempted, setAttempted] = useState<PluginRequirement | undefined>(undefined);
  // Set only by "Try again", whose button unmounts while the install it started runs.
  const retryFocus = useRef(false);
  const retryButton = useRef<HTMLButtonElement>(null);
  const readyStatus = useRef<HTMLParagraphElement>(null);
  // Outlives the reload that finds the binary: the list cannot say whether the agent will find it.
  const [offPath, setOffPath] = useState<{ readonly dir: string; readonly count: number } | null>(null);
  // Outlives the reload too: the plugin view says nothing about the provider files.
  const [configProblems, setConfigProblems] = useState<readonly PluginConfigProblem[]>([]);
  // The write landed but the list that would confirm it did not arrive: the drafts stay, as
  // the values that were written, until a list that actually arrives replaces them.
  const [unconfirmed, setUnconfirmed] = useState(false);
  const runningActions = useRef(new Set<string>());
  const [runningActionCount, setRunningActionCount] = useState(0);
  const actionRunning = useCallback(
    (actionId: string, running: boolean) => {
      if (running) runningActions.current.add(actionId);
      else runningActions.current.delete(actionId);
      setRunningActionCount(runningActions.current.size);
      onRunningChange(plugin.name, runningActions.current.size);
    },
    [plugin.name, onRunningChange],
  );
  useEffect(() => () => onRunningChange(plugin.name, 0), [plugin.name, onRunningChange]);

  useEffect(() => {
    if (installNotice === null || installNotice.ok) return;
    if (plugin.requirements.some((requirement) => requirement.binary === installNotice.binary && requirement.found)) {
      setInstallNotice(null);
    }
  }, [installNotice, plugin.requirements]);

  const toggler = useAction((enabled: boolean) => scope === 'global' ? window.devteam.setGlobalPluginEnabled!(plugin.name, enabled) : window.devteam.setPluginEnabled(projectId!, plugin.name, enabled));
  const installer = useAction((requirement?: string) => {
    if (scope === 'global') return window.devteam.installGlobalPlugin!(plugin.name);
    return requirement === undefined
      ? window.devteam.installPlugin!(projectId!, plugin.name)
      : window.devteam.installPlugin!(projectId!, plugin.name, requirement);
  });
  const opener = useAction((url: string) => scope === 'global' ? window.devteam.openGlobalPluginLink!(plugin.name, url) : window.devteam.openPluginLink!(projectId!, plugin.name, url));
  const saver = useAction((changes: Parameters<typeof window.devteam.updatePluginConfig>[2]) =>
    scope === 'global' ? window.devteam.updateGlobalPluginConfig!(plugin.name, changes) : window.devteam.updatePluginConfig(projectId!, plugin.name, changes),
  );

  const batch = useMemo(() => draftBatch(plugin.config_fields, plugin.config, drafts, t), [plugin.config_fields, plugin.config, drafts, t]);
  // Values already written are not "unsaved", even while the form still shows them as drafts;
  // an edit made since (a different draft) still is.
  const unsavedKeys =
    awaiting === null
      ? batch.dirtyKeys
      : batch.dirtyKeys.filter((key) => !(awaiting.written.has(key) && drafts[key] === awaiting.snapshot[key]));
  const unsavedCount = unsavedKeys.length;

  useEffect(() => {
    onDirtyChange(plugin.name, unsavedCount);
    return () => onDirtyChange(plugin.name, 0);
  }, [plugin.name, unsavedCount, onDirtyChange]);

  // A saved draft is dropped only once the reload has brought the value back from the CLI, so
  // the form never flashes the old value between the save and the reload. A reload that
  // finished without changing anything (it failed) also ends the wait: the form must not
  // stay disabled behind a list that will not update — but the drafts are then kept, not
  // dropped, so the form shows what was written instead of silently reverting to the old
  // values; the screen's Problem offers Try again, and a list that arrives ends the wait.
  useEffect(() => {
    if (awaiting === null) return;
    if (refreshing) {
      setUnconfirmed(false);
      return;
    }
    const answered = listVersion > awaiting.version;
    const arrived = plugin !== awaiting.before || (answered && !reloadFailed);
    if (arrived) {
      setDrafts((previous) =>
        Object.fromEntries(Object.entries(previous).filter(([key, value]) => !(awaiting.written.has(key) && value === awaiting.snapshot[key]))),
      );
      setUnconfirmed(false);
      setAwaiting(null);
    } else if (answered && reloadFailed) {
      setUnconfirmed(true);
    }
  }, [awaiting, plugin, refreshing, reloadFailed, listVersion]);

  const commands = scope === 'global' ? GLOBAL_PLUGIN_COMMANDS : PLUGIN_COMMANDS;
  const toggleGate = gateFor(environment, [plugin.enabled ? commands.disable : commands.enable], t);
  const saveGate = gateFor(environment, [commands.configSet, commands.configUnset], t);
  const runGate = gateFor(environment, [PLUGIN_COMMANDS.run], t);
  const installGate = gateFor(environment, [commands.install], t);

  const saving = saver.state.phase === 'pending' || (awaiting !== null && !unconfirmed);
  const installing = installer.state.phase === 'pending';
  const verifyingInstall = installer.state.phase === 'done' && installer.state.result.ok && installVersion !== null && (refreshing || listVersion <= installVersion);
  const toggling = toggler.state.phase === 'pending';
  const busy = saving || installing || verifyingInstall || toggling || runningActionCount > 0;
  const canSave = unsavedCount > 0 && batch.invalid.length === 0 && !saveGate.withheld && !busy;

  // Turning a plugin on needs its requirements; turning it off never does.
  const enableBlocked = !plugin.enabled && !plugin.ready;
  const switchReason = toggleGate.withheld
    ? t('integrations.common.withheld', { reason: toggleGate.reason })
    : enableBlocked
      ? t('integrations.plugin.installFirst')
      : null;

  const standing = standingOf(plugin, t);
  const incomplete = reconciliation !== null && (reconciliation.unsupported.length > 0 || reconciliation.failed.length > 0);
  // `plugin global enable` reports no `seeded`, so the machine-wide switch only says on or off.
  const toggleKey =
    scope === 'global'
      ? toggleNote === 'off' ? 'integrations.plugin.toggleOffGlobal' : 'integrations.plugin.toggleOnGlobal'
      : toggleNote === 'seeded' ? 'integrations.plugin.toggleSeeded' : toggleNote === 'on' ? 'integrations.plugin.toggleOn' : 'integrations.plugin.toggleOff';
  const savedKey = scope === 'global'
    ? (saved?.applied.length === 1 ? 'integrations.common.globalSavedOne' : 'integrations.common.globalSavedMany')
    : (saved?.applied.length === 1 ? 'integrations.common.projectSavedOne' : 'integrations.common.projectSavedMany');
  // A partly applied change is not a success: the warning stands alone, never beside a green confirmation.
  const toggleText = toggleNote === null || incomplete ? null : t(toggleKey, { title: plugin.title });
  const missing = plugin.requirements.filter((requirement) => !requirement.found);
  const hasManagedTool = (requirement: PluginRequirement) => requirement.managed_tool !== null && requirement.managed_tool !== undefined;
  // A per-requirement repair runs `plugin install --requirement` in the project; global plugins install through their own declared tool only.
  const requirementRepairable = (requirement: PluginRequirement) => scope === 'project' && hasManagedTool(requirement) && requirement.managed_tool !== plugin.install?.tool;
  const managedRepairAvailable = scope === 'project' && missing.some(hasManagedTool);
  const lastSave = saver.state.phase === 'done' ? saver.state.result : null;
  const lastToggle = toggler.state.phase === 'done' ? toggler.state.result : null;
  const lastInstall = installer.state.phase === 'done' ? installer.state.result : null;
  const installRefused = lastInstall !== null && !lastInstall.ok ? lastInstall : null;
  const installFailure = installNotice?.ok === false ? installNotice : null;
  const installFailed = installRefused !== null || installFailure !== null;
  const retryable = installFailed || configProblems.length > 0;
  // The envelope is `ok` even when the tool failed (ADR-0106): only the tool's own outcome may claim an install finished.
  const installResult = verifyingInstall ? 'verifying' : installFailed ? null : plugin.ready && (plugin.install != null || lastInstall?.ok === true) ? 'installed' : installNotice === null ? null : reloadFailed ? 'recheckFailed' : 'notReady';
  useEffect(() => { actionRunning('install-verification', verifyingInstall); return () => actionRunning('install-verification', false); }, [verifyingInstall, actionRunning]);
  // Waits out `busy`: a disabled button cannot take focus. Focus the user moved elsewhere meanwhile stays there.
  useEffect(() => {
    if (!retryFocus.current || busy) return;
    retryFocus.current = false;
    if (document.activeElement?.matches('body, [role="dialog"]')) (retryable ? retryButton.current : readyStatus.current)?.focus();
  }, [busy, retryable]);

  async function toggle(next: boolean) {
    setToggleNote(null);
    setSaved(null);
    const result = await toggler.run(next);
    if (!result.ok) return;
    setToggleNote(next ? (result.data.seeded ? 'seeded' : 'on') : 'off');
    if ('reconciliation' in result.data) {
      setReconciliation(result.data.reconciliation as PluginReconciliation | null);
      setReconciliationChoice(next);
    }
    onChanged();
  }

  async function save() {
    if (!canSave) return;
    const before = plugin;
    const result = await saver.run(batch.changes);
    if (!result.ok) return;
    setSaved(result.data.failed === null ? result.data : null);
    setReconciliation(result.data.reconciliation ?? null);
    setReconciliationChoice(plugin.enabled);
    setAwaiting({ written: new Set(result.data.applied.map((change) => change.key)), snapshot: drafts, before, version: listVersion });
    onChanged();
  }

  async function install(requirement?: PluginRequirement) {
    const installSpec = plugin.install;
    if (busy || installGate.withheld) return;
    let target: PluginRequirement;
    if (requirement !== undefined) {
      target = requirement;
    } else {
      if (installSpec == null) return;
      target = plugin.requirements.find((entry) => entry.managed_tool === installSpec.tool)
        ?? { binary: installSpec.tool, found: false, install_hint: null, managed_tool: installSpec.tool };
    }
    setAttempted(requirement);
    setInstallNotice(null);
    setOffPath(null);
    setConfigProblems([]);
    actionRunning(`install-${requirement?.binary ?? 'plugin'}`, true);
    try {
      const result = requirement === undefined ? await installer.run() : await installer.run(requirement.binary);
      if (result.ok) {
        setInstallVersion(listVersion);
        // Reported whatever the tool did: configuration follows enablement, not the tool result.
        setConfigProblems([...(result.data.mcp?.problems ?? []), ...(result.data.instructions?.problems ?? [])]);
        const outcome = installationResult(result.data.installation, target, t('integrations.plugin.installResultUnknown'));
        const refreshedRequirements = result.data.plugin.requirements;
        const refreshed = refreshedRequirements.find((entry) => entry.binary === target.binary)
          ?? (target.managed_tool != null ? refreshedRequirements.find((entry) => entry.managed_tool === target.managed_tool) : undefined);
        const succeeded = outcome.ok && refreshed?.found === true;
        setInstallNotice(
          succeeded
            ? outcome
            : { ok: false, binary: target.binary, reason: outcome.ok ? t('integrations.plugin.installResultStillMissing') : outcome.reason },
        );
        // Plugin installs are managed-only, so `present` is also the copy in the bin directory.
        const offPathDir = succeeded ? offPathBinDir(result.data.installation) : null;
        setOffPath(offPathDir === null ? null : { dir: offPathDir, count: pathNoticeCount(result.data.installation) });
      }
      onChanged();
    } finally {
      actionRunning(`install-${requirement?.binary ?? 'plugin'}`, false);
    }
  }

  function fillFromProposal(output: Readonly<Record<string, unknown>>): ProposalNotice {
    const proposal = proposalToDrafts(plugin.config_fields, plugin.config, output);
    setSaved(null);
    if (proposal.filled.length > 0) setDrafts((previous) => ({ ...previous, ...proposal.drafts }));
    return { filled: proposal.filled.length > 0, skipped: proposal.skipped };
  }

  const status =
    batch.invalid.length > 0
      ? t(batch.invalid.length === 1 ? 'integrations.common.statusInvalidOne' : 'integrations.common.statusInvalidMany', { count: batch.invalid.length })
      : unsavedCount > 0
        ? t(unsavedCount === 1 ? 'integrations.common.unsavedOne' : 'integrations.common.unsavedMany', { count: unsavedCount })
        : '';

  function actionReason(action: PluginView['actions'][number]): string | null {
    if (scope === 'global') return t('integrations.plugin.globalProjectAction');
    if (runGate.withheld) return t('integrations.common.withheld', { reason: runGate.reason });
    if (!plugin.ready) return t('integrations.plugin.missingRequirement');
    if (action.requires_enabled && !plugin.enabled) return t('integrations.plugin.enableFirst');
    if (busy) return t('integrations.plugin.waitForSave');
    return null;
  }

  // One retry for the whole install: beside the tool failure when there is one, else in the warning.
  const retryControl = (
    <Button ref={retryButton} variant="outline" size="sm" disabled={busy || installGate.withheld} onClick={() => { retryFocus.current = true; void install(attempted); }}>{t('integrations.list.tryAgain')}</Button>
  );

  const switchNode = (
    <Switch
      id={`${uid}-enabled`}
      checked={plugin.enabled}
      disabled={switchReason !== null || busy}
      aria-describedby={`${uid}-commit`}
      onCheckedChange={(next) => void toggle(next)}
    />
  );

  const notices = (
    <>
      <p aria-live="polite" className="sr-only">
        {installing ? t('integrations.plugin.installing') : installResult === 'verifying' ? t('integrations.plugin.verifyingInstall') : toggling ? t('integrations.plugin.updating') : saving ? t('integrations.common.saving') : unconfirmed ? t('integrations.plugin.savedNoReload') : (installResult === 'installed' && !incomplete ? t('integrations.plugin.installed') : (toggleText ?? status))}
      </p>

      {toggleGate.withheld || (lastToggle !== null && !lastToggle.ok) || toggleText !== null || toggling || saving || installing || installResult !== null ? (
        <div className="space-y-3 px-5 pb-4">
        {toggleGate.withheld ? (
          <p className="text-xs text-muted-foreground">{t('integrations.plugin.changeUnavailable', { reason: toggleGate.reason })}</p>
        ) : null}
        {lastToggle !== null && !lastToggle.ok ? <Problem problem={lastToggle} /> : null}
        {toggleText !== null ? (
          <div
            role="status"
            className="flex items-center gap-2 rounded-md border border-green-600 bg-green-50 px-3 py-2 text-sm text-green-900 dark:border-green-500 dark:bg-green-950 dark:text-green-200"
          >
            <CheckCircle2 className="size-4 shrink-0" aria-hidden="true" />
            {toggleText}
          </div>
        ) : null}
        {toggling || saving ? (
          <div role="status" className="flex items-center gap-2 rounded-md border bg-muted/30 px-3 py-2 text-sm text-muted-foreground">
            <Loader2 className="size-4 shrink-0 motion-safe:animate-spin" aria-hidden="true" />
            {t(toggling ? 'integrations.plugin.updating' : 'integrations.common.saving')}
          </div>
        ) : null}
        {installing ? (
          <div role="status" className="flex items-center gap-2 rounded-md border bg-muted/30 px-3 py-2 text-sm text-muted-foreground">
            <Loader2 className="size-4 shrink-0 motion-safe:animate-spin" aria-hidden="true" />
            {t('integrations.plugin.installing')}
          </div>
        ) : null}
        {installResult === 'verifying' ? (
          <div role="status" className="flex items-center gap-2 rounded-md border bg-muted/30 px-3 py-2 text-sm text-muted-foreground">
            <Loader2 className="size-4 shrink-0 motion-safe:animate-spin" aria-hidden="true" />
            {t('integrations.plugin.verifyingInstall')}
          </div>
        ) : null}
        {installResult === 'installed' && !incomplete ? (
          <div
            role="status"
            className="flex items-center gap-2 rounded-md border border-green-600 bg-green-50 px-3 py-2 text-sm text-green-900 dark:border-green-500 dark:bg-green-950 dark:text-green-200"
          >
            <CheckCircle2 className="size-4 shrink-0" aria-hidden="true" />
            {t('integrations.plugin.installed')}
          </div>
        ) : null}
        {installResult === 'recheckFailed' || installResult === 'notReady' ? <div role="status" className="text-sm text-muted-foreground"><p>{t(installResult === 'recheckFailed' ? 'integrations.plugin.installRecheckFailed' : 'integrations.plugin.installNotReady')}</p><Button variant="outline" size="sm" onClick={onChanged}>{t('integrations.list.tryAgain')}</Button></div> : null}
        </div>
      ) : null}
    </>
  );

  return (
    <Dialog open={open} onOpenChange={(next) => {
      if (!next && lockedReason !== null) return;
      if (!next) {
        setOffPath(null);
        setConfigProblems([]);
      }
      onOpenChange(plugin.name, next);
    }}>
      <DialogContent className="w-[calc(100%-2rem)] max-w-[calc(100%-2rem)] gap-0 p-0 sm:max-w-3xl" data-plugin={plugin.name}>
        <DialogHeader className="border-b px-5 py-4 pr-12">
          <div className="flex items-start justify-between gap-4">
            <div className="min-w-0 space-y-1">
              <DialogTitle id={titleId}>{plugin.title}</DialogTitle>
              <DialogDescription>{plugin.description}</DialogDescription>
            </div>
            <div className="flex shrink-0 items-center gap-2">
              <Badge variant={standing.variant} className={standing.className}>{standing.label}</Badge>
              {plugin.source === 'legacy' ? <Badge variant="outline" className="font-normal text-muted-foreground">{t('integrations.plugin.legacyBadge')}</Badge> : null}
            </div>
          </div>
          <div className="flex items-center justify-between gap-3 pt-2">
            <label htmlFor={`${uid}-enabled`} className="text-sm font-medium">{t('integrations.plugin.enable')}{' '}<span className="sr-only">{plugin.title}</span></label>
            {switchReason !== null ? <Hint content={switchReason}><span className="inline-flex">{switchNode}</span></Hint> : switchNode}
          </div>
        </DialogHeader>
        {notices}
        {configProblems.length > 0 ? (
          <Alert className="mx-5 mb-4 w-auto border-amber-500/60 text-amber-800 dark:text-amber-300">
            <AlertTriangle />
            <AlertDescription className="min-w-0 text-amber-800 dark:text-amber-300">
              <p className="font-medium">{t('integrations.plugin.configProblem')}</p>
              <ul className="max-h-40 w-full overflow-y-auto break-words">
                {filesByReason(configProblems).map(([reason, files]) => (
                  <li key={reason}><code className="break-all font-mono">{files.join(', ')}</code>: {reason}</li>
                ))}
              </ul>
              {installFailed ? null : retryControl}
            </AlertDescription>
          </Alert>
        ) : null}
        {incomplete && reconciliation !== null ? (
          <Alert className="mx-5 mb-4 w-auto border-amber-500/60 text-amber-800 dark:text-amber-300" role="alert" data-reconciliation="partial">
            <AlertTriangle /><AlertTitle>{t('integrations.globalPlugins.partialTitle')}</AlertTitle>
            <AlertDescription className="text-amber-800 dark:text-amber-300">
              <p>{t('integrations.globalPlugins.partialBody')}</p>
              <ul className="max-h-40 overflow-y-auto break-words">{reconciliation.unsupported.map((item) => <li key={item.project_id}>{item.path}: {item.reason}</li>)}{reconciliation.failed.map((item) => <li key={item.project_id}>{item.path}: {item.error}</li>)}</ul>
              <Button size="sm" variant="outline" disabled={busy || toggleGate.withheld} onClick={() => void toggle(reconciliationChoice ?? plugin.enabled)}>{t('integrations.list.tryAgain')}</Button>
            </AlertDescription>
          </Alert>
        ) : null}
        {lockedReason !== null ? <p role="status" className="px-5 pb-3 text-xs text-muted-foreground">{t('integrations.plugin.closeBlocked')}</p> : null}
        <DialogBody className="mx-0 min-w-0 space-y-0 px-0">
      <div className="space-y-3 border-t px-5 py-4">
        <p id={`${uid}-commit`} className="flex min-w-0 items-start gap-2 text-xs text-muted-foreground">
          <GitBranch className="mt-0.5 size-3.5 shrink-0" aria-hidden="true" />
          <span className="min-w-0 break-words">
            {scope === 'global' ? t('integrations.plugin.globalSetting') : (
              <Slot
                text={t('integrations.plugin.committed')}
                slots={{ file: <code className="break-all font-mono">{plugin.settings_file}</code> }}
              />
            )}
          </span>
        </p>
        {plugin.source === 'legacy' ? (
          <p className="flex min-w-0 items-start gap-2 text-xs text-muted-foreground">
            <Info className="mt-0.5 size-3.5 shrink-0" aria-hidden="true" />
            <span className="min-w-0 break-words">
              <Slot
                text={t('integrations.plugin.legacyNote')}
                slots={{ file: <code className="break-all font-mono">{plugin.settings_file}</code> }}
              />
            </span>
          </p>
        ) : null}
      </div>

      <div className="space-y-4 border-t px-5 py-4">

        {missing.length > 0 ? (
          <Alert variant="destructive">
            <AlertTriangle />
            <AlertTitle>{t('integrations.plugin.missingTitle')}</AlertTitle>
            <AlertDescription>
              <ul className="space-y-1">
                {missing.map((requirement) => (
                  <li key={requirement.binary}>
                    <Slot
                      text={t('integrations.plugin.requirementMissing')}
                      slots={{ binary: <code className="font-mono">{requirement.binary}</code> }}
                    />
                    {requirementRepairable(requirement) ? (
                      <div className="mt-2 space-y-1">
                        <Button size="sm" disabled={busy || installGate.withheld} onClick={() => void install(requirement)}>
                          {installing ? t('integrations.plugin.installing') : t('integrations.plugin.installRequirement', { binary: requirement.binary })}
                        </Button>
                        {installGate.withheld ? <p className="text-xs text-muted-foreground">{t('integrations.common.withheld', { reason: installGate.reason })}</p> : null}
                      </div>
                    ) : requirement.install_hint !== null && (!hasManagedTool(requirement) || (scope === 'global' && requirement.managed_tool !== plugin.install?.tool)) ? (
                      <>
                        {' '}
                        <Slot
                          text={t('integrations.plugin.installWith')}
                          slots={{ hint: <code className="break-all rounded bg-muted px-1 py-0.5 font-mono text-xs">{requirement.install_hint}</code> }}
                        />
                      </>
                    ) : null}
                  </li>
                ))}
              </ul>
            </AlertDescription>
          </Alert>
        ) : null}

        {!plugin.ready && plugin.install != null ? (
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-md border bg-muted/30 p-3">
            <p className="text-sm text-muted-foreground">{plugin.install.help}</p>
            <div className="space-y-1 text-right">
              <Button size="sm" disabled={busy || installGate.withheld} onClick={() => void install()}>{installing ? t('integrations.plugin.installing') : plugin.install.label || t('integrations.plugin.install')}</Button>
              {installGate.withheld ? <p className="text-xs text-muted-foreground">{t('integrations.common.withheld', { reason: installGate.reason })}</p> : null}
            </div>
          </div>
        ) : null}
        {installFailed ? (
          <div className="space-y-2">
            {installRefused !== null ? <Problem problem={installRefused} /> : null}
            {installFailure !== null ? (
              <p role="alert" className="text-sm text-destructive">{t('integrations.plugin.requirementInstallFailed', { binary: installFailure.binary, reason: installFailure.reason })}</p>
            ) : null}
            {retryControl}
          </div>
        ) : null}
        {installNotice?.ok === true && !incomplete ? (
          <p ref={readyStatus} tabIndex={-1} role="status" className="text-sm text-muted-foreground">{t('integrations.plugin.requirementInstalled', { binary: installNotice.binary })}</p>
        ) : null}

        {offPath !== null ? (
          <div role="status" className="flex items-center gap-2 rounded-md border border-amber-500/60 px-3 py-2 text-sm text-amber-800 dark:text-amber-300">
            <AlertTriangle className="size-4 shrink-0" aria-hidden="true" />
            <span className="min-w-0 break-words">{addToPathText(t, offPath.dir, offPath.count)}</span>
          </div>
        ) : null}

        {plugin.status !== null ? (
          <div className="space-y-2">
            <h4 className="text-sm font-medium">{t('integrations.plugin.status')}</h4>
            <StatusFacts summary={plugin.status.summary} facts={plugin.status.facts} />
          </div>
        ) : null}
      </div>

      {plugin.config_fields.length > 0 ? (
        <div className="border-t">
          <div className="px-5 pt-4">
            <h4 className="text-sm font-medium">{t('integrations.plugin.settings')}</h4>
            {!plugin.configured ? (
              <p className="text-xs text-muted-foreground">{t('integrations.plugin.finishSetup')}</p>
            ) : null}
          </div>
          <fieldset disabled={busy} aria-busy={saving} className="min-w-0 divide-y px-5">
            <legend className="sr-only">{t('integrations.dialog.settingsLabel', { title: plugin.title })}</legend>
            {plugin.config_fields.map((field) => (
              <ConfigField
                key={field.key}
                idPrefix={`${uid}-cfg`}
                projectId={projectId ?? undefined}
                field={field}
                state={fieldDraftState(field, plugin.config, drafts, t)}
                disabled={busy}
                onDraft={(value) => {
                  setSaved(null);
                  setDrafts((previous) => ({ ...previous, [field.key]: value }));
                }}
                onUndo={() => setDrafts((previous) => Object.fromEntries(Object.entries(previous).filter(([key]) => key !== field.key)))}
              />
            ))}
          </fieldset>
          <div className="space-y-2 px-5 pb-2">
            {plugin.unknown_config.length > 0 ? (
              <p className="text-xs text-muted-foreground">
                <Slot
                  text={t('integrations.plugin.unknownConfig')}
                  slots={{ keys: <span className="font-mono">{plugin.unknown_config.join(', ')}</span> }}
                />
              </p>
            ) : null}
            {saved !== null && !incomplete ? (
              <div
                role="status"
                className="flex items-center gap-2 rounded-md border border-green-600 bg-green-50 px-3 py-2 text-sm text-green-900 dark:border-green-500 dark:bg-green-950 dark:text-green-200"
              >
                <CheckCircle2 className="size-4 shrink-0" aria-hidden="true" />
                {t(savedKey, { count: saved.applied.length })}
              </div>
            ) : null}
            {unconfirmed ? (
              <p role="status" className="text-sm">
                {t('integrations.plugin.savedUnconfirmed')}
              </p>
            ) : null}
            {lastSave !== null && !lastSave.ok ? <Problem problem={lastSave} /> : null}
            {lastSave !== null && lastSave.ok && lastSave.data.failed !== null ? (
              <div className="space-y-2">
                <p className="text-sm">
                  {lastSave.data.applied.length === 0
                    ? t('integrations.plugin.nothingSaved')
                    : t(lastSave.data.applied.length === 1 ? 'integrations.plugin.partialOne' : 'integrations.plugin.partialMany', {
                        count: lastSave.data.applied.length,
                      })}{' '}
                  <Slot
                    text={t('integrations.common.partialUnsaved')}
                    slots={{ key: <span className="font-medium">{lastSave.data.failed.change.key}</span> }}
                  />
                </p>
                <Problem problem={lastSave.data.failed.problem} />
              </div>
            ) : null}
          </div>
          <SaveBar
            inline
            shortcut={false}
            label={t('integrations.common.unsavedLabel', { title: plugin.title })}
            dirtyCount={unsavedCount}
            invalid={batch.invalid.length}
            status={status}
            saving={saving}
            canSave={canSave}
            withheld={saveGate.withheld ? saveGate.reason : null}
            onDiscard={() => {
              setDrafts({});
              saver.reset();
            }}
            onSave={() => void save()}
          />
        </div>
      ) : null}

      {plugin.actions.length > 0 ? (
        <div className="border-t px-5 py-2">
          <h4 className="pt-2 text-sm font-medium">{t('integrations.plugin.actions')}</h4>
          <div className="divide-y">
            {plugin.actions.map((action) => (
              <ActionRow
                key={`${action.id}-${managedRepairAvailable ? 'repair' : 'ready'}`}
                projectId={projectId!}
                pluginName={plugin.name}
                action={action}
                disabledReason={actionReason(action)}
                managedRepairAvailable={managedRepairAvailable}
                onProposal={fillFromProposal}
                onRan={onChanged}
                onRunningChange={actionRunning}
              />
            ))}
          </div>
        </div>
      ) : null}

      {plugin.hooks.length > 0 ? (
        <p className="border-t px-5 py-3 text-xs text-muted-foreground">
          {t('integrations.plugin.hooks', { hooks: plugin.hooks.join(', ') })}
        </p>
      ) : null}
      {(plugin.compatibility ?? []).length > 0 ? (
        <section className="border-t px-5 py-4">
          <h4 className="text-sm font-medium">{t('integrations.plugin.compatibility')}</h4>
          <ul className="mt-2 space-y-1 text-sm text-muted-foreground">
            {(plugin.compatibility ?? []).map((entry) => <li key={`${entry.provider}-${entry.mode}`}><span className="font-medium text-foreground">{entry.provider}</span> · {entry.mode} — {entry.note}</li>)}
          </ul>
        </section>
      ) : null}
      {(plugin.links ?? []).length > 0 || plugin.homepage !== null ? (
        <section className="border-t px-5 py-4">
          <h4 className="text-sm font-medium">{t('integrations.plugin.links')}</h4>
          <ul className="mt-2 flex min-w-0 flex-wrap gap-2">
            {[...(plugin.links ?? []), ...(plugin.homepage === null || (plugin.links ?? []).some((link) => link.url === plugin.homepage) ? [] : [{ kind: 'documentation' as const, label: plugin.homepage, url: plugin.homepage }])].map((link) => (
              <li key={`${link.kind}-${link.url}`} className="max-w-full"><Button type="button" variant="outline" size="sm" className="h-auto min-h-8 max-w-full py-1.5 whitespace-normal break-all text-left" disabled={opener.state.phase === 'pending'} onClick={() => void opener.run(link.url)}><ExternalLink className="size-3 shrink-0" aria-hidden="true" />{translatedLinkLabel(t, link.label)}</Button></li>
            ))}
          </ul>
          {opener.state.phase === 'done' && !opener.state.result.ok ? <div className="mt-2"><Problem problem={opener.state.result} /></div> : null}
        </section>
      ) : null}
        </DialogBody>
      </DialogContent>
    </Dialog>
  );
}

/** One entry per CLI reason, so a lock that blocks every provider file is said once. */
function filesByReason(problems: readonly PluginConfigProblem[]): readonly (readonly [string, readonly string[]])[] {
  const grouped = new Map<string, string[]>();
  for (const { file, error } of problems) {
    const files = grouped.get(error) ?? [];
    if (!files.includes(file)) files.push(file);
    grouped.set(error, files);
  }
  return [...grouped];
}

type RequirementInstallResult =
  | { readonly ok: true; readonly binary: string }
  | { readonly ok: false; readonly binary: string; readonly reason: string };

function installationResult(installation: ToolsReport, requirement: PluginRequirement, unknownResult: string): RequirementInstallResult {
  if (requirement.managed_tool === null || requirement.managed_tool === undefined) return { ok: false, binary: requirement.binary, reason: unknownResult };
  if (installation.skipped_all !== null) return { ok: false, binary: requirement.binary, reason: installation.skipped_all };
  const tool = installation.tools.find((entry) => entry.name === requirement.managed_tool);
  if (tool === undefined) return { ok: false, binary: requirement.binary, reason: unknownResult };
  if (tool.status === 'present' || tool.status === 'installed') return { ok: true, binary: requirement.binary };
  return { ok: false, binary: requirement.binary, reason: tool.reason ?? tool.status };
}
