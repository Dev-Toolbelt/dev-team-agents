import { useEffect, useMemo, useRef, useState, useId } from 'react';
import {
  Bell,
  BookText,
  Braces,
  CheckCircle2,
  Gauge,
  GitBranch,
  Info,
  RotateCcw,
  SearchCheck,
  SlidersHorizontal,
  TriangleAlert,
  Undo2,
  type LucideIcon,
} from 'lucide-react';

import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { RadioGroup, RadioGroupItem } from '@/components/ui/radio-group';
import { Switch } from '@/components/ui/switch';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import { Hint } from '@/components/ui/tooltip';
import { cn } from '@/lib/utils';
import { PageLayout } from '../PageLayout.js';
import { SaveBar } from '../SaveBar.js';
import { ProjectIconField } from '../navigation/ProjectIconField.js';
import { useProjectsDirectory } from '../navigation/ProjectsDirectory.js';
import { useScopedId } from '../navigation/tabScope.js';
import { EditableProjectTitle } from './EditableProjectTitle.js';
import { basename } from './ProjectRow.js';
import { SELECT_CLASS } from '../formStyles.js';
import { LINE_TAB_CLASS } from '../lineTabs.js';
import { Loading, Problem } from '../Problem.js';
import { useAction, useOperation } from '../useOperation.js';
import { isWithheld, type Withheld } from '../writeActionGating.js';
import {
  BOOLEAN_SELECT_KEYS,
  FIELD_BY_KEY,
  FIELDS,
  INERT_KEYS,
  RETIRED_KEYS,
  GROUPS,
  crossFieldErrors,
  formatInteger,
  parseDraft,
  sameValue,
  type DraftInput,
  type Field,
  type GroupId,
} from '../preferences/schema.js';
import type {
  EnvironmentReport,
  PreferenceChange,
  PreferenceOrigin,
  PreferenceUpdateReport,
  PreferenceValue,
  ProjectPreferencesView,
} from '../../shared/api.js';
import { formatNumber, regionalLocale } from '../i18n/format.js';
import { useAppLanguage, useT } from '../i18n/LanguageProvider.js';
import type { Translate } from '../../shared/i18n/index.js';

/** The CLI subcommand the save runs — what `EnvironmentReport.withheld` is keyed by. */
const SAVE_COMMAND = 'prefs set';

type Drafts = Readonly<Record<string, DraftInput>>;

const GROUP_ICONS: Readonly<Record<GroupId, LucideIcon>> = {
  general: SlidersHorizontal,
  context: Gauge,
  memory: BookText,
  worktrees: GitBranch,
  notifications: Bell,
  qa: SearchCheck,
};
/** The tab of the keys the table does not know. */
const OTHER_TAB = 'other';

/** One field's state, derived on every render from the loaded values plus the draft. */
interface FieldState {
  readonly original: unknown;
  readonly origin: PreferenceOrigin | undefined;
  /** What a reset falls back to — the cascade without the project layer. `undefined` when unknown. */
  readonly inherited: unknown;
  readonly draft: DraftInput | undefined;
  readonly resetPending: boolean;
  /** The value the field would have after saving, or `undefined` while it cannot be known. */
  readonly effective: unknown;
  /**
   * What the control shows. Separate from `effective` because `null` is a real value here —
   * "Ask on first use", "Auto-detect" — and `effective ?? original` read it as absent, so
   * choosing it snapped the control back to the old value while the save would send `null`.
   */
  readonly display: unknown;
  readonly error: string | null;
  /** The error comes from a rule spanning two fields, not from this field's own input. */
  readonly crossError: boolean;
  readonly changed: boolean;
}

/** A just-saved batch, waiting for the reload that proves it landed. */
interface AwaitingReload {
  readonly written: ReadonlySet<string>;
  readonly before: ProjectPreferencesView;
}

/**
 * Every preference of one bound project, grouped and validated, written to **that
 * project's layer only** (`prefs set --scope project`).
 *
 * Edits are staged, not written per keystroke: each write is a CLI process that also
 * re-materialises `resolved/preferences.json`, and a half-applied form is harder to reason
 * about than an explicit Save. A failed save stops at the failing key and says which keys
 * were written before it — the batch is not a transaction and the screen does not pretend
 * otherwise.
 */
