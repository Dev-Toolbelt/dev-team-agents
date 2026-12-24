import { useEffect, useRef, useState } from 'react';

import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import { Hint } from '@/components/ui/tooltip';
import { cn } from '@/lib/utils';
import { PinDialog, UnbindDialog } from './ProjectDialogs.js';
import { HealthCheckButton, HealthCheckResult, useProjectHealthCheck } from './ProjectHealthCheck.js';
import { EditableProjectTitle } from './EditableProjectTitle.js';
import { basename } from './ProjectRow.js';
import { ProjectPath } from './ProjectPath.js';
import type { LibraryFocus, OutputRunRef } from './ProjectRunOutputs.js';
import {
  EMPTY_WORKSPACE_STATUS,
  isWorkspaceSection,
  ProjectWorkspace,
  type WorkspaceSection,
  type WorkspaceStatus,
} from './ProjectWorkspace.js';
import { BackNav } from '../BackNav.js';
import { bindModeDescription, bindModeLabel } from '../bindModes.js';
import { EnsureProjectsDirectory } from '../navigation/ProjectsDirectory.js';
import { useScopedId } from '../navigation/tabScope.js';
import { useOnDeactivate } from '../useOnDeactivate.js';
import { WriteButton } from '../WriteButton.js';
import type { EnvironmentReport, ProjectRecord } from '../../shared/api.js';
import { useT } from '../i18n/LanguageProvider.js';

