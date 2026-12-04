import { Button } from '@/components/ui/button';
import { Hint } from '@/components/ui/tooltip';
import { useT } from './i18n/LanguageProvider.js';
import { isWithheld, type Withheld } from './writeActionGating.js';
import type { EnvironmentReport } from '../shared/api.js';

/**
 * A write button that knows how to disable itself.
 *
 * Centralised so no row can forget the withheld check — item 5 of the brief is "the UI must
 * say why in plain language and must not present the action as available", and a button
 * that has to remember to ask `isWithheld` on its own is a button that eventually doesn't.
 */
export function WriteButton({
  command,
  environment,
  tooltip,
  children,
  ...props
}: {
  command: string;
  environment: EnvironmentReport | null;
  /** What the action does, shown on hover. A withheld reason replaces it — that is the more urgent fact. */
  tooltip?: string;
} & React.ComponentProps<typeof Button>) {
  const t = useT();
  // `environment === null` means the report has not arrived yet, not that nothing is
  // withheld — so it fails CLOSED. Reading an unanswered precondition as "no objection"
  // would enable every write action during the window before the app has checked whether
  // it could even write its own schema declaration, which is exactly the window in which
  // it must not write. The reason is worded as a wait, not a refusal, because it is one.
  const gate: Withheld =
    environment === null
      ? { withheld: true, reason: t('integrations.common.gateNotChecked') }
      : isWithheld(environment.withheld, command);
  if (gate.withheld) {
    // The tooltip hangs on a wrapper, not on the button: a `disabled` button receives no
    // mouse events, so a tooltip on it is never triggered. The reason also goes into
    // `aria-label`, because a disabled control is not focusable and a tooltip a screen
    // reader never reaches is not an explanation. `EnvironmentBanner` in `App.tsx` states
    // the same reason once, visibly, for the sighted case — this is the per-control echo.
    return (
      <Hint content={t('shell.common.withheld', { reason: gate.reason })}>
        <span className="inline-flex">
          <Button
            {...props}
            disabled
            // The visible label when it is a plain string, and the CLI subcommand otherwise.
            // Not `String(children)`: a ReactNode stringifies to "[object Object]", which is
            // how a screen reader would have been told the reason.
            aria-label={t('shell.common.withheldLabel', { name: typeof children === 'string' ? children : command, reason: gate.reason })}
          >
            {children}
          </Button>
        </span>
      </Hint>
    );
  }
  const button = <Button {...props}>{children}</Button>;
  if (tooltip === undefined) return button;
  // Wrapped in a span for the same reason as above: while pending the button is disabled
  // and would otherwise swallow the hover that shows the tooltip.
  return (
    <Hint content={tooltip}>
      <span className="inline-flex">{button}</span>
    </Hint>
  );
}


export { Notice } from './Problem.js';
