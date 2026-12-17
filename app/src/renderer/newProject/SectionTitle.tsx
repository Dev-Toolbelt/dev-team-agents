import type { ReactNode, Ref } from 'react';
import { CheckCircle2, CircleAlert, FileText, FolderGit2, Image, Loader2, MessageCircleQuestion, Plug, SlidersHorizontal } from 'lucide-react';

import { cn } from '@/lib/utils';
import { useCopy } from './copy.js';
import type { SectionState } from './intakeModel.js';

export type SectionIcon = 'document' | 'image' | 'folder' | 'tool' | 'options' | 'questions';

const ICONS = {
  document: FileText,
  image: Image,
  folder: FolderGit2,
  tool: Plug,
  options: SlidersHorizontal,
  questions: MessageCircleQuestion,
} as const;

/**
 * A section heading: the number in a badge (a standalone tool's sections have none), the section's
 * icon, the title, and where the section stands. The number is part of the heading's name ("1. Client briefing"). The state is
 * said in words too ("ready", "needs attention", "not filled in yet"), never by colour alone. A
 * section with nothing in it yet shows no mark, only the words for a screen reader: a hollow circle
 * beside the title read as something to click or tick. An optional one says nothing at all.
 */
export function SectionTitle({
  id,
  number,
  icon,
  state = 'empty',
  headingRef,
  children,
}: {
  id: string;
  number?: number | undefined;
  icon: SectionIcon;
  state?: SectionState;
  /** Makes the heading a place focus can be moved to (not a tab stop), for a section that has to say where the user is now. */
  headingRef?: Ref<HTMLHeadingElement> | undefined;
  children: ReactNode;
}) {
  const COPY = useCopy();
  const Icon = ICONS[icon];
  return (
    // The state sits beside the heading, not in it: a section is named by its heading
    // (`aria-labelledby`), and that name must not change every time a check comes back.
    <div className="flex items-center gap-2" data-state={state}>
      <h3
        id={id}
        ref={headingRef}
        {...(headingRef !== undefined ? { tabIndex: -1 } : {})}
        className={cn('flex items-center gap-2 text-sm font-medium', headingRef !== undefined && 'outline-hidden')}
      >
        {number === undefined ? null : (
          <>
            <span
              className={cn(
                'inline-flex size-5 shrink-0 items-center justify-center rounded-full text-xs',
                state === 'problem' ? 'bg-destructive text-white' : 'bg-primary text-primary-foreground',
              )}
            >
              {number}
              <span className="sr-only">.</span>
            </span>{' '}
          </>
        )}
        <Icon className="size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
        <span>{children}</span>
      </h3>
      {state === 'ok' ? <CheckCircle2 className="size-4 shrink-0 text-emerald-700 dark:text-emerald-400" aria-hidden="true" /> : null}
      {state === 'problem' ? <CircleAlert className="size-4 shrink-0 text-destructive" aria-hidden="true" /> : null}
      {state === 'checking' ? <Loader2 className="size-4 shrink-0 text-muted-foreground motion-safe:animate-spin" aria-hidden="true" /> : null}
      {state === 'optional' ? null : <span className="sr-only">{COPY.intake.status[state]}</span>}
    </div>
  );
}
