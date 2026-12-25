/**
 * Every section of the sidebar (ADR-0124). The order here is the menu order; the sidebar, the tab
 * label and the persisted state all read this table.
 */
import {
  BookOpen,
  ChartColumn,
  CirclePlay,
  CircleUserRound,
  Folders,
  GitBranch,
  KeyRound,
  Library,
  Plug,
  Puzzle,
  Settings,
  SlidersHorizontal,
  Sparkles,
  SquareKanban,
} from 'lucide-react';
import type { ComponentType } from 'react';

import { DockerIcon } from '../brandIcons.js';

import type { MessageKey } from '../../shared/i18n/index.js';
import { SECTION_SCOPES, type SectionId, type SectionScope } from '../../shared/navigationState.js';

/** A lucide icon or a brand mark: drawn in `currentColor`, sized by the class it is given. */
export type SectionIcon = ComponentType<{ className?: string; 'aria-hidden'?: 'true' }>;

/** The sidebar's blocks. `home` has no heading, and `footer` sits at the bottom. */
export type SectionGroup = 'project' | 'configure' | 'home' | 'extensions' | 'footer';

export const SECTION_GROUP_LABELS: Readonly<Record<SectionGroup, MessageKey | null>> = {
  project: 'nav.group.project',
  configure: 'nav.group.configure',
  home: null,
  extensions: 'nav.group.extensions',
  footer: null,
};

export interface Section {
  readonly id: SectionId;
  readonly scope: SectionScope;
  readonly group: SectionGroup;
  readonly icon: SectionIcon;
  readonly labelKey: MessageKey;
}

function section(id: SectionId, group: SectionGroup, icon: SectionIcon): Section {
  return { id, scope: SECTION_SCOPES[id], group, icon, labelKey: `nav.section.${id}` };
}

export const SECTIONS: readonly Section[] = [
  section('metrics', 'project', ChartColumn),
  section('board', 'project', SquareKanban),
  section('library', 'project', Library),
  section('git', 'project', GitBranch),
  section('docker', 'project', DockerIcon),
  section('preferences', 'configure', SlidersHorizontal),
  section('plugins', 'configure', Puzzle),
  section('integrations', 'configure', Plug),
  section('credentials', 'configure', KeyRound),
  section('projects', 'home', Folders),
  section('globalIntegrations', 'extensions', Plug),
  section('globalPlugins', 'extensions', Puzzle),
  section('catalog', 'extensions', BookOpen),
  section('skills', 'extensions', Sparkles),
  section('runs', 'footer', CirclePlay),
  section('settings', 'footer', Settings),
  section('account', 'footer', CircleUserRound),
];

const BY_ID = new Map(SECTIONS.map((each) => [each.id, each]));

export function sectionById(id: SectionId): Section {
  return BY_ID.get(id)!;
}

/**
 * The menu of the All projects and section tabs, or of a project tab, in order. A project tab also
 * offers the footer sections, which open their own tab.
 */
export function sectionsFor(scope: 'all' | 'project'): readonly Section[] {
  return SECTIONS.filter((each) =>
    scope === 'all' ? each.scope !== 'project' : each.scope === 'project' || each.group === 'footer',
  );
}