/** One bound project's screen: its header and actions, and its sections behind a tab bar. */
export function ProjectSettings({
  project,
  name,
  environment,
  active,
  onBack,
  onDismiss,
  onChanged,
  onUnbound,
  onOpenIntegrations,
  integrationsNonce = 0,
  storedName,
  onRenamed,
  healthCheckNonce = 0,
  onHealthCheckConsumed,
  onOpenRun,
  libraryRequest,
  onLibraryRequestHandled,
}: {
  project: ProjectRecord;
  name: string;
  /** The app's own name for this project, absent when it shows the folder's name. */
  storedName?: string | undefined;
  /** The name was set or reset; the caller's name map is now stale. */
  onRenamed?: ((projectId: string, name: string | undefined) => void) | undefined;
  environment: EnvironmentReport | null;
  /** Whether the tab holding this screen is the visible one; it stays mounted while hidden. */
  active: boolean;
  onBack: () => void;
  /**
   * The app switched to another tab while nothing here was unsaved or running: close this
   * screen quietly, so the tab reopens on the list. Not `onBack`, which also moves focus —
   * into a tab that is no longer on show.
   */
  onDismiss?: (() => void) | undefined;
  /** A pin was set or released: the list's record for this project is now stale. */
  onChanged: () => void;
  /** The project was unbound and its dialog dismissed: leave this screen and refresh the list. */
  onUnbound: () => void;
  /** The Integrations tab's "connect" hint: switch the app to its top-level Integrations tab. */
  onOpenIntegrations?: (() => void) | undefined;
  /** Bumped when an account write made the account readouts in the Integrations tab stale. */
  integrationsNonce?: number;
  /** Above zero, and new: a notification click asked to run the health check (ADR-0078). */
  healthCheckNonce?: number;
  /** The health check request was taken; the caller drops it so a later visit does not rerun it. */
  onHealthCheckConsumed?: (() => void) | undefined;
  /** A run link in the Library tab: the shell opens that run's detail on the Runs screen. */
  onOpenRun?: ((ref: OutputRunRef) => void) | undefined;
  /** A run detail's "View in the project library": a new `token` opens the Library tab, scrolled to the run's files. */
  libraryRequest?: LibraryFocus | undefined;
  /** The request was taken (the tab opened, or the project has no files): the caller drops it. */
  onLibraryRequestHandled?: (() => void) | undefined;
}) {
  const t = useT();
  const headingId = useScopedId()('settings-heading');
  const [dialog, setDialog] = useState<'pin' | 'unbind' | null>(null);
  const projectId = project.project_id;
  const healthCheck = useProjectHealthCheck(projectId, healthCheckNonce, onHealthCheckConsumed ?? (() => undefined), environment);
  const [confirmLeave, setConfirmLeave] = useState(false);
  const [tab, setTab] = useState<WorkspaceSection>('metrics');
  const [status, setStatus] = useState<WorkspaceStatus>(EMPTY_WORKSPACE_STATUS);
  const { unsaved, unsavedTotal, runningTotal, libraryShown, harnessVersion } = status;
  const headingRef = useRef<HTMLHeadingElement>(null);

  // Focus moves to the screen that just replaced the list, or a keyboard user is left on <body>.
  useEffect(() => {
    headingRef.current?.focus();
  }, []);

  // Same rule as the back button: what would make it ask keeps the screen open instead.
  useOnDeactivate(active, () => {
    if (unsavedTotal === 0 && runningTotal === 0) onDismiss?.();
  });

  function requestBack() {
    if (unsavedTotal > 0 || runningTotal > 0) setConfirmLeave(true);
    else onBack();
  }

  const header = (
    <header className="space-y-3">
      <BackNav to={t('projects.settings.back')} onBack={requestBack} />
      <div className="flex flex-wrap items-baseline justify-between gap-3">
        <div className="min-w-0">
          <EditableProjectTitle
            projectId={projectId}
            folderName={basename(project.path)}
            storedName={storedName}
            onRenamed={onRenamed ?? (() => undefined)}
            headingId={headingId}
            headingRef={headingRef}
            suffix={<span className="font-normal text-muted-foreground">{t('projects.settings.suffix')}</span>}
          />
          <ProjectPath projectId={projectId} path={project.path} />
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {project.mode != null ? (
            <Hint content={bindModeDescription(project.mode) || bindModeLabel(project.mode)}>
              <Badge
                variant="outline"
                aria-label={[t('projects.settings.bindModeAria', { label: bindModeLabel(project.mode) }), bindModeDescription(project.mode)].filter(Boolean).join(': ')}
              >
                {t('projects.settings.bindBadge', { label: bindModeLabel(project.mode) })}
              </Badge>
            </Hint>
          ) : null}
          {harnessVersion !== null ? <Badge variant="outline">{t('projects.settings.harness', { version: harnessVersion })}</Badge> : null}
          <HealthCheckButton running={healthCheck.running} environment={environment} onRun={healthCheck.run} />
          <WriteButton
            command="pin"
            environment={environment}
            variant="outline"
            size="sm"
            tooltip={t('projects.settings.pinTip')}
            onClick={() => setDialog('pin')}
          >
            {t('projects.settings.pin')}
          </WriteButton>
          <WriteButton
            command="unbind"
            environment={environment}
            variant="destructive"
            size="sm"
            tooltip={t('projects.settings.unbindTip')}
            onClick={() => setDialog('unbind')}
          >
            {t('projects.settings.unbind')}
          </WriteButton>
        </div>
      </div>
      <HealthCheckResult running={healthCheck.running} result={healthCheck.result} />
    </header>
  );

  return (
    // For the icon field in Preferences, when this screen is mounted on its own.
    <EnsureProjectsDirectory>
    <section aria-labelledby={headingId} className="space-y-5">
      {header}

      <Tabs
        value={tab}
        onValueChange={(next) => {
          if (isWorkspaceSection(next)) setTab(next);
        }}
      >
        <TabsList aria-label={t('projects.settings.tabsAria')}>
          <TabsTrigger value="metrics">{t('projects.settings.tabMetrics')}</TabsTrigger>
          <TabsTrigger value="preferences">
            {t('projects.settings.tabPreferences')}
            <TabCount count={unsaved.preferences} />
          </TabsTrigger>
          <TabsTrigger value="plugins">
            {t('projects.settings.tabPlugins')}
            <TabCount count={unsaved.plugins} />
          </TabsTrigger>
          <TabsTrigger value="integrations">
            {t('projects.settings.tabIntegrations')}
            <TabCount count={unsaved.integrations} />
          </TabsTrigger>
          <TabsTrigger value="credentials">
            {t('projects.settings.tabCredentials')}
            <TabCount count={unsaved.credentials} />
          </TabsTrigger>
          <TabsTrigger value="docker">Docker</TabsTrigger>
          <TabsTrigger value="git">Git</TabsTrigger>
          {libraryShown ? <TabsTrigger value="library">{t('projects.settings.tabLibrary')}</TabsTrigger> : null}
        </TabsList>

        <ProjectWorkspace
          project={project}
          environment={environment}
          active={active}
          section={tab}
          onSectionChange={setTab}
          onStatusChange={setStatus}
          // Panels stay mounted (`forceMount`) so switching tabs keeps every draft.
          renderPanel={(section, children) => (
            <TabsContent
              value={section}
              forceMount
              className={cn('mt-3 data-[state=inactive]:hidden', (section === 'metrics' || section === 'preferences') && 'space-y-5')}
            >
              {children}
            </TabsContent>
          )}
          saveShortcutBlocked={confirmLeave}
          onOpenIntegrations={onOpenIntegrations}
          integrationsNonce={integrationsNonce}
          onOpenRun={onOpenRun}
          libraryRequest={libraryRequest}
          onLibraryRequestHandled={onLibraryRequestHandled}
        />
      </Tabs>

      <Dialog open={confirmLeave} onOpenChange={setConfirmLeave}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{unsavedTotal > 0 ? t('projects.settings.leaveUnsavedTitle') : t('projects.settings.leaveRunningTitle')}</DialogTitle>
            <DialogDescription>
              {unsavedTotal > 0 ? (
                <>
                  {t(unsavedTotal === 1 ? 'projects.settings.leaveUnsavedOne' : 'projects.settings.leaveUnsavedMany', { count: unsavedTotal, name })}
                </>
              ) : null}
              {unsavedTotal > 0 && runningTotal > 0 ? ' ' : null}
              {runningTotal > 0 ? (
                <>
                  {t(runningTotal === 1 ? 'projects.settings.leaveRunningOne' : 'projects.settings.leaveRunningMany', { count: runningTotal })}
                </>
              ) : null}
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="outline" onClick={() => setConfirmLeave(false)}>
              {unsavedTotal > 0 ? t('projects.settings.keepEditing') : t('projects.settings.stay')}
            </Button>
            <Button
              variant="destructive"
              onClick={() => {
                setConfirmLeave(false);
                onBack();
              }}
            >
              {unsavedTotal > 0 ? t('projects.settings.discardLeave') : t('projects.settings.leave')}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <PinDialog
        open={dialog === 'pin'}
        onOpenChange={(open) => setDialog(open ? 'pin' : null)}
        projectId={projectId}
        name={name}
        currentPin={project.pin}
        onChanged={onChanged}
      />
      <UnbindDialog
        open={dialog === 'unbind'}
        onOpenChange={(open) => setDialog(open ? 'unbind' : null)}
        project={project}
        name={name}
        onUnbound={onUnbound}
      />
    </section>
    </EnsureProjectsDirectory>
  );
}

/** The unsaved-edit count on a tab, announced as text and not only as a number. */
function TabCount({ count }: { count: number }) {
  const t = useT();
  if (count === 0) return null;
  return (
    <span className="rounded-full bg-primary px-1.5 text-xs font-medium text-primary-foreground">
      <span className="sr-only">{t('projects.settings.unsavedSr')}</span>
      {count}
    </span>
  );
}