export function ProjectPreferences({
  projectId,
  environment,
  active,
  saveShortcutBlocked,
  onDirtyChange,
  revision = 0,
  onSaved,
}: {
  projectId: string;
  environment: EnvironmentReport | null;
  /** Whether this form is on show; it stays mounted while hidden. */
  active: boolean;
  /** A dialog of the host is open over the form, so ⌘S must not save behind it. */
  saveShortcutBlocked: boolean;
  onDirtyChange: (count: number) => void;
  /** How many times this project's preferences were saved from any tab. */
  revision?: number | undefined;
  /** Told after a save; answers the new count, so this form does not reload twice. */
  onSaved?: (() => number) | undefined;
}) {
  const t = useT();
  const scoped = useScopedId();
  const { state, refreshing, reload } = useOperation(() => window.devteam.projectPreferences(projectId), [projectId]);
  const [drafts, setDrafts] = useState<Drafts>({});
  const [resets, setResets] = useState<ReadonlySet<string>>(new Set());
  const [saved, setSaved] = useState<PreferenceUpdateReport | null>(null);
  const [awaiting, setAwaiting] = useState<AwaitingReload | null>(null);
  const save = useAction((changes: readonly PreferenceChange[]) =>
    window.devteam.updateProjectPreferences(projectId, changes),
  );

  const loaded = state.phase === 'done' && state.result.ok ? state.result.data : null;

  const seenRevision = useRef(revision);
  useEffect(() => {
    if (revision === seenRevision.current) return;
    seenRevision.current = revision;
    reload();
  }, [revision]);

  // One group on show at a time. Every group stays mounted, so its drafts and controls survive.
  const [tab, setTab] = useState<string>(GROUPS[0]?.id ?? '');

  // A saved draft is dropped only once the reload has brought the value back from the CLI,
  // so the form never flashes the old value between the save and the reload.
  useEffect(() => {
    if (awaiting === null || loaded === null || loaded === awaiting.before) return;
    setDrafts((previous) => Object.fromEntries(Object.entries(previous).filter(([key]) => !awaiting.written.has(key))));
    setResets((previous) => new Set([...previous].filter((key) => !awaiting.written.has(key))));
    setAwaiting(null);
  }, [loaded, awaiting]);

  const labelOf = (key: string): string => {
    const known = FIELD_BY_KEY.get(key);
    return known === undefined ? key : t(known.label);
  };

  const fieldStates = useMemo(() => {
    const states = new Map<string, FieldState>();
    if (loaded === null) return states;
    const effective: Record<string, PreferenceValue | undefined> = {};
    for (const field of FIELDS) {
      if (!(field.key in loaded.values)) continue;
      const original = loaded.values[field.key];
      const inherited = loaded.inherited !== null && field.key in loaded.inherited ? loaded.inherited[field.key] : undefined;
      const draft = drafts[field.key];
      const resetPending = resets.has(field.key);
      let value: unknown = original;
      let display: unknown = original;
      let error: string | null = null;
      if (resetPending) {
        value = inherited;
        display = inherited === undefined ? original : inherited;
      } else if (draft !== undefined) {
        const parsed = parseDraft(field, draft, t);
        if (parsed.ok) {
          value = parsed.value;
          display = parsed.value;
        } else {
          value = undefined;
          error = parsed.error;
        }
      }
      effective[field.key] = value as PreferenceValue | undefined;
      states.set(field.key, {
        original,
        origin: loaded.origin[field.key],
        inherited,
        draft,
        resetPending,
        effective: value,
        display,
        error,
        crossError: false,
        changed: resetPending || (draft !== undefined && (error !== null || !sameValue(value, original))),
      });
    }
    const cross = crossFieldErrors(effective, t);
    for (const [key, message] of Object.entries(cross)) {
      const current = states.get(key);
      if (current !== undefined && current.error === null) states.set(key, { ...current, error: message, crossError: true });
    }
    return states;
  }, [loaded, drafts, resets, t]);

  const changes: PreferenceChange[] = [];
  let invalid = 0;
  for (const [key, field] of fieldStates) {
    if (!field.changed) continue;
    if (field.resetPending) changes.push({ key, action: 'unset' });
    else if (field.error !== null) invalid += 1;
    else changes.push({ key, action: 'set', value: field.effective as PreferenceValue });
  }
  // A cross-field error blocks the save only when this batch touches the pair: a pair that
  // was already invalid in the store (set from the CLI) must not hold unrelated edits hostage.
  const crossPairChanged = [...fieldStates.values()].some((field) => field.crossError && field.changed);
  const blockingErrors = [...fieldStates.values()].filter(
    (field) => field.error !== null && (!field.crossError || crossPairChanged || field.changed),
  ).length;
  const dirtyCount = changes.length + invalid;
  const dirty = dirtyCount > 0;

  // The name saves on its own, so the save bar leaves it out; leaving the form would still lose it.
  const [nameUnsaved, setNameUnsaved] = useState(false);
  const unsavedCount = dirtyCount + (nameUnsaved ? 1 : 0);
  useEffect(() => {
    onDirtyChange(unsavedCount);
  }, [unsavedCount, onDirtyChange]);

  const gate: Withheld =
    environment === null
      ? { withheld: true, reason: t('projects.settings.gateStarting') }
      : isWithheld(environment.withheld, SAVE_COMMAND);
  // Busy until the reload lands, not only while the CLI runs: the form is disabled for the
  // whole window, so an edit made in it cannot be dropped along with the saved drafts.
  const busy = save.state.phase === 'pending' || awaiting !== null;
  const canSave = dirty && blockingErrors === 0 && !gate.withheld && !busy;

  function setDraft(key: string, input: DraftInput) {
    setSaved(null);
    setDrafts((previous) => ({ ...previous, [key]: input }));
    setResets((previous) => {
      if (!previous.has(key)) return previous;
      const next = new Set(previous);
      next.delete(key);
      return next;
    });
  }

  function undo(key: string) {
    setDrafts((previous) => Object.fromEntries(Object.entries(previous).filter(([name]) => name !== key)));
    setResets((previous) => {
      const next = new Set(previous);
      next.delete(key);
      return next;
    });
  }

  function markReset(key: string) {
    setSaved(null);
    undo(key);
    setResets((previous) => new Set(previous).add(key));
  }

  function discard() {
    setDrafts({});
    setResets(new Set());
    save.reset();
  }

  async function runSave() {
    if (!canSave || loaded === null) return;
    const before = loaded;
    const result = await save.run(changes);
    if (!result.ok) return;
    setSaved(result.data.failed === null ? result.data : null);
    setAwaiting({ written: new Set(result.data.applied.map((change) => change.key)), before });
    reload();
    if (onSaved !== undefined) seenRevision.current = onSaved();
  }

  // ⌘S / Ctrl+S saves, the shortcut every settings form on the platform honours — but only
  // while this form is the one on show. It stays mounted behind another tab, and a
  // listener on `window` would otherwise save from the Catalog. Read through refs so the
  // listener is attached once and still sees this render's state.
  const saveShortcut = useRef(runSave);
  saveShortcut.current = runSave;
  const shortcutLive = useRef(false);
  shortcutLive.current = active && !saveShortcutBlocked;
  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      if (!shortcutLive.current) return;
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 's') {
        event.preventDefault();
        void saveShortcut.current();
      }
    }
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);

  const status =
    blockingErrors > 0
      ? t(blockingErrors === 1 ? 'projects.settings.needFixingOne' : 'projects.settings.needFixingMany', { count: blockingErrors })
      : dirty
        ? t(dirtyCount === 1 ? 'projects.settings.unsavedOne' : 'projects.settings.unsavedMany', { count: dirtyCount })
        : '';

  const problem = state.phase === 'done' && !state.result.ok ? state.result : null;
  const others = (loaded === null ? [] : Object.keys(loaded.values))
    .filter((key) => !FIELD_BY_KEY.has(key) && !RETIRED_KEYS.has(key) && !INERT_KEYS.has(key) && !key.startsWith('_'))
    .sort();
  const groups = GROUPS.map((group) => ({
    group,
    fields: FIELDS.filter((field) => field.group === group.id && field.hidden !== true && fieldStates.has(field.key)),
  })).filter((entry) => entry.fields.length > 0);
  const changedIn = (id: GroupId) =>
    FIELDS.filter((field) => field.group === id && fieldStates.get(field.key)?.changed === true).length;
  const invalidIn = (id: GroupId) => FIELDS.some((field) => field.group === id && (fieldStates.get(field.key)?.error ?? null) !== null);
  const tabs = [
    ...groups.map(({ group }) => ({
      id: group.id,
      label: t(group.title),
      icon: GROUP_ICONS[group.id],
      count: changedIn(group.id),
      invalid: invalidIn(group.id),
    })),
    ...(others.length > 0 ? [{ id: OTHER_TAB, label: t('projects.settings.other'), icon: Braces, count: 0, invalid: false }] : []),
  ];
  const shownTab = tabs.some((each) => each.id === tab) ? tab : (tabs[0]?.id ?? '');

  const lastSave = save.state.phase === 'done' ? save.state.result : null;

  return (
    <PageLayout trail={[{ label: t('nav.section.preferences') }]} className="gap-5">
      {/* Heads the first tab; on its own until there are tabs to hold it. */}
      {loaded === null ? <IdentityOfProject projectId={projectId} onUnsavedNameChange={setNameUnsaved} /> : null}

      {/* Mounted for the screen's whole life, so a change of text is announced; a region
          created together with its text is often missed by screen readers. */}
      <p aria-live="polite" className="sr-only">
        {busy ? t('projects.settings.saving') : refreshing ? t('projects.settings.reloading') : status}
      </p>

      {state.phase === 'loading' ? <Loading what="devteam prefs list" /> : null}
      {problem !== null ? (
        <div className="space-y-4">
          <Problem problem={problem} />
          <Button variant="outline" size="sm" onClick={reload}>
            {t('projects.common.tryAgain')}
          </Button>
        </div>
      ) : null}

      {loaded !== null ? (
        <>
          {gate.withheld ? (
            <Alert>
              <Info />
              <AlertTitle>{t('projects.settings.gateTitle')}</AlertTitle>
              <AlertDescription>{t('projects.settings.gateBody', { reason: gate.reason })}</AlertDescription>
            </Alert>
          ) : null}

          {saved !== null ? (
            <div
              role="status"
              className="flex items-center gap-2 rounded-md border border-green-600 bg-green-50 px-3 py-2 text-sm text-green-900 dark:border-green-500 dark:bg-green-950 dark:text-green-200"
            >
              <CheckCircle2 className="size-4 shrink-0" aria-hidden="true" />
              {t(saved.applied.length === 1 ? 'projects.settings.savedOne' : 'projects.settings.savedMany', { count: saved.applied.length })}
            </div>
          ) : null}
          {lastSave !== null && !lastSave.ok ? <Problem problem={lastSave} /> : null}
          {lastSave !== null && lastSave.ok && lastSave.data.failed !== null ? (
            <div className="space-y-2">
              <p className="text-sm">
                {lastSave.data.applied.length === 0
                  ? t('projects.settings.nothingSaved')
                  : t(lastSave.data.applied.length === 1 ? 'projects.settings.partialOne' : 'projects.settings.partialMany', {
                      count: lastSave.data.applied.length,
                      list: lastSave.data.applied.map((change) => labelOf(change.key)).join(', '),
                    })}{' '}
                <span className="font-medium">
                  {labelOf(lastSave.data.failed.change.key)}
                </span>{' '}
                {t('projects.settings.andAfter')}
              </p>
              <Problem problem={lastSave.data.failed.problem} />
            </div>
          ) : null}

          <Tabs value={shownTab} onValueChange={setTab} className="gap-4">
            <TabsList variant="line" aria-label={t('projects.settings.sectionsNav')} className="h-auto! flex-wrap justify-start gap-y-2">
              {tabs.map((each) => (
                <TabsTrigger key={each.id} value={each.id} className={cn(LINE_TAB_CLASS, 'h-8 flex-none')}>
                  <each.icon aria-hidden="true" />
                  {each.label}
                  {each.count > 0 ? (
                    <span className="rounded-full bg-warning px-1.5 text-xs font-semibold text-warning-foreground tabular-nums">
                      <span className="sr-only">{t('projects.settings.changedSr')}</span>
                      {each.count}
                    </span>
                  ) : null}
                  {each.invalid ? (
                    <>
                      <TriangleAlert className="text-destructive" aria-hidden="true" />
                      <span className="sr-only">{t('projects.settings.tabInvalidSr')}</span>
                    </>
                  ) : null}
                </TabsTrigger>
              ))}
            </TabsList>

            {groups.map(({ group, fields }, index) => (
              <TabsContent key={group.id} value={group.id} forceMount className="space-y-5 data-[state=inactive]:hidden">
                {/* Outside the fieldset: name and icon save on their own, so a form save does not lock them. */}
                {index === 0 ? <IdentityOfProject projectId={projectId} onUnsavedNameChange={setNameUnsaved} /> : null}
                {/* Disabled while a save is in flight and until its reload lands — see `busy`. */}
                <fieldset disabled={busy} aria-busy={busy} className="min-w-0">
                  <section
                    id={scoped(`settings-${group.id}`)}
                    aria-labelledby={scoped(`settings-${group.id}-title`)}
                    // The rows lay out by the card's width: the sidebar takes part of the window's.
                    className="@container rounded-xl border bg-card text-card-foreground shadow-sm"
                  >
                    <header className="rounded-t-xl border-b bg-muted/40 px-5 py-4">
                      <h3 id={scoped(`settings-${group.id}-title`)} className="text-base font-semibold tracking-tight">
                        {t(group.title)}
                      </h3>
                      <p className="text-sm text-muted-foreground">{t(group.description)}</p>
                    </header>
                    <div className="divide-y px-5">
                      {fields.map((field) => {
                        const fieldState = fieldStates.get(field.key) as FieldState;
                        const dependency = field.dependsOn;
                        const dimmed =
                          dependency !== undefined && fieldStates.get(dependency.key)?.effective === false;
                        return (
                          <div key={field.key}>
                            <FieldRow
                              field={field}
                              state={fieldState}
                              dimmed={dimmed}
                              onDraft={(input) => setDraft(field.key, input)}
                              onUndo={() => undo(field.key)}
                              onReset={() => markReset(field.key)}
                            />
                            {/* Right under the pair it draws, not at the end of the group. */}
                            {field.key === 'context_window_percent_limit' ? <ContextMeter states={fieldStates} /> : null}
                          </div>
                        );
                      })}
                    </div>
                  </section>
                </fieldset>
              </TabsContent>
            ))}

            {others.length > 0 ? (
              <TabsContent value={OTHER_TAB} forceMount className="data-[state=inactive]:hidden">
                <section
                  aria-labelledby={scoped('settings-other-title')}
                  className="rounded-xl border bg-card text-card-foreground shadow-sm"
                >
                  <header className="rounded-t-xl border-b bg-muted/40 px-5 py-4">
                    <h3 id={scoped('settings-other-title')} className="text-base font-semibold tracking-tight">
                      {t('projects.settings.other')}
                    </h3>
                    <p className="text-sm text-muted-foreground">
                      {t('projects.settings.otherBody')}{' '}
                      <code className="font-mono text-xs">devteam prefs set</code>.
                    </p>
                  </header>
                  <dl className="divide-y px-5">
                    {others.map((key) => (
                      <div key={key} className="flex flex-wrap items-center justify-between gap-2 py-3">
                        <dt className="flex items-center gap-2 font-mono text-xs">
                          {key}
                          <OriginBadge origin={loaded?.origin[key]} />
                          {loaded?.unknown.includes(key) ? <Badge variant="destructive">{t('projects.settings.unknownKey')}</Badge> : null}
                        </dt>
                        <dd className="font-mono text-xs text-muted-foreground">{JSON.stringify(loaded?.values[key])}</dd>
                      </div>
                    ))}
                  </dl>
                </section>
              </TabsContent>
            ) : null}
          </Tabs>

          <SaveBar
            dirtyCount={dirtyCount}
            invalid={blockingErrors}
            status={status}
            saving={busy}
            canSave={canSave}
            withheld={gate.withheld ? gate.reason : null}
            onDiscard={discard}
            onSave={() => void runSave()}
          />
        </>
      ) : null}
    </PageLayout>
  );
}

