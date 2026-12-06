import { useCallback, useEffect, useState } from 'react';
import { ExternalLink, FileX, FolderSearch, Loader2 } from 'lucide-react';

import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import type { WorkflowArtifact } from '../../shared/api.js';
import { FileGrid } from '../files/FileGrid.js';
import { KIND_ICONS, extensionOf, kindLabel, kindOfName } from '../files/fileKind.js';
import { ThumbCard } from '../files/ThumbCard.js';
import { useFileOpener } from '../files/useFileOpener.js';
import { usePreviewQueue } from '../files/usePreviewQueue.js';
import { useT } from '../i18n/LanguageProvider.js';
import { ArtifactGallery } from '../newProject/ArtifactGallery.js';
import { useRunRef, workflowTail } from '../newProject/toolWorkflow.js';
import type { ArtifactsState } from '../newProject/useStepArtifacts.js';
import { toastAnswer } from '../toasts.js';

export interface StepArtifacts {
  readonly stepId: string;
  readonly stepTitle: string;
  readonly state: ArtifactsState | undefined;
}

/**
 * What the project's library says of each file, by its path: whether it is still there. The read also lets main accept
 * those paths for opening, previewing and revealing. `null` while it is read, and for a project the app does not list
 * (a run folder with no project): there the artifact calls stay the only way to a file.
 */
function useListedFiles(projectPath: string, enabled: boolean): ReadonlyMap<string, boolean> | null {
  const [listed, setListed] = useState<ReadonlyMap<string, boolean> | null>(null);
  useEffect(() => {
    if (!enabled) {
      setListed(null);
      return;
    }
    let live = true;
    window.devteam
      .workflowOutputs(projectPath)
      .then((answer) => {
        if (!live) return;
        setListed(answer.ok ? new Map(answer.data.groups.flatMap((group) => group.items.map((item) => [item.path, item.exists] as const))) : null);
      })
      .catch(() => live && setListed(null));
    return () => {
      live = false;
    };
  }, [projectPath, enabled]);
  return listed;
}

function nameOf(path: string): string {
  return path.split(/[\\/]/).filter(Boolean).at(-1) ?? path;
}

/**
 * What the run wrote, as cards: images as thumbnails (the existing gallery), any other document with the first lines of
 * its text. Each file offers Abrir (an HTML page opens in the preview window) and Mostrar na pasta. A document the CLI
 * could not read is not listed as a card, and the empty line says so (design § 8.3).
 */
