import { useEffect, useRef, useState } from 'react';
import { Download, FileText, FolderOpen, FolderSearch, Loader2 } from 'lucide-react';

import { Button } from '@/components/ui/button';
import { toastInfo, toastRefusal } from '../toasts.js';
import { useToolsCopy } from './copy.js';

/**
 * The end of a standalone tool run (ADR-0092): the files it generated, and what to do with them.
 * The run folder is the CLI's, so the files are saved or revealed through main, which holds the
 * path and the dialogs. The paths are run-relative text from the CLI, drawn as text.
 */
export function ToolResults({ projectPath, workflow, files }: { projectPath: string; workflow: string; files: readonly string[] | undefined }) {
  const COPY = useToolsCopy();
  const [busy, setBusy] = useState<'zip' | 'folder' | null>(null);
  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);
  if (files === undefined || files.length === 0) return null;

  async function save(as: 'zip' | 'folder') {
    setBusy(as);
    try {
      const answer = await window.devteam.saveToolResults(projectPath, workflow, as);
      if (answer.saved) toastInfo(COPY.run.results.saved, 'tool-results-save');
      else if (!answer.cancelled) toastRefusal(COPY.run.results.saveFailed, answer.message ?? '', 'tool-results-save');
    } catch (error) {
      toastRefusal(COPY.run.results.saveFailed, String(error), 'tool-results-save');
    } finally {
      if (mounted.current) setBusy(null);
    }
  }

  async function reveal() {
    try {
      const answer = await window.devteam.revealToolFolder(projectPath);
      if (!answer.ok) toastRefusal(COPY.run.results.revealFailed, answer.message, 'tool-results-reveal');
    } catch (error) {
      toastRefusal(COPY.run.results.revealFailed, String(error), 'tool-results-reveal');
    }
  }

  return (
    <section aria-labelledby="tool-results-heading" className="space-y-3 rounded-md border p-3">
      <h3 id="tool-results-heading" className="text-sm font-medium">
        {COPY.run.results.title}
      </h3>
      <ul aria-label={COPY.run.results.label} className="max-h-48 space-y-1 overflow-auto font-mono text-xs">
        {files.map((file) => (
          <li key={file} className="flex items-center gap-2">
            <FileText className="size-3.5 shrink-0 text-muted-foreground" aria-hidden="true" />
            <span className="min-w-0 break-all">{file}</span>
          </li>
        ))}
      </ul>
      <div className="flex flex-wrap items-center gap-2">
        <Button type="button" size="sm" disabled={busy !== null} aria-busy={busy === 'zip'} onClick={() => void save('zip')}>
          {busy === 'zip' ? <Loader2 className="motion-safe:animate-spin" aria-hidden="true" /> : <Download aria-hidden="true" />}
          {COPY.run.results.download}
        </Button>
        <Button type="button" size="sm" variant="outline" disabled={busy !== null} aria-busy={busy === 'folder'} onClick={() => void save('folder')}>
          {busy === 'folder' ? <Loader2 className="motion-safe:animate-spin" aria-hidden="true" /> : <FolderOpen aria-hidden="true" />}
          {COPY.run.results.saveToFolder}
        </Button>
        <Button type="button" size="sm" variant="outline" onClick={() => void reveal()}>
          <FolderSearch aria-hidden="true" />
          {COPY.run.results.reveal}
        </Button>
      </div>
    </section>
  );
}