/** The project's name and icon. Nothing until the project is listed: both are named after it. */
function IdentityOfProject({ projectId, onUnsavedNameChange }: { projectId: string; onUnsavedNameChange: (unsaved: boolean) => void }) {
  const t = useT();
  const { projects, nameOf, projectNames, renamed } = useProjectsDirectory();
  const headingId = useId();
  const heading = useRef<HTMLHeadingElement>(null);
  const project = projects?.find((entry) => entry.project_id === projectId);
  if (project === undefined) return null;
  return (
    <div className="space-y-4">
      <div role="group" aria-label={t('nav.name.title')} className="max-w-md space-y-1">
        <p className="text-sm font-medium">{t('nav.name.title')}</p>
        <EditableProjectTitle
          // Keyed: a name being typed for one project must not carry over to another.
          key={projectId}
          projectId={projectId}
          folderName={basename(project.path)}
          storedName={projectNames[projectId]}
          onRenamed={renamed}
          headingId={headingId}
          headingRef={heading}
          onUnsavedChange={onUnsavedNameChange}
        />
      </div>
      <ProjectIconField projectId={projectId} name={nameOf(project.path, projectId)} />
    </div>
  );
}

// ── a field ──────────────────────────────────────────────────────────────────────

const originLabels = (t: Translate): Record<string, { label: string; hint: string; className: string }> => ({
  project: {
    label: t('projects.settings.originProject'),
    hint: t('projects.settings.originProjectHint'),
    className: 'border-primary/40 bg-primary/10 text-foreground',
  },
  global: {
    label: t('projects.settings.originGlobal'),
    hint: t('projects.settings.originGlobalHint'),
    className: 'text-muted-foreground',
  },
  defaults: {
    label: t('projects.settings.originDefault'),
    hint: t('projects.settings.originDefaultHint'),
    className: 'text-muted-foreground',
  },
  'consent-withheld': {
    label: t('projects.settings.originConsent'),
    hint: t('projects.settings.originConsentHint'),
    className: 'border-amber-500/50 text-amber-700 dark:text-amber-400',
  },
});

