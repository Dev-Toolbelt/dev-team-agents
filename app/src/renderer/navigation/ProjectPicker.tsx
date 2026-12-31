/**
 * The one searchable list of bound projects (ADR-0124), behind both the sidebar's switcher and the
 * tab strip's "+": a combobox over a listbox, so focus stays in the search field.
 */
import { useEffect, useId, useMemo, useRef, useState, type KeyboardEvent, type ReactElement } from 'react';
import { Check, FolderPlus, Folders, Link2 } from 'lucide-react';

import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover';
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip';
import { cn } from '@/lib/utils';
import type { BoardProject } from '../../shared/api.js';
import type { ProjectIcon as ProjectIconData } from '../../shared/projectIcons.js';
import { basename, disambiguatedNames } from '../boardModel.js';
import { useT } from '../i18n/LanguageProvider.js';
import { ProjectIcon } from './ProjectIcon.js';
import { useProjectsDirectory } from './ProjectsDirectory.js';

export interface ProjectEntry {
  readonly id: string;
  readonly path: string;
  /** The name to show, told apart from any other project that goes by the same one. */
  readonly name: string;
  /** Another project goes by the same name, so the path is worth showing. */
  readonly shared: boolean;
  readonly icon: ProjectIconData;
}

/** The bound projects as the navigation shows them; empty while loading and after a failed read. */
export function useProjectEntries(): readonly ProjectEntry[] {
  const { projects, nameOf, iconOf } = useProjectsDirectory();
  return useMemo(() => {
    const listed = projects ?? [];
    const names = Object.fromEntries(listed.map((each) => [each.project_id, nameOf(each.path, each.project_id)]));
    // `disambiguatedNames` reads only the id and the root.
    const distinct = disambiguatedNames(
      listed.map((each) => ({ project_id: each.project_id, root: each.path }) as BoardProject),
      names,
    );
    return listed.map((each) => ({
      id: each.project_id,
      path: each.path,
      name: distinct[each.project_id] ?? names[each.project_id] ?? basename(each.path),
      shared: distinct[each.project_id] !== undefined,
      icon: iconOf(each.project_id),
    }));
  }, [projects, nameOf, iconOf]);
}

export interface ProjectPickerProps {
  /** The button that opens the list. It gets the popover's props and the focus back on close. */
  readonly trigger: ReactElement;
  /** A tooltip for the trigger, held back while the list is open. */
  readonly hint?: string;
  readonly hintSide?: 'top' | 'right' | 'bottom' | 'left';
  /** The project to mark and start on; `null` is All projects, `undefined` marks nothing. */
  readonly currentProjectId?: string | null;
  readonly onPick: (projectId: string) => void;
  /** The projects to list, in this order, instead of every bound project of the directory. */
  readonly entries?: readonly ProjectEntry[];
  /** No paths shown, and the search matches the shown name alone, ignoring case and accents. */
  readonly namesOnly?: boolean;
  /** Said when there is no project to list. */
  readonly emptyText?: string;
  /** Adds the All projects entry. */
  readonly onPickAll?: () => void;
  readonly onNewProject?: () => void;
  readonly onBindProject?: () => void;
  readonly side?: 'top' | 'right' | 'bottom' | 'left';
  readonly align?: 'start' | 'center' | 'end';
  /** Controls the list when given; otherwise the trigger does. */
  readonly open?: boolean;
  readonly onOpenChange?: (open: boolean) => void;
  /** Takes the focus on close, when the trigger is not something to focus. */
  readonly onCloseFocus?: () => void;
}

