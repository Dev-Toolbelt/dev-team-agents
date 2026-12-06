import type { ReactNode } from 'react';
import { CheckCircle2, Circle, CircleAlert, FileText, FolderGit2, Image, Loader2, Plug, SlidersHorizontal } from 'lucide-react';

import { cn } from '@/lib/utils';
import { useCopy } from './copy.js';
import type { SectionState } from './intakeModel.js';

export type SectionIcon = 'document' | 'image' | 'folder' | 'tool' | 'options';

const ICONS = {
  document: FileText,
  image: Image,
  folder: FolderGit2,
  tool: Plug,
  options: SlidersHorizontal,
} as const;

/**
 * A section heading: the number in a badge (a standalone tool's sections have none), the section's
 * icon, the title, and where the section stands. The number is part of the heading's name ("1. Client briefing"). The state is
 * said in words too ("ready", "needs attention", "not filled in yet"), never by colour alone. An
 * optional section with nothing in it shows no mark at all.
 */
export function SectionTitle({ id, number, icon, state = 'empty', children }: { id: string; number?: number | undefined; icon: SectionIcon; state?: SectionState; children: ReactNode }) {
  const COPY = useCopy();
  const Icon = ICONS[icon];
  return (
    // The state sits beside the heading, not in it: a section is named by its heading
    // (`aria-labelledby`), and that name must not change every time a check comes back.
    <div className="flex items-center gap-2" data-state={state}>
      <h3 id={id} className="flex items-center gap-2 text-sm font-medium">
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
      {/* A hollow mark for what is still to fill in, so a disabled Start has a visible reason. */}
      {state === 'empty' ? <Circle className="size-4 shrink-0 text-muted-foreground/60" aria-hidden="true" /> : null}
      {state === 'optional' ? null : <span className="sr-only">{COPY.intake.status[state]}</span>}
    </div>
  );
}
