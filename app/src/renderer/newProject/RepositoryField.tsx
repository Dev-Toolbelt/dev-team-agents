import { useEffect, useState } from 'react';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { NATIVE_SELECT_CLASS } from '../nativeSelect.js';
import { useCopy, type Copy } from './copy.js';
import { useScopedId } from '../navigation/tabScope.js';
import { repositoryNameProblem, repositoryProblem, splitRepository } from './intakeModel.js';

/** One place a repository can live: the signed-in account, or an organization it belongs to. */
export interface RepositoryOwner {
  readonly login: string;
  readonly personal: boolean;
}

export type OwnersState =
  | { readonly phase: 'loading' }
  | { readonly phase: 'ready'; readonly owners: readonly RepositoryOwner[] }
  /** GitHub is not connected, or the list could not be read: the field takes `owner/name` as text. */
  | { readonly phase: 'unavailable' };

/** The accounts the connected GitHub token can create a repository under, asked once when the screen opens. */
export function useRepositoryOwners(): OwnersState {
  const [state, setState] = useState<OwnersState>({ phase: 'loading' });
  useEffect(() => {
    let live = true;
    void window.devteam
      .integrationResources('github', 'owners', null)
      .then((result) => {
        if (!live) return;
        const owners = result.ok ? result.data.items.map((item) => ({ login: item.value, personal: item.kind === 'user' })) : [];
        setState(owners.length > 0 ? { phase: 'ready', owners } : { phase: 'unavailable' });
      })
      .catch(() => {
        if (live) setState({ phase: 'unavailable' });
      });
    return () => {
      live = false;
    };
  }, []);
  return state;
}

/** The picker's two groups, in this order: the person's own account, then the organizations. */
const groupsOf = (COPY: Copy) =>
  [
    { label: COPY.intake.repository.personalGroup, personal: true },
    { label: COPY.intake.repository.organizationsGroup, personal: false },
  ] as const;

/** Alphabetical whatever the case, so `astrotechsh` sits beside `AstrotechLabs`. */
const byLogin = (a: RepositoryOwner, b: RepositoryOwner): number => a.login.localeCompare(b.login, undefined, { sensitivity: 'base' });

/** One group's accounts, in the order the picker lists them. */
const membersOf = (owners: readonly RepositoryOwner[], personal: boolean): RepositoryOwner[] => owners.filter((entry) => entry.personal === personal).sort(byLogin);

/**
 * The GitHub repository, as `owner/name`. The owner is picked from the accounts the connected
 * token can use and only the name is typed, new or existing; the line under the field says which
 * of the two it is once the check has run (`note`). The picker is on screen from the start,
 * disabled while the accounts load, so the name field never moves under the cursor. Only when the
 * accounts cannot be listed at all does the field take the whole `owner/name` as text.
 */
