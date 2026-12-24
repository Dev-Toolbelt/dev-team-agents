import { useId, type ReactNode, type Ref } from 'react';
import { ChevronRight } from 'lucide-react';

import { cn } from '@/lib/utils';
import { BackNav } from './BackNav.js';

export interface PageCrumb {
  label: string;
  /** Present on every crumb but the last: the way up to that level. */
  onSelect?: () => void;
  /** Decorative mark drawn before the label, inside the heading. Keep it `aria-hidden`. */
  icon?: ReactNode;
}

/**
 * The page header of a screen body: an icon-only way back and the trail on one row, so
 * navigation costs no extra height. The trail is the page's heading and its last crumb is
 * the page on show. `fill` makes the page a column that takes the height it is given and
 * does not scroll, for a child that sizes itself to the window (the canvas).
 *
 * `headingRef` makes the heading focusable, for a screen that moves focus to it on entry.
 * `titleAside` sits beside the heading without joining its accessible name. `headerExtra`
 * is the rest of the header, below the description, and `stickyHeader` keeps the whole
 * header in view while the page scrolls.
 */
export function PageLayout({
  back,
  trail,
  headingRef,
  titleAside,
  description,
  actions,
  headerExtra,
  stickyHeader = false,
  fill = false,
  className,
  children,
}: {
  back?: { to: string; onBack: () => void } | undefined;
  trail: readonly PageCrumb[];
  headingRef?: Ref<HTMLHeadingElement> | undefined;
  titleAside?: ReactNode;
  description?: ReactNode;
  actions?: ReactNode;
  headerExtra?: ReactNode;
  stickyHeader?: boolean;
  fill?: boolean;
  className?: string;
  children: ReactNode;
}) {
  const headingId = useId();
  return (
    <section aria-labelledby={headingId} className={cn('flex flex-col gap-4', fill && 'min-h-0 flex-1', className)}>
      <header
        className={cn('space-y-1', stickyHeader && 'sticky top-0 z-10 -mx-1 border-b bg-background/95 px-1 py-2 backdrop-blur')}
      >
        <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
          <div className={cn('flex min-w-0 items-center gap-1', titleAside !== undefined && 'flex-wrap gap-y-2')}>
            {back !== undefined ? <BackNav to={back.to} onBack={back.onBack} compact /> : null}
            <h2
              id={headingId}
              ref={headingRef}
              tabIndex={headingRef === undefined ? undefined : -1}
              className={cn('flex min-w-0 flex-wrap items-center gap-x-1 text-base font-semibold', headingRef !== undefined && 'outline-hidden')}
            >
              {trail.map((crumb, index) => {
                const last = index === trail.length - 1;
                return (
                  <span key={`${index}-${crumb.label}`} className={cn('inline-flex min-w-0 items-center', crumb.icon === undefined ? 'gap-1' : 'gap-2')}>
                    {index > 0 ? <ChevronRight className="size-4 shrink-0 text-muted-foreground" aria-hidden="true" /> : null}
                    {crumb.icon}
                    {crumb.onSelect !== undefined && !last ? (
                      <button
                        type="button"
                        onClick={crumb.onSelect}
                        className="truncate rounded-sm font-medium text-muted-foreground hover:text-foreground focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:outline-hidden"
                      >
                        {crumb.label}
                      </button>
                    ) : (
                      // A title on its own wraps, so a long name stays readable; a trail truncates to hold one row.
                      <span aria-current={last ? 'page' : undefined} className={trail.length === 1 ? 'min-w-0 break-words' : 'truncate'}>
                        {crumb.label}
                      </span>
                    )}
                  </span>
                );
              })}
            </h2>
            {titleAside !== undefined ? <div className="ml-1 flex flex-wrap items-center gap-2">{titleAside}</div> : null}
          </div>
          {actions !== undefined ? <div className="flex flex-wrap items-center gap-2">{actions}</div> : null}
        </div>
        {description !== undefined ? <div className="text-sm text-muted-foreground">{description}</div> : null}
        {headerExtra !== undefined ? <div className="space-y-2 pt-1">{headerExtra}</div> : null}
      </header>
      {children}
    </section>
  );
}
