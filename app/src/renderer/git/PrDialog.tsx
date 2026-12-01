import { ExternalLink } from 'lucide-react';

import { Button } from '@/components/ui/button';
import { Dialog, DialogBody, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import type { GitPr } from '../../shared/api.js';
import { Markdown } from '../newProject/Markdown.js';
import { BranchBadges, StateBadge } from './PrBadges.js';
import { formatDateTime, prBadge } from './format.js';

/**
 * One pull request: number, state, author, dates, branches and the description. The description is untrusted text
 * from the repository host: `Markdown` parses no raw HTML, shows a link as plain text and loads no image.
 */
export function PrDialog({ pr, onClose, onOpenOnGitHub }: { pr: GitPr | null; onClose: () => void; onOpenOnGitHub: (number: number) => void }) {
  return (
    <Dialog open={pr !== null} onOpenChange={(open) => (open ? undefined : onClose())}>
      <DialogContent className="sm:max-w-2xl">
        {pr !== null ? (
          <>
            <DialogHeader>
              <DialogTitle className="break-words">
                #{pr.number} {pr.title}
              </DialogTitle>
              <DialogDescription asChild>
                <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                  <StateBadge kind={prBadge(pr)} />
                  <span>{pr.author ?? 'unknown author'}</span>
                  <span>Opened {formatDateTime(pr.created_at)}</span>
                  <span>Updated {formatDateTime(pr.updated_at)}</span>
                </div>
              </DialogDescription>
            </DialogHeader>
            <DialogBody className="space-y-3">
              <BranchBadges head={pr.head} base={pr.base} />
              {pr.body === '' ? (
                <p className="text-sm text-muted-foreground">This pull request has no description.</p>
              ) : (
                <div className="max-h-[50vh] overflow-y-auto rounded-md border p-3">
                  <Markdown source={pr.body} />
                </div>
              )}
              <p className="text-xs text-muted-foreground">Links in the description are shown as text and images are not loaded.</p>
            </DialogBody>
            <DialogFooter>
              <Button variant="outline" onClick={onClose}>
                Close
              </Button>
              <Button onClick={() => onOpenOnGitHub(pr.number)}>
                <ExternalLink aria-hidden="true" />
                Open on GitHub
              </Button>
            </DialogFooter>
          </>
        ) : null}
      </DialogContent>
    </Dialog>
  );
}
