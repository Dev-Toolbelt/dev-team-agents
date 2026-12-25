/**
 * Whether the sidebar is collapsed right now (ADR-0124). The Board needs the width, so a visit to it
 * collapses the sidebar; the person may expand it, and that lasts until the visit ends. A visit is
 * one tab on the Board, so changing tabs ends it. Nothing here is persisted: the saved preference is
 * written only by the toggle outside the Board.
 */
import { useState } from 'react';

import type { NavigationTab } from '../../shared/navigationState.js';

export function useSidebarCollapse(
  tab: NavigationTab | null,
  preference: boolean,
  setPreference: (collapsed: boolean) => void,
): { readonly collapsed: boolean; readonly setCollapsed: (collapsed: boolean) => void } {
  const visit = tab?.section === 'board' ? tab.id : null;
  const [seen, setSeen] = useState({ visit, expanded: false });
  // Adjusted during render, so a new visit is never drawn with the last one's choice.
  if (seen.visit !== visit) setSeen({ visit, expanded: false });
  const expanded = seen.visit === visit && seen.expanded;
  return visit === null
    ? { collapsed: preference, setCollapsed: setPreference }
    : { collapsed: !expanded, setCollapsed: (collapsed) => setSeen({ visit, expanded: !collapsed }) };
}
