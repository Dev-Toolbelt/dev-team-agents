/**
 * Changes a project's icon (ADR-0124): a click opens the native picker in the main process, a
 * dropped file is sent as its bytes, and removing the image goes back to the initials. The main
 * process checks the file; its message is shown as received.
 */
import { useRef, useState, type DragEvent } from 'react';
import { Upload } from 'lucide-react';

import { Button } from '@/components/ui/button';
import { cn } from '@/lib/utils';
import { PROJECT_ICON_MAX_BYTES, type ProjectIconAnswer, type ProjectIconChoice } from '../../shared/projectIcons.js';
import { useT } from '../i18n/LanguageProvider.js';
import { unreachable } from '../useOperation.js';
import { ProjectIcon } from './ProjectIcon.js';
import { useProjectsDirectory } from './ProjectsDirectory.js';
import { useScopedId } from './tabScope.js';

interface ProjectIconFieldProps {
  projectId: string;
  name: string;
}

export function ProjectIconField(props: ProjectIconFieldProps) {
  // Keyed: a message about one project's icon must not carry over to another.
  return <IconField key={props.projectId} {...props} />;
}

type Status =
  | { readonly kind: 'idle' | 'busy' | 'updated' | 'removed' }
  | { readonly kind: 'failed'; readonly message: string };

function carriesFiles(event: DragEvent): boolean {
  return Array.from(event.dataTransfer.types).includes('Files');
}

function IconField({ projectId, name }: ProjectIconFieldProps) {
  const t = useT();
  const scoped = useScopedId();
  const { iconOf, updateIcon } = useProjectsDirectory();
  const icon = iconOf(projectId);
  const [status, setStatus] = useState<Status>({ kind: 'idle' });
  const [over, setOver] = useState(false);
  // A second click or drop while one change is in flight is ignored, without disabling the
  // button: a disabled button would drop the keyboard focus.
  const busy = useRef(false);
  const uploadButton = useRef<HTMLButtonElement>(null);
  const titleId = scoped('project-icon-title');
  const helpId = scoped('project-icon-help');

  async function change(run: () => Promise<ProjectIconAnswer | ProjectIconChoice>, done: 'updated' | 'removed') {
    if (busy.current) return;
    busy.current = true;
    setStatus({ kind: 'busy' });
    try {
      const answer = await run();
      if (answer.ok) {
        updateIcon(projectId, answer.icon);
        setStatus({ kind: done });
        // The Remove button goes away with the image.
        if (done === 'removed') uploadButton.current?.focus();
      } else if (answer.reason === 'cancelled') setStatus({ kind: 'idle' });
      else setStatus({ kind: 'failed', message: answer.message });
    } catch (error) {
      setStatus({ kind: 'failed', message: unreachable(error).message });
    } finally {
      busy.current = false;
    }
  }

  function drop(event: DragEvent) {
    event.preventDefault();
    setOver(false);
    const file = event.dataTransfer.files[0];
    if (file === undefined) return;
    void change(async () => {
      // Refused before it is read: the main process checks again, but only after the bytes crossed to it.
      if (file.size > PROJECT_ICON_MAX_BYTES) return { ok: false, reason: 'too-large', message: t('dialog.icon.tooLarge') };
      return window.devteam.setProjectIcon(projectId, new Uint8Array(await file.arrayBuffer()));
    }, 'updated');
  }

  return (
    <div role="group" aria-labelledby={titleId} className="space-y-2">
      <p id={titleId} className="text-sm font-medium">
        {t('nav.icon.title')}
      </p>
      <div className="flex flex-wrap items-center gap-3">
        <button
          type="button"
          ref={uploadButton}
          aria-label={t('nav.icon.upload', { name })}
          aria-describedby={helpId}
          aria-busy={status.kind === 'busy'}
          onClick={() => void change(() => window.devteam.chooseProjectIcon(projectId), 'updated')}
          onDragOver={(event) => {
            if (!carriesFiles(event)) return;
            event.preventDefault();
            setOver(true);
          }}
          onDragLeave={() => setOver(false)}
          onDrop={drop}
          className={cn(
            'group relative rounded-lg outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50',
            over && 'ring-2 ring-primary ring-offset-2 ring-offset-background',
          )}
        >
          <ProjectIcon icon={icon} name={name} className="pointer-events-none size-16 rounded-lg text-xl" />
          <span
            aria-hidden="true"
            className="pointer-events-none absolute inset-0 flex items-center justify-center rounded-lg bg-black/55 text-white opacity-0 transition-opacity group-hover:opacity-100 group-focus-visible:opacity-100"
          >
            <Upload className="size-5" />
          </span>
        </button>
        {icon.image !== null ? (
          <Button type="button" variant="outline" size="sm" onClick={() => void change(() => window.devteam.removeProjectIcon(projectId), 'removed')}>
            {t('nav.icon.remove')}
          </Button>
        ) : null}
      </div>
      <div id={helpId} className="space-y-1 text-xs text-muted-foreground">
        <p>{t('nav.icon.help')}</p>
        <p>{t('nav.icon.fallback')}</p>
      </div>
      <p role="status" className="text-xs text-muted-foreground">
        {status.kind === 'busy' ? t('nav.icon.uploading') : null}
        {status.kind === 'updated' ? t('nav.icon.updated') : null}
        {status.kind === 'removed' ? t('nav.icon.removed') : null}
      </p>
      {status.kind === 'failed' ? (
        <p role="alert" className="text-sm text-destructive">
          {t('nav.icon.failed', { message: status.message })}
        </p>
      ) : null}
    </div>
  );
}
