import { useRef, type ReactNode } from 'react';

import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogTitle } from './ui/dialog.js';
import { DISPLAY_NAME } from '../shared/about.js';
import wordmarkLight from '../renderer/logo/derived/wordmark-light-720.png';
import wordmarkDark from '../renderer/logo/derived/wordmark-dark-720.png';

export interface AppDialogProps {
  readonly open: boolean;
  readonly onOpenChange: (open: boolean) => void;
  readonly title: ReactNode;
  readonly description?: ReactNode;
  readonly children: ReactNode;
  readonly footer?: ReactNode;
  /** Content with its own visible heading still needs the dialog's accessible name. */
  readonly titleHidden?: boolean;
  /** Status dialogs focus their content; forms focus their first reachable control. */
  readonly focusContent?: boolean;
}

/** Shared App dialog chrome. Features own their state, actions, and translated content. */
export function AppDialog({ open, onOpenChange, title, description, children, footer, titleHidden = false, focusContent = false }: AppDialogProps) {
  const content = useRef<HTMLDivElement>(null);
  const previousFocus = useRef<HTMLElement | null>(null);
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent ref={content} className="gap-0 bg-card p-[clamp(24px,5vw,44px)] sm:max-w-[620px]"
        {...(description === undefined ? { 'aria-describedby': undefined } : {})}
        onOpenAutoFocus={(event) => {
          previousFocus.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
          if (focusContent) { event.preventDefault(); content.current?.focus(); }
        }}
        onCloseAutoFocus={(event) => {
          if (previousFocus.current?.isConnected) { event.preventDefault(); previousFocus.current.focus(); }
        }}>
        <div role="img" aria-label={DISPLAY_NAME} className="flex h-[34px] items-center pr-5">
          <img src={wordmarkLight} alt="" aria-hidden="true" className="h-[30px] w-auto object-contain dark:hidden" />
          <img src={wordmarkDark} alt="" aria-hidden="true" className="hidden h-[30px] w-auto object-contain mix-blend-screen dark:block" />
        </div>
        <DialogTitle className={titleHidden ? 'sr-only' : 'mt-6 text-2xl tracking-tight'}>{title}</DialogTitle>
        {description !== undefined ? <DialogDescription className="mt-2">{description}</DialogDescription> : null}
        <div className={titleHidden && description === undefined ? 'min-w-0' : 'mt-6 min-w-0'}>{children}</div>
        {footer !== undefined ? <DialogFooter className="mt-6">{footer}</DialogFooter> : null}
      </DialogContent>
    </Dialog>
  );
}