function OriginBadge({ origin }: { origin: PreferenceOrigin | undefined }) {
  const t = useT();
  if (origin === undefined) return null;
  const known = originLabels(t)[origin] ?? { label: origin, hint: t('projects.settings.originOtherHint', { origin }), className: '' };
  return (
    <Hint content={known.hint}>
      <Badge variant="outline" className={cn('font-normal', known.className)} aria-label={t('projects.settings.originAria', { label: known.label, hint: known.hint })}>
        {known.label}
      </Badge>
    </Hint>
  );
}

function FieldRow({
  field,
  state,
  dimmed,
  onDraft,
  onUndo,
  onReset,
}: {
  field: Field;
  state: FieldState;
  dimmed: boolean;
  onDraft: (input: DraftInput) => void;
  onUndo: () => void;
  onReset: () => void;
}) {
  const t = useT();
  const appLanguageEnabled = useAppLanguage().enabled;
  const id = useScopedId()(`pref-${field.key}`);
  const helpId = `${id}-help`;
  const errorId = `${id}-error`;
  const describedBy = [helpId, state.error !== null ? errorId : null].filter(Boolean).join(' ');
  const readonly = field.control.type === 'readonly';

  return (
    <div
      className={cn(
        'grid gap-3 py-4',
        // Radio cards need the width to read as cards; everything else sits beside its label.
        field.control.type !== 'cards' && '@2xl:grid-cols-[minmax(0,1fr)_minmax(0,22rem)] @2xl:gap-6',
        dimmed && 'opacity-60',
      )}
      data-changed={state.changed || undefined}
    >
      <div className="min-w-0 space-y-1">
        <div className="flex flex-wrap items-center gap-2">
          {state.changed ? (
            <span className="size-1.5 rounded-full bg-primary" aria-hidden="true" title={t('projects.settings.changed')} />
          ) : null}
          <Label id={`${id}-label`} htmlFor={readonly ? undefined : id} className="text-sm font-medium">
            {t(field.label)}
          </Label>
          {state.resetPending ? (
            <Badge variant="outline" className="font-normal text-muted-foreground">
              {state.inherited === undefined
                ? t('projects.settings.revertsInherited')
                : t('projects.settings.revertsTo', { value: describeValue(t, state.inherited) })}
            </Badge>
          ) : state.draft === undefined ? (
            <OriginBadge origin={state.origin} />
          ) : null}
          {field.consent === true ? (
            <Badge variant="outline" className="font-normal text-muted-foreground">
              {t('projects.settings.consent')}
            </Badge>
          ) : null}
        </div>
        <p id={helpId} className="text-xs text-muted-foreground">
          {t(field.key === 'language' && !appLanguageEnabled ? 'preferences.field.language.helpLocked' : field.help)}
          {dimmed && field.dependsOn !== undefined ? <span className="block italic">{t(field.dependsOn.note)}</span> : null}
        </p>
        <div className="flex gap-3 pt-0.5">
          {state.changed ? (
            <Button variant="link" size="sm" className="h-auto p-0 text-xs" onClick={onUndo}>
              <Undo2 aria-hidden="true" />
              {t('projects.settings.undo')}
            </Button>
          ) : state.origin === 'project' && !readonly ? (
            <Hint content={t('projects.settings.resetTip')}>
              <Button variant="link" size="sm" className="h-auto p-0 text-xs text-muted-foreground" onClick={onReset}>
                <RotateCcw aria-hidden="true" />
                {t('projects.settings.reset')}
              </Button>
            </Hint>
          ) : null}
        </div>
      </div>

      <div className="min-w-0 space-y-1.5">
        <Control
          id={id}
          field={field}
          state={state}
          describedBy={describedBy}
          onDraft={onDraft}
        />
        {state.error !== null ? (
          <p id={errorId} className="text-xs text-destructive">
            {state.error}
          </p>
        ) : null}
      </div>
    </div>
  );
}

