import { useCallback, useEffect, useId, useMemo, useRef, useState } from 'react';
import { AlertTriangle, CheckCircle2, GitBranch, Info } from 'lucide-react';

import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert';
import { Badge } from '@/components/ui/badge';
import { Switch } from '@/components/ui/switch';
import { Hint } from '@/components/ui/tooltip';
import type {
  EnvironmentReport,
  PluginConfigUpdateReport,
  PluginView,
  ProjectRecord,
} from '../../shared/api.js';
import { createTranslator, type Translate } from '../../shared/i18n/index.js';
import { Slot } from '../git/Slot.js';
import { useT } from '../i18n/LanguageProvider.js';
import { Problem } from '../Problem.js';
import { SaveBar } from '../SaveBar.js';
import { useAction } from '../useOperation.js';
import { PLUGIN_COMMANDS } from '../writeActionGating.js';
import { CardShell, type Standing } from '../cards/CardShell.js';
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
  projectId: ProjectRecord['project_id'];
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
  const titleId = `${uid}-title`;
  const [drafts, setDrafts] = useState<Drafts>({});
  const [awaiting, setAwaiting] = useState<{ written: ReadonlySet<string>; snapshot: Drafts; before: PluginView; version: number } | null>(null);
  const [saved, setSaved] = useState<PluginConfigUpdateReport | null>(null);
  const [toggleNote, setToggleNote] = useState<'seeded' | 'on' | 'off' | null>(null);
  // The write landed but the list that would confirm it did not arrive: the drafts stay, as
  // the values that were written, until a list that actually arrives replaces them.
  const [unconfirmed, setUnconfirmed] = useState(false);
  const runningActions = useRef(new Set<string>());
  const actionRunning = useCallback(
    (actionId: string, running: boolean) => {
      if (running) runningActions.current.add(actionId);
      else runningActions.current.delete(actionId);
      onRunningChange(plugin.name, runningActions.current.size);
    },
    [plugin.name, onRunningChange],
  );
  useEffect(() => () => onRunningChange(plugin.name, 0), [plugin.name, onRunningChange]);

  const toggler = useAction((enabled: boolean) => window.devteam.setPluginEnabled(projectId, plugin.name, enabled));
  const saver = useAction((changes: Parameters<typeof window.devteam.updatePluginConfig>[2]) =>
    window.devteam.updatePluginConfig(projectId, plugin.name, changes),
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

  const toggleGate = gateFor(environment, [plugin.enabled ? PLUGIN_COMMANDS.disable : PLUGIN_COMMANDS.enable], t);
  const saveGate = gateFor(environment, [PLUGIN_COMMANDS.configSet, PLUGIN_COMMANDS.configUnset], t);
  const runGate = gateFor(environment, [PLUGIN_COMMANDS.run], t);

  const saving = saver.state.phase === 'pending' || (awaiting !== null && !unconfirmed);
  const busy = saving;
  const toggling = toggler.state.phase === 'pending';
  const canSave = unsavedCount > 0 && batch.invalid.length === 0 && !saveGate.withheld && !busy;

  // Turning a plugin on needs its requirements; turning it off never does.
  const enableBlocked = !plugin.enabled && !plugin.ready;
  const switchReason = toggleGate.withheld
    ? t('integrations.common.withheld', { reason: toggleGate.reason })
    : enableBlocked
      ? t('integrations.plugin.installFirst')
      : null;

  const standing = standingOf(plugin, t);
  const toggleText =
    toggleNote === null
      ? null
      : t(
          toggleNote === 'seeded' ? 'integrations.plugin.toggleSeeded' : toggleNote === 'on' ? 'integrations.plugin.toggleOn' : 'integrations.plugin.toggleOff',
          { title: plugin.title },
        );
  const missing = plugin.requirements.filter((requirement) => !requirement.found);
  const lastSave = saver.state.phase === 'done' ? saver.state.result : null;
  const lastToggle = toggler.state.phase === 'done' ? toggler.state.result : null;

  async function toggle(next: boolean) {
    setToggleNote(null);
    setSaved(null);
    const result = await toggler.run(next);
    if (!result.ok) return;
    setToggleNote(next ? (result.data.seeded ? 'seeded' : 'on') : 'off');
    onChanged();
  }

  async function save() {
    if (!canSave) return;
    const before = plugin;
    const result = await saver.run(batch.changes);
    if (!result.ok) return;
    setSaved(result.data.failed === null ? result.data : null);
    setAwaiting({ written: new Set(result.data.applied.map((change) => change.key)), snapshot: drafts, before, version: listVersion });
    onChanged();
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
    if (runGate.withheld) return t('integrations.common.withheld', { reason: runGate.reason });
    if (!plugin.ready) return t('integrations.plugin.missingRequirement');
    if (action.requires_enabled && !plugin.enabled) return t('integrations.plugin.enableFirst');
    if (busy) return t('integrations.plugin.waitForSave');
    return null;
  }

  const switchNode = (
    <Switch
      id={`${uid}-enabled`}
      checked={plugin.enabled}
      disabled={switchReason !== null || toggling}
      aria-describedby={`${uid}-commit`}
      onCheckedChange={(next) => void toggle(next)}
    />
  );

  const notices = (
    <>
      <p aria-live="polite" className="sr-only">
        {toggling ? t('integrations.plugin.updating') : saving ? t('integrations.common.saving') : unconfirmed ? t('integrations.plugin.savedNoReload') : (toggleText ?? status)}
      </p>

      {toggleGate.withheld || (lastToggle !== null && !lastToggle.ok) || toggleText !== null ? (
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
        </div>
      ) : null}
    </>
  );

  return (
    <CardShell
      titleId={titleId}
      title={plugin.title}
      description={plugin.description}
      standing={standing}
      badges={
        plugin.source === 'legacy' ? (
          <Badge variant="outline" className="font-normal text-muted-foreground">
            {t('integrations.plugin.legacyBadge')}
          </Badge>
        ) : null
      }
      headerEnd={
        <>
          <label htmlFor={`${uid}-enabled`} className="text-sm font-medium">
            {t('integrations.plugin.enable')}<span className="sr-only"> {plugin.title}</span>
          </label>
          {switchReason !== null ? (
            <Hint content={switchReason}>
              <span className="inline-flex">{switchNode}</span>
            </Hint>
          ) : (
            switchNode
          )}
        </>
      }
      notices={notices}
      dataAttr={{ 'data-plugin': plugin.name }}
      open={open}
      onOpenChange={(next) => onOpenChange(plugin.name, next)}
      lockedReason={lockedReason}
    >
      <div className="space-y-3 border-t px-5 py-4">
        <p id={`${uid}-commit`} className="flex items-start gap-2 text-xs text-muted-foreground">
          <GitBranch className="mt-0.5 size-3.5 shrink-0" aria-hidden="true" />
          <span>
            <Slot
              text={t('integrations.plugin.committed')}
              slots={{ file: <code className="font-mono">{plugin.settings_file}</code> }}
            />
          </span>
        </p>
        {plugin.source === 'legacy' ? (
          <p className="flex items-start gap-2 text-xs text-muted-foreground">
            <Info className="mt-0.5 size-3.5 shrink-0" aria-hidden="true" />
            <span>
              <Slot
                text={t('integrations.plugin.legacyNote')}
                slots={{ file: <code className="font-mono">{plugin.settings_file}</code> }}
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
                    {requirement.install_hint !== null ? (
                      <>
                        {' '}
                        <Slot
                          text={t('integrations.plugin.installWith')}
                          slots={{ hint: <code className="rounded bg-muted px-1 py-0.5 font-mono text-xs">{requirement.install_hint}</code> }}
                        />
                      </>
                    ) : null}
                  </li>
                ))}
              </ul>
            </AlertDescription>
          </Alert>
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
                projectId={projectId}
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
            {saved !== null ? (
              <div
                role="status"
                className="flex items-center gap-2 rounded-md border border-green-600 bg-green-50 px-3 py-2 text-sm text-green-900 dark:border-green-500 dark:bg-green-950 dark:text-green-200"
              >
                <CheckCircle2 className="size-4 shrink-0" aria-hidden="true" />
                {t(saved.applied.length === 1 ? 'integrations.common.projectSavedOne' : 'integrations.common.projectSavedMany', {
                  count: saved.applied.length,
                })}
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
                key={action.id}
                projectId={projectId}
                pluginName={plugin.name}
                action={action}
                disabledReason={actionReason(action)}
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
    </CardShell>
  );
}