export function RepositoryField({
  owners,
  value,
  onChange,
  note,
  disabled = false,
}: {
  owners: OwnersState;
  /** `owner/name`, or `''` while there is no usable name. */
  value: string;
  onChange: (repository: string) => void;
  /** What the repository check found (will be created, exists and will be reused), or `null`. */
  note: string | null;
  disabled?: boolean;
}) {
  const COPY = useCopy();
  const scopedId = useScopedId();
  const GROUPS = groupsOf(COPY);
  const [owner, setOwner] = useState('');
  const [name, setName] = useState('');
  // What the fallback field holds: `value` is `''` for anything that is not a usable repository,
  // so the text being typed has to live here.
  const [typed, setTyped] = useState(value);

  // When the accounts arrive, the first one on the list is chosen: the personal account, where a
  // new repository usually goes, whatever order they came in. A name typed while they loaded is kept.
  useEffect(() => {
    if (owners.phase !== 'ready') return;
    const first = GROUPS.flatMap((group) => membersOf(owners.owners, group.personal))[0];
    if (first === undefined || owners.owners.some((entry) => entry.login === owner)) return;
    setOwner(first.login);
    onChange(repositoryNameProblem(name) === null ? `${first.login}/${name.trim()}` : '');
    // Only the arrival of the list triggers this; the fields below keep the value in step after it.
  }, [owners]);

  // The accounts could not be listed after all: what was typed as a name is carried into the one field.
  useEffect(() => {
    if (owners.phase === 'unavailable' && typed === '' && name !== '') setTyped(name);
  }, [owners]);

  if (owners.phase === 'unavailable') {
    const problem = repositoryProblem(typed);
    return (
      <div className="grid min-w-64 flex-1 gap-1">
        <Label htmlFor={scopedId('workflow-repository')}>{COPY.intake.repository.label}</Label>
        <Input
          id={scopedId('workflow-repository')}
          value={typed}
          placeholder={COPY.intake.repository.placeholder}
          autoComplete="off"
          spellCheck={false}
          disabled={disabled}
          aria-invalid={problem === 'invalid'}
          aria-describedby={scopedId('workflow-repository-help')}
          onChange={(event) => {
            setTyped(event.target.value);
            onChange(repositoryProblem(event.target.value) === null ? event.target.value.trim() : '');
          }}
        />
        <p id={scopedId('workflow-repository-help')} className={problem === 'invalid' ? 'text-xs text-destructive' : 'text-xs text-muted-foreground'}>
          {problem === 'invalid' ? COPY.intake.repository.invalid : (note ?? COPY.intake.repository.ownersFailed)}
        </p>
      </div>
    );
  }

  const loading = owners.phase === 'loading';
  const listed = owners.phase === 'ready' ? owners.owners : [];
  const nameProblem = repositoryNameProblem(name);
  const compose = (nextOwner: string, nextName: string) =>
    onChange(nextOwner !== '' && repositoryNameProblem(nextName) === null ? `${nextOwner}/${nextName.trim()}` : '');

  function changeName(text: string) {
    // `owner/name` pasted whole: when the owner is one of the accounts, it is picked and the rest is the name.
    const pasted = splitRepository(text);
    if (pasted.owner !== '' && listed.some((entry) => entry.login === pasted.owner)) {
      setOwner(pasted.owner);
      setName(pasted.name);
      compose(pasted.owner, pasted.name);
      return;
    }
    setName(text);
    compose(owner, text);
  }

  return (
    <fieldset className="grid min-w-64 flex-1 gap-1">
      <legend className="mb-1 text-sm font-medium">{COPY.intake.repository.label}</legend>
      <div className="flex flex-wrap items-center gap-2">
        <select
          aria-label={COPY.intake.repository.owner}
          aria-describedby={scopedId('workflow-repository-help')}
          value={owner}
          disabled={disabled || loading}
          onChange={(event) => {
            setOwner(event.target.value);
            compose(event.target.value, name);
          }}
          className={NATIVE_SELECT_CLASS}
        >
          {loading ? <option value="">{COPY.intake.repository.loadingOwners}</option> : null}
          {GROUPS.map((group) => {
            const members = membersOf(listed, group.personal);
            return members.length === 0 ? null : (
              <optgroup key={group.label} label={group.label}>
                {members.map((entry) => (
                  <option key={entry.login} value={entry.login}>
                    {entry.login}
                  </option>
                ))}
              </optgroup>
            );
          })}
        </select>
        <span aria-hidden="true" className="text-muted-foreground">
          /
        </span>
        <Input
          aria-label={COPY.intake.repository.name}
          value={name}
          placeholder={COPY.intake.repository.namePlaceholder}
          autoComplete="off"
          spellCheck={false}
          disabled={disabled}
          aria-invalid={nameProblem === 'invalid'}
          aria-describedby={scopedId('workflow-repository-help')}
          onChange={(event) => changeName(event.target.value)}
          className="min-w-48 flex-1"
        />
      </div>
      <p id={scopedId('workflow-repository-help')} className={nameProblem === 'invalid' ? 'text-xs text-destructive' : 'text-xs text-muted-foreground'}>
        {nameProblem === 'invalid' ? COPY.intake.repository.invalidName : (note ?? COPY.intake.repository.hint)}
      </p>
    </fieldset>
  );
}
