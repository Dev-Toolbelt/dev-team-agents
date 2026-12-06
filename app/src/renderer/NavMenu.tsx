import { useEffect, useRef, type ReactNode } from 'react';
import { Check, Menu } from 'lucide-react';

import { Button } from '@/components/ui/button';
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu';
import { useT } from './i18n/LanguageProvider.js';

/** Moves focus to the visible screen's tab panel, for when the control that held it is gone. */
export function focusActivePanel(): void {
  const focused = document.activeElement;
  if (focused !== null && focused !== document.body) return;
  document.querySelector<HTMLElement>('[role="tabpanel"][data-state="active"]')?.focus();
}

export interface NavMenuItem {
  value: string;
  label: string;
  /** A screen that has its own tab: it never makes the trigger read as pressed. */
  tab?: boolean;
}

/**
 * The header's menu for the screens that are not tabs. The trigger reads as pressed while
 * one of them is open, since no tab in the strip is selected then. Choosing an item moves
 * focus into the opened screen rather than back to the trigger: to whatever the screen
 * focused itself (an error fallback does), else to its tab panel.
 */
export function NavMenu({
  items,
  current,
  onSelect,
  footer,
}: {
  items: NavMenuItem[];
  current: string;
  onSelect: (value: string) => void;
  /** Read-only information under the items, after a separator: the app and harness versions. */
  footer?: ReactNode;
}) {
  const t = useT();
  const active = items.some((item) => item.tab !== true && item.value === current);
  const chose = useRef(false);
  const pendingFocus = useRef<number | null>(null);
  useEffect(
    () => () => {
      if (pendingFocus.current !== null) cancelAnimationFrame(pendingFocus.current);
    },
    [],
  );
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button
          variant={active ? 'secondary' : 'ghost'}
          size="icon"
          aria-label={t('shell.nav.menu')}
          data-active={active}
        >
          <Menu aria-hidden="true" />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent
        align="start"
        onCloseAutoFocus={(event) => {
          if (!chose.current) return;
          chose.current = false;
          event.preventDefault();
          pendingFocus.current = requestAnimationFrame(() => {
            pendingFocus.current = null;
            focusActivePanel();
          });
        }}
      >
        {items.map((item) => (
          <DropdownMenuItem
            key={item.value}
            aria-current={item.value === current ? 'page' : undefined}
            onSelect={() => {
              chose.current = true;
              onSelect(item.value);
            }}
          >
            <Check aria-hidden="true" className={item.value === current ? '' : 'invisible'} />
            {item.label}
          </DropdownMenuItem>
        ))}
        {footer !== undefined ? (
          <>
            <DropdownMenuSeparator />
            <div role="group" aria-label={t('shell.nav.versions')} className="flex flex-col gap-1 px-2 py-1.5">
              {footer}
            </div>
          </>
        ) : null}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
