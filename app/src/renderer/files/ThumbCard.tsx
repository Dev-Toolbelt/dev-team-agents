import type { ReactNode } from 'react';
import type { LucideIcon } from 'lucide-react';

import { cn } from '@/lib/utils';
import { formatBytes } from './format.js';
import type { PreviewState } from './usePreviewQueue.js';

/** What the square shows: the thumbnail, a placeholder while it loads, or the type icon. */
export type Showing = 'image' | 'loading' | 'icon';

/**
 * The square card of a file, wherever the app lists files: a thumbnail (on a checkerboard, so a
 * transparent logo shows in both themes), a placeholder or a type icon, then the name and the
 * size, with one action in the corner. A card is the same size whatever it shows. With `onOpen`
 * the card itself is a button that opens the file; the corner action stays a separate control.
 */
export function ThumbCard({
  name,
  size,
  kind,
  showing,
  preview,
  icon: Icon,
  onOpen,
  openLabel,
  children,
}: {
  name: string;
  /** Omitted where the size is not known (a library output); the line is then not drawn. */
  size?: number | undefined;
  /** A short type label above the name; omitted where every card is the same type. */
  kind?: string;
  showing: Showing;
  preview: PreviewState | undefined;
  icon: LucideIcon;
  onOpen?: () => void;
  /** The accessible name of the card as a button; required with `onOpen`. */
  openLabel?: string;
  /** The corner action. */
  children?: ReactNode;
}) {
  const body = (
    <>
      <span className={cn('flex min-h-0 w-full flex-1 items-center justify-center overflow-hidden rounded', showing === 'image' ? 'checker-bg' : 'bg-muted')}>
        {preview?.phase === 'ready' ? (
          <img src={preview.url} alt="" draggable={false} className="size-full object-contain" />
        ) : showing === 'loading' ? (
          <span aria-hidden="true" className="size-full bg-muted-foreground/15 motion-safe:animate-pulse" />
        ) : (
          <Icon className="size-10 text-muted-foreground" aria-hidden="true" />
        )}
      </span>
      {kind !== undefined ? <span className="block w-full text-center text-[0.7rem] font-medium text-muted-foreground uppercase">{kind}</span> : null}
      <span className="block w-full truncate text-center text-xs" title={name}>
        {name}
      </span>
      {size !== undefined ? <span className="block w-full text-center text-[0.7rem] text-muted-foreground">{formatBytes(size)}</span> : null}
    </>
  );
  const layout = 'flex size-full flex-col gap-1 rounded-md p-2';
  return (
    <li className="relative size-40 rounded-md border bg-card" data-preview={showing}>
      {onOpen !== undefined ? (
        <button
          type="button"
          onClick={onOpen}
          aria-label={openLabel}
          data-open-file=""
          className={cn(layout, 'cursor-pointer outline-none hover:bg-accent/40 focus-visible:ring-[3px] focus-visible:ring-ring/50')}
        >
          {body}
        </button>
      ) : (
        <div className={layout}>{body}</div>
      )}
      {children}
    </li>
  );
}
