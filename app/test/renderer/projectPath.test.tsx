// @vitest-environment jsdom
import './setup.js';
import '@testing-library/jest-dom/vitest';

import { act, cleanup, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { ProjectPath } from '../../src/renderer/screens/ProjectPath.js';
import { fakeBridge, installBridge } from './support.js';

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe('ProjectPath', () => {
  it('opens the folder through the api with the project id only', async () => {
    const bridge = fakeBridge();
    installBridge(bridge);
    render(<ProjectPath projectId="proj-1" path="/repo/project-1" />);
    await userEvent.click(screen.getByRole('button', { name: 'Open folder /repo/project-1' }));
    expect(bridge.openProjectFolder).toHaveBeenCalledWith('proj-1');
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  });

  it('shows the refusal when opening fails', async () => {
    installBridge(fakeBridge({ openProjectFolder: vi.fn(() => Promise.resolve({ ok: false as const, message: 'This project folder could not be found on disk.' })) }));
    render(<ProjectPath projectId="proj-1" path="/repo/project-1" />);
    await userEvent.click(screen.getByRole('button', { name: /Open folder/ }));
    expect(await screen.findByRole('alert')).toHaveTextContent('could not be found on disk');
  });

  it('copies the path and announces it', async () => {
    installBridge(fakeBridge());
    const user = userEvent.setup();
    render(<ProjectPath projectId="proj-1" path="/repo/project-1" />);
    await user.click(screen.getByRole('button', { name: 'Copy path' }));
    expect(await navigator.clipboard.readText()).toBe('/repo/project-1');
    expect(screen.getByRole('status')).toHaveTextContent('Path copied');
  });

  it('shows an alert when the call itself rejects', async () => {
    installBridge(fakeBridge({ openProjectFolder: vi.fn(() => Promise.reject(new Error('ipc gone'))) }));
    render(<ProjectPath projectId="proj-1" path="/repo/project-1" />);
    await userEvent.click(screen.getByRole('button', { name: /Open folder/ }));
    expect(await screen.findByRole('alert')).toHaveTextContent('The folder could not be opened.');
  });

  it('clears the copied and failed status after their timeouts', async () => {
    installBridge(fakeBridge());
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
      render(<ProjectPath projectId="proj-1" path="/repo/project-1" />);
      await user.click(screen.getByRole('button', { name: 'Copy path' }));
      expect(await screen.findByText('Path copied')).toBeInTheDocument();
      act(() => {
        vi.advanceTimersByTime(2100);
      });
      expect(screen.queryByText('Path copied')).not.toBeInTheDocument();
      vi.spyOn(navigator.clipboard, 'writeText').mockRejectedValue(new Error('denied'));
      await user.click(screen.getByRole('button', { name: 'Copy path' }));
      expect(await screen.findAllByText(/Copy failed/)).not.toHaveLength(0);
      act(() => {
        vi.advanceTimersByTime(2100);
      });
      expect(screen.getAllByText(/Copy failed/)).not.toHaveLength(0);
      act(() => {
        vi.advanceTimersByTime(3000);
      });
      expect(screen.queryByText(/Copy failed/)).not.toBeInTheDocument();
    } finally {
      vi.useRealTimers();
    }
  });

  it('says so when the clipboard is refused', async () => {
    installBridge(fakeBridge());
    const user = userEvent.setup();
    render(<ProjectPath projectId="proj-1" path="/repo/project-1" />);
    vi.spyOn(navigator.clipboard, 'writeText').mockRejectedValue(new Error('denied'));
    await user.click(screen.getByRole('button', { name: 'Copy path' }));
    expect((await screen.findAllByText(/Copy failed: clipboard unavailable/)).length).toBeGreaterThan(0);
  });
});
