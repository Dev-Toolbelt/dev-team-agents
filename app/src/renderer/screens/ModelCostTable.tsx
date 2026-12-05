import { useMemo } from 'react';

import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import { costLabel, formatTokens } from '../canvasModel.js';
import { useT } from '../i18n/LanguageProvider.js';
import type { ModelCost } from '../../shared/api.js';

/** The list-rate figure to order by; null when the entry has no usable amount. */
function knownAmount(entry: ModelCost): number | null {
  if (entry.state === 'unknown' || entry.known_usd === null) return null;
  const value = Number(entry.known_usd);
  return Number.isFinite(value) ? value : null;
}

/**
 * Per-model usage of one task or node: calls, tokens and the list-rate estimate, highest first and
 * unknown last. Amounts come from the CLI; nothing is summed here (ADR-0063).
 */
export function ModelCostTable({ entries }: { entries: readonly ModelCost[] }) {
  const t = useT();
  const sorted = useMemo(
    () =>
      entries
        .map((entry, index) => ({ entry, index, amount: knownAmount(entry) }))
        .sort((a, b) => {
          if (a.amount === null && b.amount === null) return a.index - b.index;
          if (a.amount === null) return 1;
          if (b.amount === null) return -1;
          return b.amount - a.amount || a.index - b.index;
        })
        .map((each) => each.entry),
    [entries],
  );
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
              <TableCell className="max-w-[8rem] truncate px-2 py-1.5 font-mono" title={name}>
                {name}
              </TableCell>
              <TableCell className="px-2 py-1.5 text-right">{entry.calls ?? 1}</TableCell>
              <TableCell className="px-2 py-1.5 text-right">{formatTokens(entry.total_tokens, t)}</TableCell>
              <TableCell className="px-2 py-1.5 text-right">{costLabel(entry, t)}</TableCell>
            </TableRow>
          );
        })}
      </TableBody>
    </Table>
  );
}
