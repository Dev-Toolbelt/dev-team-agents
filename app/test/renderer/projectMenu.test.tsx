// @vitest-environment jsdom
/** The project menu (ADR-0124), and the ids it and Preferences repeat across workspace tabs. */
import './setup.js';
import '@testing-library/jest-dom/vitest';

import { cleanup, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useState } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { ProjectMenu, type ProjectMenuProps } from '../../src/renderer/navigation/ProjectMenu.js';
import { ProjectsDirectoryProvider } from '../../src/renderer/navigation/ProjectsDirectory.js';
import { TabScope } from '../../src/renderer/navigation/tabScope.js';
import { ProjectPreferences } from '../../src/renderer/screens/ProjectPreferences.js';
import type { DevteamBridge } from '../../src/shared/api.js';
import { environment, fakeBridge, installBridge, ok, project } from './support.js';

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

function install(overrides: Partial<DevteamBridge> = {}) {
  const bridge = fakeBridge({
    listProjects: vi.fn(() => Promise.resolve(ok({ current: '2.48.0', projects: [project()] }))),
    ...overrides,
  });
  installBridge(bridge);
  return bridge;
}

function mount(props: Partial<ProjectMenuProps> = {}, overrides: Partial<DevteamBridge> = {}) {
  const bridge = install(overrides);
  render(
    <ProjectsDirectoryProvider>
      <ProjectMenu project={project()} environment={environment()} {...props} />
    </ProjectsDirectoryProvider>,
  );
  return bridge;
}

const trigger = () => screen.getByRole('button', { name: /^Project menu for / });
const menu = () => screen.getByRole('dialog', { name: /^Project menu for / });

async function openMenu(user: ReturnType<typeof userEvent.setup>) {
  await user.click(trigger());
  return menu();
}

function repeatedIds(): string[] {
  const ids = Array.from(document.querySelectorAll('[id]'), (element) => element.id);
  return ids.filter((id, index) => ids.indexOf(id) !== index);
}

