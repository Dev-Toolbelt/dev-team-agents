import type { WorkflowStepState } from '../../shared/api.js';
import { formatDuration } from '../boardModel.js';
import { stepSeconds } from './runModel.js';
import { useNow } from './useNow.js';

/**
 * A step's time, written as every other duration in the app is (`boardModel.formatDuration`). The
 * one-second clock lives here, so a tick re-renders this text and nothing else.
 * Not announced: a counter that speaks every second would drown the status line.
 */
export function Elapsed({ step }: { step: WorkflowStepState }) {
  const now = useNow(step.status === 'running');
  const seconds = stepSeconds(step, now);
  return seconds === null ? null : <span className="shrink-0 font-mono text-xs tabular-nums">{formatDuration(seconds)}</span>;
}
