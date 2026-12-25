/**
 * The project menu (ADR-0124), placed beside the project name: where the project lives, how it is
 * bound, and its actions. The dialogs and the health check live outside the popover, so closing it
 * loses neither.
 */
import { useEffect, useId, useRef, useState, type ReactNode } from 'react';
import { Ellipsis } from 'lucide-react';

import { Button } from '@/components/ui/button';
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover';
import { Hint } from '@/components/ui/tooltip';
import type { EnvironmentReport, ProjectRecord } from '../../shared/api.js';
import { bindModeDescription, bindModeLabel } from '../bindModes.js';
import { useT } from '../i18n/LanguageProvider.js';
import { EditableProjectTitle } from '../screens/EditableProjectTitle.js';
import { PinDialog, UnbindDialog } from '../screens/ProjectDialogs.js';
import { EnsureProjectHealthChecks, HealthCheckButton, HealthCheckResult, useProjectHealthCheck } from '../screens/ProjectHealthCheck.js';
import { ProjectPath } from '../screens/ProjectPath.js';
import { basename } from '../screens/ProjectRow.js';
import { WriteButton } from '../WriteButton.js';
import { useProjectsDirectory } from './ProjectsDirectory.js';

export interface ProjectMenuProps {
  project: ProjectRecord;
  environment: EnvironmentReport | null;
  /** Controls the menu when given; otherwise it keeps its own open state. */
  open?: boolean | undefined;
  onOpenChange?: ((open: boolean) => void) | undefined;
  /** Above zero, and new: opens the menu on Health check and runs it (ADR-0078). */
  healthCheckNonce?: number | undefined;
  onHealthCheckConsumed?: (() => void) | undefined;
  /** Where focus lands when a menu the app opened (a notification) is closed again. */
  returnFocusTo?: (() => HTMLElement | null) | undefined;
}

export function ProjectMenu(props: ProjectMenuProps) {
  // Keyed: an open dialog of one project must not carry over to another.
  return (
    <EnsureProjectHealthChecks>
      <Menu key={props.project.project_id} {...props} />
    </EnsureProjectHealthChecks>
  );
}

