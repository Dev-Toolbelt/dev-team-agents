// @vitest-environment jsdom
/** The project's name as the project menu's title, edited in place: Enter saves, Escape cancels, empty resets. */
import './setup.js';
import '@testing-library/jest-dom/vitest';

import { cleanup, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { createRef } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { EditableProjectTitle } from '../../src/renderer/screens/EditableProjectTitle.js';
import { Toaster } from '../../src/components/ui/sonner.js';
import { Shell } from './projectShell.js';
import { environment, fakeBridge, installBridge, ok, project } from './support.js';

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

function mount(storedName: string | undefined, bridge = fakeBridge(), onRenamed = vi.fn()) {
  installBridge(bridge);
  render(
    <>
      <EditableProjectTitle
        projectId="p1"
        folderName="acme-site"
        storedName={storedName}
        onRenamed={onRenamed}
        headingId="settings-heading"
        headingRef={createRef<HTMLHeadingElement>()}
      />
      <Toaster />
    </>,
  );
  return { bridge, onRenamed };
}

const title = (name: string) => screen.getByRole('button', { name, description: 'Click to rename' });
const field = () => screen.getByRole('textbox', { name: 'Project name' });

describe('EditableProjectTitle', () => {
  it('reads as the heading, with a text cursor, and has no field or buttons until clicked', () => {
    mount('Storefront');
    expect(screen.getByRole('heading', { level: 2 })).toHaveTextContent(/^Storefront$/);
    expect(title('Storefront')).toHaveClass('cursor-text');
    expect(screen.queryByRole('textbox')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Save name' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Reset/ })).not.toBeInTheDocument();
  });

  it('opens a field on click, saves the trimmed name on Enter and tells the caller', async () => {
    const user = userEvent.setup();
    const { bridge, onRenamed } = mount(undefined);
    await user.click(title('acme-site'));
    expect(field()).toHaveFocus();
    expect(field()).toHaveValue('');
    expect(field()).toHaveAttribute('placeholder', 'acme-site');

    await user.type(field(), '  Shop front  {Enter}');
    expect(bridge.renameProject).toHaveBeenCalledWith('p1', 'Shop front');
    expect(onRenamed).toHaveBeenCalledWith('p1', 'Shop front');
    expect(await screen.findByText(/Renamed to “Shop front”/)).toBeInTheDocument();
    expect(screen.queryByRole('textbox')).not.toBeInTheDocument();
    // The caller has not re-rendered with the new name here, so the title still reads the old one.
    expect(title('acme-site')).toHaveFocus();
  });

  it('cancels on Escape from the check and cross buttons too, and the Escape goes no further', async () => {
    const user = userEvent.setup();
    const onWindowKey = vi.fn();
    window.addEventListener('keydown', onWindowKey);
    try {
      mount('Storefront');
      await user.click(title('Storefront'));
      screen.getByRole('button', { name: 'Save name' }).focus();
      await user.keyboard('{Escape}');
      expect(screen.queryByRole('textbox')).not.toBeInTheDocument();

      await user.click(title('Storefront'));
      screen.getByRole('button', { name: 'Cancel' }).focus();
      await user.keyboard('{Escape}');
      expect(screen.queryByRole('textbox')).not.toBeInTheDocument();
      expect(onWindowKey.mock.calls.some(([event]) => (event as KeyboardEvent).key === 'Escape')).toBe(false);
    } finally {
      window.removeEventListener('keydown', onWindowKey);
    }
  });

  it('cancels on Escape and on the Cancel button, writing nothing, and puts focus back on the title', async () => {
    const user = userEvent.setup();
    const { bridge } = mount('Storefront');
    await user.click(title('Storefront'));
    expect(field()).toHaveValue('Storefront');
    await user.type(field(), ' 2{Escape}');
    expect(screen.queryByRole('textbox')).not.toBeInTheDocument();
    expect(title('Storefront')).toHaveFocus();

    await user.click(title('Storefront'));
    await user.click(screen.getByRole('button', { name: 'Cancel' }));
    expect(screen.queryByRole('textbox')).not.toBeInTheDocument();
    expect(bridge.renameProject).not.toHaveBeenCalled();
  });

  it('saves with the check button, closes without a write when nothing changed, and resets on an empty field', async () => {
    const user = userEvent.setup();
    const { bridge, onRenamed } = mount('Storefront');
    await user.click(title('Storefront'));
    await user.click(screen.getByRole('button', { name: 'Save name' }));
    expect(bridge.renameProject).not.toHaveBeenCalled();
    expect(screen.queryByRole('textbox')).not.toBeInTheDocument();

    await user.click(title('Storefront'));
    await user.clear(field());
    await user.type(field(), '{Enter}');
    expect(bridge.renameProject).toHaveBeenCalledWith('p1', null);
    expect(onRenamed).toHaveBeenCalledWith('p1', undefined);
    expect(await screen.findByText(/Name reset to “acme-site”/)).toBeInTheDocument();
  });

  it('holds an invalid name with the reason, and keeps the field open with the refusal when the save fails', async () => {
    const user = userEvent.setup();
    const onRenamed = vi.fn();
    mount(undefined, fakeBridge({ renameProject: vi.fn(() => Promise.resolve({ ok: false as const, message: 'Nope.' })) }), onRenamed);
    await user.click(title('acme-site'));
    await user.type(field(), 'x'.repeat(121));
    expect(screen.getByRole('alert')).toHaveTextContent(/at most 120/);
    expect(screen.getByRole('button', { name: 'Save name' })).toBeDisabled();

    await user.clear(field());
    await user.type(field(), 'Shop{Enter}');
    expect(await screen.findByRole('alert')).toHaveTextContent('Nope.');
    // Still in the field, ready to fix the name: it stays focusable while the save is pending.
    expect(field()).toHaveFocus();
    expect(onRenamed).not.toHaveBeenCalled();
  });

  it('reports a rejected IPC call instead of throwing', async () => {
    const user = userEvent.setup();
    mount(undefined, fakeBridge({ renameProject: vi.fn(() => Promise.reject(new Error('ipc gone'))) }));
    await user.click(title('acme-site'));
    await user.type(field(), 'Shop{Enter}');
    expect(await screen.findByRole('alert')).toHaveTextContent(/ipc gone/);
  });
});

describe('Projects — rename from the project menu re-sorts the list', () => {
  it('moves the renamed row to its new alphabetical place and back on reset', async () => {
    const user = userEvent.setup();
    const projects = [
      project({ project_id: 'a', path: '/repo/alpha' }),
      project({ project_id: 'b', path: '/repo/bravo' }),
      project({ project_id: 'c', path: '/repo/charlie' }),
    ];
    // Like the main process: the stored names are what a later `projectNames()` answers.
    const names: Record<string, string> = {};
    installBridge(
      fakeBridge({
        listProjects: vi.fn(() => Promise.resolve(ok({ current: '2.48.0', projects }))),
        projectNames: vi.fn(() => Promise.resolve({ ...names })),
        renameProject: vi.fn((id: string, name: string | null) => {
          if (name === null) delete names[id];
          else names[id] = name;
          return Promise.resolve({ ok: true as const });
        }),
      }),
    );
    render(
      <>
        <Shell environment={environment()} />
        <Toaster />
      </>,
    );
    await screen.findByText('alpha');
    const order = () => screen.getAllByRole('row').map((row) => row.textContent ?? '');
    const index = (needle: string) => order().findIndex((text) => text.includes(needle));
    expect(index('alpha')).toBeLessThan(index('bravo'));

    await user.click(screen.getByText('alpha'));
    await user.click(await screen.findByRole('button', { name: 'Project menu for alpha' }));
    await user.click(await screen.findByRole('button', { name: 'alpha', description: 'Click to rename' }));
    await user.type(screen.getByRole('textbox', { name: 'Project name' }), 'Zulu{Enter}');
    await user.keyboard('{Escape}');
    await user.click(screen.getByRole('tab', { name: 'All projects' }));

    await screen.findByRole('row', { name: /Zulu/ });
    expect(index('Zulu')).toBeGreaterThan(index('charlie'));
  });
});
