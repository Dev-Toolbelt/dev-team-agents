import { Loader2, Trash2 } from 'lucide-react';
import { forwardRef } from 'react';

import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import { Checkbox } from '@/components/ui/checkbox';
import { Label } from '@/components/ui/label';
import type { DockerStack } from '../../shared/api.js';

/**
 * Orphan stacks (S57). The checkbox only sets `wantVolumes` on the request; it confirms nothing, the
 * native dialogs do. The page names no stack: main shows the preview it ran itself and applies what was confirmed.
 */
export const OrphansSection = forwardRef<
  HTMLButtonElement,
  {
    orphans: readonly DockerStack[];
    wantVolumes: boolean;
    onWantVolumes: (value: boolean) => void;
    pending: boolean;
    disabledReason: string | null;
    onClean: () => void;
  }
>(function OrphansSection({ orphans, wantVolumes, onWantVolumes, pending, disabledReason, onClean }, ref) {
  return (
    <section aria-labelledby="docker-orphans-heading" className="space-y-2">
      <h3 id="docker-orphans-heading" className="text-sm font-semibold">
        Orphan stacks
      </h3>
      <Card className="space-y-3 p-4">
        <p className="text-sm text-muted-foreground">
          These stacks belong to worktrees that no longer exist. Cleaning removes their containers and networks; their volumes are kept
          unless you choose otherwise below.
        </p>
        <ul className="space-y-1">
          {orphans.map((stack) => (
            <li key={`${stack.project}:${stack.working_dir}`} className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
              <span className="font-mono">{stack.project}</span>
              <span className="min-w-0 max-w-[24rem] truncate text-xs text-muted-foreground" title={stack.worktree ?? stack.working_dir}>
                {stack.worktree ?? stack.working_dir}
              </span>
              <span className="text-xs text-muted-foreground">
                {stack.services.length} service{stack.services.length === 1 ? '' : 's'}
              </span>
              {stack.shared_name ? (
                <Badge variant="outline" className="border-warning text-foreground">
                  Will be skipped
                </Badge>
              ) : null}
            </li>
          ))}
        </ul>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="space-y-1">
            <div className="flex items-center gap-2">
              <Checkbox
                id="docker-orphans-volumes"
                checked={wantVolumes}
                disabled={pending}
                onCheckedChange={(checked) => onWantVolumes(checked === true)}
                aria-describedby="docker-orphans-volumes-help"
              />
              <Label htmlFor="docker-orphans-volumes">Also remove volumes</Label>
            </div>
            <p id="docker-orphans-volumes-help" className="text-xs text-muted-foreground">
              Removes the data volumes of these stacks. You will be asked to confirm this separately.
            </p>
          </div>
          <div className="space-y-1">
            <Button
              ref={ref}
              variant="destructive"
              size="sm"
              disabled={pending || disabledReason !== null}
              aria-label={disabledReason !== null ? `Clean orphans — disabled: ${disabledReason}` : undefined}
              onClick={onClean}
            >
              {pending ? <Loader2 className="animate-spin" aria-hidden="true" /> : <Trash2 aria-hidden="true" />}
              {pending ? 'Cleaning…' : 'Clean orphans'}
            </Button>
            {disabledReason !== null ? <p className="max-w-xs text-xs text-muted-foreground">{disabledReason}</p> : null}
          </div>
        </div>
      </Card>
    </section>
  );
});
