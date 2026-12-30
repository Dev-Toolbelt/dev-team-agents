import { useEffect, useId, useReducer, useRef, useState } from 'react';
import { ChevronDown, ChevronsUpDown, CircleAlert, Clock, FolderOpen, ListPlus, Loader2, Play, SlidersHorizontal, X } from 'lucide-react';

import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from '@/components/ui/collapsible';
import { Label } from '@/components/ui/label';
import { RadioGroup, RadioGroupItem } from '@/components/ui/radio-group';
import { cn } from '@/lib/utils';
import { MAIN_AREA_STICKY_BOTTOM } from '../mainAreaClass.js';
import type { ToolClarifyAnswers, ToolClarifyOutcome, BoardProject, WorkflowBusy, WorkflowCheck, WorkflowDefinition, WorkflowPreflightRequest, WorkflowQueueEntry, WorkflowSnapshot } from '../../shared/api.js';
import type { Translate } from '../../shared/i18n/index.js';
import type { Provider } from '../../shared/providers.js';
import { localizeToolCheck, type CheckedDestination } from '../../shared/toolChecks.js';
import { InputPicker } from '../newProject/InputPicker.js';
import { ProviderChoice, type DetectState } from '../newProject/ProviderChoice.js';
import { SectionProblems } from '../newProject/SectionProblems.js';
import { SectionTitle } from '../newProject/SectionTitle.js';
import { useCopy } from '../newProject/copy.js';
import { inputSection, preselectProvider, runnableProviders, requestSignature, sectionsWaiting, type ChecksView } from '../newProject/intakeModel.js';
import {
  EMPTY_TOOL_DRAFT,
  toToolRequest,
  toolOptionValues,
  toolHasFolder,
  toolOptionsSection,
  toolPreflightShape,
  toolProjectSection,
  toolProviderSection,
  toolStartRequest,
  toolUnclaimed,
  type ToolDraft,
} from '../newProject/toolIntakeModel.js';
import { usePreflight } from '../newProject/usePreflight.js';
import { Problem } from '../Problem.js';
import { providerChoiceLabel } from '../providers/ProviderIcon.js';
import { EnsureRuns, useRunDrafts, useRuns, type IntakePrefill } from '../runs/RunsProvider.js';
import { cleanLabel, LABEL_MAX } from '../runs/runsModel.js';
import { useAppLanguage, useT } from '../i18n/LanguageProvider.js';
import { derivedProjectIconColor } from '../../shared/projectIcons.js';
import { basename, disambiguatedNames } from '../boardModel.js';
import { ProjectIcon } from '../navigation/ProjectIcon.js';
import { useScopedId } from '../navigation/tabScope.js';
import { ProjectPicker, type ProjectEntry } from '../navigation/ProjectPicker.js';
import { useOptionalProjectsDirectory } from '../navigation/ProjectsDirectory.js';
import { useFocusOnMount } from '../onboarding/CopyButton.js';
import { PageLayout } from '../PageLayout.js';
import { toastRefusal } from '../toasts.js';
import { checkAnswers, clarifyKey, clarifyReducer, initialClarifyState, isChecking, onStart, runAnswers } from './clarifyModel.js';
import { useToolsCopy } from './copy.js';
import { saveCheckLog } from '../runs/saveLog.js';
import { PreRunQuestions } from './PreRunQuestions.js';
import { toolIcon } from './toolIcons.js';

/** A project this app lists as bound: the id main resolves the folder from, the folder, and the name the list shows. */
export interface BoundProject {
  readonly id: string;
  readonly path: string;
  readonly name: string;
}

const askTool = (request: WorkflowPreflightRequest) => window.devteam.toolPreflight(toToolRequest(request));

/**
 * The screen before a standalone tool runs: the project, the AI tool, the tool's options and the
 * client files. It composes the New project intake's sections; a tool has no repository,
 * visibility or bind type. Start stays disabled until every section is ready.
 */
export function ToolIntakeScreen(props: ToolIntakeProps) {
  return (
    <EnsureRuns>
      <ToolIntake {...props} />
    </EnsureRuns>
  );
}

interface ToolIntakeProps {
  definition: WorkflowDefinition;
  bound: readonly BoundProject[];
  initialPath?: string | undefined;
  initialProjectId?: string | undefined;
  initialProvider?: Provider | undefined;
  prefill?: IntakePrefill | null | undefined;
  onStarted: (snapshot: WorkflowSnapshot, provider: Provider) => void;
  onQueued?: ((entry: WorkflowQueueEntry) => void) | undefined;
  onHeldChange?: ((hold: IntakeHold) => void) | undefined;
}

/** What closing an intake would lose (files, options, answers) or interrupt (the pre-run check, a start). */
export interface IntakeHold {
  readonly dirty: boolean;
  readonly busy: 'check' | 'start' | null;
}

