import type { Translate } from '../../shared/i18n/index.js';
import { formatDuration } from '../boardModel.js';
import { formatMoment, regionalLocale } from '../i18n/format.js';
import type { RunCardModel } from './runsModel.js';
import { minutesWaiting } from './runsModel.js';

/** "2 minutes ago" for a finished run's card line. */
export function agoText(t: Translate, endedAt: number | null, now: number): string {
  if (endedAt === null) return t('runs.ago.now');
  const minutes = Math.max(0, Math.floor((now - endedAt) / 60_000));
  if (minutes < 1) return t('runs.ago.now');
  if (minutes < 60) return t('runs.ago.minutes', { count: minutes });
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return t('runs.ago.hours', { count: hours });
  return t('runs.ago.days', { count: Math.floor(hours / 24) });
}

/** "Queued: waiting for '<label>' to free project <name>". */
export function queuedLine(t: Translate, card: RunCardModel, projectName: string): string {
  const blocker = card.queue?.external === true || card.queue?.blockerLabel == null ? t('runs.card.blockerExternal') : card.queue.blockerLabel;
  return t('runs.card.queuedLine', { blocker, project: projectName });
}

export function waitedText(t: Translate, enqueuedAt: number, now: number): string {
  const minutes = minutesWaiting(enqueuedAt, now);
  return minutes < 1 ? t('runs.card.waitedLess') : t('runs.card.waited', { duration: formatDuration(minutes * 60) });
}

/** The clock time (24-hour) of an epoch-millisecond moment, in the computer's regional format. */
export function clockTime(epochMs: number): string {
  return formatMoment(epochMs, regionalLocale(), { hour: '2-digit', minute: '2-digit', hourCycle: 'h23' });
}

/** A day as the history header shows it: a short date such as "3 Dec". */
export function shortDate(epochSeconds: number): string {
  return formatMoment(epochSeconds * 1000, regionalLocale(), { day: 'numeric', month: 'short' });
}
