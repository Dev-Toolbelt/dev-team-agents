/**
 * The one strip of workspace tabs (ADR-0124): the fixed All projects tab, then the pinned project
 * tabs, the other project, section, intake and run tabs, "+" and the bell. Presentational: the tab model stays
 * with the caller. A project tab has a context menu (right click, Shift+F10 or the menu key).
 *
 * Activation is manual, so passing over a tab starts nothing: arrows, Home and End move focus,
 * Enter or Space opens. Tabs close by their × button, a middle click or Delete (a pinned one only
 * from its menu), and move by drag and drop or Ctrl/⌘+Shift+←/→, pinned and unpinned never crossing.
 * The window-wide shortcuts are in `useTabShortcuts`.
 */
import { Fragment, useId, useEffect, useLayoutEffect, useRef, useState, type DragEvent, type KeyboardEvent, type ReactNode, type Ref } from 'react';
import { Folders, Globe, Plus, X } from 'lucide-react';

import { Button } from '@/components/ui/button';
import { Hint, Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip';
import { cn } from '@/lib/utils';
import type { NavigationTab } from '../../shared/navigationState.js';
import { useT } from '../i18n/LanguageProvider.js';
import { STATUS_TONES, type RunStatus } from '../runs/runTones.js';
import { toolIcon } from '../tools/toolIcons.js';
import { ProjectIcon } from './ProjectIcon.js';
import { ProjectPicker, useProjectEntries } from './ProjectPicker.js';
import { useProjectsDirectory, useUnnamedProject } from './ProjectsDirectory.js';
import { sectionById } from './sections.js';
import { InsertBesidePicker, TabContextMenu, type Inserting, type TabMenuActions } from './TabContextMenu.js';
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

/** What the tab of an intake or a run shows. */
export interface TaskTabInfo {
  readonly label: string;
  /** The standalone tool it is about; `null` for a Static site. */
  readonly tool: string | null;
  /** `null` for an intake, and for a run not read yet. */
  readonly status: RunStatus | null;
}

export interface TabStripProps {
  readonly tabs: readonly NavigationTab[];
  /** `null` is the All projects tab. */
  readonly activeTabId: string | null;
  /** Ids of the tabs that hold unsaved edits. */
  readonly unsavedTabIds?: ReadonlySet<string>;
  /** The intake and run tabs, by tab id. */
  readonly tasks?: Readonly<Record<string, TaskTabInfo>>;
  /** The panel a tab controls; `undefined` while that panel is not mounted. */
  readonly panelId: (tabId: string | null) => string | undefined;
  readonly onSelect: (tabId: string | null) => void;
  /** The caller may ask first: the tab goes only when it leaves `tabs`. */
  readonly onClose: (tabId: string) => void;
  /** `toIndex` among the project tabs, as `moveTab` takes it. */
  readonly onMove: (tabId: string, toIndex: number) => void;
  /** "+" picked a project: open a new tab for it. */
  readonly onOpenProject: (projectId: string) => void;
  /** Without it, project tabs have no context menu. */
  readonly menu?: TabMenuActions;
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
  tasks,
  panelId,
  onSelect,
  onClose,
  onMove,
  onOpenProject,
  menu,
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
  const pinnedKeysId = useId();
  const projectKeysId = useId();
  const root = useRef<HTMLDivElement>(null);
  const buttons = useRef(new Map<string | null, HTMLButtonElement>());
  const dragged = useRef<string | null>(null);
  const pending = useRef<PendingFocus | null>(null);
  const [drop, setDrop] = useState<DropTarget | null>(null);
  const [announcement, setAnnouncement] = useState('');
  const [hinting, setHinting] = useState<string | null>(null);
  const [inserting, setInserting] = useState<Inserting | null>(null);
  const afterInsert = useRef<string | null>(null);

  const ids: (string | null)[] = [null, ...tabs.map((tab) => tab.id)];
  const named = tabs.map((tab) => {
    const task = tasks?.[tab.id];
    if (task !== undefined) {
      const Icon = task.tool === null ? Globe : toolIcon(task.tool);
      const state = task.status === null ? null : STATUS_TONES[task.status];
      // The status has its own icon and is part of the name, so it never rests on colour.
      const title = task.status === null ? task.label : t('nav.tabs.title', { name: task.label, section: t(`runs.status.${task.status}`) });
      const mark = (
        <span className="flex shrink-0 items-center gap-1">
          <Icon className="size-4" aria-hidden="true" />
          {state === null ? null : <state.icon data-run-status={task.status} className={cn('size-3.5', state.spin === true && 'motion-safe:animate-spin')} aria-hidden="true" />}
        </span>
      );
      return { tab, name: task.label, title, mark };
    }
    if (tab.projectId === null) {
      const { icon: Icon, labelKey } = sectionById(tab.section);
      const label = t(labelKey);
      return { tab, name: label, title: label, mark: <Icon className="size-4 shrink-0" aria-hidden="true" /> };
    }
    const entry = entries.find((each) => each.id === tab.projectId);
    // Without the list, the stored name is all there is; never the bare id.
    const name = entry?.name ?? projectNames[tab.projectId] ?? unnamed;
    const title = t('nav.tabs.title', { name, section: t(sectionById(tab.section).labelKey) });
    const icon = entry?.icon ?? iconOf(tab.projectId);
    return { tab, name, title, mark: <ProjectIcon icon={icon} name={name} className="size-4.5 text-[9px]" /> };
  });
  const isPinned = (id: string) => tabs.find((tab) => tab.id === id)?.pinned === true;

  useLayoutEffect(() => {
    const wanted = pending.current;
    if (wanted === null) return;
    if (wanted.kind === 'move') {
      if (!buttons.current.has(wanted.id)) return;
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
      const other = tabs[target];
      if (other === undefined || (other.pinned === true) !== isPinned(id)) return;
      pending.current = { kind: 'move', id };
      announceMove(id, target);
      onMove(id, target);
      return;
    }
    if (id !== null && event.key === 'Delete') {
      event.preventDefault();
      if (!isPinned(id)) close(id, true);
      return;
    }
    // macOS sends no `contextmenu` for these keys, and elsewhere preventing them stops the native one.
    if (id !== null && (event.key === 'ContextMenu' || (event.shiftKey && event.key === 'F10'))) {
      event.preventDefault();
      const box = event.currentTarget.getBoundingClientRect();
      event.currentTarget.dispatchEvent(
        new MouseEvent('contextmenu', { bubbles: true, cancelable: true, clientX: box.left + 8, clientY: box.bottom }),
      );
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
    // Pinned and unpinned tabs do not cross: no drop, and no mark, over the other group.
    if (isPinned(dragged.current) !== isPinned(id)) {
      setDrop(null);
      return;
    }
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
            className={cn('no-drag w-11 justify-center outline-hidden', tabClass(allSelected))}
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
          {named.map(({ tab, title, mark }) => {
            const selected = tab.id === activeTabId;
            const unsaved = unsavedTabIds?.has(tab.id) === true;
            const pinned = tab.pinned === true;
            const unsavedName = unsaved ? t('nav.tabs.unsaved', { name: title }) : title;
            const element = (
              <div
                role="presentation"
                draggable
                data-testid={`workspace-tab-${tab.id}`}
                data-pinned={pinned ? '' : undefined}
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
                  if (event.button === 1 && !pinned) close(tab.id, false);
                }}
                className={cn(
                  'no-drag relative cursor-grab active:cursor-grabbing',
                  pinned ? 'w-11' : tab.projectId === null ? 'w-44 pr-1 pl-2.5' : 'w-52 pr-1 pl-2.5',
                  tabClass(selected),
                  drop?.id === tab.id && drop.side === 'before' && 'before:absolute before:inset-y-1 before:-left-0.5 before:w-0.5 before:rounded before:bg-primary',
                  drop?.id === tab.id && drop.side === 'after' && 'after:absolute after:inset-y-1 after:-right-0.5 after:w-0.5 after:rounded after:bg-primary',
                )}
              >
                {/* Always wrapped, open only when pinned: pinning must not remount the button. */}
                <Tooltip open={pinned && hinting === tab.id} onOpenChange={(next) => setHinting(next ? tab.id : null)}>
                  <TooltipTrigger asChild>
                    <button
                      ref={register(tab.id)}
                      type="button"
                      role="tab"
                      id={stripTabId(tab.id)}
                      aria-label={pinned ? t('nav.tabs.pinned', { name: unsavedName }) : unsavedName}
                      aria-selected={selected}
                      aria-controls={panelId(tab.id)}
                      aria-describedby={pinned ? pinnedKeysId : menu !== undefined && tab.projectId !== null ? projectKeysId : keysId}
                      // The close-tab key acts on the tab on show only.
                      aria-keyshortcuts={`${pinned ? '' : `Delete ${selected ? `${closeKeys.aria} ` : ''}`}Control+Shift+ArrowLeft Control+Shift+ArrowRight Meta+Shift+ArrowLeft Meta+Shift+ArrowRight`}
                      tabIndex={selected ? 0 : -1}
                      title={pinned ? undefined : title}
                      onClick={() => onSelect(tab.id)}
                      onKeyDown={(event) => onKeyDown(event, tab.id)}
                      className={cn('flex h-full min-w-0 flex-1 items-center gap-2 text-left outline-hidden', pinned && 'justify-center')}
                    >
                      {mark}
                      {pinned ? null : <span className="truncate">{title}</span>}
                      {unsaved ? (
                        <span
                          data-unsaved=""
                          aria-hidden="true"
                          className={cn('size-2 shrink-0 rounded-full bg-warning', pinned ? 'absolute top-1 right-1' : 'ml-auto')}
                        />
                      ) : null}
                    </button>
                  </TooltipTrigger>
                  <TooltipContent side="bottom">{title}</TooltipContent>
                </Tooltip>
                {/* Hidden from assistive tech: a tablist holds only tabs, and Delete closes the focused tab. */}
                {pinned ? null : (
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
                )}
              </div>
            );
            if (menu === undefined || tab.projectId === null) return <Fragment key={tab.id}>{element}</Fragment>;
            return (
              <TabContextMenu
                key={tab.id}
                title={title}
                pinned={pinned}
                hasOthers={tabs.some((each) => each.id !== tab.id && each.pinned !== true)}
                onFocusTab={() => buttons.current.get(tab.id)?.focus()}
                onInsert={(side) => {
                  const box = buttons.current.get(tab.id)?.parentElement?.getBoundingClientRect();
                  afterInsert.current = tab.id;
                  setInserting({ anchorId: tab.id, side, left: (side === 'left' ? box?.left : box?.right) ?? 0, top: box?.bottom ?? 0 });
                }}
                onReload={() => menu.onReload(tab.id)}
                onDuplicate={() => {
                  const id = menu.onDuplicate(tab.id);
                  if (id !== null) pending.current = { kind: 'move', id };
                }}
                onTogglePin={() => {
                  pending.current = { kind: 'move', id: tab.id };
                  menu.onSetPinned(tab.id, !pinned);
                }}
                onCloseOthers={() => menu.onCloseOthers(tab.id)}
                onClose={() => close(tab.id, true)}
              >
                {element}
              </TabContextMenu>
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
      {inserting !== null && menu !== undefined ? (
        <InsertBesidePicker
          key={`${inserting.anchorId}:${inserting.side}`}
          inserting={inserting}
          onDismiss={() => setInserting(null)}
          onPick={(projectId) => {
            const id = menu.onNewTabBeside(projectId, inserting.anchorId, inserting.side);
            if (id !== null) afterInsert.current = id;
          }}
          onCloseFocus={() => buttons.current.get(afterInsert.current)?.focus()}
        />
      ) : null}
      <div className="min-w-2 flex-1 self-stretch" />
      {bell !== undefined ? <div className="no-drag mr-3 mb-1 shrink-0">{bell}</div> : null}
      <p id={keysId} className="sr-only">
        {t('nav.tabs.keys', { modifier: modifierName })}
      </p>
      <p id={projectKeysId} className="sr-only">
        {t('nav.tabs.projectKeys', { modifier: modifierName })}
      </p>
      <p id={pinnedKeysId} className="sr-only">
        {t('nav.tabs.pinnedKeys', { modifier: modifierName })}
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
    // Keyboard focus only: a click leaves no ring around the tab on show. The tab is the button
    // itself (All projects) or wraps it.
    'focus-visible:ring-1 focus-visible:ring-ring focus-visible:ring-inset',
    'has-[:focus-visible]:ring-1 has-[:focus-visible]:ring-ring has-[:focus-visible]:ring-inset',
    selected
      ? '-mb-px border-border bg-background pb-px font-medium text-foreground'
      : 'border-transparent text-muted-foreground hover:bg-muted/60 hover:text-foreground',
  );
}
