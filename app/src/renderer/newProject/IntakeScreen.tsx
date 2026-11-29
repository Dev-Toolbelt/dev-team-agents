import { useEffect, useRef, useState } from 'react';
import { FolderOpen, Loader2, Play } from 'lucide-react';

import { Button } from '@/components/ui/button';
import { Label } from '@/components/ui/label';
import { RadioGroup, RadioGroupItem } from '@/components/ui/radio-group';
import { WORKFLOW_INPUT_LIMITS, type WorkflowDefinition, type WorkflowSnapshot, type WorkflowVisibility } from '../../shared/api.js';
import { BackNav } from '../BackNav.js';
import { useFocusOnMount } from '../onboarding/CopyButton.js';
import { toastRefusal } from '../toasts.js';
import { InputPicker } from './InputPicker.js';
import { ModeChoice } from '../ModeChoice.js';
import { Problem } from '../Problem.js';
import { ProviderChoice, type DetectState } from './ProviderChoice.js';
import { RepositoryField, useRepositoryOwners } from './RepositoryField.js';
import { SectionProblems } from './SectionProblems.js';
import { SectionTitle } from './SectionTitle.js';
import { COPY } from './copy.js';
import {
  EMPTY_DRAFT,
  LIMIT_MEGABYTES,
  inputSection,
  overLimits,
  preselectProvider,
  projectSection,
  sectionsWaiting,
  repositoryNote,
  toPreflightRequest,
  toRequest,
  toolSection,
  unclaimedProblems,
  type ChecksView,
  type IntakeDraft,
} from './intakeModel.js';
import { usePreflight } from './usePreflight.js';

/** The Project and AI tool cards come first; the file inputs follow. */
const FIRST_INPUT_NUMBER = 3;

/**
 * The one screen the person fills in before a workflow runs: the folder, the AI tool, the bind type, the GitHub
 * repository and the client files the workflow asks for. Generic over the definition. There is no
 * list of checks at the end: the checks run as soon as a folder is chosen, and each section shows
 * its own (a mark in its title, and what to fix inside it). Start stays disabled until every
 * section is ready.
 */
