import { useMemo } from 'react';

import type { OperationResult, WorkflowList, WorkflowSnapshot } from '../../shared/api.js';
import type { Provider } from '../../shared/providers.js';
import { Problem } from '../Problem.js';
import { BackNav } from '../BackNav.js';
import { useToolsCopy } from '../tools/copy.js';
import { ToolIntakeScreen, type BoundProject } from '../tools/ToolIntakeScreen.js';
import { IntakeScreen } from './IntakeScreen.js';
import { ResumePicker } from './ResumePicker.js';
import { RunScreen } from './RunScreen.js';
import { useCopy } from './copy.js';
import type { FlowView } from './flowView.js';

/** The New project flow's screens, one at a time: the intake form, the runs to resume, a folder's run, and a standalone tool's intake. */
export function NewProjectFlow({
  view,
  list,
  tools,
  bound,
  runs,
  onClose,
  onStarted,
  onToolStarted,
  onRunAgain,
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
  runs: Readonly<Record<string, WorkflowSnapshot>>;
  onClose: () => void;
  /** A run began or was resumed: follow it and show its screen. `name` is the one typed at intake, if any. */
  onStarted: (snapshot: WorkflowSnapshot, name?: string) => void;
  /** A tool run began: follow it and show its screen. */
  onToolStarted: (snapshot: WorkflowSnapshot, provider: Provider) => void;
  /** Open the tool's intake again, as a failed or stopped tool run is started over; a standalone run starts again with no project. */
  onRunAgain: (workflow: string, path: string, standalone: boolean) => void;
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
  const toolNames = useMemo(() => new Set(toolDefinitions.filter((tool) => tool.kind === 'tool').map((tool) => tool.name)), [tools]);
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
        onBack={onClose}
        onStarted={onToolStarted}
      />
    );
  }
  if (view.kind === 'resume') {
    return <ResumePicker definitions={definitions} toolNames={toolNames} nameOf={nameOf} onBack={onClose} onOpen={onOpenResumable} />;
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
  const definition = [...definitions, ...toolDefinitions].find((candidate) => candidate.name === snapshot.workflow);
  const runAgainName = definition?.kind === 'tool' ? definition.name : undefined;
  return (
    <RunScreen
      snapshot={snapshot}
      definition={definition}
      projectName={nameOf(snapshot.projectPath)}
      onBack={onClose}
      onResumed={onStarted}
      onRunAgain={runAgainName === undefined ? undefined : () => onRunAgain(runAgainName, snapshot.projectPath, snapshot.destination === 'standalone')}
    />
  );
}
