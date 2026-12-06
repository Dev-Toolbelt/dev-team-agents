import { ExternalLink } from 'lucide-react';

import { Button } from '@/components/ui/button';
import { Dialog, DialogBody, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import type { GitPr } from '../../shared/api.js';
import { useT } from '../i18n/LanguageProvider.js';
import { Markdown } from '../newProject/Markdown.js';
import { BranchBadges, StateBadge } from './PrBadges.js';
import { formatDateTime, prBadge } from './format.js';

/**
 * One pull request: number, state, author, dates, branches and the description. The description is untrusted text
 * from the repository host: `Markdown` parses no raw HTML, shows a link as plain text and loads no image.
 */
export function PrDialog({ pr, onClose, onOpenOnGitHub }: { pr: GitPr | null; onClose: () => void; onOpenOnGitHub: (number: number) => void }) {
  const t = useT();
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
                  <span>{pr.author ?? t('git.prDialog.unknownAuthor')}</span>
                  <span>{t('git.prDialog.opened', { when: formatDateTime(pr.created_at) })}</span>
                  <span>{t('git.prDialog.updated', { when: formatDateTime(pr.updated_at) })}</span>
                </div>
              </DialogDescription>
            </DialogHeader>
            <DialogBody className="space-y-3">
              <BranchBadges head={pr.head} base={pr.base} />
              {pr.body === '' ? (
                <p className="text-sm text-muted-foreground">{t('git.prDialog.noBody')}</p>
              ) : (
                <div className="max-h-[50vh] overflow-y-auto rounded-md border p-3">
                  <Markdown source={pr.body} />
                </div>
              )}
              <p className="text-xs text-muted-foreground">{t('git.prDialog.linksNote')}</p>
            </DialogBody>
            <DialogFooter>
              <Button variant="outline" onClick={onClose}>
                {t('git.close')}
              </Button>
              <Button onClick={() => onOpenOnGitHub(pr.number)}>
                <ExternalLink aria-hidden="true" />
                {t('git.prDialog.openOnGitHub')}
              </Button>
            </DialogFooter>
          </>
        ) : null}
      </DialogContent>
    </Dialog>
  );
}
