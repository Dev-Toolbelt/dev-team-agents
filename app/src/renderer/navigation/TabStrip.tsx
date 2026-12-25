/**
 * The one strip of workspace tabs (ADR-0124): the fixed All projects tab, then one tab per open
 * project workspace, "+" and the bell. Presentational: the tab model stays with the caller.
 *
 * Activation is manual, so passing over a tab starts nothing: arrows, Home and End move focus,
 * Enter or Space opens. Project tabs close by their × button, a middle click or Delete, and move by
 * drag and drop or Ctrl/⌘+Shift+←/→. The window-wide shortcuts are in `useTabShortcuts`.
 */
import { useId, useEffect, useLayoutEffect, useRef, useState, type DragEvent, type KeyboardEvent, type ReactNode, type Ref } from 'react';
import { Folders, Plus, X } from 'lucide-react';

import { Button } from '@/components/ui/button';
import { Hint } from '@/components/ui/tooltip';
import { cn } from '@/lib/utils';
import type { NavigationTab } from '../../shared/navigationState.js';
import { useT } from '../i18n/LanguageProvider.js';
import { ProjectIcon } from './ProjectIcon.js';
import { ProjectPicker, useProjectEntries } from './ProjectPicker.js';
import { useProjectsDirectory, useUnnamedProject } from './ProjectsDirectory.js';
import { sectionById } from './sections.js';
import { tabShortcutLabel } from './useTabShortcuts.js';

const DRAG_TYPE = 'application/x-devteam-workspace-tab';

/** The id of a tab's button, for its panel's `aria-labelledby`; `null` is the All projects tab. */
export function stripTabId(tabId: string | null): string {
  return tabId === null ? 'workspace-tab-all' : `workspace-tab-project-${tabId}`;
}

/** Where a dragged tab would land: before or after the tab under the pointer. */
interface DropTarget {
  readonly id: string;
  readonly side: 'before' | 'after';
}

/** What a keyboard action left to focus once the caller's state catches up. */
type PendingFocus =
  | { readonly kind: 'move'; readonly id: string }
  | { readonly kind: 'close'; readonly id: string; readonly index: number; readonly wasActive: boolean };

export interface TabStripProps {
  readonly tabs: readonly NavigationTab[];
  /** `null` is the All projects tab. */
  readonly activeTabId: string | null;
  /** Ids of the tabs that hold unsaved edits. */
  readonly unsavedTabIds?: ReadonlySet<string>;
  /** The panel a tab controls; `undefined` while that panel is not mounted. */
  readonly panelId: (tabId: string | null) => string | undefined;
  readonly onSelect: (tabId: string | null) => void;
  /** The caller may ask first: the tab goes only when it leaves `tabs`. */
  readonly onClose: (tabId: string) => void;
  /** `toIndex` among the project tabs, as `moveTab` takes it. */
  readonly onMove: (tabId: string, toIndex: number) => void;
  /** "+" picked a project: open a new tab for it. */
  readonly onOpenProject: (projectId: string) => void;
  /** The "+" button, for the new-tab shortcut. */
  readonly newTabRef?: Ref<HTMLButtonElement>;
  readonly onNewProject?: () => void;
  readonly onBindProject?: () => void;
  /** The notification bell, at the right end. */
  readonly bell?: ReactNode;
  readonly className?: string;
}

