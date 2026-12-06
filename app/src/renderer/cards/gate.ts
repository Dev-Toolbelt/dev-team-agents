import type { EnvironmentReport } from '../../shared/api.js';
import type { Translate } from '../../shared/i18n/index.js';
import { isAnyWithheld, type Withheld } from '../writeActionGating.js';

/**
 * Whether any of `commands` is withheld; withheld outright until the environment report has arrived.
 * The "not checked yet" reason is the app's own wording, built with `t`; a reason from the CLI is passed through as received.
 */
export function gateFor(environment: EnvironmentReport | null, commands: readonly string[], t: Translate): Withheld {
  return environment === null
    ? { withheld: true, reason: t('integrations.common.gateNotChecked') }
    : isAnyWithheld(environment.withheld, commands);
}
