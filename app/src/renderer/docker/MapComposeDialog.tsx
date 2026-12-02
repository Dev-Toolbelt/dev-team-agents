import { Loader2 } from 'lucide-react';
import { useEffect, useState } from 'react';

import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert';
import { Button } from '@/components/ui/button';
import { Checkbox } from '@/components/ui/checkbox';
import { Dialog, DialogBody, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import type { DockerMapBody, DockerProject, OperationResult } from '../../shared/api.js';
import { Problem } from '../Problem.js';
import { useAction } from '../useOperation.js';
import { composePathProblem, filesChecked, MAP_STACK_RUNNING } from './format.js';

function Body({ projectId, compose, onSaved, onClose, onBusy }: { projectId: string; compose: DockerProject; onSaved: (result: OperationResult<DockerMapBody>) => void; onClose: () => void; onBusy: (busy: boolean) => void }) {
  const [chosen, setChosen] = useState<readonly string[]>(filesChecked(compose));
  const [typed, setTyped] = useState('');
  const [typedProblem, setTypedProblem] = useState<string | null>(null);
  const save = useAction((request: Parameters<typeof window.devteam.dockerMap>[1]) => window.devteam.dockerMap(projectId, request));
  const [failed, setFailed] = useState<Extract<OperationResult<never>, { ok: false }> | null>(null);
  const pending = save.state.phase === 'pending';
  // Escape, the backdrop and the X must not close the dialog over a running save, or its result is lost.
  useEffect(() => {
    onBusy(pending);
    return () => onBusy(false);
  }, [pending, onBusy]);
  // Candidates first (the root's own files lead them), then anything in use, mapped or typed that the scan did not list.
  const rows = [...new Set([...compose.candidates, ...(compose.root_file !== null ? [compose.root_file] : []), ...compose.mapped_files, ...chosen])];
  const hasMapping = compose.files_source === 'mapped' || compose.files_source === 'invalid';

  function addTyped() {
    const problem = composePathProblem(typed);
    setTypedProblem(problem);
    if (problem !== null) return;
    const path = typed.trim();
    setChosen((current) => (current.includes(path) ? current : [...current, path]));
    setTyped('');
  }

  async function run(request: Parameters<typeof window.devteam.dockerMap>[1]) {
    const result = await save.run(request);
    if (result.ok) onSaved(result);
    else setFailed(result);
  }

  return (
    <>
      <DialogBody className="space-y-4">
        {compose.files_source === 'invalid' && compose.mapping_error !== null ? (
          <Alert className="border-warning text-foreground">
            <AlertTitle>The current mapping does not work</AlertTitle>
            <AlertDescription>{compose.mapping_error}</AlertDescription>
          </Alert>
        ) : null}
        <fieldset className="space-y-2">
          <legend className="text-sm font-semibold">Compose files</legend>
          {rows.length === 0 ? <p className="text-sm text-muted-foreground">No compose file was found in infra/, docker/, .docker/, deploy/ or ops/. Type a path below.</p> : null}
          <ul className="space-y-2">
            {rows.map((file) => (
              <li key={file} className="flex items-center gap-2">
                <Checkbox
                  id={`map-${file}`}
                  checked={chosen.includes(file)}
                  onCheckedChange={(on) => setChosen((current) => (on === true ? [...current, file] : current.filter((entry) => entry !== file)))}
                />
                <label htmlFor={`map-${file}`} className="break-all font-mono text-sm">
                  {file}
                </label>
              </li>
            ))}
          </ul>
        </fieldset>
        <div className="space-y-1">
          <label htmlFor="map-typed" className="text-sm font-medium">
            Another file, relative to the project folder
          </label>
          <div className="flex gap-2">
            <Input
              id="map-typed"
              value={typed}
              placeholder="infra/compose.dev.yml"
              aria-invalid={typedProblem !== null}
              aria-describedby={typedProblem !== null ? 'map-typed-problem' : undefined}
              onChange={(event) => setTyped(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === 'Enter') {
                  event.preventDefault();
                  addTyped();
                }
              }}
            />
            <Button variant="outline" onClick={addTyped}>
              Add
            </Button>
          </div>
          {typedProblem !== null ? (
            <p id="map-typed-problem" className="text-xs text-destructive">
              {typedProblem}
            </p>
          ) : null}
        </div>
        <p className="text-xs text-muted-foreground">
          This changes <code className="rounded bg-muted px-1 font-mono">.dev-team-agents/project.json</code>. Commit it so your team and every worktree use the same files. devteam does not commit it for you.
        </p>
        {failed !== null && failed.reason === 'stack_running' ? (
          <Alert className="border-warning text-foreground" role="alert">
            <AlertTitle>The stack is running</AlertTitle>
            <AlertDescription>{MAP_STACK_RUNNING}, then try again.</AlertDescription>
          </Alert>
        ) : failed !== null ? (
          <Problem problem={failed} />
        ) : null}
      </DialogBody>
      <DialogFooter className="sm:justify-between">
        <div>
          {hasMapping ? (
            <Button variant="outline" disabled={pending} onClick={() => void run({ clear: true })}>
              {compose.root_file !== null ? 'Use the project root file' : 'Clear mapping'}
            </Button>
          ) : null}
        </div>
        <div className="flex gap-2">
          <Button variant="outline" onClick={onClose} disabled={pending}>
            Cancel
          </Button>
          <Button disabled={pending || chosen.length === 0} onClick={() => void run({ files: chosen })}>
            {pending ? <Loader2 className="animate-spin" aria-hidden="true" /> : null}
            {pending ? 'Saving…' : 'Save mapping'}
          </Button>
        </div>
      </DialogFooter>
    </>
  );
}

/** Maps compose files outside the project root (ADR-0085). Saved through `docker map --apply`, which only edits `project.json`. */
export function MapComposeDialog({ open, projectId, compose, onSaved, onClose }: { open: boolean; projectId: string; compose: DockerProject | null; onSaved: (result: OperationResult<DockerMapBody>) => void; onClose: () => void }) {
  const [busy, setBusy] = useState(false);
  return (
    <Dialog open={open} onOpenChange={(next) => (next || busy ? undefined : onClose())}>
      <DialogContent className="sm:max-w-xl">
        <DialogHeader>
          <DialogTitle>Map compose files</DialogTitle>
          <DialogDescription>Tell devteam which compose files start this project when they are not in the project folder.</DialogDescription>
        </DialogHeader>
        {compose !== null ? <Body projectId={projectId} compose={compose} onSaved={onSaved} onClose={onClose} onBusy={setBusy} /> : null}
      </DialogContent>
    </Dialog>
  );
}