function Menu({ project, environment, open, onOpenChange, healthCheckNonce = 0, onHealthCheckConsumed, returnFocusTo }: ProjectMenuProps) {
  const t = useT();
  const projectId = project.project_id;
  const { nameOf, projectNames, renamed, reload } = useProjectsDirectory();
  const name = nameOf(project.path, projectId);
  const headingId = useId();
  const healthId = useId();
  const headingRef = useRef<HTMLHeadingElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const healthRef = useRef<HTMLDivElement>(null);
  const [innerOpen, setInnerOpen] = useState(false);
  const shown = open ?? innerOpen;
  const [dialog, setDialog] = useState<'pin' | 'unbind' | null>(null);
  const toDialog = useRef(false);
  const toHealth = useRef(false);
  const takenNonce = useRef(0);
  const healthCheck = useProjectHealthCheck(projectId, healthCheckNonce, onHealthCheckConsumed ?? (() => undefined), environment);

  const openedByApp = useRef(false);

  function setOpen(next: boolean) {
    if (next) {
      toDialog.current = false;
      openedByApp.current = false;
    }
    setInnerOpen(next);
    onOpenChange?.(next);
  }

  useEffect(() => {
    if (healthCheckNonce <= 0 || healthCheckNonce === takenNonce.current) return;
    takenNonce.current = healthCheckNonce;
    if (healthRef.current !== null) healthRef.current.focus();
    else toHealth.current = true;
    setOpen(true);
    openedByApp.current = true;
  }, [healthCheckNonce]);

  function openDialog(next: 'pin' | 'unbind') {
    setOpen(false);
    toDialog.current = true;
    setDialog(next);
  }

  function returnFocus(event: Event) {
    event.preventDefault();
    triggerRef.current?.focus();
  }

  const label = t('nav.menu.trigger', { name });

  return (
    <>
      <Popover open={shown} onOpenChange={setOpen}>
        <Hint content={label}>
          <PopoverTrigger asChild>
            <Button ref={triggerRef} type="button" variant="ghost" size="icon-sm" aria-label={label}>
              <Ellipsis aria-hidden="true" />
            </Button>
          </PopoverTrigger>
        </Hint>
        <PopoverContent
          align="start"
          aria-label={label}
          className="max-h-(--radix-popover-content-available-height) w-80 space-y-4 overflow-y-auto p-4"
          onOpenAutoFocus={(event) => {
            // Not the first control: that is the path, whose tooltip would open with the menu.
            event.preventDefault();
            const target = toHealth.current ? healthRef.current : (event.currentTarget as HTMLElement);
            toHealth.current = false;
            target?.focus();
          }}
          onCloseAutoFocus={(event) => {
            // The dialog that replaces the menu owns the focus.
            if (toDialog.current) {
              event.preventDefault();
              return;
            }
            const target = openedByApp.current ? (returnFocusTo?.() ?? null) : null;
            openedByApp.current = false;
            if (target === null) return;
            event.preventDefault();
            target.focus();
          }}
          onEscapeKeyDown={(event) => {
            // Escape in the rename form cancels the rename, not the menu.
            if (event.target instanceof Element && event.target.closest('form') !== null) event.preventDefault();
          }}
        >
          <Field label={t('nav.menu.rename')}>
            <EditableProjectTitle
              projectId={projectId}
              folderName={basename(project.path)}
              storedName={projectNames[projectId]}
              onRenamed={renamed}
              headingId={headingId}
              headingRef={headingRef}
            />
          </Field>
          <Field label={t('nav.menu.path')}>
            <ProjectPath projectId={projectId} path={project.path} />
          </Field>
          <Field label={t('nav.menu.bindMode')}>
            <p className="text-sm">{project.mode !== null ? bindModeLabel(project.mode) : '—'}</p>
            {project.mode !== null && bindModeDescription(project.mode) !== '' ? (
              <p className="text-xs text-muted-foreground">{bindModeDescription(project.mode)}</p>
            ) : null}
          </Field>
          <Field label={t('nav.menu.harness')}>
            <p className="text-sm">{project.resolves_to ?? '—'}</p>
          </Field>
          <div
            ref={healthRef}
            role="group"
            aria-labelledby={healthId}
            tabIndex={-1}
            className="space-y-2 rounded-sm border-t pt-3 outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50"
          >
            <p id={healthId} className="text-xs font-medium text-muted-foreground">
              {t('nav.menu.healthCheck')}
            </p>
            <HealthCheckButton running={healthCheck.running} environment={environment} onRun={healthCheck.run} />
            <HealthCheckResult running={healthCheck.running} result={healthCheck.result} />
          </div>
          <div className="flex flex-wrap gap-2 border-t pt-3">
            <WriteButton
              command="pin"
              environment={environment}
              variant="outline"
              size="sm"
              tooltip={t('projects.settings.pinTip')}
              onClick={() => openDialog('pin')}
            >
              {t('nav.menu.pin')}
            </WriteButton>
            <WriteButton
              command="unbind"
              environment={environment}
              variant="destructive"
              size="sm"
              tooltip={t('projects.settings.unbindTip')}
              onClick={() => openDialog('unbind')}
            >
              {t('nav.menu.unbind')}
            </WriteButton>
          </div>
        </PopoverContent>
      </Popover>

      <PinDialog
        open={dialog === 'pin'}
        onOpenChange={(next) => setDialog(next ? 'pin' : null)}
        projectId={projectId}
        name={name}
        currentPin={project.pin}
        onChanged={reload}
        onCloseAutoFocus={returnFocus}
      />
      <UnbindDialog
        open={dialog === 'unbind'}
        onOpenChange={(next) => setDialog(next ? 'unbind' : null)}
        project={project}
        name={name}
        onUnbound={reload}
        onCloseAutoFocus={returnFocus}
      />
    </>
  );
}

function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="min-w-0 space-y-1">
      <p className="text-xs font-medium text-muted-foreground">{label}</p>
      {children}
    </div>
  );
}
