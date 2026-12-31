import type { OperationResult, WorkflowList, WorkflowQueueEntry, WorkflowSnapshot } from '../../shared/api.js';
import type { Provider } from '../../shared/providers.js';
import { Problem } from '../Problem.js';
import { useToolsCopy } from '../tools/copy.js';
import { ToolIntakeScreen, type BoundProject, type IntakeHold } from '../tools/ToolIntakeScreen.js';
import { IntakeScreen } from './IntakeScreen.js';
import { useCopy } from './copy.js';
import type { FlowView } from './flowView.js';

/** What an intake's tab shows: the Static site's form or a standalone tool's. */
export function NewProjectFlow({
  view,
  list,
  tools,
  bound,
  onStarted,
  onToolStarted,
  onToolQueued,
  onHeldChange,
  onOpenIntegrations,
}: {
  view: FlowView;
  list: OperationResult<WorkflowList> | null;
  /** The standalone tools (`workflow list --kind tool`), which a tool's intake looks itself up in. */
  tools: OperationResult<WorkflowList> | null;
  /** The projects this app lists as bound, for a tool's project picker. */
  bound: readonly BoundProject[];
  /** A run began. `name` is the one typed at intake, if any. */
  onStarted: (snapshot: WorkflowSnapshot, name?: string) => void;
  /** A tool run began. */
  onToolStarted: (snapshot: WorkflowSnapshot, provider: Provider) => void;
  /** A tool run joined the queue of a busy project. */
  onToolQueued: (entry: WorkflowQueueEntry) => void;
  /** What closing the intake would lose or interrupt. */
  onHeldChange: (hold: IntakeHold) => void;
  onOpenIntegrations: (() => void) | undefined;
}) {
  const COPY = useCopy();
  const TOOLS = useToolsCopy();
  if (view.kind === 'intake') {
    const definition = list !== null && list.ok ? list.data.workflows.find((candidate) => candidate.name === view.workflow) : undefined;
    if (definition === undefined) {
      return list !== null && !list.ok ? <Problem problem={list} /> : <p className="text-sm text-muted-foreground">{COPY.intake.unknownType}</p>;
    }
    return <IntakeScreen definition={definition} onStarted={onStarted} onHeldChange={onHeldChange} onOpenIntegrations={onOpenIntegrations} />;
  }
  const definition = tools !== null && tools.ok ? tools.data.workflows.find((candidate) => candidate.name === view.workflow) : undefined;
  if (definition === undefined) {
    return tools !== null && !tools.ok ? <Problem problem={tools} /> : <p className="text-sm text-muted-foreground">{TOOLS.intake.unknownTool}</p>;
  }
  return (
    <ToolIntakeScreen
      definition={definition}
      bound={bound}
      initialPath={view.path}
      initialProjectId={view.projectId}
      initialProvider={view.provider}
      prefill={view.prefill}
      onStarted={onToolStarted}
      onQueued={onToolQueued}
      onHeldChange={onHeldChange}
    />
  );
}
