/** Which screen of the New project flow is open. `null` in `Projects` means the project list. */
export type FlowView =
  | { readonly kind: 'intake'; readonly workflow: string }
  | { readonly kind: 'resume' }
  | { readonly kind: 'run'; readonly path: string };