export function ProducedFiles({
  projectPath,
  workflow,
  steps,
  loading,
  listed: inProject = false,
}: {
  projectPath: string;
  workflow: string | undefined;
  steps: readonly StepArtifacts[];
  loading: boolean;
  /** The run belongs to a project this app lists: its files can be opened, previewed and revealed by path. */
  listed?: boolean;
}) {
  const t = useT();
  const runId = useRunRef();
  const act = useCallback(
    async (action: 'reveal' | 'open', stepId: string, key: string) => {
      const bridge = window.devteam;
      const tail = workflowTail(workflow, runId);
      try {
        const answer =
          action === 'reveal'
            ? await bridge.revealWorkflowArtifact(projectPath, stepId, key, ...tail)
            : await bridge.openWorkflowArtifact(projectPath, stepId, key, ...tail);
        toastAnswer(answer, action === 'reveal' ? t('runs.detail.fileShown') : t('runs.detail.fileOpened'), t('runs.detail.fileRefused'), ['artifact', stepId, key, action].join('-'));
      } catch (error) {
        toastAnswer({ ok: false, message: String(error) }, '', t('runs.detail.fileRefused'), ['artifact', stepId, key, action].join('-'));
      }
    },
    [projectPath, workflow, runId, t],
  );
  const index = useListedFiles(projectPath, inProject);
  const { openFile, prompt } = useFileOpener((id, mode) => window.devteam.openWorkflowOutput(id, mode));
  const present = (path: string): boolean | null => (index === null || !index.has(path) ? null : (index.get(path) ?? null));
  const openListed = useCallback(
    async (path: string) => {
      const id = ['output', path].join('-');
      try {
        const file = await window.devteam.workflowOutputFile(projectPath, path);
        if (file.ok) openFile({ id: file.id, name: file.name });
        else toastAnswer(file, '', t('runs.detail.fileRefused'), id);
      } catch (error) {
        toastAnswer({ ok: false, message: String(error) }, '', t('runs.detail.fileRefused'), id);
      }
    },
    [projectPath, openFile, t],
  );
  const revealListed = useCallback(
    async (path: string) => {
      const id = ['output', path, 'reveal'].join('-');
      try {
        toastAnswer(await window.devteam.revealWorkflowOutput(projectPath, path), t('runs.detail.fileShown'), t('runs.detail.fileRefused'), id);
      } catch (error) {
        toastAnswer({ ok: false, message: String(error) }, '', t('runs.detail.fileRefused'), id);
      }
    },
    [projectPath, t],
  );
  const reveal = useCallback((stepId: string) => (key: string) => void act('reveal', stepId, key), [act]);

  const items: { readonly stepId: string; readonly artifact: WorkflowArtifact }[] = steps.flatMap((step) =>
    step.state?.phase === 'done' ? step.state.artifacts.map((artifact) => ({ stepId: step.stepId, artifact })) : [],
  );
  const imagePaths = items.filter(({ artifact }) => artifact.kind === 'image' && artifact.files === undefined && present(artifact.path) === true).map(({ artifact }) => artifact.path);
  const previews = usePreviewQueue(imagePaths, (path) => window.devteam.workflowOutputPreview(projectPath, path));
  if (items.length === 0) {
    return loading ? (
      <p role="status" className="flex items-center gap-2 text-sm text-muted-foreground">
        <Loader2 className="size-4 motion-safe:animate-spin" aria-hidden="true" />
        {t('runs.detail.filesLoading')}
      </p>
    ) : (
      <p className="text-sm text-muted-foreground">{t('runs.detail.filesNone')}</p>
    );
  }
  return (
    <>
      {prompt}
      <FileGrid aria-label={t('runs.detail.files')}>
        {items.map(({ stepId, artifact }) => {
          const itemKey = [stepId, artifact.key].join('|');
          const name = nameOf(artifact.path);
          if (artifact.kind === 'directory' && artifact.files !== undefined) {
            return (
              <li key={itemKey} className="col-span-full rounded-lg border bg-card p-3">
                <p className="mb-2 text-sm font-medium">{artifact.key}</p>
                <ArtifactGallery projectPath={projectPath} stepId={stepId} artifactKey={artifact.key} files={artifact.files} truncated={artifact.truncated === true} workflow={workflow} onReveal={reveal(stepId)} />
              </li>
            );
          }
          const exists = present(artifact.path);
          const missing = exists === false;
          const byPath = exists === true;
          const preview = previews[artifact.path];
          const kind = kindOfName(name);
          const canOpen = byPath || artifact.kind === 'html';
          const showing = missing ? 'icon' : preview?.phase === 'ready' ? 'image' : preview?.phase === 'loading' ? 'loading' : 'icon';
          return (
            <ThumbCard key={itemKey} name={name} kind={kindLabel(kind, extensionOf(name), t)} showing={showing} preview={missing ? undefined : preview} icon={KIND_ICONS[kind]}>
              {missing ? (
                <Badge variant="outline" className="absolute top-1 left-1 bg-card">
                  <FileX aria-hidden="true" />
                  {t('runs.detail.fileNotFound')}
                </Badge>
              ) : null}
              <span className="absolute top-1 right-1 flex gap-1">
                {canOpen || missing ? (
                  <Button
                    type="button"
                    size="icon-xs"
                    variant="secondary"
                    disabled={missing}
                    aria-label={t('runs.detail.fileOpenLabel', { name })}
                    title={t('runs.detail.fileOpen')}
                    onClick={() => (byPath ? void openListed(artifact.path) : void act('open', stepId, artifact.key))}
                  >
                    <ExternalLink aria-hidden="true" />
                  </Button>
                ) : null}
                <Button
                  type="button"
                  size="icon-xs"
                  variant="secondary"
                  disabled={missing}
                  aria-label={t('runs.detail.fileRevealLabel', { name })}
                  title={t('runs.detail.fileReveal')}
                  onClick={() => (byPath ? void revealListed(artifact.path) : void act('reveal', stepId, artifact.key))}
                >
                  <FolderSearch aria-hidden="true" />
                </Button>
              </span>
            </ThumbCard>
          );
        })}
      </FileGrid>
    </>
  );
}
