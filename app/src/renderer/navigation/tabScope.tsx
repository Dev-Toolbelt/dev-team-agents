/**
 * DOM ids scoped to a workspace tab (ADR-0124). Kept-mounted tabs may show the same project, so a
 * fixed id would repeat and a label would act on the hidden tab's control. Outside a
 * {@link TabScope} an id stays as written.
 */
import { createContext, useCallback, useContext, type ReactNode } from 'react';

const TabScopeContext = createContext<string | null>(null);

export function TabScope({ tabId, children }: { tabId: string; children: ReactNode }) {
  return <TabScopeContext.Provider value={tabId}>{children}</TabScopeContext.Provider>;
}

/**
 * Returns the function that scopes a name, for `id`, `htmlFor`, `aria-*` references,
 * `getElementById` and the `name` of a radio group.
 */
export function useScopedId(): (name: string) => string {
  const tabId = useContext(TabScopeContext);
  return useCallback((name: string) => (tabId === null ? name : `${name}--${tabId}`), [tabId]);
}
