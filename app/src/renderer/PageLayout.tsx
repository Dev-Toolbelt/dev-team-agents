import { useId, type ReactNode } from 'react';
import { ChevronRight } from 'lucide-react';

import { cn } from '@/lib/utils';
import { BackNav } from './BackNav.js';

export interface PageCrumb {
  label: string;
  /** Present on every crumb but the last: the way up to that level. */
  onSelect?: () => void;
}

/**
 * The page header of a screen body: an icon-only way back and the trail on one row, so
 * navigation costs no extra height. The trail is the page's heading and its last crumb is
 * the page on show. `fill` makes the page a column that takes the height it is given and
 * does not scroll, for a child that sizes itself to the window (the canvas).
 */
export function PageLayout({
  back,
  trail,
  description,
  actions,
  fill = false,
  className,
  children,
}: {
  back?: { to: string; onBack: () => void } | undefined;
  trail: readonly PageCrumb[];
  description?: ReactNode;
  actions?: ReactNode;
  fill?: boolean;
  className?: string;
  children: ReactNode;
}) {
  const headingId = useId();
  return (
    <section aria-labelledby={headingId} className={cn('flex flex-col gap-4', fill && 'min-h-0 flex-1', className)}>
      <header className="space-y-1">
        <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
          <div className="flex min-w-0 items-center gap-1">
            {back !== undefined ? <BackNav to={back.to} onBack={back.onBack} compact /> : null}
            <h2 id={headingId} className="flex min-w-0 flex-wrap items-center gap-x-1 text-base font-semibold">
              {trail.map((crumb, index) => {
                const last = index === trail.length - 1;
                return (
                  <span key={`${index}-${crumb.label}`} className="inline-flex min-w-0 items-center gap-1">
                    {index > 0 ? <ChevronRight className="size-4 shrink-0 text-muted-foreground" aria-hidden="true" /> : null}
                    {crumb.onSelect !== undefined && !last ? (
                      <button
                        type="button"
                        onClick={crumb.onSelect}
                        className="truncate rounded-sm font-medium text-muted-foreground hover:text-foreground focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:outline-hidden"
                      >
                        {crumb.label}
                      </button>
                    ) : (
                      <span aria-current={last ? 'page' : undefined} className="truncate">
                        {crumb.label}
                      </span>
                    )}
                  </span>
                );
              })}
            </h2>
          </div>
          {actions !== undefined ? <div className="flex flex-wrap items-center gap-2">{actions}</div> : null}
        </div>
        {description !== undefined ? <p className="text-sm text-muted-foreground">{description}</p> : null}
      </header>
      {children}
    </section>
  );
}