export function TabStrip({
  tabs,
  activeTabId,
  unsavedTabIds,
  panelId,
  onSelect,
  onClose,
  onMove,
  onOpenProject,
  newTabRef,
  onNewProject,
  onBindProject,
  bell,
  className,
}: TabStripProps) {
  const t = useT();
  const entries = useProjectEntries();
  const { projectNames, iconOf } = useProjectsDirectory();
  const unnamed = useUnnamedProject();
  const keysId = useId();
  const root = useRef<HTMLDivElement>(null);
  const buttons = useRef(new Map<string | null, HTMLButtonElement>());
  const dragged = useRef<string | null>(null);
  const pending = useRef<PendingFocus | null>(null);
  const [drop, setDrop] = useState<DropTarget | null>(null);
  const [announcement, setAnnouncement] = useState('');

  const ids: (string | null)[] = [null, ...tabs.map((tab) => tab.id)];
  const named = tabs.map((tab) => {
    const entry = entries.find((each) => each.id === tab.projectId);
    // Without the list, the stored name is all there is; never the bare id.
    const name = entry?.name ?? projectNames[tab.projectId] ?? unnamed;
    const title = t('nav.tabs.title', { name, section: t(sectionById(tab.section).labelKey) });
    return { tab, name, title, icon: entry?.icon ?? iconOf(tab.projectId) };
  });

  useLayoutEffect(() => {
    const wanted = pending.current;
    if (wanted === null) return;
    if (wanted.kind === 'move') {
      pending.current = null;
      buttons.current.get(wanted.id)?.focus();
      return;
    }
    if (tabs.some((tab) => tab.id === wanted.id)) return;
    const focused = document.activeElement;
    // A confirmation still on screen keeps the focus; the next render tries again.
    if (focused?.closest('[role="dialog"], [role="alertdialog"]')) return;
    pending.current = null;
    if (focused !== null && focused !== document.body && !root.current?.contains(focused)) return;
    const target = wanted.wasActive ? activeTabId : (tabs[wanted.index]?.id ?? tabs[wanted.index - 1]?.id ?? null);
    buttons.current.get(target)?.focus();
  });

  const shownTitle = named.find((each) => each.tab.id === activeTabId)?.title;
  useEffect(() => {
    buttons.current.get(activeTabId)?.parentElement?.scrollIntoView({ block: 'nearest', inline: 'nearest' });
  }, [activeTabId, tabs.length, shownTitle]);

  function announceMove(id: string, toIndex: number) {
    const name = named.find((each) => each.tab.id === id)?.name ?? '';
    setAnnouncement(t('nav.tabs.moved', { name, position: toIndex + 1, total: tabs.length }));
  }

  function close(id: string, fromKeyboard: boolean) {
    if (fromKeyboard) {
      pending.current = { kind: 'close', id, index: tabs.findIndex((tab) => tab.id === id), wasActive: id === activeTabId };
    }
    onClose(id);
  }

  function onKeyDown(event: KeyboardEvent<HTMLButtonElement>, id: string | null) {
    const index = ids.indexOf(id);
    const modifier = event.ctrlKey || event.metaKey;
    if (modifier && event.shiftKey && (event.key === 'ArrowLeft' || event.key === 'ArrowRight')) {
      event.preventDefault();
      if (id === null) return;
      // `index` counts the fixed tab; `onMove` does not.
      const target = index - 1 + (event.key === 'ArrowLeft' ? -1 : 1);
      if (target < 0 || target >= tabs.length) return;
      pending.current = { kind: 'move', id };
      announceMove(id, target);
      onMove(id, target);
      return;
    }
    if (id !== null && event.key === 'Delete') {
      event.preventDefault();
      close(id, true);
      return;
    }
    let next: number | null = null;
    if (event.key === 'ArrowRight') next = (index + 1) % ids.length;
    else if (event.key === 'ArrowLeft') next = (index - 1 + ids.length) % ids.length;
    else if (event.key === 'Home') next = 0;
    else if (event.key === 'End') next = ids.length - 1;
    if (next === null) return;
    event.preventDefault();
    buttons.current.get(ids[next] ?? null)?.focus();
  }

  function onDragStart(event: DragEvent<HTMLDivElement>, id: string, name: string) {
    dragged.current = id;
    event.dataTransfer.effectAllowed = 'move';
    event.dataTransfer.setData(DRAG_TYPE, id);
    event.dataTransfer.setData('text/plain', name);
  }

  function onDragOver(event: DragEvent<HTMLDivElement>, id: string) {
    if (dragged.current === null) return;
    event.preventDefault();
    event.dataTransfer.dropEffect = 'move';
    const box = event.currentTarget.getBoundingClientRect();
    const side = event.clientX < box.left + box.width / 2 ? 'before' : 'after';
    if (drop?.id !== id || drop.side !== side) setDrop({ id, side });
  }

  function onDrop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    const source = dragged.current;
    const target = drop;
    endDrag();
    if (source === null || target === null || source === target.id) return;
    const rest = tabs.map((tab) => tab.id).filter((id) => id !== source);
    const to = rest.indexOf(target.id) + (target.side === 'after' ? 1 : 0);
    announceMove(source, to);
    onMove(source, to);
  }

  function endDrag() {
    dragged.current = null;
    setDrop(null);
  }

  function register(id: string | null) {
    return (element: HTMLButtonElement | null) => {
      if (element === null) buttons.current.delete(id);
      else buttons.current.set(id, element);
    };
  }

  const allSelected = activeTabId === null;
  const modifierName = navigator.platform.startsWith('Mac') ? '⌘' : 'Ctrl';
  const newKeys = tabShortcutLabel('T');
  const closeKeys = tabShortcutLabel('W');

  return (
    // The empty part of the row drags the window; every control opts back out.
    <div ref={root} className={cn('app-drag flex h-11 shrink-0 items-end gap-1 border-b bg-card/60 px-2', className)}>
      <div role="tablist" aria-label={t('nav.tabs.list')} aria-keyshortcuts="Control+Tab Control+Shift+Tab" className="flex min-w-0 items-end gap-1">
        <Hint content={t('nav.allProjects')} side="bottom">
          <button
            ref={register(null)}
            type="button"
            role="tab"
            id={stripTabId(null)}
            aria-label={t('nav.allProjects')}
            aria-selected={allSelected}
            aria-controls={panelId(null)}
            tabIndex={allSelected ? 0 : -1}
            onClick={() => onSelect(null)}
            onKeyDown={(event) => onKeyDown(event, null)}
            className={cn('no-drag w-11 justify-center', tabClass(allSelected))}
          >
            <Folders className="size-4" aria-hidden="true" />
          </button>
        </Hint>
        <div
          role="presentation"
          onWheel={(event) => {
            // A mouse wheel only turns vertically; the row only scrolls sideways.
            if (event.deltaX === 0) event.currentTarget.scrollLeft += event.deltaY;
          }}
          className="flex min-w-0 items-end gap-1 overflow-x-auto overflow-y-hidden [scrollbar-width:none] [&::-webkit-scrollbar]:hidden"
        >
          {named.map(({ tab, name, title, icon }) => {
            const selected = tab.id === activeTabId;
            const unsaved = unsavedTabIds?.has(tab.id) === true;
            return (
              <div
                key={tab.id}
                role="presentation"
                draggable
                data-testid={`workspace-tab-${tab.id}`}
                data-drop={drop?.id === tab.id ? drop.side : undefined}
                onDragStart={(event) => onDragStart(event, tab.id, title)}
                onDragOver={(event) => onDragOver(event, tab.id)}
                onDragLeave={(event) => {
                  // Crossing into the tab's own buttons is not leaving the tab.
                  if (event.relatedTarget instanceof Node && event.currentTarget.contains(event.relatedTarget)) return;
                  setDrop((each) => (each?.id === tab.id ? null : each));
                }}
                onDrop={onDrop}
                onDragEnd={endDrag}
                onMouseDown={(event) => {
                  // The middle button would start the platform's autoscroll instead of closing.
                  if (event.button === 1) event.preventDefault();
                }}
                onAuxClick={(event) => {
                  if (event.button === 1) close(tab.id, false);
                }}
                className={cn(
                  'no-drag relative w-52 cursor-grab pr-1 pl-2.5 active:cursor-grabbing',
                  tabClass(selected),
                  drop?.id === tab.id && drop.side === 'before' && 'before:absolute before:inset-y-1 before:-left-0.5 before:w-0.5 before:rounded before:bg-primary',
                  drop?.id === tab.id && drop.side === 'after' && 'after:absolute after:inset-y-1 after:-right-0.5 after:w-0.5 after:rounded after:bg-primary',
                )}
              >
                <button
                  ref={register(tab.id)}
                  type="button"
                  role="tab"
                  id={stripTabId(tab.id)}
                  aria-label={unsaved ? t('nav.tabs.unsaved', { name: title }) : title}
                  aria-selected={selected}
                  aria-controls={panelId(tab.id)}
                  aria-describedby={keysId}
                  // The close-tab key acts on the tab on show only.
                  aria-keyshortcuts={`Delete ${selected ? `${closeKeys.aria} ` : ''}Control+Shift+ArrowLeft Control+Shift+ArrowRight Meta+Shift+ArrowLeft Meta+Shift+ArrowRight`}
                  tabIndex={selected ? 0 : -1}
                  title={title}
                  onClick={() => onSelect(tab.id)}
                  onKeyDown={(event) => onKeyDown(event, tab.id)}
                  className="flex h-full min-w-0 flex-1 items-center gap-2 text-left outline-hidden"
                >
                  <ProjectIcon icon={icon} name={name} className="size-4.5 text-[9px]" />
                  <span className="truncate">{title}</span>
                  {unsaved ? <span data-unsaved="" aria-hidden="true" className="ml-auto size-2 shrink-0 rounded-full bg-warning" /> : null}
                </button>
                {/* Hidden from assistive tech: a tablist holds only tabs, and Delete closes the focused tab. */}
                <button
                  type="button"
                  tabIndex={-1}
                  aria-hidden="true"
                  aria-label={t('nav.tabs.close', { name: title })}
                  title={selected ? t('nav.tabs.closeShortcut', { shortcut: closeKeys.shown }) : t('nav.tabs.closeTitle')}
                  onClick={() => close(tab.id, false)}
                  className="shrink-0 rounded p-1 text-muted-foreground hover:bg-muted hover:text-foreground"
                >
                  <X className="size-3.5" aria-hidden="true" />
                </button>
              </div>
            );
          })}
        </div>
      </div>
      <ProjectPicker
        hint={t('nav.tabs.newShortcut', { shortcut: newKeys.shown })}
        onPick={onOpenProject}
        {...(onNewProject !== undefined ? { onNewProject } : {})}
        {...(onBindProject !== undefined ? { onBindProject } : {})}
        trigger={
          <Button
            ref={newTabRef}
            variant="ghost"
            size="icon-sm"
            aria-label={t('nav.tabs.new')}
            aria-keyshortcuts={newKeys.aria}
            className="no-drag mb-1 shrink-0"
          >
            <Plus aria-hidden="true" />
          </Button>
        }
      />
      <div className="min-w-2 flex-1 self-stretch" />
      {bell !== undefined ? <div className="no-drag mb-1 shrink-0">{bell}</div> : null}
      <p id={keysId} className="sr-only">
        {t('nav.tabs.keys', { modifier: modifierName })}
      </p>
      <p aria-live="polite" className="sr-only">
        {announcement}
      </p>
    </div>
  );
}

function tabClass(selected: boolean): string {
  return cn(
    'flex h-9 shrink-0 items-center gap-1 rounded-t-lg border border-b-0 text-sm transition-colors select-none',
    'focus-within:ring-[3px] focus-within:ring-ring/50 focus-within:ring-inset',
    selected
      ? '-mb-px border-border bg-background pb-px font-medium text-foreground'
      : 'border-transparent text-muted-foreground hover:bg-muted/60 hover:text-foreground',
  );
}
