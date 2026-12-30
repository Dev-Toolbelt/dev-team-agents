import { useEffect, useId, useRef, useState } from 'react';
import { FolderOpen, Loader2, Play } from 'lucide-react';

import { Button } from '@/components/ui/button';
import { cn } from '@/lib/utils';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { RadioGroup, RadioGroupItem } from '@/components/ui/radio-group';
import { MAIN_AREA_STICKY_BOTTOM } from '../mainAreaClass.js';
import { PROJECT_NAME_MAX_LENGTH, WORKFLOW_INPUT_LIMITS, projectNameProblem, type WorkflowDefinition, type WorkflowSnapshot, type WorkflowVisibility } from '../../shared/api.js';
import { basename as basenameOf } from '../screens/ProjectRow.js';
import { useFocusOnMount } from '../onboarding/CopyButton.js';
import { PageLayout } from '../PageLayout.js';
import { toastRefusal } from '../toasts.js';
import { InputPicker } from './InputPicker.js';
import { useT } from '../i18n/LanguageProvider.js';
import { ModeChoice } from '../ModeChoice.js';
import { Problem } from '../Problem.js';
import { ProviderChoice, type DetectState } from './ProviderChoice.js';
import { RepositoryField, useRepositoryOwners } from './RepositoryField.js';
import { SectionProblems } from './SectionProblems.js';
import { SectionTitle } from './SectionTitle.js';
import { useCopy } from './copy.js';
import {
  EMPTY_DRAFT,
  effectiveOptions,
  LIMIT_MEGABYTES,
  inputSection,
  optionsSection,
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
import { EnsureRuns, useRunDrafts, useRuns } from '../runs/RunsProvider.js';
import { useScopedId } from '../navigation/tabScope.js';
import type { IntakeHold } from '../tools/ToolIntakeScreen.js';
import { cleanLabel, LABEL_MAX } from '../runs/runsModel.js';

/** The Project and AI tool cards come first, then Options when the workflow has any; the file inputs follow. */
const FIRST_SECTION_AFTER_TOOL = 3;

/**
 * The one screen the person fills in before a workflow runs: the folder, the AI tool, the bind type, the GitHub
 * repository and the client files the workflow asks for. Generic over the definition. There is no
 * list of checks at the end: the checks run as soon as a folder is chosen, and each section shows
 * its own (a mark in its title, and what to fix inside it). Start stays disabled until every
 * section is ready.
 */
export function IntakeScreen(props: IntakeProps) {
  return (
    <EnsureRuns>
      <Intake {...props} />
    </EnsureRuns>
  );
}

/** What the screen keeps for the session when the person leaves it unfinished (keyed by the workflow). */
interface SavedDraft {
  readonly draft: IntakeDraft;
  readonly label: string;
  readonly pickedProvider?: boolean;
}

interface IntakeProps {
  definition: WorkflowDefinition;
  /** `name` is what the person typed for the project, trimmed; `''` keeps the folder's name. */
  onStarted: (snapshot: WorkflowSnapshot, name: string) => void;
  onHeldChange?: ((hold: IntakeHold) => void) | undefined;
  onOpenIntegrations: (() => void) | undefined;
}

function Intake({
  definition,
  onStarted,
  onHeldChange,
  onOpenIntegrations,
}: IntakeProps) {
  const scopedId = useScopedId();
  const COPY = useCopy();
  const t = useT();
  const runs = useRuns();
  const draftStore = useRunDrafts();
  const saved = draftStore.drafts[definition.name] as SavedDraft | undefined;
  const [draft, setDraft] = useState<IntakeDraft>(saved?.draft ?? EMPTY_DRAFT);
  const [label, setLabel] = useState(saved?.label ?? '');
  // The AI tool the screen preselects does not count as chosen; one the person picks does.
  const [pickedProvider, setPickedProvider] = useState(saved?.pickedProvider ?? false);
  const dropDraft = useRef(false);
  useEffect(() => {
    if (!dropDraft.current) draftStore.setDraft(definition.name, { draft, label, pickedProvider } satisfies SavedDraft);
  }, [draft, label, pickedProvider]);

  const [detect, setDetect] = useState<DetectState>({ phase: 'idle' });
  const [starting, setStarting] = useState(false);
  const inFlight = useRef(false);
  // What the person chose.
  const dirty =
    pickedProvider ||
    draft.path !== null ||
    draft.name !== '' ||
    label !== '' ||
    draft.repository !== '' ||
    draft.mode !== EMPTY_DRAFT.mode ||
    draft.visibility !== EMPTY_DRAFT.visibility ||
    Object.keys(draft.options).length > 0 ||
    Object.values(draft.inputs).some((files) => files.length > 0);
  useEffect(() => {
    onHeldChange?.({ dirty, busy: starting ? 'start' : null });
  }, [dirty, starting, onHeldChange]);
  const headingRef = useFocusOnMount<HTMLHeadingElement>();

  const owners = useRepositoryOwners();
  const request = toRequest(definition, draft);
  const nameId = useId();
  const nameErrorId = useId();
  const labelId = useId();
  const labelNoteId = useId();
  const trimmedName = draft.name.trim();
  // What the run is called when the field stays empty: the site and the folder's name, made unique among the live runs.
  // The folder's name, not the name typed above: that one is shown only in this app and never reaches the CLI.
  const projectLabel = draft.path === null ? '' : basenameOf(draft.path);
  const defaultLabel = projectLabel === '' ? t('runs.site.title') : t('runs.intake.siteLabel', { name: projectLabel });
  const baseLabel = (cleanLabel(label).trim() || defaultLabel).slice(0, LABEL_MAX);
  const uniqueName = runs.uniqueLabel(baseLabel);
  const finalLabel = uniqueName.length <= LABEL_MAX ? uniqueName : runs.uniqueLabel(baseLabel.slice(0, LABEL_MAX - 6));
  const collides = uniqueName !== baseLabel;
  const nameProblem = trimmedName === '' ? null : projectNameProblem(draft.name, t);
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
  const hasOptions = definition.options.length > 0;
  const chosenOptions = effectiveOptions(definition, draft);
  const optionView = hasOptions ? optionsSection(draft, checks) : null;
  const firstInputNumber = FIRST_SECTION_AFTER_TOOL + (hasOptions ? 1 : 0);
  const inputViews = definition.inputs.map((input) => inputSection(input, draft.inputs[input.key] ?? [], checks, draft.path !== null));
  // Failed checks no section shows (an id from a step this screen does not know), from the last
  // answer. Listed above Start so that button never stays off in silence.
  const unclaimed = checks.checks !== null ? unclaimedProblems(definition, checks.checks) : [];
  const counted = sectionsWaiting([project, tool, ...(optionView !== null ? [optionView] : []), ...inputViews]) + (unclaimed.length > 0 ? 1 : 0);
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
    // A ref, not the state: a second click lands before React has re-rendered with `starting`.
    if (request === null || nameProblem !== null || starting || inFlight.current) return;
    inFlight.current = true;
    setStarting(true);
    try {
      const answer = await window.devteam.workflowStart({ ...request, label: finalLabel });
      if (answer.started) {
        dropDraft.current = true;
        draftStore.clearDraft(definition.name);
        onStarted(answer.snapshot, trimmedName);
      }
      else if (answer.queued !== true) toastRefusal(COPY.intake.startRefused, answer.message, 'workflow-start');
    } catch (error) {
      toastRefusal(COPY.intake.startRefused, String(error), 'workflow-start');
    } finally {
      inFlight.current = false;
      setStarting(false);
    }
  }

  return (
    <PageLayout
      trail={[{ label: COPY.intake.title(definition.title) }]}
      headingRef={headingRef}
      description={definition.description ?? COPY.intake.intro}
      className="mx-auto max-w-3xl gap-5"
    >
      <section aria-labelledby={scopedId('project-heading')} className="space-y-4 rounded-md border p-3">
        <SectionTitle id={scopedId('project-heading')} number={1} icon="folder" state={project.state}>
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
        <div className="grid gap-2">
          <Label htmlFor={nameId}>{COPY.intake.name.label}</Label>
          <Input
            id={nameId}
            value={draft.name}
            maxLength={PROJECT_NAME_MAX_LENGTH}
            disabled={starting}
            placeholder={draft.path === null ? undefined : basenameOf(draft.path)}
            aria-invalid={nameProblem !== null}
            aria-describedby={nameErrorId}
            onChange={(event) => {
              const name = event.target.value;
              setDraft((previous) => ({ ...previous, name }));
            }}
          />
          <p id={nameErrorId} className={nameProblem !== null ? 'text-xs text-destructive' : 'text-xs text-muted-foreground'}>
            {nameProblem ?? COPY.intake.name.note}
          </p>
        </div>
        <div className="grid gap-2">
          <Label htmlFor={labelId}>
            {t('runs.intake.label')} <span className="font-normal text-muted-foreground">{t('runs.intake.optional')}</span>
          </Label>
          <Input
            id={labelId}
            value={label}
            maxLength={LABEL_MAX}
            disabled={starting}
            placeholder={defaultLabel}
            aria-describedby={labelNoteId}
            onChange={(event) => setLabel(cleanLabel(event.target.value))}
          />
          <p id={labelNoteId} className="text-xs text-muted-foreground">
            {t('runs.intake.helper')}
            {collides ? ' ' + t('runs.intake.collision', { label: finalLabel }) : ''}
          </p>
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
                <RadioGroupItem id={scopedId(`workflow-visibility-${visibility}`)} value={visibility} />
                <Label htmlFor={scopedId(`workflow-visibility-${visibility}`)}>{COPY.intake.repository[visibility]}</Label>
              </div>
            ))}
          </RadioGroup>
        </div>
        <SectionProblems problems={project.problems} onRecheck={preflight.recheck} checking={preflight.checking} onOpenIntegrations={onOpenIntegrations} />
      </section>

      <section aria-labelledby={scopedId('tool-heading')} className="space-y-4 rounded-md border p-3">
        <SectionTitle id={scopedId('tool-heading')} number={2} icon="tool" state={tool.state}>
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
            onChange={(provider) => {
              setPickedProvider(true);
              setDraft((previous) => ({ ...previous, provider }));
            }}
          />
        </div>
        <div className="space-y-2">
          <Label asChild>
            <h4 id={scopedId('workflow-mode-heading')}>{COPY.intake.mode.label}</h4>
          </Label>
          <ModeChoice labelledBy={scopedId('workflow-mode-heading')} idPrefix={scopedId('workflow-mode')} value={draft.mode} onChange={(mode) => setDraft((previous) => ({ ...previous, mode }))} disabled={starting} />
        </div>
        <SectionProblems problems={tool.problems} onRecheck={preflight.recheck} checking={preflight.checking} onOpenIntegrations={undefined} />
      </section>

      {optionView !== null ? (
        <section aria-labelledby={scopedId('options-heading')} className="space-y-4 rounded-md border p-3">
          <SectionTitle id={scopedId('options-heading')} number={FIRST_SECTION_AFTER_TOOL} icon="options" state={optionView.state}>
            {COPY.intake.sections.options}
          </SectionTitle>
          <p className="text-sm text-muted-foreground">{COPY.intake.options.hint}</p>
          {definition.options.map((option) => {
            const value = chosenOptions[option.key] ?? option.default;
            return (
              <div key={option.key} className="space-y-2">
                {/* The label and each choice are the CLI's own text, drawn as text. */}
                <Label asChild>
                  <h4 id={scopedId(`workflow-option-${option.key}`)}>{option.label}</h4>
                </Label>
                <RadioGroup
                  aria-labelledby={scopedId(`workflow-option-${option.key}`)}
                  value={value}
                  disabled={starting}
                  onValueChange={(next) => setDraft((previous) => ({ ...previous, options: { ...previous.options, [option.key]: next } }))}
                  className="flex flex-wrap items-center gap-4"
                >
                  {option.choices.map((choice) => (
                    <div key={choice.value} className="flex items-center gap-2">
                      <RadioGroupItem id={scopedId(`workflow-option-${option.key}-${choice.value}`)} value={choice.value} />
                      <Label htmlFor={scopedId(`workflow-option-${option.key}-${choice.value}`)}>{choice.label}</Label>
                    </div>
                  ))}
                </RadioGroup>
              </div>
            );
          })}
          <SectionProblems problems={optionView.problems} onRecheck={preflight.recheck} checking={preflight.checking} onOpenIntegrations={undefined} />
        </section>
      ) : null}

      <div className="space-y-3">
        {definition.inputs.map((input, index) => (
          <InputPicker
            key={input.key}
            number={firstInputNumber + index}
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

      <div className={cn(MAIN_AREA_STICKY_BOTTOM, 'z-10 flex flex-wrap items-center justify-end gap-3 border-t bg-background/95 py-3 backdrop-blur')}>
        {/* One line, beside the button: why Start is off. Always mounted, so a change is announced. */}
        <p role="status" className="min-w-0 flex-1 text-xs text-muted-foreground">
          {waiting === 0 ? '' : COPY.intake.checks.summary(waiting)}
        </p>
        <Button type="button" disabled={request === null || nameProblem !== null || !preflight.ready || starting} onClick={() => void start()}>
          {starting ? <Loader2 className="motion-safe:animate-spin" aria-hidden="true" /> : <Play aria-hidden="true" />}
          {starting ? COPY.intake.starting : COPY.intake.start}
        </Button>
      </div>
    </PageLayout>
  );
}
