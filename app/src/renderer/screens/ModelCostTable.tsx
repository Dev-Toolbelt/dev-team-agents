import { useMemo } from 'react';

import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import { costLabel, formatTokens, orderModelCosts } from '../canvasModel.js';
import { useT } from '../i18n/LanguageProvider.js';
import type { ModelCost } from '../../shared/api.js';

/** Older CLIs do not report calls; the figure is never invented, so the cell reads as empty. */
function MissingCalls() {
  const t = useT();
  return (
    <span className="text-muted-foreground">
      <span aria-hidden="true">-</span>
      <span className="sr-only">{t('board.detail.none')}</span>
    </span>
  );
}

/**
 * Per-model usage of one task or node: calls, tokens and the list-rate estimate, highest first and
 * unknown last. Amounts come from the CLI; nothing is summed here (ADR-0063).
 */
export function ModelCostTable({ entries }: { entries: readonly ModelCost[] }) {
  const t = useT();
  const sorted = useMemo(() => orderModelCosts(entries), [entries]);
  return (
    <Table className="text-xs tabular-nums">
      <TableHeader>
        <TableRow>
          <TableHead className="h-8 px-2">{t('board.detail.model')}</TableHead>
          <TableHead className="h-8 px-2 text-right">{t('board.models.calls')}</TableHead>
          <TableHead className="h-8 px-2 text-right">{t('board.detail.tokens')}</TableHead>
          <TableHead className="h-8 px-2 text-right">{t('board.models.listRate')}</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {sorted.map((entry, index) => {
          const name = `${entry.provider}/${entry.model}`;
          return (
            <TableRow key={index}>
              <TableCell className="px-2 py-1.5 font-mono break-all">
                {name}
              </TableCell>
              <TableCell className="px-2 py-1.5 text-right">{entry.calls === undefined ? <MissingCalls /> : entry.calls}</TableCell>
              <TableCell className="px-2 py-1.5 text-right">{formatTokens(entry.total_tokens, t)}</TableCell>
              <TableCell className="px-2 py-1.5 text-right">{costLabel(entry, t)}</TableCell>
            </TableRow>
          );
        })}
      </TableBody>
    </Table>
  );
}
