import type { WorkflowInputFile } from "../../shared/api.js";
import { wantsThumbnail } from "../files/fileKind.js";
import { usePreviewQueue, type PreviewState } from "../files/usePreviewQueue.js";

const loadInputPreview = (id: string) =>
  window.devteam.workflowInputPreview(id);

/** A thumbnail per chosen file that can have one (an image), through the shared request queue. */
export function usePreviews(
  files: readonly WorkflowInputFile[],
): Readonly<Record<string, PreviewState>> {
  return usePreviewQueue(
    files.filter((file) => wantsThumbnail(file.name)).map((file) => file.id),
    loadInputPreview,
  );
}