export function ProjectPicker({
  trigger,
  hint,
  hintSide = 'bottom',
  side = 'bottom',
  align = 'start',
  open: controlled,
  onOpenChange,
  onCloseFocus,
  ...body
}: ProjectPickerProps) {
  const t = useT();
  const [inner, setInner] = useState(false);
  const open = controlled ?? inner;
  const setOpen = (next: boolean) => {
    setInner(next);
    onOpenChange?.(next);
  };
  const [hinting, setHinting] = useState(false);
  // New project and Bind project open a dialog: they run once focus is back on the trigger, so the
  // dialog returns it there when it closes.
  const afterClose = useRef<(() => void) | null>(null);
  const button = <PopoverTrigger asChild>{trigger}</PopoverTrigger>;
  return (
    <Popover
      open={open}
      onOpenChange={(next) => {
        setOpen(next);
        setHinting(false);
      }}
    >
      {/* The wrapper stays with or without a hint: a trigger remounted by it would drop the focus. */}
      <Tooltip open={hint !== undefined && hinting && !open} onOpenChange={setHinting}>
        <TooltipTrigger asChild>{button}</TooltipTrigger>
        {hint !== undefined ? <TooltipContent side={hintSide}>{hint}</TooltipContent> : null}
      </Tooltip>
      <PopoverContent
        side={side}
        align={align}
        className="no-drag w-72 p-2"
        aria-label={t('nav.picker.search')}
        onCloseAutoFocus={(event) => {
          if (onCloseFocus !== undefined) {
            event.preventDefault();
            onCloseFocus();
          }
          const action = afterClose.current;
          afterClose.current = null;
          if (action !== null) setTimeout(action);
        }}
      >
        <PickerBody
          {...body}
          close={(then) => {
            afterClose.current = then ?? null;
            setOpen(false);
          }}
        />
      </PopoverContent>
    </Popover>
  );
}

type Option = { readonly kind: 'all' } | { readonly kind: 'project'; readonly entry: ProjectEntry };

type BodyProps = Omit<ProjectPickerProps, 'trigger' | 'hint' | 'hintSide' | 'side' | 'align' | 'open' | 'onOpenChange' | 'onCloseFocus'> & {
  close: (then?: () => void) => void;
};

/** Where the list stands, when it comes from the directory. */
interface ListState {
  readonly loading: boolean;
  readonly failure: string | null;
  readonly refreshing: boolean;
  readonly reload: () => void;
}

const GIVEN: ListState = { loading: false, failure: null, refreshing: false, reload: () => undefined };

/** A list given by the caller needs no directory above it. */
function PickerBody({ entries, ...props }: BodyProps) {
  return entries === undefined ? <DirectoryBody {...props} /> : <ListBody {...props} entries={entries} state={GIVEN} />;
}

function DirectoryBody(props: Omit<BodyProps, 'entries'>) {
  const { list, reload, refreshing } = useProjectsDirectory();
  const entries = useProjectEntries();
  const failure = list.phase === 'done' && !list.result.ok ? list.result.message : null;
  return <ListBody {...props} entries={entries} state={{ loading: list.phase !== 'done', failure, refreshing, reload }} />;
}

/** `text` as a name-only search compares it: without case or accents. */
const folded = (text: string): string => text.normalize('NFD').replace(/\p{Diacritic}/gu, '').toLocaleLowerCase();

