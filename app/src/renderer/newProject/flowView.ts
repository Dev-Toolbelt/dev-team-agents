import type { Provider } from '../../shared/providers.js';
import type { IntakePrefill } from '../runs/RunsProvider.js';

/** An intake, which has a tab of its own: the Static site's or a standalone tool's. */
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
    };