/** A value as a person reads it, for the reset badge. */
function describeValue(t: Translate, value: unknown): string {
  if (value === null) return t('projects.settings.valueNotSet');
  if (typeof value === 'boolean') return value ? t('projects.settings.valueOn') : t('projects.settings.valueOff');
  if (typeof value === 'number') return formatNumber(value, regionalLocale());
  if (typeof value === 'string') return `“${value}”`;
  return JSON.stringify(value);
}

// ── controls ─────────────────────────────────────────────────────────────────────

const NULL_OPTION = '__null__';
const OTHER_OPTION = '__other__';

function encode(value: unknown): string {
  if (value === null || value === undefined) return NULL_OPTION;
  return typeof value === 'string' ? value : JSON.stringify(value);
}

function Control({
  id,
  field,
  state,
  describedBy,
  onDraft,
}: {
  id: string;
  field: Field;
  state: FieldState;
  describedBy: string;
  onDraft: (input: DraftInput) => void;
}) {
  const t = useT();
  const { control } = field;
  const invalid = state.error !== null;
  const disabled = state.resetPending;
  const shown = state.display;

  if (control.type === 'readonly') {
    return (
      <div className="flex items-center gap-2">
        <span className="font-mono text-sm">{JSON.stringify(state.original)}</span>
        <Badge variant="secondary" className="font-normal">
          {t(control.reason)}
        </Badge>
      </div>
    );
  }

  if (control.type === 'switch') {
    const list = Array.isArray(state.original) && state.draft === undefined ? (state.original as unknown[]) : null;
    const checked = list !== null ? list.length > 0 : shown === true;
    return (
      <div className="space-y-1">
        <div className="flex h-9 items-center gap-3">
          <Switch
            id={id}
            checked={checked}
            disabled={disabled}
            aria-describedby={describedBy}
            onCheckedChange={(next) => onDraft({ kind: 'value', value: next })}
          />
          <span className="text-sm text-muted-foreground" aria-hidden="true">
            {checked ? t('projects.common.on') : t('projects.common.off')}
          </span>
        </div>
        {list !== null ? (
          <p className="text-xs text-muted-foreground">
            {t('projects.settings.mutedFor', { list: list.map(String).join(', ') })}
          </p>
        ) : null}
      </div>
    );
  }

  if (control.type === 'integer') {
    const grouped = control.grouped === true;
    // The auto value is shown as an empty field with an "Auto" placeholder, not as a number.
    const isAuto = (value: unknown) => control.auto !== undefined && value === control.auto;
    const text =
      state.draft?.kind === 'text'
        ? state.draft.text
        : typeof shown === 'number' && !isAuto(shown)
          ? formatInteger(shown, grouped)
          : '';
    const current = typeof state.effective === 'number' ? state.effective : null;
    // A `null` the CLI stored for an empty value is auto too, as long as nothing is being typed.
    const autoNow =
      control.auto !== undefined && (isAuto(current) || (current === null && shown === null && state.draft === undefined));
    const step = (delta: number) => {
      // From auto there is no number to step from: start at the first real preset (200K), not at `min`.
      const seed = control.presets?.find((preset) => !isAuto(preset.value))?.value ?? control.min;
      const base = current !== null && !isAuto(current) ? current : autoNow ? seed : control.min;
      const next = Math.min(control.max, Math.max(control.min, base + delta));
      onDraft({ kind: 'text', text: formatInteger(next, grouped) });
    };
    const autoId = `${id}-auto`;
    return (
      <div className="space-y-2">
        <div className="relative">
          <Input
            id={id}
            inputMode="numeric"
            autoComplete="off"
            value={text}
            disabled={disabled}
            aria-invalid={invalid || undefined}
            aria-describedby={autoNow ? `${describedBy} ${autoId}` : describedBy}
            className="pr-20 tabular-nums"
            placeholder={control.auto !== undefined ? t('projects.settings.auto') : undefined}
            onChange={(event) => onDraft({ kind: 'text', text: event.target.value })}
            onBlur={() => {
              // Masking on blur, not per keystroke, so the caret never jumps mid-edit.
              if (current !== null && state.draft?.kind === 'text') {
                onDraft({ kind: 'text', text: isAuto(current) ? '' : formatInteger(current, grouped) });
              }
            }}
            onKeyDown={(event) => {
              if (event.key === 'ArrowUp' || event.key === 'ArrowDown') {
                event.preventDefault();
                const size = event.shiftKey ? (grouped ? 100_000 : 10) : grouped ? 1_000 : 1;
                step(event.key === 'ArrowUp' ? size : -size);
              }
            }}
          />
          <span
            className="pointer-events-none absolute inset-y-0 right-3 flex items-center text-sm text-muted-foreground"
            aria-hidden="true"
          >
            {t(control.unit)}
          </span>
          {autoNow ? (
            <span id={autoId} className="sr-only">
              {t('projects.settings.autoSr')}
            </span>
          ) : null}
        </div>
        {control.presets !== undefined ? (
          <div className="flex flex-wrap gap-1.5" role="group" aria-label={t('projects.settings.presets', { label: t(field.label) })}>
            {control.presets.map((preset) => (
              <Button
                key={preset.label}
                type="button"
                variant={(isAuto(preset.value) ? autoNow : current === preset.value) ? 'secondary' : 'outline'}
                size="xs"
                disabled={disabled}
                aria-pressed={isAuto(preset.value) ? autoNow : current === preset.value}
                onClick={() => onDraft({ kind: 'text', text: isAuto(preset.value) ? '' : formatInteger(preset.value, grouped) })}
              >
                {t(preset.label)}
              </Button>
            ))}
          </div>
        ) : null}
      </div>
    );
  }

  if (control.type === 'text') {
    const text = state.draft?.kind === 'text' ? state.draft.text : typeof shown === 'string' ? shown : '';
    return (
      <div className="space-y-2">
        <Input
            id={id}
            value={text}
            placeholder={t(control.placeholder)}
            spellCheck={false}
            autoComplete="off"
            disabled={disabled}
            aria-invalid={invalid || undefined}
            aria-describedby={describedBy}
            className="font-mono"
            onChange={(event) => onDraft({ kind: 'text', text: event.target.value })}
          />
        {control.nullable && text.trim() !== '' ? (
          <Button
            type="button"
            variant="link"
            size="sm"
            className="h-auto p-0 text-xs"
            disabled={disabled}
            onClick={() => onDraft({ kind: 'text', text: '' })}
          >
            {t(control.placeholder)}
          </Button>
        ) : null}
      </div>
    );
  }

  if (control.type === 'cards') {
    return (
      <RadioGroup
        value={encode(shown)}
        disabled={disabled}
        aria-labelledby={`${id}-label`}
        aria-describedby={describedBy}
        onValueChange={(value) => onDraft({ kind: 'value', value: value === NULL_OPTION ? null : value })}
        className="grid-cols-2 @xl:grid-cols-4"
      >
        {control.options.map((option, index) => {
          const optionId = index === 0 ? id : `${id}-${encode(option.value)}`;
          const selected = encode(shown) === encode(option.value);
          return (
            <label
              key={encode(option.value)}
              htmlFor={optionId}
              className={cn(
                'flex cursor-pointer items-start gap-2.5 rounded-lg border p-3 transition-colors hover:bg-accent/50',
                selected && 'border-primary bg-primary/5',
              )}
            >
              <RadioGroupItem value={encode(option.value)} id={optionId} className="mt-0.5" />
              <span className="space-y-0.5">
                <span className="block text-sm font-medium">{t(option.label)}</span>
                {option.description !== undefined ? (
                  <span className="block text-xs text-muted-foreground">{t(option.description)}</span>
                ) : null}
              </span>
            </label>
          );
        })}
      </RadioGroup>
    );
  }

  // select
  const booleanValues = BOOLEAN_SELECT_KEYS.has(field.key);
  const listed = new Set(control.options.map((option) => encode(option.value)));
  const otherMode =
    control.other !== undefined &&
    (state.draft?.kind === 'text' || (state.draft === undefined && !listed.has(encode(shown))));
  const otherText =
    state.draft?.kind === 'text' ? state.draft.text : typeof shown === 'string' && !listed.has(shown) ? shown : '';
  return (
    <div className="space-y-2">
      <select
        id={id}
        value={otherMode ? OTHER_OPTION : encode(shown)}
        disabled={disabled}
        aria-describedby={describedBy}
        aria-invalid={invalid || undefined}
        className={SELECT_CLASS}
        onChange={(event) => {
          const raw = event.target.value;
          if (raw === OTHER_OPTION) {
            onDraft({ kind: 'text', text: otherText });
            return;
          }
          const value: PreferenceValue =
            raw === NULL_OPTION ? null : booleanValues ? raw === 'true' : raw;
          onDraft({ kind: 'value', value });
        }}
      >
        {control.options.map((option) => (
          <option key={encode(option.value)} value={encode(option.value)}>
            {t(option.label)}
          </option>
        ))}
        {control.other !== undefined ? <option value={OTHER_OPTION}>{t(control.other.label)}</option> : null}
      </select>
      {otherMode && control.other !== undefined ? (
        <Input
          aria-label={t('projects.settings.customValue', { label: t(field.label) })}
          value={otherText}
          placeholder={t(control.other.placeholder)}
          spellCheck={false}
          autoComplete="off"
          autoFocus={state.draft?.kind === 'text' && otherText === ''}
          disabled={disabled}
          aria-invalid={invalid || undefined}
          aria-describedby={describedBy}
          className="font-mono"
          onChange={(event) => onDraft({ kind: 'text', text: event.target.value })}
        />
      ) : null}
    </div>
  );
}

