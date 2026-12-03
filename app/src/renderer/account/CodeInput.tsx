import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { CODE_LENGTH, type FieldProblem } from '../../shared/accountRules.js';
import { fieldMessage } from './support.js';
import type { Translate } from './strings.js';

/**
 * The emailed code: one real input (so pasting a code, grouped or not, works as it always
 * did) with a box per digit drawn over it. The input is transparent and on top; the boxes
 * only mirror its digits, and the group takes the focus ring.
 */
export function CodeInput({
  id,
  label,
  help,
  value,
  onChange,
  problem,
  disabled,
  t,
  autoFocus = false,
}: {
  id: string;
  label: string;
  help: string;
  value: string;
  onChange: (value: string) => void;
  problem: FieldProblem | null;
  disabled: boolean;
  t: Translate;
  autoFocus?: boolean;
}) {
  const digits = value.replace(/\D/g, '').slice(0, CODE_LENGTH);
  const helpId = `${id}-help`;
  const errorId = `${id}-error`;
  return (
    <div className="space-y-1.5">
      <Label htmlFor={id}>{label}</Label>
      <div className="relative">
        <Input
          id={id}
          value={value}
          readOnly={disabled}
          aria-disabled={disabled || undefined}
          inputMode="numeric"
          autoComplete="one-time-code"
          autoFocus={autoFocus}
          spellCheck={false}
          aria-invalid={problem !== null}
          aria-describedby={problem !== null ? `${helpId} ${errorId}` : helpId}
          onChange={(event) => onChange(event.target.value)}
          className="peer absolute inset-0 z-10 h-full w-full border-0 bg-transparent font-mono text-transparent caret-transparent opacity-0 shadow-none focus-visible:ring-0"
        />
        <div
          aria-hidden="true"
          className={`grid grid-cols-8 gap-1.5 rounded-md peer-focus-visible:ring-[3px] peer-focus-visible:ring-ring/50 ${disabled ? 'opacity-60' : ''}`}
        >
          {Array.from({ length: CODE_LENGTH }, (_, index) => (
            <span
              key={index}
              className={`flex h-11 items-center justify-center rounded-md border bg-transparent font-mono text-lg dark:bg-input/30 ${
                problem !== null ? 'border-destructive' : 'border-input'
              }`}
            >
              {digits[index] ?? ''}
            </span>
          ))}
        </div>
      </div>
      <p id={helpId} className="text-xs text-muted-foreground">
        {help}
      </p>
      {problem !== null ? (
        <p id={errorId} role="alert" className="text-sm text-destructive">
          {fieldMessage(problem, t)}
        </p>
      ) : null}
    </div>
  );
}
