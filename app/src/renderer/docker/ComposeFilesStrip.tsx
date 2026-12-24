import { Hint } from '@/components/ui/tooltip';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import type { DockerProject } from '../../shared/api.js';
import { useT } from '../i18n/LanguageProvider.js';
import { useScopedId } from '../navigation/tabScope.js';
import { composeSourceLabel } from './format.js';

/**
 * The compose files this checkout's Up and stack view use, and where they come from (S96): the project root, or a mapping in
 * `project.json`. Change opens the mapping dialog, and is off while one of this checkout's own stacks runs (S98), with the reason
 * written beside it. Drawn only for a source that names files; an invalid or missing mapping keeps its own card.
 */
export function ComposeFilesStrip({
  compose,
  source,
  disabledReason,
  onChange,
}: {
  compose: DockerProject;
  source: 'root' | 'mapped';
  /** Why Change is off, or `null`. */
  disabledReason: string | null;
  onChange: () => void;
}) {
  const t = useT();
  const scoped = useScopedId();
  const files = compose.files_in_use.length > 0 ? compose.files_in_use : compose.mapped_files;
  return (
    <section aria-labelledby={scoped('docker-compose-files-heading')} className="space-y-1" data-docker-compose-files="">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2 rounded-lg border px-3 py-2">
        <h3 id={scoped('docker-compose-files-heading')} className="text-sm font-semibold">{t('git.docker.compose.heading')}</h3>
        {files.length > 0 ? (
          <ul className="flex min-w-0 flex-wrap gap-x-3 gap-y-1">
            {files.map((file) => (
              <li key={file} className="break-all font-mono text-xs">
                {file}
              </li>
            ))}
          </ul>
        ) : null}
        <Badge variant="outline">{composeSourceLabel(source, t)}</Badge>
        <Hint content={disabledReason ?? t('git.docker.compose.choose')}>
          <span className="ml-auto inline-flex">
            <Button
              variant="outline"
              size="sm"
              disabled={disabledReason !== null}
              aria-label={disabledReason !== null ? t('git.docker.compose.changeDisabled', { reason: disabledReason }) : t('git.docker.compose.change')}
              onClick={onChange}
            >
              {t('git.docker.compose.changeButton')}
            </Button>
          </span>
        </Hint>
      </div>
      {disabledReason !== null ? <p className="text-xs text-muted-foreground">{disabledReason}.</p> : null}
    </section>
  );
}
