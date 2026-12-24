// @vitest-environment jsdom
/**
 * The project directory (ADR-0124): one owner of the list, the names and the icons. A failed
 * list is not an empty one, since a later step closes tabs of projects missing from the list.
 */
import './setup.js';
import '@testing-library/jest-dom/vitest';

import { act, cleanup, render, renderHook, screen, waitFor } from '@testing-library/react';
import type { ReactNode } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { ProjectsDirectoryProvider, useProjectsDirectory } from '../../src/renderer/navigation/ProjectsDirectory.js';
import { useRunNames } from '../../src/renderer/runs/RunsProvider.js';
import { Projects } from '../../src/renderer/screens/Projects.js';
import { derivedProjectIconColor, type ProjectIcons } from '../../src/shared/projectIcons.js';
import { deferred, environment, fail, fakeBridge, installBridge, ok, project } from './support.js';

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const wrapper = ({ children }: { children: ReactNode }) => <ProjectsDirectoryProvider>{children}</ProjectsDirectoryProvider>;

function listOf(...ids: readonly string[]) {
  return vi.fn(() => Promise.resolve(ok({ current: '2.48.0', projects: ids.map((id) => project({ project_id: id, path: `/repo/${id}` })) })));
}

function directory() {
  return renderHook(() => ({ ...useProjectsDirectory(), published: useRunNames().directory }), { wrapper });
}

describe('ProjectsDirectory — the list', () => {
  it('has no projects while loading, then the listed ones', async () => {
    installBridge(fakeBridge({ listProjects: listOf('alpha') }));
    const { result } = directory();

    expect(result.current.list.phase).toBe('loading');
    expect(result.current.projects).toBeNull();
    await waitFor(() => expect(result.current.projects).toHaveLength(1));
  });

  it('keeps a failed read apart from an empty list', async () => {
    const listProjects = vi.fn().mockResolvedValueOnce(fail('store is locked')).mockResolvedValue(ok({ current: '2.48.0', projects: [] }));
    installBridge(fakeBridge({ listProjects }));
    const { result } = directory();

    await waitFor(() => expect(result.current.list.phase).toBe('done'));
    expect(result.current.projects).toBeNull();
    expect(result.current.list.phase === 'done' && result.current.list.result.ok).toBe(false);

    act(() => result.current.reload());
    await waitFor(() => expect(result.current.projects).toEqual([]));
  });

  it('is read once when Projects sits under the provider', async () => {
    const listProjects = listOf('alpha');
    const projectNames = vi.fn(() => Promise.resolve({}));
    installBridge(fakeBridge({ listProjects, projectNames }));

    render(
      <ProjectsDirectoryProvider>
        <Projects environment={environment()} />
      </ProjectsDirectoryProvider>,
    );
    await screen.findByRole('button', { name: /alpha — open settings/i });

    expect(listProjects).toHaveBeenCalledTimes(1);
    expect(projectNames).toHaveBeenCalledTimes(1);
  });
});

describe('ProjectsDirectory — names', () => {
  it('looks a name up, follows a rename and publishes it to the runs', async () => {
    installBridge(fakeBridge({ listProjects: listOf('alpha'), projectNames: vi.fn(() => Promise.resolve({ alpha: 'Alpha site' })) }));
    const { result } = directory();

    await waitFor(() => expect(result.current.nameOf('/repo/alpha')).toBe('Alpha site'));
    expect(result.current.published).toEqual([{ id: 'alpha', path: '/repo/alpha', name: 'Alpha site' }]);

    act(() => result.current.renamed('alpha', 'Beta'));
    expect(result.current.nameOf('/repo/alpha', 'alpha')).toBe('Beta');
    expect(result.current.published[0]?.name).toBe('Beta');

    act(() => result.current.renamed('alpha', undefined));
    expect(result.current.nameOf('/repo/alpha')).toBe('alpha');
  });

  it('uses a pending name for a folder that is not bound yet', async () => {
    installBridge(fakeBridge({ listProjects: listOf() }));
    const { result } = directory();
    await waitFor(() => expect(result.current.projects).toEqual([]));

    act(() => result.current.keepPendingName('/repo/new', 'Shop'));
    expect(result.current.nameOf('/repo/new')).toBe('Shop');
    expect(result.current.published).toEqual([{ id: '', path: '/repo/new', name: 'Shop' }]);

    act(() => result.current.keepPendingName('/repo/new', ''));
    expect(result.current.nameOf('/repo/new')).toBe('new');
  });
});

describe('ProjectsDirectory — icons', () => {
  it('gives the stored icon, and the derived color for a project without one', async () => {
    const projectIcons = vi.fn(() => Promise.resolve<ProjectIcons>({ alpha: { color: 'teal', image: null } }));
    installBridge(fakeBridge({ listProjects: listOf('alpha', 'beta'), projectIcons }));
    const { result } = directory();

    await waitFor(() => expect(result.current.iconOf('alpha')).toEqual({ color: 'teal', image: null }));
    expect(projectIcons).toHaveBeenCalledWith(['alpha', 'beta']);
    expect(result.current.iconOf('beta')).toEqual({ color: derivedProjectIconColor('beta'), image: null });
  });

  it('falls back to the derived color when icons cannot be read', async () => {
    const projectIcons = vi.fn(() => Promise.reject(new Error('no handler')));
    installBridge(fakeBridge({ listProjects: listOf('alpha'), projectIcons }));
    const { result } = directory();

    await waitFor(() => expect(projectIcons).toHaveBeenCalled());
    expect(result.current.iconOf('alpha')).toEqual({ color: derivedProjectIconColor('alpha'), image: null });
  });

  it('keeps an icon changed while an older read was still pending', async () => {
    const read = deferred<ProjectIcons>();
    const projectIcons = vi.fn(() => read.promise);
    installBridge(fakeBridge({ listProjects: listOf('alpha'), projectIcons }));
    const { result } = directory();
    await waitFor(() => expect(projectIcons).toHaveBeenCalled());

    act(() => result.current.updateIcon('alpha', { color: 'red', image: null }));
    await act(() => {
      read.resolve({ alpha: { color: 'blue', image: null } });
      return read.promise;
    });

    expect(result.current.iconOf('alpha').color).toBe('red');
  });

  it('reads the icons again on reload', async () => {
    const projectIcons = vi
      .fn<() => Promise<ProjectIcons>>()
      .mockResolvedValueOnce({ alpha: { color: 'blue', image: null } })
      .mockResolvedValue({ alpha: { color: 'pink', image: null } });
    installBridge(fakeBridge({ listProjects: listOf('alpha'), projectIcons }));
    const { result } = directory();
    await waitFor(() => expect(result.current.iconOf('alpha').color).toBe('blue'));

    act(() => result.current.reload());

    await waitFor(() => expect(result.current.iconOf('alpha').color).toBe('pink'));
  });
});
