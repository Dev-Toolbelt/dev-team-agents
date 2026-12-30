import { FileText } from 'lucide-react';

import { useScopedId } from '../navigation/tabScope.js';
import { useToolsCopy } from './copy.js';

/**
 * The files a tool run left in the project, as main reported them. They are not committed, and the
 * title says so. The paths are project-relative text from the CLI, drawn as text.
 */
export function WrittenFiles({ files }: { files: readonly string[] | undefined }) {
  const headingId = useScopedId()('tool-written-heading');
  const COPY = useToolsCopy();
  if (files === undefined || files.length === 0) return null;
  return (
    <section aria-labelledby={headingId} className="space-y-2 rounded-md border p-3">
      <h3 id={headingId} className="text-sm font-medium">
        {COPY.run.written.title}
      </h3>
      <p className="text-sm text-muted-foreground">{COPY.run.written.body}</p>
      <ul aria-label={COPY.run.written.label} className="max-h-48 space-y-1 overflow-auto font-mono text-xs">
        {files.map((file) => (
          <li key={file} className="flex items-center gap-2">
            <FileText className="size-3.5 shrink-0 text-muted-foreground" aria-hidden="true" />
            <span className="min-w-0 break-all">{file}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}
