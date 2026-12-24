/**
 * The adapter between today's shell, which names its screens with tab strings, and the places the
 * runs provider navigates by. Every one of those screens belongs to the All projects tab. It goes
 * away with that shell (ADR-0124).
 */
import type { SectionId } from '../../shared/navigationState.js';
import type { ShellPlace } from './RunsProvider.js';

const SECTION_OF_TAB: Readonly<Record<string, SectionId>> = { integrations: 'globalIntegrations', plugins: 'globalPlugins' };

export function placeOfTab(tab: string): ShellPlace {
  return { tabId: null, section: SECTION_OF_TAB[tab] ?? (tab as SectionId) };
}

export function tabOfPlace(place: ShellPlace): string {
  return Object.keys(SECTION_OF_TAB).find((tab) => SECTION_OF_TAB[tab] === place.section) ?? place.section;
}
