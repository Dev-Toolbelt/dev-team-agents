// @vitest-environment jsdom
/** The searchable project list behind the switcher and "+" (ADR-0124). */
import './setup.js';
import '@testing-library/jest-dom/vitest';

import { cleanup, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { ProjectPicker, type ProjectPickerProps } from '../../src/renderer/navigation/ProjectPicker.js';
import { ProjectsDirectoryProvider } from '../../src/renderer/navigation/ProjectsDirectory.js';
import type { DevteamBridge } from '../../src/shared/api.js';
import { fail, fakeBridge, installBridge, ok, project } from './support.js';

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

function listOf(paths: Readonly<Record<string, string>>) {
  return vi.fn(() =>
    Promise.resolve(ok({ current: '2.48.0', projects: Object.entries(paths).map(([id, path]) => project({ project_id: id, path })) })),
  );
}

const THREE = { alpha: '/work/alpha', shop: '/acme/store', other: '/globex/store' };

async function open(props: Partial<ProjectPickerProps> = {}, bridge: Partial<DevteamBridge> = { listProjects: listOf(THREE) }) {
  installBridge(fakeBridge(bridge));
  const onPick = vi.fn();
  render(
    <ProjectsDirectoryProvider>
      <ProjectPicker onPick={onPick} trigger={<button type="button">Pick</button>} {...props} />
    </ProjectsDirectoryProvider>,
  );
  await userEvent.click(screen.getByRole('button', { name: 'Pick' }));
  return { onPick, search: screen.getByRole('combobox', { name: 'Search projects' }) };
}

/** What each option reads, without the decorative icon. */
const options = () =>
  screen.queryAllByRole('option').map((each) => each.querySelector(':scope > span:not([aria-hidden])')?.textContent);
const active = (search: HTMLElement) => document.getElementById(search.getAttribute('aria-activedescendant') ?? '');

describe('ProjectPicker — list', () => {
  it('lists the projects, with the path of those that share a name', async () => {
    await open();

    await waitFor(() => expect(options()).toHaveLength(3));
    expect(options()).toEqual(['alpha', 'store (acme)/acme/store', 'store (globex)/globex/store']);
  });

  it('filters by name or path and says when nothing matches', async () => {
    const { search } = await open();
    await waitFor(() => expect(options()).toHaveLength(3));

    await userEvent.type(search, 'globex');
    expect(options()).toEqual(['store (globex)/globex/store']);

    await userEvent.type(search, 'zzz');
    expect(options()).toEqual([]);
    expect(screen.getByRole('status')).toHaveTextContent('No projects found');
    expect(search).not.toHaveAttribute('aria-activedescendant');
  });

  it('says it is loading, then that nothing is bound', async () => {
    let answer!: () => void;
    const listProjects = vi.fn(
      () =>
        new Promise<Awaited<ReturnType<DevteamBridge['listProjects']>>>((resolve) => {
          answer = () => resolve(ok({ current: '2.48.0', projects: [] }));
        }),
    );
    await open({}, { listProjects });
    expect(screen.getByRole('status')).toHaveTextContent('Loading projects…');

    answer();
    await waitFor(() => expect(screen.getByRole('status')).toHaveTextContent('No project is bound yet.'));
  });

  it('shows a failed read and reads again', async () => {
    const listProjects = vi.fn().mockResolvedValueOnce(fail('store is locked')).mockImplementation(listOf(THREE));
    await open({}, { listProjects });

    expect(await screen.findByRole('alert')).toHaveTextContent('The projects could not be loaded: store is locked');
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }));
    await waitFor(() => expect(options()).toHaveLength(3));
    expect(screen.queryByRole('alert')).toBeNull();
  });
});

describe('ProjectPicker — keyboard', () => {
  it('starts on the current project, moves with the arrows and picks with Enter, returning focus', async () => {
    const { onPick, search } = await open({ currentProjectId: 'shop' });
    await waitFor(() => expect(options()).toHaveLength(3));
    expect(search).toHaveFocus();
    expect(active(search)).toHaveTextContent('store (acme)');

    await userEvent.keyboard('{ArrowDown}');
    expect(active(search)).toHaveTextContent('store (globex)');
    await userEvent.keyboard('{ArrowDown}');
    expect(active(search)).toHaveTextContent('alpha');
    await userEvent.keyboard('{ArrowUp}{Enter}');

    expect(onPick).toHaveBeenCalledWith('other');
    await waitFor(() => expect(screen.getByRole('button', { name: 'Pick' })).toHaveFocus());
    expect(screen.queryByRole('listbox')).toBeNull();
  });

  it('closes on Escape with focus back on the trigger', async () => {
    const { onPick } = await open();

    await userEvent.keyboard('{Escape}');

    await waitFor(() => expect(screen.getByRole('button', { name: 'Pick' })).toHaveFocus());
    expect(onPick).not.toHaveBeenCalled();
  });

  it('offers All projects only when asked to', async () => {
    const onPickAll = vi.fn();
    const { search } = await open({ onPickAll, currentProjectId: null });
    await waitFor(() => expect(options()).toHaveLength(4));
    expect(active(search)).toHaveTextContent('All projects');

    await userEvent.keyboard('{Enter}');
    expect(onPickAll).toHaveBeenCalledOnce();
  });

  it('runs New project and Bind project after closing', async () => {
    const onNewProject = vi.fn();
    const onBindProject = vi.fn();
    await open({ onNewProject, onBindProject });

    await userEvent.click(screen.getByRole('button', { name: 'New project' }));
    await waitFor(() => expect(onNewProject).toHaveBeenCalledOnce());
    await userEvent.click(screen.getByRole('button', { name: 'Pick' }));
    screen.getByRole('button', { name: 'Bind project' }).focus();
    await userEvent.keyboard('{Enter}');

    await waitFor(() => expect(onBindProject).toHaveBeenCalledOnce());
    expect(screen.queryByRole('listbox')).toBeNull();
  });
});
