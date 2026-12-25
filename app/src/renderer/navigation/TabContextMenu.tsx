/**
 * The context menu of a project tab in the strip (ADR-0124), and the project list its "New tab to
 * the right/left" opens. The tab model, the focus and where the list hangs stay with `TabStrip`.
 */
import { useRef, type ReactElement } from 'react';
import { ArrowLeftFromLine, ArrowRightFromLine, Copy, Pin, PinOff, RotateCw, SquareX, X } from 'lucide-react';

import { ContextMenu, ContextMenuContent, ContextMenuItem, ContextMenuSeparator, ContextMenuTrigger } from '@/components/ui/context-menu';
import { useT } from '../i18n/LanguageProvider.js';
import { ProjectPicker } from './ProjectPicker.js';

/** What a project tab's context menu does. The two openers answer the new tab's id. */
export interface TabMenuActions {
  readonly onNewTabBeside: (projectId: string, anchorId: string, side: 'left' | 'right') => string | null;
  readonly onReload: (tabId: string) => void;
  readonly onDuplicate: (tabId: string) => string | null;
  readonly onSetPinned: (tabId: string, pinned: boolean) => void;
  readonly onCloseOthers: (tabId: string) => void;
}

/** The picker a "New tab to the right/left" opened, under its tab. */
export interface Inserting {
  readonly anchorId: string;
  readonly side: 'left' | 'right';
  readonly left: number;
  readonly top: number;
}

export function TabContextMenu({
  title,
  pinned,
  hasOthers,
  children,
  onFocusTab,
  onInsert,
  onReload,
  onDuplicate,
  onTogglePin,
  onCloseOthers,
  onClose,
}: {
  title: string;
  pinned: boolean;
  /** There is another unpinned tab to close. */
  hasOthers: boolean;
  /** The tab itself, which opens the menu. */
  children: ReactElement;
  onFocusTab: () => void;
  onInsert: (side: 'left' | 'right') => void;
  onReload: () => void;
  onDuplicate: () => void;
  onTogglePin: () => void;
  onCloseOthers: () => void;
  onClose: () => void;
}) {
  const t = useT();
  // A menu entry runs once the menu has closed and the focus is on its tab, so a dialog it opens
  // returns there.
  const afterMenu = useRef<(() => void) | null>(null);
  const later = (action: () => void) => () => {
    afterMenu.current = action;
  };
  return (
    <ContextMenu>
      <ContextMenuTrigger asChild>{children}</ContextMenuTrigger>
      <ContextMenuContent
        aria-label={t('nav.tabMenu.label', { name: title })}
        onCloseAutoFocus={(event) => {
          event.preventDefault();
          const action = afterMenu.current;
          afterMenu.current = null;
          onFocusTab();
          if (action !== null) setTimeout(action);
        }}
      >
        <ContextMenuItem onSelect={later(() => onInsert('right'))}>
          <ArrowRightFromLine aria-hidden="true" />
          {t('nav.tabMenu.newRight')}
        </ContextMenuItem>
        <ContextMenuItem onSelect={later(() => onInsert('left'))}>
          <ArrowLeftFromLine aria-hidden="true" />
          {t('nav.tabMenu.newLeft')}
        </ContextMenuItem>
        <ContextMenuSeparator />
        <ContextMenuItem onSelect={later(onReload)}>
          <RotateCw aria-hidden="true" />
          {t('nav.tabMenu.reload')}
        </ContextMenuItem>
        <ContextMenuItem onSelect={later(onDuplicate)}>
          <Copy aria-hidden="true" />
          {t('nav.tabMenu.duplicate')}
        </ContextMenuItem>
        <ContextMenuItem onSelect={later(onTogglePin)}>
          {pinned ? <PinOff aria-hidden="true" /> : <Pin aria-hidden="true" />}
          {pinned ? t('nav.tabMenu.unpin') : t('nav.tabMenu.pin')}
        </ContextMenuItem>
        <ContextMenuSeparator />
        <ContextMenuItem disabled={!hasOthers} onSelect={later(onCloseOthers)}>
          <SquareX aria-hidden="true" />
          {t('nav.tabMenu.closeOthers')}
        </ContextMenuItem>
        <ContextMenuItem onSelect={later(onClose)}>
          <X aria-hidden="true" />
          {t('nav.tabMenu.close')}
        </ContextMenuItem>
      </ContextMenuContent>
    </ContextMenu>
  );
}

/** Lists bound projects only: "New project" and "Bind project" could not keep the chosen position. */
export function InsertBesidePicker({
  inserting,
  onPick,
  onDismiss,
  onCloseFocus,
}: {
  inserting: Inserting;
  onPick: (projectId: string) => void;
  onDismiss: () => void;
  onCloseFocus: () => void;
}) {
  return (
    <ProjectPicker
      open
      onOpenChange={(open) => (open ? undefined : onDismiss())}
      onPick={onPick}
      onCloseFocus={onCloseFocus}
      // Only where the list hangs from: nothing to see or to reach.
      trigger={<span aria-hidden="true" className="fixed size-0" style={{ left: inserting.left, top: inserting.top }} />}
    />
  );
}