function ToolIntake({
  definition,
  bound,
  initialPath,
  initialProjectId,
  initialProvider,
  prefill,
  onStarted,
  onQueued,
  onHeldChange,
}: ToolIntakeProps) {
  const scopedId = useScopedId();
  const COPY = useCopy();
  const TOOLS = useToolsCopy();
  const t = useT();
  const drafts = useRunDrafts();
  const runs = useRuns();
  // A draft kept by this session for this tool; an intake opened for a project or from an earlier run starts fresh.
  const saved = prefill == null && initialPath === undefined && initialProjectId === undefined ? (drafts.drafts[definition.name] as SavedDraft | undefined) : undefined;
  const [draft, setDraft] = useState<ToolDraft>(
    () =>
      saved?.draft ?? {
        ...EMPTY_TOOL_DRAFT,
        destination: initialPath !== undefined || initialProjectId !== undefined ? 'project' : 'standalone',
        path: initialPath ?? null,
        ...(prefill != null
          ? {
              options: prefill.answer.options,
              inputs: prefillInputs(prefill),
            }
          : {}),
      },
  );
  const [label, setLabel] = useState(saved?.label ?? '');
  // Set by what the user does, never by what the screen fills in on its own (the AI tool, the offered project).
  const [dirty, setDirty] = useState(saved?.dirty ?? false);
  function edit(change: (previous: ToolDraft) => ToolDraft) {
    setDirty(true);
    setDraft(change);
  }
  // Files of an earlier run that are no longer where they were: Start waits until each is removed (S43).
  const [missing, setMissing] = useState<readonly string[]>(() => (prefill == null ? [] : prefill.answer.files.filter((file) => file.missing).map((file) => file.name)));
  const [detect, setDetect] = useState<DetectState>({ phase: 'idle' });
  const [detectAttempt, setDetectAttempt] = useState(0);
  const [starting, setStarting] = useState(false);
  const inFlight = useRef(false);
  // A project being offered: the picker waits for the answer, and only the latest request's answer applies.
  const [offering, setOffering] = useState(false);
  const offerSeq = useRef(0);
  // Run again from a selected project: until main's answer for it arrives, the missing path is a wait, not a block.
  const [pendingInitial, setPendingInitial] = useState(initialProjectId !== undefined && bound.some((entry) => entry.id === initialProjectId));
  const preferred = useRef<Provider | null>(initialProvider ?? null);
  const headingRef = useFocusOnMount<HTMLHeadingElement>();
  const projectId = useId();
  const projectLabelId = useId();
  const projectValueId = useId();
  const projectTrigger = useRef<HTMLButtonElement>(null);
  // Set by a pick from the list: the trigger is off while the offer runs, so the focus it could not take is given back after.
  const refocusProject = useRef(false);
  const directory = useOptionalProjectsDirectory();
  const { resolved: language } = useAppLanguage();
  const destinationId = useId();
  const Icon = toolIcon(definition.name);

  const shape = toolPreflightShape(definition, draft);
  const preflight = usePreflight(shape, askTool);
  const checks: ChecksView = {
    checking: preflight.checking,
    // The folder's own failures are said in the app's language (the CLI writes them in English).
    checks: localizedChecks(
      preflight.last !== null && preflight.last.result.ok ? preflight.last.result.data.checks : null,
      { folder: draft.path ?? '', provider: preflight.last?.request.provider ?? null },
      t,
    ),
    asked: preflight.last?.request ?? null,
    current: shape,
  };
  // A project that is only busy does not block a run: it joins the queue (ADR-0094). Any other failed check still blocks.
  const answered = preflight.result !== null && preflight.result.ok ? preflight.result.data : null;
  const failedIds = answered === null ? [] : answered.checks.filter((check) => !check.ok).map((check) => check.id);
  const queueable = draft.destination === 'project' && draft.path !== null && answered !== null && !answered.ready && failedIds.length > 0 && failedIds.every((id) => id === 'idle');
  const baseProject = toolProjectSection(draft, checks);
  const project = queueable ? { state: 'ok' as const, problems: baseProject.problems.filter((problem) => problem.id !== 'idle') } : baseProject;
  const tool = toolProviderSection(draft, checks);
  const hasOptions = definition.options.length > 0;
  const chosenOptions = toolOptionValues(definition, draft);
  const optionView = hasOptions ? toolOptionsSection(draft, checks) : null;
  const inputViews = definition.inputs.map((input) => inputSection(input, draft.inputs[input.key] ?? [], checks, toolHasFolder(draft)));
  const unclaimed = checks.checks !== null ? toolUnclaimed(definition, checks.checks) : [];
  const counted = sectionsWaiting([project, tool, ...(optionView !== null ? [optionView] : []), ...inputViews]) + (unclaimed.length > 0 ? 1 : 0);
  // Held still while a check runs, so the line is not read out on every pause in typing.
  const settled = useRef(counted);
  if (!preflight.checking) settled.current = counted;
  const waiting = settled.current;
  const request = toolStartRequest(definition, draft);

  // The run's name: what the user typed, else "<tool> · <first file>"; a name a live run already has gets " (2)" (S12 to S14).
  const firstFile = definition.inputs.map((input) => draft.inputs[input.key]?.[0]?.name).find((name) => name !== undefined);
  const defaultLabel = firstFile !== undefined ? t('runs.intake.defaultLabel', { tool: definition.title, file: firstFile }) : definition.title;
  const baseLabel = (cleanLabel(label).trim() || defaultLabel).slice(0, LABEL_MAX);
  const uniqueName = runs.uniqueLabel(baseLabel);
  const finalLabel = uniqueName.length <= LABEL_MAX ? uniqueName : runs.uniqueLabel(baseLabel.slice(0, LABEL_MAX - 6));
  const collides = uniqueName !== baseLabel;
  const labelId = useId();
  const labelHintId = useId();

  // What holds the project, said before Start: the run this app supervises, or one it does not (S16).
  const [busy, setBusy] = useState<WorkflowBusy | null>(null);
  const busyPath = queueable ? draft.path : null;
  useEffect(() => {
    if (busyPath === null) {
      setBusy(null);
      return;
    }
    let live = true;
    void window.devteam
      .workflowBusy(busyPath)
      .then((answer) => live && setBusy(answer))
      .catch(() => live && setBusy({ busy: true, label: null, external: true }));
    return () => {
      live = false;
    };
  }, [busyPath, answered]);
  const blockerName = busy !== null && busy.busy && busy.label !== null && !busy.external ? busy.label : t('runs.card.blockerExternal');
  const waitingInLine = busyPath === null ? 0 : runs.queue.filter((entry) => entry.projectPath === busyPath && entry.state === 'queued').length;

  // The draft stays for this session, per tool, until the run starts or queues.
  const dropDraft = useRef(false);
  useEffect(() => {
    if (!dropDraft.current) drafts.setDraft(definition.name, { draft, label, dirty } satisfies SavedDraft);
  }, [draft, label, dirty]);

  // The settings are folded away while they are fine. One that blocks Start opens them, once, as it starts
  // to block: the reader can close them again afterwards.
  const toolMissing = draft.provider === null && (detect.phase === 'done' || detect.phase === 'failed');
  const blocking =
    project.state === 'problem' ||
        (draft.destination === 'project' && draft.path === null && !pendingInitial) ||
    tool.state === 'problem' ||
    toolMissing ||
    optionView?.state === 'problem';
  const [settingsOpen, setSettingsOpen] = useState(false);
  const wasBlocking = useRef(false);
  useEffect(() => {
    if (blocking && !wasBlocking.current) setSettingsOpen(true);
    wasBlocking.current = blocking;
  }, [blocking]);

  // The machine's AI tools: asked with no folder for a standalone run, and for the project's folder once one is chosen.
  const detectPath = draft.destination === 'project' ? draft.path : null;
  const detects = draft.destination === 'standalone' || draft.path !== null;
  useEffect(() => {
    if (!detects) {
      setDetect({ phase: 'idle' });
      return;
    }
    let live = true;
    setDetect({ phase: 'detecting' });
    void window.devteam
      .workflowDetect(detectPath)
      .then((result) => {
        if (!live) return;
        if (!result.ok) {
          setDetect({ phase: 'failed', message: result.message });
          return;
        }
        setDetect({ phase: 'done', report: result.data });
        const wanted = preferred.current;
        preferred.current = null;
        const runnableNames: readonly string[] = runnableProviders(result.data);
        // A tool already chosen stays; else the earlier run's; else the CLI's suggestion.
        setDraft((previous) => ({
          ...previous,
          provider:
            previous.provider !== null && runnableNames.includes(previous.provider)
              ? previous.provider
              : wanted !== null && runnableNames.includes(wanted)
                ? wanted
                : preselectProvider(result.data),
        }));
      })
      .catch((error: unknown) => {
        if (live) setDetect({ phase: 'failed', message: String(error) });
      });
    return () => {
      live = false;
    };
  }, [detects, detectPath, detectAttempt]);

  // The project selected in the list: main resolves it from its id, as a pick from this screen's own list would.
  useEffect(() => {
    if (initialProjectId === undefined) return;
    const entry = bound.find((candidate) => candidate.id === initialProjectId);
    if (entry !== undefined) void pickBound(entry.path).finally(() => setPendingInitial(false));
  }, []);

  function changePath(path: string) {
    setDraft((previous) => (path === previous.path ? previous : { ...previous, path }));
  }

  async function pickBound(path: string) {
    const entry = bound.find((candidate) => candidate.path === path);
    if (entry === undefined) return;
    const mine = ++offerSeq.current;
    setOffering(true);
    try {
      const answer = await window.devteam.offerWorkflowProject(entry.id);
      if (mine !== offerSeq.current) return;
      if (answer.ok) changePath(answer.data.path);
      else toastRefusal(TOOLS.intake.project.offerFailed, answer.message, 'tool-project');
    } catch (error) {
      if (mine === offerSeq.current) toastRefusal(TOOLS.intake.project.offerFailed, String(error), 'tool-project');
    } finally {
      if (mine === offerSeq.current) setOffering(false);
    }
  }

  useEffect(() => {
    if (offering || !refocusProject.current) return;
    refocusProject.current = false;
    if (document.activeElement === document.body) projectTrigger.current?.focus();
  }, [offering]);

  async function chooseFolder() {
    try {
      const choice = await window.devteam.chooseWorkflowFolder();
      if (choice.chosen) {
        offerSeq.current += 1;
        setDirty(true);
        changePath(choice.path);
      }
    } catch (error) {
      toastRefusal(COPY.intake.folder.choose, String(error), 'tool-folder');
    }
  }

  // The pre-run check (ADR-0120): Start asks the tool whether it has questions, shows them, and starts the run itself once none is left.
  // A CLI that does not list `clarify` in its features, or a tool with no checked step, runs as it always did.
  const offersCheck = runs.features.includes('clarify') && definition.steps.some((step) => step.clarify === true);
  const [clarify, clarifyDispatch] = useReducer(clarifyReducer, undefined, () => initialClarifyState(null, prefill?.answer.clarification ?? []));
  const checkingNow = offersCheck && isChecking(clarify);
  const locked = starting || checkingNow;
  const busyWith = starting ? 'start' : checkingNow ? 'check' : null;
  useEffect(() => {
    onHeldChange?.({ dirty, busy: busyWith });
  }, [dirty, busyWith, onHeldChange]);
  const [activity, setActivity] = useState<string | null>(null);
  const checkSeq = useRef(0);
  const checkIdRef = useRef<string | null>(null);
  // A ref, not the state: a second call lands before React has re-rendered with the check running.
  const checkRunning = useRef(false);
  const clarifyKeyNow = clarifyKey({ tool: definition.name, provider: draft.provider, options: chosenOptions, inputs: draft.inputs });
  const keyRef = useRef(clarifyKeyNow);
  keyRef.current = clarifyKeyNow;
  // The check's result holds for the tool, the AI tool, the options and the files it was asked about (S28). The AI tool is
  // still being detected while it is `null`, which is not a change.
  const keyKnown = draft.provider !== null;
  useEffect(() => {
    if (offersCheck && keyKnown) clarifyDispatch({ type: 'keyChanged', key: clarifyKeyNow });
  }, [offersCheck, keyKnown, clarifyKeyNow, clarify.phase]);

  useEffect(() => {
    if (!offersCheck) return undefined;
    return window.devteam.onToolClarifyActivity((line) => {
      if (line.checkId === checkIdRef.current) setActivity(line.message);
    });
  }, [offersCheck]);
  // Leaving the screen stops a check that is still running.
  useEffect(
    () => () => {
      const running = checkIdRef.current;
      checkIdRef.current = null;
      checkSeq.current += 1;
      if (running !== null) void window.devteam.toolClarifyCancel(running).catch(() => undefined);
    },
    [],
  );

  // The one gate every launch and every check asks: the destination can take a run now (a busy project queues it).
  const startable = request !== null && (preflight.ready || queueable) && missing.length === 0;

  const failedLog = clarify.failure?.logId;
  // A clear check that answered while the destination was still being checked: it starts when that answers ready.
  const pending = useRef<{ readonly key: string; readonly signature: string; readonly answers: ToolClarifyAnswers } | null>(null);
  const signature = requestSignature(shape);

  async function launch(answers?: ToolClarifyAnswers) {
    // A ref, not the state: a second click lands before React has re-rendered with `starting`.
    if (request === null || inFlight.current) return;
    if (!startable) {
      // Said where it can be fixed; the check's result stays, so Start runs once it is.
      if (blocking) setSettingsOpen(true);
      return;
    }
    pending.current = null;
    inFlight.current = true;
    setStarting(true);
    try {
      const answer = await window.devteam.toolStart({
        ...request,
        label: finalLabel,
        ...(queueable ? { queueIfBusy: true } : {}),
        ...(answers !== undefined ? { answers } : {}),
      });
      if (answer.started) {
        dropDraft.current = true;
        drafts.clearDraft(definition.name);
        onStarted(answer.snapshot, request.provider);
      } else if (answer.queued === true) {
        dropDraft.current = true;
        drafts.clearDraft(definition.name);
        onQueued?.(answer.entry);
      } else {
        const { logId } = answer;
        toastRefusal(
          TOOLS.intake.startRefused,
          answer.message,
          'tool-start',
          logId === undefined ? undefined : { label: t('runs.log.download'), onClick: () => void saveCheckLog(t, logId), keep: true },
        );
        // Main may know something the last check did not (the folder was unbound since): ask again, so the section says it.
        preflight.recheck();
      }
    } catch (error) {
      toastRefusal(TOOLS.intake.startRefused, String(error), 'tool-start');
    } finally {
      inFlight.current = false;
      setStarting(false);
    }
  }

  // Read after an await: the destination may have changed while the check ran.
  const launchRef = useRef(launch);
  launchRef.current = launch;
  const latest = useRef({ signature, checking: preflight.checking });
  latest.current = { signature, checking: preflight.checking };

  useEffect(() => {
    const waiting = pending.current;
    if (waiting === null) return;
    // Another destination, other files or another check: what was cleared no longer starts anything.
    if (waiting.signature !== signature || waiting.key !== clarifyKeyNow) {
      pending.current = null;
      return;
    }
    if (preflight.checking) return;
    pending.current = null;
    if (startable) void launchRef.current(waiting.answers);
  }, [signature, clarifyKeyNow, preflight.checking, startable]);

  async function runCheck() {
    if (request === null || !startable || starting || inFlight.current || checkRunning.current || isChecking(clarify)) return;
    checkRunning.current = true;
    pending.current = null;
    const sent = checkAnswers(clarify);
    const askedFor = keyRef.current;
    const mine = ++checkSeq.current;
    const checkId = crypto.randomUUID();
    checkIdRef.current = checkId;
    setActivity(null);
    clarifyDispatch({ type: 'begin', key: askedFor });
    let outcome: ToolClarifyOutcome;
    try {
      outcome = await window.devteam.toolClarify({ ...request, checkId, ...(sent !== undefined ? { answers: sent } : {}) });
    } catch (error) {
      outcome = { status: 'failed', message: String(error), signin: null };
    }
    // A cancel, a second check or a screen that is gone has answered for this one already.
    if (mine !== checkSeq.current) return;
    checkRunning.current = false;
    checkIdRef.current = null;
    setActivity(null);
    clarifyDispatch({ type: 'outcome', outcome });
    // The inputs changed while the check ran: its result is out of date and does not start anything.
    if (outcome.status !== 'clear' || keyRef.current !== askedFor) return;
    const answers = { round: outcome.round, items: sent?.items ?? [] };
    if (latest.current.checking) pending.current = { key: askedFor, signature: latest.current.signature, answers };
    else await launchRef.current(answers);
  }

  function cancelCheck() {
    checkSeq.current += 1;
    checkRunning.current = false;
    const running = checkIdRef.current;
    checkIdRef.current = null;
    setActivity(null);
    clarifyDispatch({ type: 'cancel' });
    if (running !== null) void window.devteam.toolClarifyCancel(running).catch(() => undefined);
  }

  function start() {
    if (request === null || starting || inFlight.current) return;
    if (!offersCheck) {
      void launch();
      return;
    }
    const next = onStart(clarify, keyRef.current);
    if (next === 'run') void launch(runAnswers(clarify));
    else if (next === 'check') void runCheck();
  }

  /** Run anyway, at the cap: each open question the user left empty goes as `null`, and the CLI applies the recommendation and records the cap. */
  function startAnyway() {
    void launch(runAnswers(clarify));
  }

  const projectName =
    draft.path === null ? null : (bound.find((entry) => entry.path === draft.path)?.name ?? (draft.path.split(/[\\/]/).filter(Boolean).at(-1) ?? draft.path));
  const collator = new Intl.Collator(language, { sensitivity: 'base', numeric: true });
  // `disambiguatedNames` reads only the id and the root.
  const distinct = disambiguatedNames(
    bound.map((entry) => ({ project_id: entry.id, root: entry.path }) as BoardProject),
    Object.fromEntries(bound.map((entry) => [entry.id, entry.name])),
  );
  const projectEntries: readonly ProjectEntry[] = bound
    .map((entry) => ({
      id: entry.id,
      path: entry.path,
      name: distinct[entry.id] ?? entry.name,
      shared: distinct[entry.id] !== undefined,
      icon: directory?.iconOf(entry.id) ?? { color: derivedProjectIconColor(entry.id), image: null },
    }))
    .sort((left, right) => collator.compare(left.name, right.name));
  const picked = projectEntries.find((entry) => entry.path === draft.path);
  // What the picker shows, so equal names stay told apart in the summary and the busy line too.
  const shownProject = picked?.name ?? projectName;
  return (
    <PageLayout
      trail={[{ label: TOOLS.intake.title(definition.title), icon: <Icon className="size-5 shrink-0" aria-hidden="true" /> }]}
      headingRef={headingRef}
      description={definition.description ?? TOOLS.intake.intro}
      className="mx-auto max-w-3xl gap-5"
    >
      <div className="space-y-3">
        {definition.inputs.map((input, index) => (
          <InputPicker
            key={input.key}
            workflow={definition.name}
            input={input}
            files={draft.inputs[input.key] ?? []}
            onChange={(files) => edit((previous) => ({ ...previous, inputs: { ...previous.inputs, [input.key]: files } }))}
            view={inputViews[index] ?? { state: 'empty', problems: [] }}
            onRecheck={preflight.recheck}
            checking={preflight.checking}
            disabled={locked}
          />
        ))}
      </div>

      {prefill != null ? <p className="text-sm text-muted-foreground">{t('runs.intake.runAgainNote')}</p> : null}

      {missing.length > 0 ? (
        <Alert variant="destructive" role="alert">
          <CircleAlert aria-hidden="true" />
          <AlertTitle>{t('runs.intake.missingTitle')}</AlertTitle>
          <AlertDescription>
            <ul className="space-y-1">
              {missing.map((name) => (
                <li key={name} className="flex items-center gap-2">
                  <span className="min-w-0 flex-1">{t('runs.intake.missingBody', { name })}</span>
                  <Button type="button" variant="outline" size="xs" aria-label={t('runs.intake.missingRemove', { name })} onClick={() => setMissing((previous) => previous.filter((entry) => entry !== name))}>
                    <X aria-hidden="true" />
                  </Button>
                </li>
              ))}
            </ul>
          </AlertDescription>
        </Alert>
      ) : null}

      <div className="space-y-1.5">
        <Label htmlFor={labelId}>
          {t('runs.intake.label')} <span className="font-normal text-muted-foreground">{t('runs.intake.optional')}</span>
        </Label>
        <Input
          id={labelId}
          value={label}
          maxLength={LABEL_MAX}
          placeholder={defaultLabel}
          disabled={locked}
          aria-describedby={labelHintId}
          onChange={(event) => {
            setDirty(true);
            setLabel(cleanLabel(event.target.value));
          }}
        />
        <p id={labelHintId} className="text-xs text-muted-foreground">
          {t('runs.intake.helper')}
          {collides ? ' ' + t('runs.intake.collision', { label: finalLabel }) : ''}
        </p>
      </div>

      {offersCheck && (clarify.phase !== 'idle' || clarify.fields.length > 0) ? (
        <PreRunQuestions
          state={clarify}
          activity={activity}
          disabled={starting}
          notReady={!startable}
          onDownloadLog={failedLog === undefined ? undefined : () => void saveCheckLog(t, failedLog)}
          onEdit={(id, text) => {
            setDirty(true);
            clarifyDispatch({ type: 'edit', id, text });
          }}
          onUseRecommendation={(id) => {
            setDirty(true);
            clarifyDispatch({ type: 'useRecommendation', id });
          }}
          onCheckAgain={() => void runCheck()}
          onRunAnyway={startAnyway}
          onCancel={cancelCheck}
          onDismiss={() => clarifyDispatch({ type: 'dismiss' })}
          onRetry={() => void runCheck()}
        />
      ) : offersCheck ? (
        <p className="text-sm text-muted-foreground">{TOOLS.intake.clarify.idle}</p>
      ) : null}

      <p className="text-sm">{COPY.intake.privacy}</p>

      <Collapsible open={settingsOpen} onOpenChange={setSettingsOpen} className={cn('rounded-md border', blocking && 'border-warning')}>
        <CollapsibleTrigger className="flex w-full flex-wrap items-center gap-2 rounded-md p-3 text-left text-sm font-medium outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50">
          <SlidersHorizontal className="size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
          <span>{TOOLS.intake.moreSettings}</span>
          {blocking ? (
            <>
              <CircleAlert className="size-4 shrink-0 text-warning" aria-hidden="true" />
              <span className="sr-only">, {COPY.intake.status.problem}</span>
            </>
          ) : null}
          <span className="flex flex-wrap items-center gap-1.5 text-xs font-normal">
            <span className="sr-only">: </span>
            <span className="rounded-full border px-2 py-0.5 text-muted-foreground">
              {draft.destination === 'standalone' ? TOOLS.intake.summary.noProject : (shownProject ?? TOOLS.intake.summary.inProject)}
            </span>
            {draft.provider !== null || toolMissing ? (
              <span className="sr-only">, </span>
            ) : null}
            {draft.provider !== null || toolMissing ? (
              <span className="rounded-full border px-2 py-0.5 text-muted-foreground">
                {draft.provider !== null ? providerChoiceLabel(draft.provider) : TOOLS.intake.summary.noTool}
              </span>
            ) : null}
          </span>
          <ChevronDown className={cn('ml-auto size-4 shrink-0 motion-safe:transition-transform', settingsOpen && 'rotate-180')} aria-hidden="true" />
        </CollapsibleTrigger>
        <CollapsibleContent className="space-y-5 px-3 pb-3">
          <section aria-labelledby={scopedId('tool-project-heading')} className="space-y-4 rounded-md border p-3">
            <SectionTitle id={scopedId('tool-project-heading')} icon="folder" state={project.state}>
              {TOOLS.intake.sections.project}
            </SectionTitle>
            <div className="space-y-2">
              <Label asChild>
                <h4 id={destinationId}>{TOOLS.intake.destination.label}</h4>
              </Label>
              <RadioGroup
                aria-labelledby={destinationId}
                value={draft.destination}
                disabled={locked}
                onValueChange={(next) => edit((previous) => ({ ...previous, destination: next === 'project' ? 'project' : 'standalone' }))}
                className="flex flex-wrap items-center gap-4"
              >
                {(['standalone', 'project'] as const).map((value) => (
                  <div key={value} className="flex items-center gap-2">
                    <RadioGroupItem id={scopedId(`tool-destination-${value}`)} value={value} />
                    <Label htmlFor={scopedId(`tool-destination-${value}`)}>{TOOLS.intake.destination[value]}</Label>
                  </div>
                ))}
              </RadioGroup>
            </div>
            {draft.destination === 'project' ? (
              <div className="space-y-2">
                <Label id={projectLabelId} htmlFor={projectId}>
                  {TOOLS.intake.project.label}
                </Label>
                <div className="flex flex-wrap items-center gap-3">
                  <ProjectPicker
                    entries={projectEntries}
                    namesOnly
                    emptyText={TOOLS.intake.project.none}
                    {...(picked !== undefined ? { currentProjectId: picked.id } : {})}
                    onPick={(id) => {
                      const entry = projectEntries.find((each) => each.id === id);
                      if (entry === undefined) return;
                      refocusProject.current = true;
                      setDirty(true);
                      void pickBound(entry.path);
                    }}
                    trigger={
                      <Button
                        ref={projectTrigger}
                        id={projectId}
                        type="button"
                        variant="outline"
                        aria-labelledby={`${projectLabelId} ${projectValueId}`}
                        disabled={locked || offering}
                        className="h-10 w-full max-w-xs min-w-0 justify-start gap-2.5 px-2"
                      >
                        {picked !== undefined ? <ProjectIcon icon={picked.icon} name={picked.name} className="size-5.5 text-[9px]" /> : null}
                        <span id={projectValueId} className={cn('min-w-0 flex-1 truncate text-left', draft.path === null && 'text-muted-foreground')}>
                          {picked?.name ?? (draft.path === null ? TOOLS.intake.project.choose : basename(draft.path))}
                        </span>
                        <ChevronsUpDown className="shrink-0 text-muted-foreground" aria-hidden="true" />
                      </Button>
                    }
                  />
                  <Button type="button" variant="outline" size="sm" disabled={locked || offering} onClick={() => void chooseFolder()}>
                    <FolderOpen aria-hidden="true" />
                    {COPY.intake.folder.choose}
                  </Button>
                </div>
                {bound.length === 0 && draft.path === null ? <p className="text-sm text-muted-foreground">{TOOLS.intake.project.none}</p> : null}
                {draft.path !== null ? (
                  <p className="truncate font-mono text-xs text-muted-foreground" title={draft.path}>
                    {draft.path}
                  </p>
                ) : null}
              </div>
            ) : null}
            <SectionProblems problems={project.problems} onRecheck={preflight.recheck} checking={preflight.checking} onOpenIntegrations={undefined} />
          </section>

          <section aria-labelledby={scopedId('tool-provider-heading')} className="space-y-4 rounded-md border p-3">
            <SectionTitle id={scopedId('tool-provider-heading')} icon="tool" state={tool.state}>
              {TOOLS.intake.sections.tool}
            </SectionTitle>
            <div className="space-y-2">
              <Label asChild>
                <h4>{COPY.intake.provider.label}</h4>
              </Label>
              <ProviderChoice
                detect={detect}
                onRetry={() => setDetectAttempt((attempt) => attempt + 1)}
                value={draft.provider}
                onChange={(provider) => edit((previous) => ({ ...previous, provider }))}
                disabled={locked}
              />
            </div>
            <SectionProblems problems={tool.problems} onRecheck={preflight.recheck} checking={preflight.checking} onOpenIntegrations={undefined} />
          </section>

          {optionView !== null ? (
            <section aria-labelledby={scopedId('tool-options-heading')} className="space-y-4 rounded-md border p-3">
              <SectionTitle id={scopedId('tool-options-heading')} icon="options" state={optionView.state}>
                {COPY.intake.sections.options}
              </SectionTitle>
              <p className="text-sm text-muted-foreground">{COPY.intake.options.hint}</p>
              {definition.options.map((option) => (
                <div key={option.key} className="space-y-2">
                  {/* The label and each choice are the CLI's own text, drawn as text. */}
                  <Label asChild>
                    <h4 id={scopedId('tool-option-' + option.key)}>{option.label}</h4>
                  </Label>
                  <RadioGroup
                    aria-labelledby={scopedId('tool-option-' + option.key)}
                    value={chosenOptions[option.key] ?? option.default}
                    disabled={locked}
                    onValueChange={(next) => edit((previous) => ({ ...previous, options: { ...previous.options, [option.key]: next } }))}
                    className="flex flex-wrap items-center gap-4"
                  >
                    {option.choices.map((choice) => (
                      <div key={choice.value} className="flex items-center gap-2">
                        <RadioGroupItem id={scopedId(['tool-option', option.key, choice.value].join('-'))} value={choice.value} />
                        <Label htmlFor={scopedId(['tool-option', option.key, choice.value].join('-'))}>{choice.label}</Label>
                      </div>
                    ))}
                  </RadioGroup>
                </div>
              ))}
              <SectionProblems problems={optionView.problems} onRecheck={preflight.recheck} checking={preflight.checking} onOpenIntegrations={undefined} />
            </section>
          ) : null}
        </CollapsibleContent>
      </Collapsible>

      {/* The checks themselves could not run (no CLI, a refused request): said once, here. */}
      {preflight.result !== null && !preflight.result.ok ? (
        <div className="space-y-2">
          <Problem problem={preflight.result} />
          <Button type="button" variant="outline" size="xs" onClick={preflight.recheck}>
            {COPY.intake.checks.recheck}
          </Button>
        </div>
      ) : null}

      <SectionProblems problems={unclaimed} onRecheck={preflight.recheck} checking={preflight.checking} onOpenIntegrations={undefined} />

      {queueable ? (
        <Alert>
          <Clock aria-hidden="true" />
          <AlertTitle>{t('runs.intake.busyTitle')}</AlertTitle>
          <AlertDescription>
            <p className="line-clamp-2">
              {t('runs.intake.busyBody', { project: shownProject ?? '', blocker: blockerName })}
              {waitingInLine > 0 ? ' ' + t('runs.intake.busyPosition', { position: waitingInLine + 1 }) : ''}
            </p>
          </AlertDescription>
        </Alert>
      ) : null}

      <div className={cn(MAIN_AREA_STICKY_BOTTOM, 'z-10 flex flex-wrap items-center justify-end gap-3 border-t bg-background/95 py-3 backdrop-blur')}>
        {/* One line, beside the button: why Start is off. Always mounted, so a change is announced. */}
        <p role="status" className="min-w-0 flex-1 text-xs text-muted-foreground">
          {missing.length > 0
            ? t('runs.intake.missingStatus', { count: missing.length })
            : waiting === 0
              ? queueable
                ? t('runs.intake.busyStatus')
                : ''
              : COPY.intake.checks.summary(waiting) + (blocking && !settingsOpen ? ' ' + TOOLS.intake.openSettingsHint : '')}
        </p>
        <Button
          type="button"
          disabled={!startable || starting || (offersCheck && onStart(clarify, clarifyKeyNow) === 'wait')}
          onClick={start}
        >
          {starting || checkingNow ? <Loader2 className="motion-safe:animate-spin" aria-hidden="true" /> : queueable ? <ListPlus aria-hidden="true" /> : <Play aria-hidden="true" />}
          {starting ? (queueable ? t('runs.intake.queuing') : COPY.intake.starting) : checkingNow ? COPY.intake.checks.checking : queueable ? t('runs.intake.queue') : COPY.intake.start}
        </Button>
      </div>
    </PageLayout>
  );
}

function localizedChecks(checks: readonly WorkflowCheck[] | null, destination: CheckedDestination, t: Translate): readonly WorkflowCheck[] | null {
  return checks === null ? null : checks.map((check) => localizeToolCheck(check, checks, destination, t));
}

/** What this session keeps of an intake that is drawn again before its tab closes: its choices and the run name. */
interface SavedDraft {
  readonly draft: ToolDraft;
  readonly label: string;
  readonly dirty?: boolean;
}

/** The files of an earlier run that are still there, as intake files. A file's size is not known to the run record, so it reads as zero. */
function prefillInputs(prefill: IntakePrefill): ToolDraft['inputs'] {
  const byKey: Record<string, { id: string; name: string; size: number }[]> = {};
  for (const file of prefill.answer.files) {
    if (file.missing || file.id === null) continue;
    (byKey[file.key] ??= []).push({ id: file.id, name: file.name, size: 0 });
  }
  return byKey;
}
