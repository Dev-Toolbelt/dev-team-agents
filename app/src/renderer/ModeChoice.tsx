import { RadioGroup, RadioGroupItem } from '@/components/ui/radio-group';
import { cn } from '@/lib/utils';
import type { BindMode } from '../shared/api.js';
import { MODES, MODE_DESCRIPTIONS, MODE_LABELS, RECOMMENDED_MODE, RECOMMENDED_SUFFIX } from './bindModes.js';

/**
 * The four bind modes as option cards: label, consequence and the recommendation. The bind dialog
 * and the New project intake both render this, so the two cannot drift. Two columns, and the
 * whole card is the click target.
 */
export function ModeChoice({
  labelledBy,
  idPrefix,
  value,
  onChange,
  disabled = false,
}: {
  /** The id of the visible heading that names the group. */
  labelledBy: string;
  /** Keeps the option ids apart when two screens that list the modes are mounted at once. */
  idPrefix: string;
  value: BindMode;
  onChange: (mode: BindMode) => void;
  disabled?: boolean;
}) {
  return (
    <RadioGroup
      aria-labelledby={labelledBy}
      value={value}
      disabled={disabled}
      onValueChange={(next) => onChange(next as BindMode)}
      className="grid gap-2 sm:grid-cols-2"
    >
      {MODES.map((candidate) => (
        <label
          key={candidate}
          htmlFor={`${idPrefix}-${candidate}`}
          className={cn(
            'flex items-start gap-2 rounded-md border px-3 py-2 transition-colors',
            disabled ? 'cursor-not-allowed opacity-50' : 'cursor-pointer hover:bg-accent/50',
            value === candidate ? 'border-primary bg-accent/40' : 'border-border',
          )}
        >
          <RadioGroupItem
            value={candidate}
            id={`${idPrefix}-${candidate}`}
            // Named by the title alone and described by the consequence: the wrapping <label>
            // would otherwise read both as the name.
            aria-labelledby={`${idPrefix}-${candidate}-label`}
            aria-describedby={`${idPrefix}-${candidate}-description`}
            className="mt-0.5"
          />
          <span className="space-y-0.5">
            <span id={`${idPrefix}-${candidate}-label`} className="block text-sm font-medium leading-none">
              {MODE_LABELS[candidate]}
              {candidate === RECOMMENDED_MODE ? RECOMMENDED_SUFFIX : ''}
            </span>
            <span id={`${idPrefix}-${candidate}-description`} className="block text-xs text-muted-foreground">
              {MODE_DESCRIPTIONS[candidate]}
            </span>
          </span>
        </label>
      ))}
    </RadioGroup>
  );
}
