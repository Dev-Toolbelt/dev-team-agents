import type { Provider } from '../../shared/providers.js';

/** Which screen of the New project flow is open. `null` in `Projects` means the project list. */
export type FlowView =
  | { readonly kind: 'intake'; readonly workflow: string }
  | { readonly kind: 'tool-intake'; readonly workflow: string; readonly path?: string | undefined; readonly projectId?: string | undefined; readonly provider?: Provider | undefined }
  | { readonly kind: 'resume' }
  | { readonly kind: 'run'; readonly path: string };
