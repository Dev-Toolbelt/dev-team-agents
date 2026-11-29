import type { ComponentProps } from 'react';

import { cn } from '@/lib/utils';

/** The grid file cards sit in: as many 10rem columns as fit, wrapping, never scrolling sideways. */
export function FileGrid({ className, ...props }: ComponentProps<'ul'>) {
  return <ul className={cn('grid grid-cols-[repeat(auto-fill,10rem)] gap-3', className)} {...props} />;
}