export function IntakeScreen({
  definition,
  onBack,
  onStarted,
  onOpenIntegrations,
}: {
  definition: WorkflowDefinition;
  onBack: () => void;
  onStarted: (snapshot: WorkflowSnapshot) => void;
  onOpenIntegrations: (() => void) | undefined;
}) {
  const [draft, setDraft] = useState<IntakeDraft>(EMPTY_DRAFT);
  const [detect, setDetect] = useState<DetectState>({ phase: 'idle' });
  const [starting, setStarting] = useState(false);
  const headingRef = useFocusOnMount<HTMLHeadingElement>();

  const owners = useRepositoryOwners();
  const request = toRequest(definition, draft);
  const [detectAttempt, setDetectAttempt] = useState(0);
  const asking = toPreflightRequest(definition, draft);
  const preflight = usePreflight(asking);
  // The last answer that landed, which may be for an earlier state of the form: each section
  // shows its part only while its own fields are unchanged since (`intakeModel.ts`).
  const checks: ChecksView = {
    checking: preflight.checking,
    checks: preflight.last !== null && preflight.last.result.ok ? preflight.last.result.data.checks : null,
    asked: preflight.last?.request ?? null,
    current: asking,
  };
  const project = projectSection(draft, checks);
  const tool = toolSection(draft, checks);
  const inputViews = definition.inputs.map((input) => inputSection(input, draft.inputs[input.key] ?? [], checks, draft.path !== null));
  // Failed checks no section shows (an id from a step this screen does not know), from the last
  // answer. Listed above Start so that button never stays off in silence.
  const unclaimed = checks.checks !== null ? unclaimedProblems(definition, checks.checks) : [];
  const counted = sectionsWaiting([project, tool, ...inputViews]) + (unclaimed.length > 0 ? 1 : 0);
  // The count holds still while a check runs: a section that is only being checked again would
  // otherwise move it up and back on every pause in typing, and the line would be read out each time.
  const settled = useRef(counted);
  if (!preflight.checking) settled.current = counted;
  const waiting = settled.current;

  useEffect(() => {
    const { path } = draft;
    if (path === null) return;
    let live = true;
    setDetect({ phase: 'detecting' });
    void window.devteam
      .workflowDetect(path)
      .then((result) => {
        if (!live) return;
        if (!result.ok) {
          setDetect({ phase: 'failed', message: result.message });
          return;
        }
        setDetect({ phase: 'done', report: result.data });
        setDraft((previous) => (previous.path === path ? { ...previous, provider: preselectProvider(result.data) } : previous));
      })
      .catch((error: unknown) => {
        if (live) setDetect({ phase: 'failed', message: String(error) });
      });
    return () => {
      live = false;
    };
  }, [draft.path, detectAttempt]);

  async function chooseFolder() {
    try {
      const choice = await window.devteam.chooseWorkflowFolder();
      if (choice.chosen && choice.path !== draft.path)
        setDraft((previous) => ({
          ...previous,
          path: choice.path,
          provider: null,
        }));
    } catch (error) {
      toastRefusal(COPY.intake.folder.choose, String(error), 'workflow-folder');
    }
  }

  async function start() {
    if (request === null || starting) return;
    setStarting(true);
    try {
      const answer = await window.devteam.workflowStart(request);
      if (answer.started) onStarted(answer.snapshot);
      else toastRefusal(COPY.intake.startRefused, answer.message, 'workflow-start');
    } catch (error) {
      toastRefusal(COPY.intake.startRefused, String(error), 'workflow-start');
    } finally {
      setStarting(false);
    }
  }

  return (
    <section aria-labelledby="intake-heading" className="mx-auto max-w-3xl space-y-5">
      <BackNav to={COPY.intake.back} onBack={onBack} />
      <header className="space-y-1">
        <h2 id="intake-heading" ref={headingRef} tabIndex={-1} className="text-lg font-semibold outline-hidden">
          {COPY.intake.title(definition.title)}
        </h2>
        <p className="text-sm text-muted-foreground">{definition.description ?? COPY.intake.intro}</p>
      </header>

      <section aria-labelledby="project-heading" className="space-y-4 rounded-md border p-3">
        <SectionTitle id="project-heading" number={1} icon="folder" state={project.state}>
          {COPY.intake.sections.project}
        </SectionTitle>
        <div className="space-y-2">
          <Label asChild>
            <h4>{COPY.intake.folder.label}</h4>
          </Label>
          <div className="flex flex-wrap items-center gap-3">
            <Button type="button" variant="outline" size="sm" disabled={starting} onClick={() => void chooseFolder()}>
              <FolderOpen aria-hidden="true" />
              {draft.path === null ? COPY.intake.folder.choose : COPY.intake.folder.change}
            </Button>
            <p className="min-w-0 flex-1 truncate font-mono text-xs text-muted-foreground" title={draft.path ?? undefined}>
              {draft.path ?? COPY.intake.folder.none}
            </p>
          </div>
        </div>
        <div className="flex flex-wrap items-start gap-4">
          <RepositoryField
            owners={owners}
            value={draft.repository}
            onChange={(repository) => setDraft((previous) => ({ ...previous, repository }))}
            note={repositoryNote(draft, checks)}
            disabled={starting}
          />
          <RadioGroup
            aria-label={COPY.intake.repository.visibility}
            value={draft.visibility}
            disabled={starting}
            onValueChange={(next) =>
              setDraft((previous) => ({
                ...previous,
                visibility: next as WorkflowVisibility,
              }))
            }
            className="flex items-center gap-4 pt-8"
          >
            {(['private', 'public'] as const).map((visibility) => (
              <div key={visibility} className="flex items-center gap-2">
                <RadioGroupItem id={`workflow-visibility-${visibility}`} value={visibility} />
                <Label htmlFor={`workflow-visibility-${visibility}`}>{COPY.intake.repository[visibility]}</Label>
              </div>
            ))}
          </RadioGroup>
        </div>
        <SectionProblems problems={project.problems} onRecheck={preflight.recheck} checking={preflight.checking} onOpenIntegrations={onOpenIntegrations} />
      </section>

      <section aria-labelledby="tool-heading" className="space-y-4 rounded-md border p-3">
        <SectionTitle id="tool-heading" number={2} icon="tool" state={tool.state}>
          {COPY.intake.sections.tool}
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
        <div className="space-y-2">
          <Label asChild>
            <h4 id="workflow-mode-heading">{COPY.intake.mode.label}</h4>
          </Label>
          <ModeChoice labelledBy="workflow-mode-heading" idPrefix="workflow-mode" value={draft.mode} onChange={(mode) => setDraft((previous) => ({ ...previous, mode }))} disabled={starting} />
        </div>
        <SectionProblems problems={tool.problems} onRecheck={preflight.recheck} checking={preflight.checking} onOpenIntegrations={undefined} />
      </section>

      <div className="space-y-3">
        {definition.inputs.map((input, index) => (
          <InputPicker
            key={input.key}
            number={FIRST_INPUT_NUMBER + index}
            workflow={definition.name}
            input={input}
            files={draft.inputs[input.key] ?? []}
            onChange={(files) =>
              setDraft((previous) => ({
                ...previous,
                inputs: { ...previous.inputs, [input.key]: files },
              }))
            }
            view={inputViews[index] ?? { state: 'empty', problems: [] }}
            onRecheck={preflight.recheck} checking={preflight.checking}
            disabled={starting}
          />
        ))}
        <p className="text-sm">{COPY.intake.privacy}</p>
        {overLimits(draft) ? (
          <p role="alert" className="text-sm text-destructive">
            {COPY.intake.inputs.overLimit(WORKFLOW_INPUT_LIMITS.maxFiles, LIMIT_MEGABYTES)}
          </p>
        ) : null}
      </div>

      {/* The checks themselves could not run (no CLI, a refused request): said once, here, since no section owns it. */}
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
          {waiting === 0 ? '' : COPY.intake.checks.summary(waiting)}
        </p>
        <Button type="button" disabled={request === null || !preflight.ready || starting} onClick={() => void start()}>
          {starting ? <Loader2 className="motion-safe:animate-spin" aria-hidden="true" /> : <Play aria-hidden="true" />}
          {starting ? COPY.intake.starting : COPY.intake.start}
        </Button>
      </div>
    </section>
  );
}
