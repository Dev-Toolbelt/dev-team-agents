import { useCallback } from "react";
import { CheckCircle2, Copy, ExternalLink, FolderSearch } from "lucide-react";

import { Button } from "@/components/ui/button";
import type {
  WorkflowActionAnswer,
  WorkflowArtifact,
} from "../../shared/api.js";
import { toastAnswer } from "../toasts.js";
import { ArtifactGallery } from "./ArtifactGallery.js";
import { useRunRef, workflowTail } from "./toolWorkflow.js";
import { Markdown } from "./Markdown.js";
import { useCopy } from "./copy.js";

type Action = "reveal" | "open" | "copy";

/** The documents one finished step produced, each with what can be done with it. */
export function ArtifactPanel({
  projectPath,
  stepId,
  stepTitle,
  artifacts,
  workflow,
}: {
  projectPath: string;
  stepId: string;
  stepTitle: string;
  artifacts: readonly WorkflowArtifact[];
  /** The standalone tool the step belongs to; absent for a project workflow. */
  workflow?: string | undefined;
}) {
  const COPY = useCopy();
  const runId = useRunRef();
  async function act(action: Action, key: string) {
    const bridge = window.devteam;
    let answer: WorkflowActionAnswer;
    try {
      answer =
        action === "reveal"
          ? await bridge.revealWorkflowArtifact(projectPath, stepId, key, ...workflowTail(workflow, runId))
          : action === "open"
            ? await bridge.openWorkflowArtifact(projectPath, stepId, key, ...workflowTail(workflow, runId))
            : await bridge.copyWorkflowArtifact(projectPath, stepId, key, ...workflowTail(workflow));
    } catch (error) {
      answer = { ok: false, message: String(error) };
    }
    const success =
      action === "reveal"
        ? COPY.run.shown
        : action === "open"
          ? COPY.run.opened
          : COPY.run.copied;
    toastAnswer(
      answer,
      success,
      COPY.run.actionRefused,
      // Joined, not a template literal: the hardcoded-text lint rule reads a template as visible text.
      ['artifact', stepId, key, action].join('-'),
    );
  }

  const reveal = useCallback(
    (key: string) => void act("reveal", key),
    [projectPath, stepId, workflow],
  );

  if (artifacts.length === 0)
    return <p className="text-sm text-muted-foreground">{COPY.run.noDocs}</p>;
  return (
    <div className="space-y-3">
      <p role="status" className="flex items-center gap-2 text-sm font-medium">
        <CheckCircle2
          className="size-4 text-emerald-700 dark:text-emerald-400"
          aria-hidden="true"
        />
        {COPY.run.stepDone(stepTitle)}
      </p>
      {artifacts.map((artifact) => (
        <div key={artifact.key} className="space-y-2 rounded-md border p-3">
          <p className="text-sm font-medium">{artifact.key}</p>
          <p
            className="truncate font-mono text-xs text-muted-foreground"
            title={artifact.path}
          >
            {artifact.path}
          </p>
          {artifact.kind === "markdown" && artifact.content !== null ? (
            <div
              role="region"
              tabIndex={0}
              aria-label={`${COPY.markdown.label}: ${artifact.key}`}
              className="max-h-[28rem] overflow-auto rounded-md border bg-background p-4 outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50"
            >
              <Markdown source={artifact.content} />
            </div>
          ) : null}
          {artifact.kind === "directory" && artifact.files !== undefined ? (
            <ArtifactGallery
              projectPath={projectPath}
              stepId={stepId}
              artifactKey={artifact.key}
              files={artifact.files}
              truncated={artifact.truncated === true}
              workflow={workflow}
              onReveal={reveal}
            />
          ) : (
            <div className="flex flex-wrap gap-2">
              {artifact.kind === "html" ? (
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() => void act("open", artifact.key)}
                >
                  <ExternalLink aria-hidden="true" />
                  {COPY.run.preview}
                </Button>
              ) : null}
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => void act("reveal", artifact.key)}
              >
                <FolderSearch aria-hidden="true" />
                {COPY.run.show}
              </Button>
              {artifact.kind === "markdown" && artifact.content !== null ? (
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() => void act("copy", artifact.key)}
                >
                  <Copy aria-hidden="true" />
                  {COPY.run.copy}
                </Button>
              ) : null}
            </div>
          )}
        </div>
      ))}
    </div>
  );
}
