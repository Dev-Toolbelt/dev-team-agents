import { cn } from '@/lib/utils';

/**
 * The responsive grid every integration screen shares: four columns from 1024 px up, three from 768 px,
 * two below. Each child is one tile (an `li`).
 */
export function IntegrationGrid({ children, label, className }: { children: React.ReactNode; label: string; className?: string }) {
  return (
    <ul aria-label={label} className={cn('grid grid-cols-2 gap-4 md:grid-cols-3 lg:grid-cols-4', className)}>
      {children}
    </ul>
  );
}