// ── the context meter ───────────────────────────────────────────────────────────

/**
 * The two thresholds drawn on one bar, in tokens as well as percent — "55%" of an unknown
 * window is not something a person can judge, "110,000 tokens" is.
 */
function ContextMeter({ states }: { states: ReadonlyMap<string, FieldState> }) {
  const t = useT();
  const warning = states.get('context_window_percent_warning')?.effective;
  const limit = states.get('context_window_percent_limit')?.effective;
  const contextWindow = states.get('model_max_tokens')?.effective;
  if (typeof warning !== 'number' || typeof limit !== 'number' || warning >= limit) return null;
  // `0` is auto: the window depends on the model that runs, so there is no token count to show.
  const tokens = (percent: number) =>
    typeof contextWindow === 'number' && contextWindow > 0
      ? ' ' + t('projects.settings.meterTokens', { count: formatNumber(Math.round((contextWindow * percent) / 100), regionalLocale()) })
      : '';
  return (
    <div className="space-y-2 pb-4">
      <div
        className="relative h-2 overflow-hidden rounded-full bg-muted"
        role="img"
        aria-label={t('projects.settings.meterAria', { warning, limit })}
      >
        <div className="absolute inset-y-0 bg-amber-500/70" style={{ left: `${warning}%`, width: `${limit - warning}%` }} />
        <div className="absolute inset-y-0 right-0 bg-destructive/70" style={{ left: `${limit}%` }} />
      </div>
      <p className="text-xs text-muted-foreground">
        {t('projects.settings.meterWarn')} <span className="font-medium text-foreground">{warning}%</span>
        {tokens(warning)} {t('projects.settings.meterCritical')} <span className="font-medium text-foreground">{limit}%</span>
        {tokens(limit)}.
      </p>
    </div>
  );
}
