import { useEffect, useId, useRef, useState, type FormEvent, type KeyboardEvent, type Ref } from 'react';
import { Check, X } from 'lucide-react';
import { toast } from 'sonner';

import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { cn } from '@/lib/utils';
import { PROJECT_NAME_MAX_LENGTH, projectNameProblem } from '../../shared/api.js';
import { useT } from '../i18n/LanguageProvider.js';

/**
 * The project's display name as the screen's title, edited in place: the title reads as text
 * until it is pointed at (a text cursor and a highlight) or focused, and a click or Enter turns it
 * into a field with Save and Cancel. Enter saves, Escape cancels. App-local (see
 * `BindRequest.name`): saving never runs a CLI command, so it works even when the write gate
 * refuses the store's writes.
 *
 * An empty field saves as "no name of its own": the title goes back to the folder's name, which
 * is what the separate Reset button used to do.
 */
export function EditableProjectTitle({
  projectId,
  folderName,
  storedName,
  onRenamed,
  headingId,
  headingRef,
  onUnsavedChange,
}: {
  projectId: string;
  folderName: string;
  /** The name the app holds, absent when the title shows the folder's name. */
  storedName: string | undefined;
  /** The new stored name, or `undefined` once reset to the folder's name. */
  onRenamed: (projectId: string, name: string | undefined) => void;
  headingId: string;
  headingRef: Ref<HTMLHeadingElement>;
  /** Told while a typed name differs from the stored one, for a host that guards leaving. */
  onUnsavedChange?: ((unsaved: boolean) => void) | undefined;
}) {
  const t = useT();
  const inputId = useId();
  const errorId = useId();
  const hintId = useId();
  const renameHintId = useId();
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState('');
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const titleButtonRef = useRef<HTMLButtonElement>(null);
  const returnFocus = useRef(false);
  const shown = storedName ?? folderName;

  useEffect(() => {
    if (editing) {
      inputRef.current?.focus();
      inputRef.current?.select();
    } else if (returnFocus.current) {
      returnFocus.current = false;
      titleButtonRef.current?.focus();
    }
  }, [editing]);

  const trimmed = draft.trim();
  const invalid = trimmed !== '' ? projectNameProblem(draft, t) : null;
  const shownError = error ?? invalid;

  const unsaved = editing && trimmed !== (storedName ?? '');
  useEffect(() => {
    if (!unsaved) return;
    onUnsavedChange?.(true);
    return () => onUnsavedChange?.(false);
  }, [unsaved, onUnsavedChange]);

  function open() {
    setDraft(storedName ?? '');
    setError(null);
    setEditing(true);
  }

  function close() {
    returnFocus.current = true;
    setEditing(false);
    setError(null);
  }

  async function apply(name: string | null) {
    setPending(true);
    setError(null);
    try {
      const answer = await window.devteam.renameProject(projectId, name);
      if (!answer.ok) {
        setError(answer.message);
        return;
      }
      onRenamed(projectId, name ?? undefined);
      toast.success(name === null ? t('projects.title.reset', { name: folderName }) : t('projects.title.renamed', { name }), { duration: 4_000 });
      close();
    } catch (caught) {
      setError(t('projects.title.saveFailed', { message: caught instanceof Error ? caught.message : String(caught) }));
    } finally {
      setPending(false);
    }
  }

  function submit(event?: FormEvent) {
    event?.preventDefault();
    if (pending || invalid !== null) return;
    const next = trimmed === '' ? null : trimmed;
    // Nothing to write: the same name, or an empty field over a title that already is the folder's.
    if (next === (storedName ?? null)) {
      close();
      return;
    }
    void apply(next);
  }

  /** On the form, so Escape cancels from the field and from the ✓ and ✕ buttons alike. */
  function onKeyDown(event: KeyboardEvent<HTMLFormElement>) {
    if (event.key === 'Escape') {
      event.preventDefault();
      // Stopped here: no listener above (the window, a dialog around the screen) takes it as its own.
      event.stopPropagation();
      if (!pending) close();
    }
  }

  if (editing) {
    return (
      <form onSubmit={submit} onKeyDown={onKeyDown} className="space-y-1" noValidate>
        {/* The heading stays in the outline while the name is edited; the field is its content. */}
        <h2 id={headingId} ref={headingRef} tabIndex={-1} className="sr-only">
          {shown}
        </h2>
        <Input
          id={inputId}
          ref={inputRef}
          value={draft}
          placeholder={folderName}
          maxLength={PROJECT_NAME_MAX_LENGTH + 40}
          readOnly={pending}
          aria-busy={pending}
          aria-label={t('projects.title.fieldLabel')}
          aria-invalid={shownError !== null}
          aria-describedby={[hintId, shownError !== null ? errorId : null].filter(Boolean).join(' ')}
          onChange={(event) => {
            setDraft(event.target.value);
            setError(null);
          }}
          className="h-9 text-base font-semibold md:text-base"
        />
        <div className="flex flex-wrap items-start justify-between gap-2">
          <p id={hintId} className="text-xs text-muted-foreground">
            {t('projects.title.hint')}
          </p>
          <div className="flex gap-1">
            <Button
              type="submit"
              variant="outline"
              size="icon"
              className="size-7"
              disabled={pending || invalid !== null}
              aria-label={t('projects.title.save')}
            >
              <Check aria-hidden="true" />
            </Button>
            <Button type="button" variant="outline" size="icon" className="size-7" disabled={pending} aria-label={t('projects.common.cancel')} onClick={close}>
              <X aria-hidden="true" />
            </Button>
          </div>
        </div>
        <p id={errorId} role="alert" className="text-xs text-destructive">
          {shownError}
        </p>
      </form>
    );
  }

  return (
    <>
      <h2 id={headingId} ref={headingRef} tabIndex={-1} className="text-base font-semibold outline-none">
        <button
          ref={titleButtonRef}
          type="button"
          onClick={open}
          aria-describedby={renameHintId}
          className={cn(
            '-mx-1 cursor-text rounded-sm px-1 text-left outline-none motion-safe:transition-colors',
            'hover:bg-muted focus-visible:bg-muted focus-visible:ring-[3px] focus-visible:ring-ring/50',
          )}
        >
          {shown}
        </button>
      </h2>
      {/* A description, not part of the name, and outside the heading, which reads the name only. */}
      <span id={renameHintId} hidden>
        {t('projects.title.clickToRename')}
      </span>
    </>
  );
}
