/**
 * The persistent sidebar (ADR-0124): the sections of the tab on show, read from the section table,
 * expanded or icon-only.
 */
import { useId, type ReactNode } from 'react';
import { PanelLeftClose } from 'lucide-react';

import { Button } from '@/components/ui/button';
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip';
import { cn } from '@/lib/utils';
import type { SectionId } from '../../shared/navigationState.js';
import { useAppLanguage, useT } from '../i18n/LanguageProvider.js';
// From derived/, as App.tsx does; the dark wordmark needs `mix-blend-screen` (see there).
import symbol from '../logo/derived/symbol-128.png';
import wordmarkDark from '../logo/derived/wordmark-dark-720.png';
import wordmarkLight from '../logo/derived/wordmark-light-720.png';
import { SECTION_GROUP_LABELS, sectionsFor, type Section, type SectionGroup } from './sections.js';

export interface SidebarProps {
  /** `all` for the All projects tab, `project` for a project tab. */
  readonly scope: 'all' | 'project';
  readonly current: SectionId;
  readonly onSelect: (section: SectionId) => void;
  readonly collapsed: boolean;
  readonly onCollapsedChange: (collapsed: boolean) => void;
  /** The project switcher, already told whether the sidebar is collapsed. */
  readonly switcher?: ReactNode;
  /** How many unsaved edits a section holds. */
  readonly unsaved?: Partial<Readonly<Record<SectionId, number>>>;
  /** Leaves the top clear for the macOS window buttons. */
  readonly windowButtons?: boolean;
  readonly className?: string;
}

export function Sidebar({ scope, current, onSelect, collapsed, onCollapsedChange, switcher, unsaved, windowButtons = false, className }: SidebarProps) {
  const t = useT();
  const appLanguage = useAppLanguage();
  const headingId = useId();
  // While the launch lock is on the Settings screen holds nothing, so it is not offered.
  const sections = sectionsFor(scope).filter((each) => each.id !== 'settings' || appLanguage.enabled);
  const groups = [...new Set(sections.map((each) => each.group))];
  const inGroup = (group: SectionGroup) => sections.filter((each) => each.group === group);
  const toggleLabel = t(collapsed ? 'nav.sidebar.expand' : 'nav.sidebar.collapse');

  function item({ id, icon: Icon, labelKey }: Section) {
    const label = t(labelKey);
    const count = unsaved?.[id] ?? 0;
    const countText = count === 0 ? '' : t(count === 1 ? 'projects.settings.unsavedOne' : 'projects.settings.unsavedMany', { count });
    const name = count === 0 ? label : `${label}, ${countText}`;
    const button = (
      <button
        type="button"
        aria-current={id === current ? 'page' : undefined}
        aria-label={name}
        onClick={() => onSelect(id)}
        className={cn(
          'no-drag relative flex h-8 shrink-0 items-center gap-3 rounded-md text-sm outline-hidden transition-colors',
          'focus-visible:ring-[3px] focus-visible:ring-ring/50',
          collapsed ? 'w-10 justify-center self-center' : 'w-full px-2.5 text-left',
          id === current ? 'bg-muted font-semibold text-foreground' : 'text-muted-foreground hover:bg-muted/60 hover:text-foreground',
        )}
      >
        <Icon className="size-4 shrink-0" aria-hidden="true" />
        {collapsed ? null : <span className="min-w-0 flex-1 truncate">{label}</span>}
        {count === 0 ? null : (
          <span
            aria-hidden="true"
            data-unsaved=""
            className={cn(
              'rounded-full bg-warning text-warning-foreground',
              collapsed ? 'absolute top-1 right-1 size-2' : 'min-w-5 px-1.5 text-center text-[11px] leading-5 font-semibold',
            )}
          >
            {collapsed ? null : count}
          </span>
        )}
      </button>
    );
    // The wrapper stays in both widths: a button remounted by the collapse would drop the focus.
    return (
      <Tooltip key={id}>
        <TooltipTrigger asChild>{button}</TooltipTrigger>
        {collapsed ? <TooltipContent side="right">{name}</TooltipContent> : null}
      </Tooltip>
    );
  }

  function group(name: SectionGroup, index: number) {
    const labelKey = SECTION_GROUP_LABELS[name];
    const id = `${headingId}-${name}`;
    return (
      <div key={name} role={labelKey === null ? undefined : 'group'} aria-labelledby={labelKey === null ? undefined : id} className="flex flex-col gap-0.5">
        {/* Icon-only shows a rule where the heading was; the heading still names the group. */}
        {collapsed && index > 0 ? <div aria-hidden="true" className="mx-auto my-1.5 w-8 border-t" /> : null}
        {labelKey === null ? null : (
          <div id={id} className={cn(collapsed ? 'sr-only' : 'px-2.5 pt-3 pb-1 text-[11px] font-medium tracking-wider text-muted-foreground uppercase')}>
            {t(labelKey)}
          </div>
        )}
        {inGroup(name).map(item)}
      </div>
    );
  }

  return (
    <div
      data-collapsed={collapsed}
      className={cn('relative flex h-full shrink-0 flex-col gap-2 border-r bg-card/60 pb-3', collapsed ? 'w-16 px-1.5 pt-3' : 'w-56 px-2.5 pt-0.5', className)}
    >
      {windowButtons && collapsed ? <div aria-hidden="true" data-window-buttons="" className="app-drag h-6 shrink-0" /> : null}
      {/* Expanded, this row is level with the macOS window buttons, which sit at its left. */}
      <div
        data-window-buttons={windowButtons && !collapsed ? '' : undefined}
        className={cn('app-drag flex shrink-0', collapsed ? 'justify-center' : 'h-8 items-center justify-end')}
      >
        {/* One button in both widths, so focus stays on it across the change. */}
        <Button
          variant="ghost"
          size={collapsed ? 'icon' : 'icon-sm'}
          aria-label={toggleLabel}
          title={toggleLabel}
          onClick={() => onCollapsedChange(!collapsed)}
          className="no-drag shrink-0"
        >
          {collapsed ? <img src={symbol} alt="" aria-hidden="true" className="size-7" /> : <PanelLeftClose aria-hidden="true" />}
        </Button>
      </div>
      <h1 className={cn(collapsed ? 'sr-only' : 'app-drag mb-1 shrink-0')}>
        <span className="sr-only">dev-team-agents</span>
        {collapsed ? null : (
          <>
            <img src={wordmarkLight} alt="" aria-hidden="true" className="h-auto w-full dark:hidden" />
            <img src={wordmarkDark} alt="" aria-hidden="true" className="hidden h-auto w-full mix-blend-screen dark:block" />
          </>
        )}
      </h1>
      {switcher !== undefined ? <div className="shrink-0">{switcher}</div> : null}
      <nav aria-label={t('nav.sidebar.label')} className="flex min-h-0 flex-1 flex-col">
        <div className="flex min-h-0 flex-1 flex-col overflow-y-auto">{groups.filter((each) => each !== 'footer').map(group)}</div>
        <div className="flex shrink-0 flex-col gap-0.5 border-t pt-2">{inGroup('footer').map(item)}</div>
      </nav>
    </div>
  );
}
