import { Loader2 } from 'lucide-react';
import { useEffect, useState } from 'react';

import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert';
import { Button } from '@/components/ui/button';
import { Checkbox } from '@/components/ui/checkbox';
import { Dialog, DialogBody, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import type { DockerMapBody, DockerProject, OperationResult } from '../../shared/api.js';
import { Slot } from '../git/Slot.js';
import { useT } from '../i18n/LanguageProvider.js';
import { useScopedId } from '../navigation/tabScope.js';
import { Problem } from '../Problem.js';
import { useAction } from '../useOperation.js';
import { composePathProblem, filesChecked } from './format.js';

function Body({ projectId, compose, onSaved, onClose, onBusy }: { projectId: string; compose: DockerProject; onSaved: (result: OperationResult<DockerMapBody>) => void; onClose: () => void; onBusy: (busy: boolean) => void }) {
  const t = useT();
  const scoped = useScopedId();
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
    const problem = composePathProblem(typed, t);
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
            <AlertTitle>{t('git.docker.map.badMapping')}</AlertTitle>
            <AlertDescription>{compose.mapping_error}</AlertDescription>
          </Alert>
        ) : null}
        <fieldset className="space-y-2">
          <legend className="text-sm font-semibold">{t('git.docker.map.heading')}</legend>
          {rows.length === 0 ? <p className="text-sm text-muted-foreground">{t('git.docker.map.noneFound')}</p> : null}
          <ul className="space-y-2">
            {rows.map((file) => (
              <li key={file} className="flex items-center gap-2">
                <Checkbox
                  id={scoped(`map-${file}`)}
                  checked={chosen.includes(file)}
                  onCheckedChange={(on) => setChosen((current) => (on === true ? [...current, file] : current.filter((entry) => entry !== file)))}
                />
                <label htmlFor={scoped(`map-${file}`)} className="break-all font-mono text-sm">
                  {file}
                </label>
              </li>
            ))}
          </ul>
        </fieldset>
        <div className="space-y-1">
          <label htmlFor={scoped('map-typed')} className="text-sm font-medium">
            {t('git.docker.map.another')}
          </label>
          <div className="flex gap-2">
            <Input
              id={scoped('map-typed')}
              value={typed}
              placeholder="infra/compose.dev.yml"
              aria-invalid={typedProblem !== null}
              aria-describedby={typedProblem !== null ? scoped('map-typed-problem') : undefined}
              onChange={(event) => setTyped(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === 'Enter') {
                  event.preventDefault();
                  addTyped();
                }
              }}
            />
            <Button variant="outline" onClick={addTyped}>
              {t('git.docker.map.add')}
            </Button>
          </div>
          {typedProblem !== null ? (
            <p id={scoped('map-typed-problem')} className="text-xs text-destructive">
              {typedProblem}
            </p>
          ) : null}
        </div>
        <p className="text-xs text-muted-foreground">
          <Slot text={t('git.docker.map.changes')} slots={{ file: <code className="rounded bg-muted px-1 font-mono">.dev-team-agents/project.json</code> }} />
        </p>
        {failed !== null && failed.reason === 'stack_running' ? (
          <Alert className="border-warning text-foreground" role="alert">
            <AlertTitle>{t('git.docker.map.running')}</AlertTitle>
            <AlertDescription>{t('git.docker.map.thenRetry', { reason: t('git.docker.mapStackRunning') })}</AlertDescription>
          </Alert>
        ) : failed !== null ? (
          <Problem problem={failed} />
        ) : null}
      </DialogBody>
      <DialogFooter className="sm:justify-between">
        <div>
          {hasMapping ? (
            <Button variant="outline" disabled={pending} onClick={() => void run({ clear: true })}>
              {compose.root_file !== null ? t('git.docker.map.useRoot') : t('git.docker.map.clear')}
            </Button>
          ) : null}
        </div>
        <div className="flex gap-2">
          <Button variant="outline" onClick={onClose} disabled={pending}>
            {t('git.cancel')}
          </Button>
          <Button disabled={pending || chosen.length === 0} onClick={() => void run({ files: chosen })}>
            {pending ? <Loader2 className="animate-spin" aria-hidden="true" /> : null}
            {pending ? t('git.docker.map.saving') : t('git.docker.map.save')}
          </Button>
        </div>
      </DialogFooter>
    </>
  );
}

/** Maps compose files outside the project root (ADR-0085). Saved through `docker map --apply`, which only edits `project.json`. */
export function MapComposeDialog({ open, projectId, compose, onSaved, onClose }: { open: boolean; projectId: string; compose: DockerProject | null; onSaved: (result: OperationResult<DockerMapBody>) => void; onClose: () => void }) {
  const t = useT();
  const [busy, setBusy] = useState(false);
  return (
    <Dialog open={open} onOpenChange={(next) => (next || busy ? undefined : onClose())}>
      <DialogContent className="sm:max-w-xl">
        <DialogHeader>
          <DialogTitle>{t('git.docker.map.title')}</DialogTitle>
          <DialogDescription>{t('git.docker.map.description')}</DialogDescription>
        </DialogHeader>
        {compose !== null ? <Body projectId={projectId} compose={compose} onSaved={onSaved} onClose={onClose} onBusy={setBusy} /> : null}
      </DialogContent>
    </Dialog>
  );
}
