/**
 * The sidebar's switcher (ADR-0124): which project the tab on show is about, and the list to
 * change it.
 */
import type { ReactNode } from 'react';
import { ChevronsUpDown, Folders } from 'lucide-react';

import { Button } from '@/components/ui/button';
import { cn } from '@/lib/utils';
import { useT } from '../i18n/LanguageProvider.js';
import { ProjectIcon } from './ProjectIcon.js';
import { ProjectPicker, useProjectEntries } from './ProjectPicker.js';
import { useProjectsDirectory, useUnnamedProject } from './ProjectsDirectory.js';

export interface ProjectSwitcherProps {
  /** The project of the tab on show; `null` is All projects. */
  readonly projectId: string | null;
  readonly collapsed: boolean;
  readonly onPick: (projectId: string) => void;
  readonly onPickAll: () => void;
  readonly onNewProject?: () => void;
  readonly onBindProject?: () => void;
  /** Sits beside the name, or under the icon when collapsed. */
  readonly menu?: ReactNode;
}

export function ProjectSwitcher({ projectId, collapsed, onPick, onPickAll, onNewProject, onBindProject, menu }: ProjectSwitcherProps) {
  const t = useT();
  const entries = useProjectEntries();
  const { projectNames, iconOf } = useProjectsDirectory();
  const unnamed = useUnnamedProject();
  const entry = entries.find((each) => each.id === projectId);
  const name = projectId === null ? t('nav.allProjects') : (entry?.name ?? projectNames[projectId] ?? unnamed);
  const label = t('nav.switcher.current', { name });

  return (
    <div className={cn('flex items-center gap-1', collapsed && 'flex-col')}>
      <ProjectPicker
        currentProjectId={projectId}
        onPick={onPick}
        onPickAll={onPickAll}
        {...(onNewProject !== undefined ? { onNewProject } : {})}
        {...(onBindProject !== undefined ? { onBindProject } : {})}
        {...(collapsed ? { hint: name, hintSide: 'right' as const, side: 'right' as const } : {})}
        trigger={
          <Button
            variant={collapsed ? 'ghost' : 'outline'}
            size={collapsed ? 'icon' : 'default'}
            aria-label={label}
            className={cn('no-drag', !collapsed && 'h-10 min-w-0 flex-1 justify-start gap-2.5 px-2')}
          >
            {projectId === null ? (
              <Folders className="size-4.5 shrink-0" aria-hidden="true" />
            ) : (
              <ProjectIcon icon={entry?.icon ?? iconOf(projectId)} name={name} className={collapsed ? 'size-7 text-[11px]' : 'size-5.5 text-[9px]'} />
            )}
            {collapsed ? null : (
              <>
                <span className="min-w-0 flex-1 truncate text-left font-semibold">{name}</span>
                <ChevronsUpDown className="shrink-0 text-muted-foreground" aria-hidden="true" />
              </>
            )}
          </Button>
        }
      />
      {/* The menu's column is kept without a menu, so the switcher is one width on every tab. */}
      <div className={collapsed ? 'contents' : 'size-8 shrink-0'}>{menu}</div>
    </div>
  );
}
