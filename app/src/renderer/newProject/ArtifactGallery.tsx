import { memo, useCallback, useRef, useState } from "react";
import { Download, FolderSearch, Loader2 } from "lucide-react";

import { Button } from "@/components/ui/button";
import type {
  WorkflowArtifactFile,
  WorkflowSaveAnswer,
} from "../../shared/api.js";
import { toastAnswer, toastRefusal } from "../toasts.js";
import { useCopy } from "./copy.js";
import { KIND_ICONS } from "../files/fileKind.js";
import { ThumbCard } from "../files/ThumbCard.js";
import { useRunRef, workflowTail } from "./toolWorkflow.js";
import { usePreviewQueue, type PreviewState } from "../files/usePreviewQueue.js";

type Saving =
  { readonly kind: "file"; readonly name: string } | { readonly kind: "zip" };

/** One generated image as a square card, the size of an intake file card: thumbnail, name, size and a Download button in the corner. */
const ImageCard = memo(function ImageCard({
  file,
  preview,
  busy,
  disabled,
  onDownload,
}: {
  file: WorkflowArtifactFile;
  preview: PreviewState | undefined;
  busy: boolean;
  disabled: boolean;
  onDownload: (name: string) => void;
}) {
  const COPY = useCopy();
  // A preview not asked for yet reads as loading, so the card does not flash the icon for a paint.
  const showing =
    preview?.phase === "ready"
      ? "image"
      : preview === undefined || preview.phase === "loading"
        ? "loading"
        : "icon";
  const label = COPY.run.gallery.download(file.name);
  return (
    <ThumbCard
      name={file.name}
      size={file.size}
      showing={showing}
      preview={preview}
      icon={KIND_ICONS.image}
    >
      <Button
        type="button"
        variant="secondary"
        size="icon-xs"
        aria-disabled={disabled}
        aria-busy={busy}
        aria-label={label}
        title={label}
        onClick={() => {
          if (!disabled) onDownload(file.name);
        }}
        className="absolute top-1 right-1 opacity-90 aria-disabled:cursor-not-allowed aria-disabled:opacity-50"
      >
        {busy ? (
          <Loader2 className="motion-safe:animate-spin" aria-hidden="true" />
        ) : (
          <Download aria-hidden="true" />
        )}
      </Button>
    </ThumbCard>
  );
});

/**
 * The images of a directory artifact as cards, with a download for each and one for all of them as a
 * zip. Only one save runs at a time (the main process allows one per project), so every download
 * button is aria-disabled while one is in flight (not `disabled`, which would drop the pressed button's focus). A save the user cancels says nothing.
 */
export const ArtifactGallery = memo(function ArtifactGallery({
  projectPath,
  stepId,
  artifactKey,
  files,
  truncated,
  workflow,
  onReveal,
}: {
  projectPath: string;
  stepId: string;
  artifactKey: string;
  files: readonly WorkflowArtifactFile[];
  truncated: boolean;
  /** The standalone tool the step belongs to; absent for a project workflow. */
  workflow?: string | undefined;
  /** Stable across renders, so the gallery is not drawn again for a change that is not its own. */
  onReveal: (key: string) => void;
}) {
  const COPY = useCopy();
  const runId = useRunRef();
  const [saving, setSaving] = useState<Saving | null>(null);
  const inFlight = useRef(false);
  const images = files.filter((file) => file.kind === "image");
  const others = files.length - images.length;
  const previews = usePreviewQueue(
    images.map((file) => file.name),
    useCallback(
      (name: string) =>
        window.devteam.workflowArtifactPreview(
          projectPath,
          stepId,
          artifactKey,
          name,
          ...workflowTail(workflow, runId),
        ),
      [projectPath, stepId, artifactKey, workflow, runId],
    ),
  );

  const save = useCallback(
    async (target: Saving) => {
      if (inFlight.current) return;
      inFlight.current = true;
      setSaving(target);
      const id = `save-${stepId}-${artifactKey}`;
      try {
        let answer: WorkflowSaveAnswer;
        try {
          answer =
            target.kind === "zip"
              ? await window.devteam.saveWorkflowArtifactZip(
                  projectPath,
                  stepId,
                  artifactKey,
                  ...workflowTail(workflow),
                )
              : await window.devteam.saveWorkflowArtifactFile(
                  projectPath,
                  stepId,
                  artifactKey,
                  target.name,
                  ...workflowTail(workflow),
                );
        } catch (error) {
          answer = { saved: false, cancelled: false, message: String(error) };
        }
        if (answer.saved)
          toastAnswer(
            { ok: true },
            target.kind === "zip"
              ? COPY.run.gallery.savedZip
              : COPY.run.gallery.savedFile(target.name),
            "",
            id,
          );
        else if (!answer.cancelled)
          toastRefusal(
            COPY.run.gallery.saveRefused,
            answer.message ?? COPY.run.gallery.saveFailed,
            id,
          );
      } finally {
        inFlight.current = false;
        setSaving(null);
      }
    },
    [projectPath, stepId, artifactKey, workflow],
  );
  const downloadFile = useCallback(
    (name: string) => void save({ kind: "file", name }),
    [save],
  );
  const zipping = saving?.kind === "zip";

  return (
    <div className="space-y-3">
      <p role="status" className="sr-only">
        {saving === null
          ? ""
          : saving.kind === "zip"
            ? COPY.run.gallery.savingZip
            : COPY.run.gallery.savingFile(saving.name)}
      </p>
      <div className="flex flex-wrap items-center gap-2">
        <p className="mr-auto text-sm font-medium">
          {COPY.run.gallery.images(images.length)}
        </p>
        <Button
          type="button"
          size="sm"
          aria-disabled={saving !== null}
          aria-busy={zipping}
          onClick={() => {
            if (saving === null) void save({ kind: "zip" });
          }}
          className="aria-disabled:cursor-not-allowed aria-disabled:opacity-50"
        >
          {zipping ? (
            <Loader2 className="motion-safe:animate-spin" aria-hidden="true" />
          ) : (
            <Download aria-hidden="true" />
          )}
          {zipping ? COPY.run.gallery.saving : COPY.run.gallery.downloadAll}
        </Button>
        <Button
          type="button"
          variant="outline"
          size="sm"
          onClick={() => onReveal(artifactKey)}
        >
          <FolderSearch aria-hidden="true" />
          {COPY.run.show}
        </Button>
      </div>
      {truncated ? (
        <p className="text-xs text-muted-foreground">
          {COPY.run.gallery.truncated}
        </p>
      ) : null}
      {images.length > 0 ? (
        <ul
          role="list"
          aria-label={COPY.run.gallery.list}
          className="flex flex-wrap gap-3"
        >
          {images.map((file) => (
            <ImageCard
              key={file.name}
              file={file}
              preview={previews[file.name]}
              busy={saving?.kind === "file" && saving.name === file.name}
              disabled={saving !== null}
              onDownload={downloadFile}
            />
          ))}
        </ul>
      ) : null}
      {others > 0 ? (
        <p className="text-xs text-muted-foreground">
          {COPY.run.gallery.otherFiles(others)}
        </p>
      ) : null}
    </div>
  );
});
