// @vitest-environment jsdom
/** The tools step that follows a bind (ADR-0060): reported on its own, never able to fail the bind. */
import './setup.js';
import '@testing-library/jest-dom/vitest';

import { cleanup, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { toast } from 'sonner';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { Toaster } from '../../src/components/ui/sonner.js';
import { runToolsInstall } from '../../src/renderer/toolsInstall.js';
import { Projects } from '../../src/renderer/screens/Projects.js';
import type { ToolsReport } from '../../src/shared/api.js';
import { bindReport, environment, fail, fakeBridge, installBridge, ok } from './support.js';

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const toolsReport = (tools: ToolsReport['tools']): ToolsReport => ({ bin_dir: '/b', platform: 'linux', skipped_all: null, on_path: true, tools });
const record = (name: string, status: ToolsReport['tools'][number]['status'], reason: string | null = null) => ({
  name,
  version: null,
  purpose: '',
  status,
  method: null,
  path: null,
  reason,
});

describe('runToolsInstall', () => {
  it('toasts the installed tools', async () => {
    installBridge(fakeBridge({ installTools: vi.fn(() => Promise.resolve(ok(toolsReport([record('jq', 'installed')])))) }));
    render(<Toaster />);
    await runToolsInstall();
    expect(await screen.findByText(/Installed helper tools: jq/)).toBeInTheDocument();
  });

  describe('the Copy path action', () => {
    async function installOffPath(bin_dir: string | null) {
      const report = { ...toolsReport([record('jq', 'installed')]), bin_dir, on_path: false };
      installBridge(fakeBridge({ installTools: vi.fn(() => Promise.resolve(ok(report))) }));
      const user = userEvent.setup();
      render(<Toaster />);
      await runToolsInstall();
      await screen.findByText(/Installed helper tools: jq/);
      return user;
    }

    afterEach(() => {
      toast.dismiss();
    });

    it('copies the full bin directory, announces it and keeps the notice up', async () => {
      const user = await installOffPath('/home/u/.local/bin');
      const writeText = vi.spyOn(navigator.clipboard, 'writeText').mockResolvedValue();
      await user.click(screen.getByRole('button', { name: 'Copy path' }));
      expect(writeText).toHaveBeenCalledWith('/home/u/.local/bin');
      const copied = await screen.findByText('Path copied');
      expect(copied.closest('[aria-live="polite"]')).not.toBeNull();
      expect(screen.getByText(/Add the bin folder to your PATH/)).toBeInTheDocument();
    });

    it('reports a refused clipboard with the path to copy by hand', async () => {
      const user = await installOffPath('/home/u/.local/bin');
      vi.spyOn(navigator.clipboard, 'writeText').mockRejectedValue(new Error('denied'));
      await user.click(screen.getByRole('button', { name: 'Copy path' }));
      expect(await screen.findByText('Copy failed: clipboard unavailable')).toBeInTheDocument();
      expect(screen.getByText('/home/u/.local/bin')).toBeInTheDocument();
    });

    it('does not carry the action onto a later run that fails', async () => {
      await installOffPath('/home/u/.local/bin');
      expect(screen.getByRole('button', { name: 'Copy path' })).toBeInTheDocument();
      vi.mocked(window.devteam.installTools).mockResolvedValue(fail('the second run broke'));
      await runToolsInstall();
      const failure = (await screen.findByText('the second run broke')).closest('[data-sonner-toast]') as HTMLElement;
      expect(within(failure).queryByRole('button', { name: 'Copy path' })).not.toBeInTheDocument();
      await waitFor(() => expect(screen.queryByRole('button', { name: 'Copy path' })).not.toBeInTheDocument());
    });

    it('replaces a refused copy, path and all, with the success of the next one', async () => {
      const user = await installOffPath('/home/u/.local/bin');
      vi.spyOn(navigator.clipboard, 'writeText').mockRejectedValueOnce(new Error('denied')).mockResolvedValue();
      await user.click(screen.getByRole('button', { name: 'Copy path' }));
      expect(await screen.findByText('/home/u/.local/bin')).toHaveClass('select-all', 'break-all', 'font-mono');
      await user.click(screen.getByRole('button', { name: 'Copy path' }));
      const copied = (await screen.findByText('Path copied')).closest('[data-sonner-toast]') as HTMLElement;
      expect(copied).not.toHaveTextContent('/home/u/.local/bin');
      await waitFor(() => expect(screen.queryByText('Copy failed: clipboard unavailable')).not.toBeInTheDocument());
      expect(screen.queryByText('/home/u/.local/bin')).not.toBeInTheDocument();
    });

    it.each([
      ['success', {}],
      ['warning', { notice: 'a note from the CLI' }],
    ] as const)('never dismisses the %s toast that carries it on a timer', async (kind, extra) => {
      const shown = vi.spyOn(toast, kind);
      const report = { ...toolsReport([record('jq', 'installed')]), on_path: false };
      installBridge(fakeBridge({ installTools: vi.fn(() => Promise.resolve({ ...ok(report), ...extra })) }));
      render(<Toaster />);
      await runToolsInstall();
      expect(shown).toHaveBeenCalledWith(expect.anything(), expect.objectContaining({ duration: Infinity, closeButton: true, action: expect.objectContaining({ label: 'Copy path' }) as unknown }));
    });

    it('is absent when no bin_dir is known', async () => {
      await installOffPath(null);
      expect(screen.queryByRole('button', { name: 'Copy path' })).not.toBeInTheDocument();
    });
  });

  it('keeps a failed tool on screen with its reason', async () => {
    installBridge(fakeBridge({ installTools: vi.fn(() => Promise.resolve(ok(toolsReport([record('semgrep', 'failed', 'offline')])))) }));
    render(<Toaster />);
    await runToolsInstall();
    expect(await screen.findByText(/1 helper tool could not be installed/)).toBeInTheDocument();
    expect(screen.getByText(/semgrep \(failed\): offline/)).toBeInTheDocument();
  });

  it('turns a refused or timed-out install, and a rejected call, into a toast and never throws', async () => {
    const installTools = vi.fn().mockResolvedValueOnce(fail('timeout')).mockRejectedValueOnce(new Error('ipc down'));
    installBridge(fakeBridge({ installTools }));
    render(<Toaster />);
    await expect(runToolsInstall()).resolves.toBeUndefined();
    await expect(runToolsInstall()).resolves.toBeUndefined();
    expect(installTools).toHaveBeenCalledTimes(2);
  });
});

describe('Projects — the tools step after a bind', () => {
  async function bindOnce(bridgeOverrides: Parameters<typeof fakeBridge>[0]) {
    const user = userEvent.setup();
    installBridge(
      fakeBridge({
        listProjects: vi.fn(() => Promise.resolve(ok({ current: '2.48.0', projects: [] }))),
        chooseProjectDirectory: vi.fn(() => Promise.resolve({ chosen: true as const, path: '/Users/dev/p' })),
        ...bridgeOverrides,
      }),
    );
    render(
      <>
        <Projects environment={environment()} />
        <Toaster />
      </>,
    );
    await screen.findByText(/nothing is bound yet/i);
    await user.click(screen.getByRole('button', { name: /^bind project$/i }));
    const dialog = await screen.findByRole('dialog');
    await user.click(within(dialog).getByRole('button', { name: /choose directory/i }));
    await within(dialog).findByText('/Users/dev/p');
    await user.click(within(dialog).getByRole('button', { name: /^bind$/i }));
    return dialog;
  }

  it('runs the install after a successful bind, and a failed install leaves the bind done', async () => {
    const bindProject = vi.fn(() => Promise.resolve(ok(bindReport({ merged_project_files: ['.gitignore'] }))));
    const installTools = vi.fn(() => Promise.resolve(fail('timeout')));
    const dialog = await bindOnce({ bindProject, installTools });
    await waitFor(() => expect(installTools).toHaveBeenCalledTimes(1));
    // The bind's own result is still on screen; the failure is a toast beside it.
    expect(await within(dialog).findByText('.gitignore')).toBeInTheDocument();
    expect(within(dialog).queryByRole('alert')).not.toBeInTheDocument();
  });

  it('does not run the install when the bind failed', async () => {
    const bindProject = vi.fn(() => Promise.resolve(fail('exit')));
    const installTools = vi.fn(() => Promise.resolve(ok(toolsReport([]))));
    await bindOnce({ bindProject, installTools });
    await waitFor(() => expect(bindProject).toHaveBeenCalled());
    expect(installTools).not.toHaveBeenCalled();
  });
});