describe('ProjectMenu', () => {
  it('shows the folder, the bind mode, the harness version and the actions', async () => {
    const user = userEvent.setup();
    mount();
    const content = await openMenu(user);
    const record = project();

    expect(content).toHaveFocus();
    expect(within(content).getByRole('button', { name: `Open folder ${record.path}` })).toBeInTheDocument();
    expect(content).toHaveTextContent('Link');
    expect(content).toHaveTextContent(record.resolves_to!);
    for (const name of ['Health check', 'Pin…', 'Unbind…']) {
      expect(within(content).getByRole('button', { name })).toBeEnabled();
    }
  });

  it('gates the write actions on the environment', async () => {
    const user = userEvent.setup();
    mount({ environment: null });
    const content = await openMenu(user);

    expect(within(content).getByRole('button', { name: /^Pin…/ })).toBeDisabled();
    expect(within(content).getByRole('button', { name: /^Unbind…/ })).toBeDisabled();
    expect(within(content).getByRole('button', { name: /^Health check/ })).toBeDisabled();
  });

  it('returns focus to the trigger on Escape', async () => {
    const user = userEvent.setup();
    mount();
    await openMenu(user);
    await user.keyboard('{Escape}');

    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(trigger()).toHaveFocus();
  });

  it('cancels a rename on Escape and stays open', async () => {
    const user = userEvent.setup();
    const bridge = mount();
    const content = await openMenu(user);
    const rename = within(content).getByRole('button', { description: 'Click to rename' });

    await user.click(rename);
    await user.keyboard('{Escape}');

    expect(menu()).toBeInTheDocument();
    expect(screen.queryByRole('textbox')).not.toBeInTheDocument();
    expect(within(menu()).getByRole('button', { description: 'Click to rename' })).toHaveFocus();
    expect(bridge.renameProject).not.toHaveBeenCalled();
  });

  it('renames the project and names the trigger after it', async () => {
    const user = userEvent.setup();
    const bridge = mount();
    const content = await openMenu(user);

    await user.click(within(content).getByRole('button', { description: 'Click to rename' }));
    await user.type(screen.getByRole('textbox', { name: 'Project name' }), 'Shop front{Enter}');

    expect(bridge.renameProject).toHaveBeenCalledWith('proj-1', 'Shop front');
    await waitFor(() => expect(trigger()).toHaveAccessibleName('Project menu for Shop front'));
  });

  it.each([
    ['Pin…', /^Pin /],
    ['Unbind…', /^Unbind /],
  ])('%s closes the menu, keeps its dialog and gives focus back to the trigger', async (action, title) => {
    const user = userEvent.setup();
    mount();
    const content = await openMenu(user);

    await user.click(within(content).getByRole('button', { name: action }));
    const dialog = await screen.findByRole('dialog', { name: title });
    expect(screen.queryByRole('dialog', { name: /^Project menu for / })).not.toBeInTheDocument();
    expect(dialog).toContainElement(document.activeElement as HTMLElement);

    await user.keyboard('{Escape}');
    await waitFor(() => expect(trigger()).toHaveFocus());
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });

  it('opens on the health check when asked, runs it once and keeps the result', async () => {
    const user = userEvent.setup();
    const consumed = vi.fn();
    const bridge = install();

    function Host() {
      const [nonce, setNonce] = useState(1);
      const [open, setOpen] = useState(false);
      return (
        <ProjectMenu
          project={project()}
          environment={environment()}
          open={open}
          onOpenChange={setOpen}
          healthCheckNonce={nonce}
          onHealthCheckConsumed={() => {
            consumed();
            setNonce(0);
          }}
        />
      );
    }
    render(
      <ProjectsDirectoryProvider>
        <Host />
      </ProjectsDirectoryProvider>,
    );

    const group = await within(await screen.findByRole('dialog')).findByRole('group', { name: 'Health check' });
    expect(group).toHaveFocus();
    expect(consumed).toHaveBeenCalledOnce();
    expect(bridge.projectHealthCheck).toHaveBeenCalledExactlyOnceWith('proj-1');
    await within(group).findByRole('status');

    await user.keyboard('{Escape}');
    expect(trigger()).toHaveFocus();
    await openMenu(user);
    expect(within(within(menu()).getByRole('group', { name: 'Health check' })).getByRole('status')).toBeInTheDocument();
    expect(bridge.projectHealthCheck).toHaveBeenCalledOnce();
  });

  it('repeats no id across two workspace tabs', async () => {
    const user = userEvent.setup();
    install();
    render(
      <ProjectsDirectoryProvider>
        {['one', 'two'].map((tabId) => (
          <TabScope key={tabId} tabId={tabId}>
            <ProjectMenu project={project()} environment={environment()} open />
          </TabScope>
        ))}
      </ProjectsDirectoryProvider>,
    );

    expect(screen.getAllByRole('dialog')).toHaveLength(2);
    expect(repeatedIds()).toEqual([]);
    await user.click(screen.getAllByRole('button', { name: 'Pin…' })[0]!);
    expect(await screen.findByRole('textbox', { name: 'Version' })).toHaveAttribute('id', 'pin-version--one');
  });
});

describe('ProjectPreferences in two workspace tabs', () => {
  it('has the page header, the icon field and no repeated id', async () => {
    install();
    render(
      <ProjectsDirectoryProvider>
        {['one', 'two'].map((tabId) => (
          <TabScope key={tabId} tabId={tabId}>
            <ProjectPreferences
              projectId="proj-1"
              environment={environment()}
              active
              saveShortcutBlocked={false}
              onDirtyChange={() => undefined}
              onVersionChange={() => undefined}
            />
          </TabScope>
        ))}
      </ProjectsDirectoryProvider>,
    );

    await waitFor(() => expect(document.querySelectorAll('[id^="pref-"]').length).toBeGreaterThan(0));
    await waitFor(() => expect(screen.getAllByRole('group', { name: 'Icon' })).toHaveLength(2));
    expect(screen.getAllByRole('heading', { level: 2, name: 'Preferences' })).toHaveLength(2);
    expect(repeatedIds()).toEqual([]);
    const links = Array.from(document.querySelectorAll('a[href^="#settings-"]'), (link) => link.getAttribute('href')!.slice(1));
    expect(links.length).toBeGreaterThan(0);
    expect(links.filter((id) => document.getElementById(id) === null)).toEqual([]);
  });
});
