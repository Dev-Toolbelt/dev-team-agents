import { useId, useState } from 'react';

import { Button } from '@/components/ui/button';
import type { WorkflowRecordedClarification } from '../../shared/api.js';
import { useT } from '../i18n/LanguageProvider.js';

/** Whether the run detail has anything to say about the pre-run check: a list of answers, or the plain fact that it was skipped. */
export function hasPreRunAnswers(clarification: WorkflowRecordedClarification | null | undefined): clarification is WorkflowRecordedClarification {
  return clarification !== null && clarification !== undefined && (clarification.items.length > 0 || clarification.outcome === 'skipped');
}

/**
 * What the pre-run check settled, as the run record kept it (ADR-0120 § 9): how the check ended, and each question with
 * the answer the run used. Everything is plain text, the user's own words included; nothing is rendered as Markdown.
 * A run that skipped the check has no list.
 */
export function PreRunAnswers({ clarification }: { clarification: WorkflowRecordedClarification }) {
  const t = useT();
  const [open, setOpen] = useState(false);
  const headingId = useId();
  const listId = useId();
  const listed = clarification.outcome !== 'skipped' && clarification.items.length > 0;
  const outcome =
    clarification.outcome === 'skipped'
      ? t('runs.detail.clarify.skipped')
      : clarification.outcome === 'cap-reached'
        ? t('runs.detail.clarify.capReached')
        : t('runs.detail.clarify.clear', { count: clarification.rounds });

  return (
    <section aria-labelledby={headingId} className="space-y-2">
      <div className="flex items-center justify-between gap-2">
        <h3 id={headingId} className="text-sm font-semibold">
          {t('runs.detail.clarify.title')}
        </h3>
        {listed ? (
          <Button type="button" variant="ghost" size="xs" aria-expanded={open} aria-controls={listId} onClick={() => setOpen(!open)}>
            {open ? t('runs.detail.clarify.hide') : t('runs.detail.clarify.show')}
          </Button>
        ) : null}
      </div>
      <p className="text-sm text-muted-foreground">{outcome}</p>
      {listed ? (
        <ol id={listId} hidden={!open} aria-labelledby={headingId} className="list-decimal space-y-3 pl-5 text-sm marker:text-muted-foreground">
          {clarification.items.map((item) => (
            <li key={item.id} className="space-y-1">
              <p className="font-medium break-words whitespace-pre-wrap">{item.question}</p>
              {item.source === 'answered' ? (
                <p className="break-words whitespace-pre-wrap">{item.answer}</p>
              ) : item.source === 'recommendation' ? (
                <p className="break-words whitespace-pre-wrap">
                  <span className="text-xs text-muted-foreground">{t('runs.detail.clarify.recommendationUsed')}</span>
                  {item.recommended !== undefined && item.recommended !== null && item.recommended !== '' ? (
                    <>
                      <br />
                      {item.recommended}
                    </>
                  ) : null}
                </p>
              ) : (
                <p className="text-muted-foreground">{t('runs.detail.clarify.noAnswer')}</p>
              )}
            </li>
          ))}
        </ol>
      ) : null}
    </section>
  );
}
