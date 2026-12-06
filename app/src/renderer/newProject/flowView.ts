import type { Provider } from '../../shared/providers.js';
import type { IntakePrefill } from '../runs/RunsProvider.js';

/**
 * Which screen of the New project flow is open. `null` in `Projects` means the project list. A run's own screen is
 * not here: it lives on the Execuções tab, so the intake and the run never share a tab.
 */
export type FlowView =
  | { readonly kind: 'intake'; readonly workflow: string }
  | {
      readonly kind: 'tool-intake';
      readonly workflow: string;
      readonly path?: string | undefined;
      readonly projectId?: string | undefined;
      readonly provider?: Provider | undefined;
      /** An earlier run's inputs, for Run again: the intake opens filled in and starts nothing. */
      readonly prefill?: IntakePrefill | null | undefined;
    }
  | { readonly kind: 'resume' };
