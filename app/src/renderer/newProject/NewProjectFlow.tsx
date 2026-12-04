import type { OperationResult, WorkflowList, WorkflowSnapshot } from '../../shared/api.js';
import { Problem } from '../Problem.js';
import { BackNav } from '../BackNav.js';
import { IntakeScreen } from './IntakeScreen.js';
import { ResumePicker } from './ResumePicker.js';
import { RunScreen } from './RunScreen.js';
import { useCopy } from './copy.js';
import type { FlowView } from './flowView.js';

/** The New project flow's screens, one at a time: the intake form, the runs to resume, and a folder's run. */
export function NewProjectFlow({
  view,
  list,
  runs,
  onClose,
  onStarted,
  onOpenResumable,
  nameOf,
  onOpenIntegrations,
}: {
  view: FlowView;
  list: OperationResult<WorkflowList> | null;
  runs: Readonly<Record<string, WorkflowSnapshot>>;
  onClose: () => void;
  /** A run began or was resumed: follow it and show its screen. `name` is the one typed at intake, if any. */
  onStarted: (snapshot: WorkflowSnapshot, name?: string) => void;
  /** A project was picked to resume: open its run's screen (or say why not). */
  onOpenResumable: (path: string) => Promise<void>;
  /** The project's name in this app, else its folder's name. */
  nameOf: (path: string, projectId?: string) => string;
  onOpenIntegrations: (() => void) | undefined;
}) {
  const COPY = useCopy();
  const definitions = list !== null && list.ok ? list.data.workflows : [];
  if (view.kind === 'intake') {
    const definition = definitions.find((candidate) => candidate.name === view.workflow);
    if (definition === undefined) {
      return (
        <div className="space-y-3">
          <BackNav to={COPY.intake.back} onBack={onClose} />
          {list !== null && !list.ok ? <Problem problem={list} /> : <p className="text-sm text-muted-foreground">{COPY.intake.unknownType}</p>}
        </div>
      );
    }
    return <IntakeScreen definition={definition} onBack={onClose} onStarted={onStarted} onOpenIntegrations={onOpenIntegrations} />;
  }
  if (view.kind === 'resume') {
    return <ResumePicker definitions={definitions} nameOf={nameOf} onBack={onClose} onOpen={onOpenResumable} />;
  }
  const snapshot = runs[view.path];
  if (snapshot === undefined) {
    return (
      <div className="space-y-3">
        <BackNav to={COPY.run.back} onBack={onClose} />
        <p className="text-sm text-muted-foreground">{COPY.run.end.noRun}</p>
      </div>
    );
  }
  return (
    <RunScreen
      snapshot={snapshot}
      definition={definitions.find((candidate) => candidate.name === snapshot.workflow)}
      projectName={nameOf(snapshot.projectPath)}
      onBack={onClose}
      onResumed={onStarted}
    />
  );
}