function ListBody({
  currentProjectId,
  onPick,
  onPickAll,
  onNewProject,
  onBindProject,
  close,
  entries,
  namesOnly = false,
  emptyText,
  state: { loading, failure, refreshing, reload },
}: Omit<BodyProps, 'entries'> & { entries: readonly ProjectEntry[]; state: ListState }) {
  const t = useT();
  const baseId = useId();
  const listId = `${baseId}-list`;
  const [query, setQuery] = useState('');
  // `null` until the person moves: the start follows the current project, even when the list is late.
  const [moved, setMoved] = useState<number | null>(null);

  const fold = namesOnly ? folded : (text: string) => text.toLocaleLowerCase();
  const needle = fold(query.trim());
  const allLabel = t('nav.allProjects');
  const options: Option[] = [
    ...(onPickAll !== undefined && fold(allLabel).includes(needle) ? [{ kind: 'all' } as const] : []),
    ...entries
      .filter((entry) => fold(entry.name).includes(needle) || (!namesOnly && fold(entry.path).includes(needle)))
      .map((entry) => ({ kind: 'project', entry }) as const),
  ];
  const isCurrent = (option: Option) => (option.kind === 'all' ? currentProjectId === null : option.entry.id === currentProjectId);
  const start = needle === '' ? options.findIndex(isCurrent) : -1;
  const active = Math.min(moved ?? Math.max(start, 0), options.length - 1);
  const optionId = (index: number) => `${baseId}-option-${index}`;

  useEffect(() => {
    if (active >= 0) document.getElementById(optionId(active))?.scrollIntoView({ block: 'nearest' });
  }, [active]);

  function choose(option: Option) {
    close();
    if (option.kind === 'all') onPickAll?.();
    else onPick(option.entry.id);
  }

  function onKeyDown(event: KeyboardEvent<HTMLInputElement>) {
    if (event.nativeEvent.isComposing) return;
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault();
      if (options.length === 0) return;
      const step = event.key === 'ArrowDown' ? 1 : -1;
      setMoved((active + step + options.length) % options.length);
    } else if (event.key === 'Enter') {
      event.preventDefault();
      const option = options[active];
      if (option !== undefined) choose(option);
    }
  }

  const status =
    loading
      ? t('nav.picker.loading')
      : failure !== null
        ? null
        : needle !== '' && options.length === 0
          ? t('nav.picker.none')
          : entries.length === 0
            ? (emptyText ?? t('nav.picker.empty'))
            : null;

  return (
    <div className="flex flex-col gap-1">
      <Input
        role="combobox"
        aria-label={t('nav.picker.search')}
        aria-expanded="true"
        aria-controls={listId}
        aria-autocomplete="list"
        aria-activedescendant={active >= 0 ? optionId(active) : undefined}
        autoComplete="off"
        spellCheck={false}
        placeholder={t('nav.picker.placeholder')}
        value={query}
        onChange={(event) => {
          setQuery(event.target.value);
          setMoved(null);
        }}
        onKeyDown={onKeyDown}
      />
      <div id={listId} role="listbox" aria-label={t('nav.picker.list')} className="flex max-h-72 flex-col gap-0.5 overflow-y-auto">
        {options.map((option, index) => (
          // The keyboard works from the search field, so an option takes the pointer only.
          <div
            key={option.kind === 'all' ? 'all' : `project-${option.entry.id}`}
            id={optionId(index)}
            role="option"
            aria-selected={index === active}
            aria-current={isCurrent(option) ? 'true' : undefined}
            title={option.kind === 'all' || namesOnly ? undefined : option.entry.path}
            onMouseMove={() => setMoved(index)}
            onMouseDown={(event) => event.preventDefault()}
            onClick={() => choose(option)}
            className={cn(
              'flex min-h-9 shrink-0 cursor-pointer items-center gap-2.5 rounded-md px-2 py-1 text-sm select-none',
              index === active && 'bg-accent text-accent-foreground',
            )}
          >
            {option.kind === 'all' ? (
              <Folders className="size-5.5 shrink-0 p-0.5" aria-hidden="true" />
            ) : (
              <ProjectIcon icon={option.entry.icon} name={option.entry.name} className="size-5.5 text-[9px]" />
            )}
            <span className="min-w-0 flex-1">
              <span className="block truncate">{option.kind === 'all' ? allLabel : option.entry.name}</span>
              {option.kind === 'project' && option.entry.shared && !namesOnly ? (
                <span className="block truncate text-xs text-muted-foreground">{option.entry.path}</span>
              ) : null}
            </span>
            {isCurrent(option) ? <Check className="size-4 shrink-0" aria-hidden="true" /> : null}
          </div>
        ))}
      </div>
      {/* Always present, so a change of its text is announced. */}
      <p role="status" className={cn('text-sm text-muted-foreground', status !== null && 'px-2 py-1.5')}>
        {status}
      </p>
      {failure !== null ? (
        <div role="alert" className="flex flex-col items-start gap-2 px-2 py-1.5 text-sm text-destructive">
          <p>{t('nav.picker.failed', { message: failure })}</p>
          <Button variant="outline" size="sm" disabled={refreshing} onClick={reload}>
            {t('shell.common.tryAgain')}
          </Button>
        </div>
      ) : null}
      {onNewProject !== undefined || onBindProject !== undefined ? (
        <div className="flex flex-col border-t pt-1">
          {onNewProject !== undefined ? (
            <Button variant="ghost" size="sm" className="justify-start" onClick={() => close(onNewProject)}>
              <FolderPlus aria-hidden="true" />
              {t('nav.picker.newProject')}
            </Button>
          ) : null}
          {onBindProject !== undefined ? (
            <Button variant="ghost" size="sm" className="justify-start" onClick={() => close(onBindProject)}>
              <Link2 aria-hidden="true" />
              {t('nav.picker.bindProject')}
            </Button>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}
