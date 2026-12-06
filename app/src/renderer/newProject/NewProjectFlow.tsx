import type { OperationResult, WorkflowList, WorkflowQueueEntry, WorkflowSnapshot } from '../../shared/api.js';
import type { Provider } from '../../shared/providers.js';
import { Problem } from '../Problem.js';
import { BackNav } from '../BackNav.js';
import { useToolsCopy } from '../tools/copy.js';
import { ToolIntakeScreen, type BoundProject } from '../tools/ToolIntakeScreen.js';
import { IntakeScreen } from './IntakeScreen.js';
import { ResumePicker } from './ResumePicker.js';
import { useCopy } from './copy.js';
import type { FlowView } from './flowView.js';

/** The New project flow's screens, one at a time: the intake form, the runs to resume, a folder's run, and a standalone tool's intake. */
export function NewProjectFlow({
  view,
  list,
  tools,
  bound,
  onClose,
  onStarted,
  onToolStarted,
  onToolQueued,
  onOpenResumable,
  nameOf,
  onOpenIntegrations,
}: {
  view: FlowView;
  list: OperationResult<WorkflowList> | null;
  /** The standalone tools (`workflow list --kind tool`), which a tool's run screen and intake look themselves up in. */
  tools: OperationResult<WorkflowList> | null;
  /** The projects this app lists as bound, for a tool's project picker. */
  bound: readonly BoundProject[];
  onClose: () => void;
  /** A run began or was resumed: follow it and show its screen. `name` is the one typed at intake, if any. */
  onStarted: (snapshot: WorkflowSnapshot, name?: string) => void;
  /** A tool run began: follow it and show its screen. */
  onToolStarted: (snapshot: WorkflowSnapshot, provider: Provider) => void;
  /** A tool run joined the queue of a busy project. */
  onToolQueued: (entry: WorkflowQueueEntry) => void;
  /** A project was picked to resume: open its run's screen (or say why not). */
  onOpenResumable: (path: string) => Promise<void>;
  /** The project's name in this app, else its folder's name. */
  nameOf: (path: string, projectId?: string) => string;
  onOpenIntegrations: (() => void) | undefined;
}) {
  const COPY = useCopy();
  const TOOLS = useToolsCopy();
  const definitions = list !== null && list.ok ? list.data.workflows : [];
  const toolDefinitions = tools !== null && tools.ok ? tools.data.workflows : [];
  const toolNames = new Set(toolDefinitions.map((tool) => tool.name));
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
  if (view.kind === 'tool-intake') {
    const definition = toolDefinitions.find((candidate) => candidate.name === view.workflow);
    if (definition === undefined) {
      return (
        <div className="space-y-3">
          <BackNav to={COPY.intake.back} onBack={onClose} />
          {tools !== null && !tools.ok ? <Problem problem={tools} /> : <p className="text-sm text-muted-foreground">{TOOLS.intake.unknownTool}</p>}
        </div>
      );
    }
    return (
      <ToolIntakeScreen
        definition={definition}
        bound={bound}
        initialPath={view.path}
        initialProjectId={view.projectId}
        initialProvider={view.provider}
        prefill={view.prefill}
        onBack={onClose}
        onStarted={onToolStarted}
        onQueued={onToolQueued}
      />
    );
  }
  return <ResumePicker definitions={definitions} toolNames={toolNames} nameOf={nameOf} onBack={onClose} onOpen={onOpenResumable} />;
}
