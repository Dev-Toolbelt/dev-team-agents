import { useEffect, useId, useRef, useState } from 'react';
import { ChevronDown, CircleAlert, FolderOpen, Loader2, Play, SlidersHorizontal } from 'lucide-react';

import { Button } from '@/components/ui/button';
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from '@/components/ui/collapsible';
import { Label } from '@/components/ui/label';
import { RadioGroup, RadioGroupItem } from '@/components/ui/radio-group';
import { cn } from '@/lib/utils';
import type { WorkflowDefinition, WorkflowPreflightRequest, WorkflowSnapshot } from '../../shared/api.js';
import type { Provider } from '../../shared/providers.js';
import { BackNav } from '../BackNav.js';
import { NATIVE_SELECT_CLASS } from '../nativeSelect.js';
import { InputPicker } from '../newProject/InputPicker.js';
import { ProviderChoice, type DetectState } from '../newProject/ProviderChoice.js';
import { SectionProblems } from '../newProject/SectionProblems.js';
import { SectionTitle } from '../newProject/SectionTitle.js';
import { useCopy } from '../newProject/copy.js';
import { inputSection, preselectProvider, sectionsWaiting, type ChecksView } from '../newProject/intakeModel.js';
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
import { useFocusOnMount } from '../onboarding/CopyButton.js';
import { toastRefusal } from '../toasts.js';
import { useToolsCopy } from './copy.js';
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
export function ToolIntakeScreen({
  definition,
  bound,
  initialPath,
  initialProjectId,
  initialProvider,
  onBack,
  onStarted,
}: {
  definition: WorkflowDefinition;
  bound: readonly BoundProject[];
  /** A project to start on (Run again). Main handed it out earlier in this session. */
  initialPath?: string | undefined;
  /** The project selected in the list: main resolves its folder, and the destination starts on "In a project". */
  initialProjectId?: string | undefined;
  /** The AI tool the earlier run used, kept when it is still usable. */
  initialProvider?: Provider | undefined;
  onBack: () => void;
  onStarted: (snapshot: WorkflowSnapshot, provider: Provider) => void;
}) {
  const COPY = useCopy();
  const TOOLS = useToolsCopy();
  const [draft, setDraft] = useState<ToolDraft>({
    ...EMPTY_TOOL_DRAFT,
    destination: initialPath !== undefined || initialProjectId !== undefined ? 'project' : 'standalone',
    path: initialPath ?? null,
  });
  const [detect, setDetect] = useState<DetectState>({ phase: 'idle' });
  const [detectAttempt, setDetectAttempt] = useState(0);
  const [starting, setStarting] = useState(false);
  // A project being offered: the select waits for the answer, and only the latest request's answer applies.
  const [offering, setOffering] = useState(false);
  const offerSeq = useRef(0);
  // Run again from a selected project: until main's answer for it arrives, the missing path is a wait, not a block.
  const [pendingInitial, setPendingInitial] = useState(initialProjectId !== undefined && bound.some((entry) => entry.id === initialProjectId));
  const preferred = useRef<Provider | null>(initialProvider ?? null);
  const headingRef = useFocusOnMount<HTMLHeadingElement>();
  const projectId = useId();
  const destinationId = useId();
  const Icon = toolIcon(definition.name);

  const shape = toolPreflightShape(definition, draft);
  const preflight = usePreflight(shape, askTool);
  const checks: ChecksView = {
    checking: preflight.checking,
    checks: preflight.last !== null && preflight.last.result.ok ? preflight.last.result.data.checks : null,
    asked: preflight.last?.request ?? null,
    current: shape,
  };
  const project = toolProjectSection(draft, checks);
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
        const usableNames = result.data.providers.installed.filter((entry) => entry.usable).map((entry) => entry.name);
        // A tool already chosen stays; else the earlier run's; else the CLI's suggestion.
        setDraft((previous) => ({
          ...previous,
          provider:
            previous.provider !== null && usableNames.includes(previous.provider)
              ? previous.provider
              : wanted !== null && usableNames.includes(wanted)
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

  async function chooseFolder() {
    try {
      const choice = await window.devteam.chooseWorkflowFolder();
      if (choice.chosen) {
        offerSeq.current += 1;
        changePath(choice.path);
      }
    } catch (error) {
      toastRefusal(COPY.intake.folder.choose, String(error), 'tool-folder');
    }
  }

  async function start() {
    if (request === null || starting) return;
    setStarting(true);
    try {
      const answer = await window.devteam.toolStart(request);
      if (answer.started) onStarted(answer.snapshot, request.provider);
      else toastRefusal(TOOLS.intake.startRefused, answer.message, 'tool-start');
    } catch (error) {
      toastRefusal(TOOLS.intake.startRefused, String(error), 'tool-start');
    } finally {
      setStarting(false);
    }
  }

  const projectName =
    draft.path === null ? null : (bound.find((entry) => entry.path === draft.path)?.name ?? (draft.path.split(/[\\/]/).filter(Boolean).at(-1) ?? draft.path));
  const known = draft.path !== null && bound.some((entry) => entry.path === draft.path);
  return (
    <section aria-labelledby="tool-intake-heading" className="mx-auto max-w-3xl space-y-5">
      <BackNav to={COPY.intake.back} onBack={onBack} />
      <header className="space-y-1">
        <h2 id="tool-intake-heading" ref={headingRef} tabIndex={-1} className="flex items-center gap-2 text-lg font-semibold outline-hidden">
          <Icon className="size-5" aria-hidden="true" />
          {TOOLS.intake.title(definition.title)}
        </h2>
        <p className="text-sm text-muted-foreground">{definition.description ?? TOOLS.intake.intro}</p>
      </header>

      <div className="space-y-3">
        {definition.inputs.map((input, index) => (
          <InputPicker
            key={input.key}
            workflow={definition.name}
            input={input}
            files={draft.inputs[input.key] ?? []}
            onChange={(files) => setDraft((previous) => ({ ...previous, inputs: { ...previous.inputs, [input.key]: files } }))}
            view={inputViews[index] ?? { state: 'empty', problems: [] }}
            onRecheck={preflight.recheck}
            checking={preflight.checking}
            disabled={starting}
          />
        ))}
      </div>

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
              {draft.destination === 'standalone' ? TOOLS.intake.summary.noProject : (projectName ?? TOOLS.intake.summary.inProject)}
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
          <section aria-labelledby="tool-project-heading" className="space-y-4 rounded-md border p-3">
            <SectionTitle id="tool-project-heading" icon="folder" state={project.state}>
              {TOOLS.intake.sections.project}
            </SectionTitle>
            <div className="space-y-2">
              <Label asChild>
                <h4 id={destinationId}>{TOOLS.intake.destination.label}</h4>
              </Label>
              <RadioGroup
                aria-labelledby={destinationId}
                value={draft.destination}
                disabled={starting}
                onValueChange={(next) => setDraft((previous) => ({ ...previous, destination: next === 'project' ? 'project' : 'standalone' }))}
                className="flex flex-wrap items-center gap-4"
              >
                {(['standalone', 'project'] as const).map((value) => (
                  <div key={value} className="flex items-center gap-2">
                    <RadioGroupItem id={`tool-destination-${value}`} value={value} />
                    <Label htmlFor={`tool-destination-${value}`}>{TOOLS.intake.destination[value]}</Label>
                  </div>
                ))}
              </RadioGroup>
            </div>
            {draft.destination === 'project' ? (
              <div className="space-y-2">
                <Label htmlFor={projectId}>{TOOLS.intake.project.label}</Label>
                <div className="flex flex-wrap items-center gap-3">
                  <select
                    id={projectId}
                    className={NATIVE_SELECT_CLASS}
                    value={draft.path ?? ''}
                    disabled={starting || offering}
                    onChange={(event) => void pickBound(event.target.value)}
                  >
                    <option value="" disabled>
                      {TOOLS.intake.project.choose}
                    </option>
                    {bound.map((entry) => (
                      <option key={entry.id} value={entry.path}>
                        {entry.name}
                      </option>
                    ))}
                    {draft.path !== null && !known ? <option value={draft.path}>{draft.path}</option> : null}
                  </select>
                  <Button type="button" variant="outline" size="sm" disabled={starting || offering} onClick={() => void chooseFolder()}>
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

          <section aria-labelledby="tool-provider-heading" className="space-y-4 rounded-md border p-3">
            <SectionTitle id="tool-provider-heading" icon="tool" state={tool.state}>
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
                onChange={(provider) => setDraft((previous) => ({ ...previous, provider }))}
              />
            </div>
            <SectionProblems problems={tool.problems} onRecheck={preflight.recheck} checking={preflight.checking} onOpenIntegrations={undefined} />
          </section>

          {optionView !== null ? (
            <section aria-labelledby="tool-options-heading" className="space-y-4 rounded-md border p-3">
              <SectionTitle id="tool-options-heading" icon="options" state={optionView.state}>
                {COPY.intake.sections.options}
              </SectionTitle>
              <p className="text-sm text-muted-foreground">{COPY.intake.options.hint}</p>
              {definition.options.map((option) => (
                <div key={option.key} className="space-y-2">
                  {/* The label and each choice are the CLI's own text, drawn as text. */}
                  <Label asChild>
                    <h4 id={'tool-option-' + option.key}>{option.label}</h4>
                  </Label>
                  <RadioGroup
                    aria-labelledby={'tool-option-' + option.key}
                    value={chosenOptions[option.key] ?? option.default}
                    disabled={starting}
                    onValueChange={(next) => setDraft((previous) => ({ ...previous, options: { ...previous.options, [option.key]: next } }))}
                    className="flex flex-wrap items-center gap-4"
                  >
                    {option.choices.map((choice) => (
                      <div key={choice.value} className="flex items-center gap-2">
                        <RadioGroupItem id={['tool-option', option.key, choice.value].join('-')} value={choice.value} />
                        <Label htmlFor={['tool-option', option.key, choice.value].join('-')}>{choice.label}</Label>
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

      <div className="flex flex-wrap items-center justify-end gap-3 pb-4">
        {/* One line, beside the button: why Start is off. Always mounted, so a change is announced. */}
        <p role="status" className="min-w-0 flex-1 text-xs text-muted-foreground">
          {waiting === 0 ? '' : COPY.intake.checks.summary(waiting) + (blocking && !settingsOpen ? ' ' + TOOLS.intake.openSettingsHint : '')}
        </p>
        <Button type="button" disabled={request === null || !preflight.ready || starting} onClick={() => void start()}>
          {starting ? <Loader2 className="motion-safe:animate-spin" aria-hidden="true" /> : <Play aria-hidden="true" />}
          {starting ? COPY.intake.starting : COPY.intake.start}
        </Button>
      </div>
    </section>
  );
}
