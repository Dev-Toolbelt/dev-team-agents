import type { ReactNode } from 'react';
import { Loader2 } from 'lucide-react';

import { Button } from '@/components/ui/button';
import type { WorkflowCheck } from '../../shared/api.js';
import { CommandBox } from '../onboarding/CopyButton.js';
import { useCopy } from './copy.js';

/**
 * The failed checks of one section, inside that section: what is wrong, then what fixes it. Only
 * failures are listed; a check that passed says so through the mark in the section's title.
 */
export function SectionProblems({
  problems,
  onRecheck,
  checking = false,
  onOpenIntegrations,
  renderDetail,
  recheckDisabled = false,
}: {
  problems: readonly WorkflowCheck[];
  onRecheck: () => void;
  /** A check is running: the button says so instead of looking as if nothing happened. */
  checking?: boolean;
  /** Something this section shows is still working, and asking again would take it away. */
  recheckDisabled?: boolean;
  onOpenIntegrations: (() => void) | undefined;
  /** More about one problem, drawn between what is wrong and what fixes it. */
  renderDetail?: ((check: WorkflowCheck) => ReactNode) | undefined;
}) {
  const COPY = useCopy();
  if (problems.length === 0) return null;
  return (
    <div role="group" aria-label={COPY.intake.checks.problems} className="space-y-2 rounded-md border border-destructive/40 bg-destructive/5 p-2 text-sm">
      <ul className="space-y-2">
        {problems.map((check) => (
          <li key={check.id} className="space-y-1">
            <p className="text-destructive">{check.message}</p>
            {renderDetail?.(check)}
            {/* A fix may be numbered steps, one per line. */}
            {check.fix !== null ? <p className="whitespace-pre-line text-muted-foreground">{check.fix}</p> : null}
            {typeof check.command === 'string' ? <CommandBox text={check.command} label={COPY.intake.checks.copyCommand} /> : null}
            {check.id === 'github' && onOpenIntegrations !== undefined ? (
              <Button type="button" variant="outline" size="xs" onClick={onOpenIntegrations}>
                {COPY.intake.checks.openIntegrations}
              </Button>
            ) : null}
          </li>
        ))}
      </ul>
      <Button type="button" variant="outline" size="xs" disabled={checking || recheckDisabled} onClick={onRecheck}>
        {checking ? <Loader2 className="motion-safe:animate-spin" aria-hidden="true" /> : null}
        {checking ? COPY.intake.checks.checking : COPY.intake.checks.recheck}
      </Button>
    </div>
  );
}
