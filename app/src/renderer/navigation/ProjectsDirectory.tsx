/**
 * The bound projects (ADR-0124): the one owner of the project list, the names and the icons, so
 * the sidebar, the tab strip and the All projects screen read the same thing and `devteam list`
 * runs once. It also tells the runs provider what each folder is called.
 */
import { createContext, useCallback, useContext, useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from 'react';

import type { ProjectRecord } from '../../shared/api.js';
import { hostPlatformFrom, isSameDirectory } from '../../shared/directoryPaths.js';
import { derivedProjectIconColor, type ProjectIcon, type ProjectIcons } from '../../shared/projectIcons.js';
import { useT } from '../i18n/LanguageProvider.js';
import { useCopy } from '../newProject/copy.js';
import { EnsureRuns, useRunNames, useRuns } from '../runs/RunsProvider.js';
import { basename } from '../screens/ProjectRow.js';
import { toastRefusal } from '../toasts.js';
import { useOperation, type Load } from '../useOperation.js';

type ListAnswer = Awaited<ReturnType<typeof window.devteam.listProjects>>;
type Listing = Extract<ListAnswer, { ok: true }>['data'];

export interface ProjectsDirectoryValue {
  /** The list as last answered. A failed read is `done` with `ok: false`, never an empty list. */
  readonly list: Load<Listing>;
  /** The bound projects, or `null` while loading and after a failed read. */
  readonly projects: readonly ProjectRecord[] | null;
  readonly refreshing: boolean;
  /** Reads the list, the names and the icons again. */
  readonly reload: () => void;
  /** The stored names by `project_id`; a project without one is shown by its folder's name. */
  readonly projectNames: Readonly<Record<string, string>>;
  readonly nameOf: (path: string, projectId?: string) => string;
  /** A rename was saved; `undefined` removes the stored name. */
  readonly renamed: (projectId: string, name: string | undefined) => void;
  /**
   * The name typed for a folder that is not bound yet. It is saved once the folder's run has bound
   * it. `''` drops a name left from an earlier run.
   */
  readonly keepPendingName: (path: string, name: string) => void;
  /** Always answers: a project with no icon read gets the color derived from its id. */
  readonly iconOf: (projectId: string) => ProjectIcon;
  readonly updateIcon: (projectId: string, icon: ProjectIcon) => void;
}

const DirectoryContext = createContext<ProjectsDirectoryValue | null>(null);

const HOST_PLATFORM = hostPlatformFrom(typeof navigator === 'undefined' ? undefined : navigator.platform);

export function useProjectsDirectory(): ProjectsDirectoryValue {
  const value = useContext(DirectoryContext);
  if (value === null) throw new Error('useProjectsDirectory needs a ProjectsDirectoryProvider');
  return value;
}

/** The directory, or `null` for a screen that can do without it. */
export function useOptionalProjectsDirectory(): ProjectsDirectoryValue | null {
  return useContext(DirectoryContext);
}

/** What to call a project nothing names yet: the list is on its way, or could not be read. */
export function useUnnamedProject(): string {
  const t = useT();
  const { list } = useProjectsDirectory();
  return list.phase === 'done' && !list.result.ok ? t('nav.picker.unavailable') : t('nav.picker.loading');
}

export function ProjectsDirectoryProvider({ children }: { children: ReactNode }) {
  return (
    <EnsureRuns>
      <DirectorySource>{children}</DirectorySource>
    </EnsureRuns>
  );
}

/** Uses the directory above when there is one, so the list is never read twice. */
export function EnsureProjectsDirectory({ children }: { children: ReactNode }) {
  const existing = useContext(DirectoryContext);
  return existing === null ? <ProjectsDirectoryProvider>{children}</ProjectsDirectoryProvider> : <>{children}</>;
}

function DirectorySource({ children }: { children: ReactNode }) {
  const COPY = useCopy();
  // The latest texts, read where an async result lands: a toast follows the language at that moment.
  const copyRef = useRef(COPY);
  useLayoutEffect(() => {
    copyRef.current = COPY;
  });
  const { state, refreshing, reload: reloadList } = useOperation((): Promise<ListAnswer> => window.devteam.listProjects());
  const { runs } = useRuns();
  const listed = state.phase === 'done' && state.result.ok ? state.result.data.projects : null;
  /** Bumped by every reload: the names and the icons are read again with the list. */
  const [nonce, setNonce] = useState(0);

  // The app's own names, fetched separately from `list` because they live in this app's
  // settings file, not the store.
  const [projectNames, setProjectNames] = useState<Readonly<Record<string, string>>>({});
  useEffect(() => {
    let live = true;
    // A failed read leaves every name falling back to the directory's basename.
    void window.devteam
      .projectNames()
      .then((names) => {
        if (live) setProjectNames(names);
      })
      .catch(() => {
        if (live) setProjectNames({});
      });
    return () => {
      live = false;
    };
  }, [nonce]);

  const [icons, setIcons] = useState<ProjectIcons>({});
  // A read that was asked before an icon changed must not put the old icon back.
  const changes = useRef(0);
  const changedAt = useRef(new Map<string, number>());
  const idsKey = (listed ?? []).map((entry) => entry.project_id).join('\n');
  useEffect(() => {
    if (listed === null || listed.length === 0) return;
    let live = true;
    const askedAt = changes.current;
    void Promise.resolve()
      .then(() => window.devteam.projectIcons(listed.map((entry) => entry.project_id)))
      .then((answer) => {
        if (!live) return;
        setIcons((previous) => {
          const next: Record<string, ProjectIcon> = { ...answer };
          for (const [id, at] of changedAt.current) {
            const newer = previous[id];
            if (at > askedAt && newer !== undefined) next[id] = newer;
          }
          return next;
        });
      })
      // Icons that cannot be read leave what is shown: the derived color for one never read.
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, [idsKey, nonce]);

  // The name typed at intake, by folder, until the run's project step has bound the folder and the
  // store has an id to keep it under (`renameProject`, app-local like the bind dialog's name).
  const [pendingNames, setPendingNames] = useState<Readonly<Record<string, string>>>({});

  const dropPendingName = useCallback((path: string) => {
    setPendingNames((previous) => {
      if (!Object.hasOwn(previous, path)) return previous;
      const rest = { ...previous };
      delete rest[path];
      return rest;
    });
  }, []);

  const keepPendingName = useCallback(
    (path: string, name: string) => {
      if (name === '') dropPendingName(path);
      else setPendingNames((previous) => ({ ...previous, [path]: name }));
    },
    [dropPendingName],
  );

  const projectIdAt = useCallback(
    (path: string): string | undefined => listed?.find((entry) => isSameDirectory(entry.path, path, HOST_PLATFORM))?.project_id,
    [listed],
  );

  const nameOf = useCallback(
    (path: string, projectId?: string): string => {
      const id = projectId ?? projectIdAt(path);
      // A name typed at intake wins until it is saved: it is the newest word on what this project is called.
      return pendingNames[path] ?? (id !== undefined ? projectNames[id] : undefined) ?? basename(path);
    },
    [pendingNames, projectNames, projectIdAt],
  );

  // The Runs tab and the run cards name projects the way the list does.
  const { publishDirectory } = useRunNames();
  useEffect(() => {
    const known = (listed ?? []).map((entry) => ({ id: entry.project_id, path: entry.path, name: nameOf(entry.path, entry.project_id) }));
    // A name typed at intake reaches the run before its folder is in the list (the id is empty until then).
    const typed = Object.entries(pendingNames)
      .filter(([path]) => known.every((entry) => entry.path !== path))
      .map(([path, name]) => ({ id: '', path, name }));
    publishDirectory([...known, ...typed]);
  }, [listed, projectNames, pendingNames, publishDirectory]);

  // A pending name is saved once its run's project step is done: the list is asked again for the
  // folder's id once, and the name is stored under it. A folder the new list still does not hold,
  // or a save that fails, is said in a toast and the name is dropped, never kept waiting unseen.
  const askedForId = useRef(new Map<string, unknown>());
  const savingName = useRef(new Set<string>());
  useEffect(() => {
    for (const [path, name] of Object.entries(pendingNames)) {
      const bound = runs[path]?.steps.find((step) => step.id === 'project')?.status === 'done';
      if (!bound || savingName.current.has(path)) continue;
      const id = projectIdAt(path);
      if (id === undefined) {
        // Asked only once the first list is in: that list's arrival must not read as the reload's answer.
        if (listed === null) continue;
        if (!askedForId.current.has(path)) {
          askedForId.current.set(path, listed);
          reloadList();
        } else if (askedForId.current.get(path) !== listed) {
          askedForId.current.delete(path);
          dropPendingName(path);
          toastRefusal(copyRef.current.intake.name.notSaved, copyRef.current.intake.name.notListed, 'workflow-project-name');
        }
        continue;
      }
      askedForId.current.delete(path);
      savingName.current.add(path);
      const settle = (problem: string | null) => {
        savingName.current.delete(path);
        if (problem === null) {
          setProjectNames((previous) => ({ ...previous, [id]: name }));
          setNonce((n) => n + 1);
        } else {
          toastRefusal(copyRef.current.intake.name.notSaved, problem, 'workflow-project-name');
        }
        dropPendingName(path);
      };
      void window.devteam
        .renameProject(id, name)
        .then((answer) => settle(answer.ok ? null : answer.message))
        .catch((error: unknown) => settle(String(error)));
    }
  }, [pendingNames, runs, listed]);

  // `useOperation`'s reload is a new function each render; consumers get a stable one.
  const reloadListRef = useRef(reloadList);
  useLayoutEffect(() => {
    reloadListRef.current = reloadList;
  });
  const reload = useCallback(() => {
    reloadListRef.current();
    setNonce((n) => n + 1);
  }, []);

  const renamed = useCallback((projectId: string, name: string | undefined) => {
    setProjectNames((previous) => {
      const rest = Object.fromEntries(Object.entries(previous).filter(([id]) => id !== projectId));
      return name === undefined ? rest : { ...rest, [projectId]: name };
    });
  }, []);

  const iconOf = useCallback(
    (projectId: string): ProjectIcon => icons[projectId] ?? { color: derivedProjectIconColor(projectId), image: null },
    [icons],
  );

  const updateIcon = useCallback((projectId: string, icon: ProjectIcon) => {
    changes.current += 1;
    changedAt.current.set(projectId, changes.current);
    setIcons((previous) => ({ ...previous, [projectId]: icon }));
  }, []);

  const value = useMemo<ProjectsDirectoryValue>(
    () => ({ list: state, projects: listed, refreshing, reload, projectNames, nameOf, renamed, keepPendingName, iconOf, updateIcon }),
    // `state` is a new object for a loading read on every render; its phase and result are what change.
    [state.phase, state.phase === 'done' ? state.result : null, refreshing, reload, projectNames, nameOf, renamed, keepPendingName, iconOf, updateIcon],
  );

  return <DirectoryContext.Provider value={value}>{children}</DirectoryContext.Provider>;
}
