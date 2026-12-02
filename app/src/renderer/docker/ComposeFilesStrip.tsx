import { Hint } from '@/components/ui/tooltip';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import type { DockerProject } from '../../shared/api.js';
import { COMPOSE_SOURCE_LABELS } from './format.js';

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
  const files = compose.files_in_use.length > 0 ? compose.files_in_use : compose.mapped_files;
  return (
    <section aria-labelledby="docker-compose-files-heading" className="space-y-1" data-docker-compose-files="">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2 rounded-lg border px-3 py-2">
        <h3 id="docker-compose-files-heading" className="text-sm font-semibold">Compose files</h3>
        {files.length > 0 ? (
          <ul className="flex min-w-0 flex-wrap gap-x-3 gap-y-1">
            {files.map((file) => (
              <li key={file} className="break-all font-mono text-xs">
                {file}
              </li>
            ))}
          </ul>
        ) : null}
        <Badge variant="outline">{COMPOSE_SOURCE_LABELS[source]}</Badge>
        <Hint content={disabledReason ?? 'Choose which compose files this project uses'}>
          <span className="ml-auto inline-flex">
            <Button
              variant="outline"
              size="sm"
              disabled={disabledReason !== null}
              aria-label={disabledReason !== null ? `Change compose files — disabled: ${disabledReason}` : 'Change compose files'}
              onClick={onChange}
            >
              Change
            </Button>
          </span>
        </Hint>
      </div>
      {disabledReason !== null ? <p className="text-xs text-muted-foreground">{disabledReason}.</p> : null}
    </section>
  );
}
