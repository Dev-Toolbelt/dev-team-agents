import { useCallback, useEffect, useRef, useState } from 'react';
import { FilePlus2, TriangleAlert } from 'lucide-react';

import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert';
import { Button } from '@/components/ui/button';
import { WORKFLOW_INPUT_LIMITS, type WorkflowInputDefinition, type WorkflowInputFile } from '../../shared/api.js';
import { FileCard } from '../files/FileCard.js';
import { FileGrid } from '../files/FileGrid.js';
import { sectionIconKind } from '../files/fileKind.js';
import { useFileOpener } from '../files/useFileOpener.js';
import { useScopedId } from '../navigation/tabScope.js';
import { toastRefusal } from '../toasts.js';
import { useCopy } from './copy.js';
import { SectionTitle } from './SectionTitle.js';
import { usePreviews } from './usePreviews.js';
import { SectionProblems } from './SectionProblems.js';
import { acceptedList, addFiles, removeFile, type SectionView } from './intakeModel.js';

/** Module scope, so its identity is stable across renders. */
const openInput = (id: string, mode: 'preview' | 'system') => window.devteam.openWorkflowInput(id, mode);

/** One kind of client file: what it is for, what is accepted, the files chosen, and the way to add or drop them. */
export function InputPicker({
  workflow,
  input,
  number,
  files,
  onChange,
  view,
  onRecheck,
  checking = false,
  disabled = false,
}: {
  workflow: string;
  input: WorkflowInputDefinition;
  /** Its place among the numbered sections, from 1; a screen without numbered sections leaves it out. */
  number?: number | undefined;
  files: readonly WorkflowInputFile[];
  onChange: (files: readonly WorkflowInputFile[]) => void;
  /** Where this section stands and the checks that failed for it. */
  view: SectionView;
  onRecheck: () => void;
  checking?: boolean;
  disabled?: boolean;
}) {
  const COPY = useCopy();
  const [refused, setRefused] = useState<readonly string[]>([]);
  const [busy, setBusy] = useState(false);
  const previews = usePreviews(files);
  const opener = useFileOpener(openInput);
  const section = useRef<HTMLElement>(null);
  const addButton = useRef<HTMLButtonElement>(null);
  // Where focus goes once the removed card is gone: the card that took its place, or (`card: null`) the Add button.
  const focusAfter = useRef<{ readonly card: string | null } | null>(null);
  const [announcement, setAnnouncement] = useState('');

  useEffect(() => {
    const target = focusAfter.current;
    if (target === null) return;
    focusAfter.current = null;
    if (target.card === null) addButton.current?.focus();
    else section.current?.querySelector<HTMLElement>(`[data-remove-id="${CSS.escape(target.card)}"]`)?.focus();
  }, [files]);

  // Stable across renders, so a card re-renders for its own file and thumbnail only.
  const latest = useRef({ files, onChange });
  latest.current = { files, onChange };
  const remove = useCallback((id: string) => {
    const now = latest.current;
    const at = now.files.findIndex((file) => file.id === id);
    const removed = now.files[at];
    if (removed === undefined) return;
    focusAfter.current = { card: now.files[at + 1]?.id ?? now.files[at - 1]?.id ?? null };
    setAnnouncement(COPY.intake.inputs.removed(removed.name));
    now.onChange(removeFile(now.files, id));
  }, []);
  const headingId = useScopedId()(`input-${input.key}`);
  const need = input.min > 0 ? COPY.intake.inputs.atLeast(input.min) : COPY.intake.inputs.optional;

  async function choose() {
    setBusy(true);
    try {
      const choice = await window.devteam.chooseWorkflowInputs(workflow, input.key);
      if (!choice.chosen) {
        // Joined, not a template literal: the hardcoded-text lint rule reads a template as visible text.
        if (choice.message !== undefined) toastRefusal(COPY.intake.inputs.refusedTitle, choice.message, ['input', input.key].join('-'));
        return;
      }
      setRefused(choice.refused);
      if (choice.refused.length > 0) setAnnouncement(`${COPY.intake.inputs.refusedTitle}: ${choice.refused.join(' ')}`);
      onChange(addFiles(files, choice.files));
    } catch (error) {
      toastRefusal(COPY.intake.inputs.refusedTitle, String(error), ['input', input.key].join('-'));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section ref={section} aria-labelledby={headingId} className="space-y-2 rounded-md border p-3">
      <p role="status" className="sr-only">
        {announcement}
      </p>
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <SectionTitle id={headingId} number={number} icon={sectionIconKind(input.extensions)} state={view.state}>
          {input.label}
        </SectionTitle>
        <p className="text-xs text-muted-foreground">
          {need}
          {input.extensions.length > 0 ? `; ${COPY.intake.inputs.accepts(acceptedList(input.extensions))}` : ''}
        </p>
      </div>
      {files.length === 0 ? (
        <p className="text-sm text-muted-foreground">{COPY.intake.inputs.none}</p>
      ) : (
        <FileGrid>
          {files.map((file) => (
            <FileCard key={file.id} file={file} preview={previews[file.id]} disabled={disabled} onOpen={opener.openFile} onRemove={remove} />
          ))}
        </FileGrid>
      )}
      <SectionProblems problems={view.problems} onRecheck={onRecheck} checking={checking} onOpenIntegrations={undefined} />
      {opener.prompt}
      {/* Not a live region itself: one that appears together with its text is often not announced,
          so the refusal is said through the section's one always-mounted status line above. */}
      <div>
        {refused.length > 0 ? (
          <Alert role="group" aria-label={COPY.intake.inputs.refusedTitle}>
            <TriangleAlert aria-hidden="true" />
            <AlertTitle>{COPY.intake.inputs.refusedTitle}</AlertTitle>
            <AlertDescription>
              <ul className="list-disc pl-4">
                {refused.map((sentence) => (
                  <li key={sentence}>{sentence}</li>
                ))}
              </ul>
            </AlertDescription>
          </Alert>
        ) : null}
      </div>
      <div className="flex flex-wrap items-center gap-3">
        <Button ref={addButton} type="button" variant="outline" size="sm" disabled={disabled || busy} onClick={() => void choose()}>
          <FilePlus2 aria-hidden="true" />
          {COPY.intake.inputs.choose}
        </Button>
        <span className="text-xs text-muted-foreground">
          {COPY.intake.inputs.limit(WORKFLOW_INPUT_LIMITS.maxFiles, WORKFLOW_INPUT_LIMITS.maxTotalBytes / (1024 * 1024))}
        </span>
      </div>
    </section>
  );
}
