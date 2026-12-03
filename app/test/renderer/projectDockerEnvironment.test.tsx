// @vitest-environment jsdom
/**
 * The Docker tab (ADR-0081, S53-S60, S72-S78): what it shows for each engine and stack state, which
 * controls are disabled and why, that logs are plain text, and that every action is a call on the
 * bridge (the CLI door) that carries a project id and nothing else about where to act.
 */
import './setup.js';
import '@testing-library/jest-dom/vitest';

import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { ProjectDockerEnvironment } from '../../src/renderer/screens/ProjectDockerEnvironment.js';
import type { OperationResult } from '../../src/shared/api.js';
import type { DockerEngine, DockerLogs, DockerStack, DockerStatus, DockerStatusAnswer } from '../../src/shared/api.js';
import { upRefusalMessage } from '../../src/renderer/docker/format.js';
import { toastFailure, toastInfo, toastPartialFailure, toastAnswer } from '../../src/renderer/toasts.js';
import { fail, fakeBridge, installBridge, ok, project } from './support.js';

vi.mock('../../src/renderer/toasts.js', async (importOriginal) => ({
  ...(await importOriginal<Record<string, unknown>>()),
  toastFailure: vi.fn(),
  toastInfo: vi.fn(),
  toastAnswer: vi.fn(),
  toastPartialFailure: vi.fn(),
}));

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.mocked(toastFailure).mockClear();
  vi.mocked(toastInfo).mockClear();
  vi.mocked(toastAnswer).mockClear();
  vi.mocked(toastPartialFailure).mockClear();
});

const ENGINE: DockerEngine = {
  available: true,
  reason: null,
  product: 'docker-desktop',
  context: 'desktop-linux',
  endpoint: null,
  remote: false,
  server_version: '27.3',
  compose_version: '2.29',
};

function stack(overrides: Partial<DockerStack> = {}): DockerStack {
  return {
    project: 'app',
    working_dir: '/p',
    worktree: null,
    isolated: false,
    orphan: false,
    shared_name: false,
    config_files: ['/p/compose.yaml'],
    services: [
      {
        service: 'web',
        container: 'app-web-1',
        state: 'running',
        health: 'healthy',
        started_at: null,
        uptime_seconds: 125,
        ports: [
          { host_ip: '127.0.0.1', host_ips: ['127.0.0.1'], host_port: 8080, container_port: 80, protocol: 'tcp', all_interfaces: false, url: 'http://localhost:8080' },
          { host_ip: '0.0.0.0', host_ips: ['0.0.0.0'], host_port: 5432, container_port: 5432, protocol: 'tcp', all_interfaces: true, url: null },
        ],
      },
    ],
    ...overrides,
  };
}

const orphan = (name = 'old_wt', overrides: Partial<DockerStack> = {}) => stack({ project: name, orphan: true, worktree: `/gone/${name}`, ...overrides });

function answer(status: Partial<DockerStatus> = {}, hasCompose: boolean | null = true): DockerStatusAnswer {
  return {
    status: { engine: ENGINE, stacks: [stack()], orphans: [], warnings: [], ...status },
    project: hasCompose === null ? null : { has_compose: hasCompose, files_source: hasCompose ? ('root' as const) : ('none' as const), mapped_files: [], mapping_error: null, candidates: [], files_in_use: [], root_file: null },
  };
}

function logs(lines: string[], overrides: Partial<DockerLogs> = {}): DockerLogs {
  return { engine: ENGINE, project: 'app', service: 'web', tail: 200, tail_capped: false, errors_only: false, lines, truncated: false, redactions: 0, ...overrides };
}

async function open(status: DockerStatusAnswer, overrides: Parameters<typeof fakeBridge>[0] = {}) {
  const bridge = fakeBridge({ dockerStatus: vi.fn(() => Promise.resolve(ok(status))), ...overrides });
  installBridge(bridge);
  render(<ProjectDockerEnvironment project={project()} active onRunningChange={vi.fn()} />);
  const user = userEvent.setup();
  await screen.findByRole('heading', { name: /^(Stacks|This project doesn't use Docker)$/ });
  return { bridge, user };
}

const stopButton = () => screen.getByRole('button', { name: /^Stop/ });
const cleanButton = () => screen.getByRole('button', { name: /^Clean orphans/ });
const upButton = (name = 'app') => screen.getByRole('button', { name: new RegExp(`^Up ${name}`) });
const downButton = (name = 'app') => screen.getByRole('button', { name: new RegExp(`^Down ${name}`) });
const noStackUp = () => screen.getByRole('button', { name: /^Up this project's stack/ });

/** A stack whose service is not running, so Up is allowed. */
function stopped(overrides: Partial<DockerStack> = {}): DockerStack {
  const base = stack();
  return stack({ services: [{ ...base.services[0]!, state: 'exited', ports: [], uptime_seconds: null }], ...overrides });
}

describe('what is shown', () => {
  it('[spec:docker-integration#S53] loads the status of the registered project id and lists the stack and its services', async () => {
    const { bridge } = await open(answer());
    expect(bridge.dockerStatus).toHaveBeenCalledWith('proj-1', true);
    expect(screen.getByText('Docker Desktop · context "desktop-linux" · Docker 27.3 · Compose 2.29')).toBeInTheDocument();
    expect(screen.getByText('app')).toBeInTheDocument();
    expect(screen.getByText('This checkout')).toBeInTheDocument();
    expect(screen.getByText('web')).toBeInTheDocument();
    expect(screen.getByText('running')).toBeInTheDocument();
    expect(screen.getByText('healthy')).toBeInTheDocument();
    expect(screen.getByText('2m')).toBeInTheDocument();
    expect(bridge.dockerUsage).toHaveBeenCalledWith('proj-1');
  });

  it('[spec:docker-integration#S53] marks worktree, isolated and shared-name stacks', async () => {
    await open(answer({ stacks: [stack(), stack({ project: 'wt', worktree: '/wt', isolated: true, shared_name: true })] }));
    expect(screen.getByText('Worktree')).toBeInTheDocument();
    expect(screen.getByText('Isolated')).toBeInTheDocument();
    expect(screen.getByText('Shared name')).toBeInTheDocument();
  });

  it('[spec:docker-integration#S53] says the project does not use Docker when has_compose is false', async () => {
    await open(answer({ stacks: [] }, false));
    expect(screen.getByRole('heading', { name: "This project doesn't use Docker" })).toBeInTheDocument();
    expect(screen.queryByText('No stack exists for this project')).not.toBeInTheDocument();
  });

  it('[spec:docker-integration#S53] says no stack exists, with an Up button, when there is a compose file or when it is unknown', async () => {
    await open(answer({ stacks: [] }, true));
    expect(screen.getByText('No stack exists for this project')).toBeInTheDocument();
    cleanup();
    await open(answer({ stacks: [] }, null));
    expect(screen.getByText('No stack exists for this project')).toBeInTheDocument();
  });

  it('[spec:docker-integration#S53] explains an unavailable engine with its reason and shows no stacks', async () => {
    await open(answer({ engine: { ...ENGINE, available: false, reason: 'daemon_down' }, stacks: [] }, null));
    expect(screen.getByText('Docker is not running')).toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: 'Disk usage' })).not.toBeInTheDocument();
    expect(stopButton()).toBeDisabled();
    expect(cleanButton()).toBeDisabled();
  });

  it('[spec:docker-integration#S53] shows the usage card with sizes, and keeps a usage failure inside the card', async () => {
    const usage = {
      engine: ENGINE,
      mode: 'fast' as const,
      projects: [{ containers_bytes: 2048, images_bytes: 1024 ** 3, volumes_bytes: null, volumes_count: 3, reclaimable_bytes: null }],
      unattributed: { containers_bytes: null, images_bytes: null, volumes_bytes: null, build_cache_bytes: null },
      totals: { containers_bytes: null, images_bytes: null, volumes_bytes: null, build_cache_bytes: null, reclaimable_bytes: null },
    };
    await open(answer(), { dockerUsage: vi.fn(() => Promise.resolve(ok(usage))) });
    expect(await screen.findByText('1.0 GB')).toBeInTheDocument();
    cleanup();
    await open(answer(), { dockerUsage: vi.fn(() => Promise.resolve(fail('usage failed'))) });
    expect(await screen.findByText(/usage failed/)).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Stacks' })).toBeInTheDocument();
  });

  it('[spec:docker-integration#S53] shows the failure and a retry when the status cannot be read', async () => {
    const dockerStatus = vi.fn().mockResolvedValueOnce(fail('no cli')).mockResolvedValue(ok(answer()));
    installBridge(fakeBridge({ dockerStatus }));
    render(<ProjectDockerEnvironment project={project()} active onRunningChange={vi.fn()} />);
    const user = userEvent.setup();
    expect(await screen.findByText(/no cli/)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Try again' }));
    expect(await screen.findByRole('heading', { name: 'Stacks' })).toBeInTheDocument();
  });
});

describe('disk usage that is not measured', () => {
  const usage = {
    engine: ENGINE,
    mode: 'fast' as const,
    projects: [{ containers_bytes: 2048, images_bytes: 1024 ** 3, volumes_bytes: null, volumes_count: 3, reclaimable_bytes: null }],
    unattributed: { containers_bytes: 0, images_bytes: null, volumes_bytes: null, build_cache_bytes: null },
    totals: { containers_bytes: null, images_bytes: 5, volumes_bytes: null, build_cache_bytes: null, reclaimable_bytes: null },
  };

  it('[spec:docker-integration#S73] renders a null size as Not measured, never as zero, and counts the volumes', async () => {
    await open(answer(), { dockerUsage: vi.fn(() => Promise.resolve(ok(usage))) });
    expect(await screen.findByText('1.0 GB')).toBeInTheDocument();
    expect(screen.getByText('2.0 KB')).toBeInTheDocument();
    expect(screen.getByText(/3 volumes,/)).toBeInTheDocument();
    expect(screen.getByText('size not measured')).toBeInTheDocument();
    expect(screen.getAllByText('Not measured')).toHaveLength(1);
    expect(screen.getByText('Images built by Compose')).toBeInTheDocument();
  });

  it('[spec:docker-integration#S102] shows only this project, never the unattributed or engine-wide sizes', async () => {
    await open(answer(), { dockerUsage: vi.fn(() => Promise.resolve(ok(usage))) });
    await screen.findByText('1.0 GB');
    expect(screen.getByText('This project')).toBeInTheDocument();
    expect(screen.queryByText('Not attributed to any project')).not.toBeInTheDocument();
    expect(screen.queryByText('Total on this Docker engine')).not.toBeInTheDocument();
    expect(screen.queryByText('Build cache')).not.toBeInTheDocument();
    expect(screen.queryByText('0 B')).not.toBeInTheDocument();
    expect(screen.queryByText('5 B')).not.toBeInTheDocument();
  });

  it('[spec:docker-integration#S73] explains the fast mode and points to --full in the agent session; the app never asks for it', async () => {
    const { bridge } = await open(answer(), { dockerUsage: vi.fn(() => Promise.resolve(ok(usage))) });
    expect(await screen.findByText(/are not measured here/)).toBeInTheDocument();
    expect(screen.getByText(/devteam docker usage --full/)).toBeInTheDocument();
    expect(vi.mocked(bridge.dockerUsage).mock.calls.every((call) => call.length === 1)).toBe(true);
  });

  it('[spec:docker-integration#S73] shows no fast-mode note when the CLI measured everything', async () => {
    await open(answer(), { dockerUsage: vi.fn(() => Promise.resolve(ok({ ...usage, mode: 'full' as const }))) });
    await screen.findByText('1.0 GB');
    expect(screen.queryByText(/are not measured here/)).not.toBeInTheDocument();
  });
});

describe('Up and Down', () => {
  it('[spec:docker-integration#S76] shows Up and Down on every card, worktree stacks included, and sends only the stack name', async () => {
    const wt = stopped({ project: 'wt_stack', worktree: '/wt' });
    const { bridge, user } = await open(answer({ stacks: [stopped(), wt] }));
    expect(upButton('wt_stack')).toBeEnabled();
    expect(downButton('wt_stack')).toBeEnabled();
    await user.click(upButton('wt_stack'));
    await waitFor(() => expect(bridge.dockerUp).toHaveBeenCalledWith('proj-1', 'wt_stack', expect.any(String)));
    await user.click(downButton());
    await waitFor(() => expect(bridge.dockerDown).toHaveBeenCalledWith('proj-1', 'app', expect.any(String)));
    expect(JSON.stringify([...vi.mocked(bridge.dockerUp).mock.calls, ...vi.mocked(bridge.dockerDown).mock.calls])).not.toMatch(/\/wt|compose\.yaml|working/);
  });

  it('[spec:docker-integration#S76] a cancelled dialog changes nothing: no toast, no reload', async () => {
    const { bridge, user } = await open(answer({ stacks: [stopped()] }));
    await user.click(upButton());
    await waitFor(() => expect(bridge.dockerUp).toHaveBeenCalled());
    await user.click(downButton());
    await waitFor(() => expect(bridge.dockerDown).toHaveBeenCalled());
    expect(bridge.dockerStatus).toHaveBeenCalledTimes(1);
    for (const toast of [toastAnswer, toastInfo, toastFailure, toastPartialFailure]) expect(toast).not.toHaveBeenCalled();
  });

  it('[spec:docker-integration#S76] Up reports the started services and reloads the status and usage', async () => {
    const body = { engine: ENGINE, applied: true, project: 'app', new_stack: false, working_dir: '/p', worktree: null, config_files: ['/p/compose.yaml'], services: [], risks: [], config_digest: 'a'.repeat(64), included_files: [], started: ['web'], failed: [] };
    const { bridge, user } = await open(answer({ stacks: [stopped()] }), { dockerUp: vi.fn(() => Promise.resolve(ok({ outcome: 'done' as const, body }))) });
    await user.click(upButton());
    await waitFor(() => expect(bridge.dockerStatus).toHaveBeenCalledTimes(2));
    expect(toastAnswer).toHaveBeenCalledWith({ ok: true }, 'Started app: 1 service running.', '', 'docker-up');
    await waitFor(() => expect(bridge.dockerUsage).toHaveBeenCalledTimes(2));
  });

  it('[spec:docker-integration#S76] Down reports that volumes were kept', async () => {
    const body = { engine: ENGINE, project: 'app', working_dir: '/p', worktree: null, config_files: ['/p/compose.yaml'], stopped: ['web'], failed: [], volumes_kept: true };
    const { bridge, user } = await open(answer(), { dockerDown: vi.fn(() => Promise.resolve(ok({ outcome: 'done' as const, body }))) });
    await user.click(downButton());
    await waitFor(() => expect(bridge.dockerStatus).toHaveBeenCalledTimes(2));
    expect(toastAnswer).toHaveBeenCalledWith({ ok: true }, 'Brought app down. Volumes were kept.', '', 'docker-down');
  });

  it('[spec:docker-integration#S76] a partial failure and a refusal show their toasts and reload so the tab reflects the new state', async () => {
    const failedBody = { engine: ENGINE, applied: true, project: 'app', new_stack: false, working_dir: '/p', worktree: null, config_files: [], services: [], risks: [], config_digest: 'a'.repeat(64), included_files: [], started: [], failed: [{ project: 'app', kind: 'stack', name: 'app', reason: 'timeout' }] };
    const first = await open(answer({ stacks: [stopped()] }), { dockerUp: vi.fn(() => Promise.resolve(ok({ outcome: 'done' as const, body: failedBody }))) });
    await first.user.click(upButton());
    await waitFor(() => expect(toastPartialFailure).toHaveBeenCalledWith('app did not start', 'app: timeout'));
    cleanup();
    const second = await open(answer(), { dockerDown: vi.fn(() => Promise.resolve(fail('remote context'))) });
    await second.user.click(downButton());
    await waitFor(() => expect(toastFailure).toHaveBeenCalled());
    expect(vi.mocked(toastFailure).mock.calls[0]![1]).toBe('docker-down');
    await waitFor(() => expect(second.bridge.dockerStatus).toHaveBeenCalledTimes(2));
  });

  it('[spec:docker-integration#S80] [spec:docker-integration#S81] [spec:docker-integration#S83] tells the user why an Up was refused', async () => {
    const cases: readonly { readonly reason: string; readonly details: Record<string, unknown>; readonly text: RegExp }[] = [
      { reason: 'shared_project_name', details: { cause: 'checkout' }, text: /Another checkout resolves to the same/ },
      { reason: 'shared_project_name', details: { cause: 'containers' }, text: /Another checkout has containers/ },
      { reason: 'worktree_not_started', details: {}, text: /no stack yet/ },
      { reason: 'remote_include', details: { references: ['oci://x'] }, text: /remote file/ },
    ];
    for (const { reason, details, text } of cases) {
      vi.mocked(toastFailure).mockClear();
      const { user } = await open(answer({ stacks: [stopped()] }), { dockerUp: vi.fn(() => Promise.resolve(fail('cli words', { kind: 'conflict', exitCode: 3, reason, details }))) });
      await user.click(upButton());
      await waitFor(() => expect(toastFailure).toHaveBeenCalled());
      const shown = vi.mocked(toastFailure).mock.calls[0]![0].message;
      expect(shown).toMatch(text);
      cleanup();
    }
  });

  it('[spec:docker-integration#S82] tells the user the configuration changed after the preview', async () => {
    const { user } = await open(answer({ stacks: [stopped()] }), { dockerUp: vi.fn(() => Promise.resolve(fail('cli words', { kind: 'conflict', exitCode: 4, reason: 'config_changed' }))) });
    await user.click(upButton());
    await waitFor(() => expect(toastFailure).toHaveBeenCalled());
    expect(vi.mocked(toastFailure).mock.calls[0]![0]).toMatchObject({ message: 'The configuration changed after the preview, so nothing was started. Try again.' });
    expect(upRefusalMessage('expect_required', undefined, 'x')).toMatch(/Update devteam/);
    expect(upRefusalMessage('other', undefined, 'kept')).toBe('kept');
    expect(upRefusalMessage('shared_project_name', undefined, 'main words')).toBe('main words');
  });

  it('[spec:docker-integration#S76] gives the buttons names that contain their visible text', async () => {
    await open(answer({ stacks: [stopped()] }));
    expect(upButton()).toHaveAccessibleName('Up app');
    expect(downButton()).toHaveAccessibleName('Down app');
  });

  it('[spec:docker-integration#S76] places focus on the stack\'s Down only once the reload has landed, not while it is pending', async () => {
    const body = { engine: ENGINE, applied: true, project: 'app', new_stack: false, working_dir: '/p', worktree: null, config_files: ['/p/compose.yaml'], services: [], risks: [], config_digest: 'a'.repeat(64), included_files: [], started: ['web'], failed: [] };
    let release: (value: OperationResult<DockerStatusAnswer>) => void = () => undefined;
    let calls = 0;
    const { bridge, user } = await open(answer({ stacks: [stopped()] }), {
      dockerStatus: vi.fn(() => {
        calls += 1;
        if (calls === 1) return Promise.resolve(ok(answer({ stacks: [stopped()] })));
        return new Promise<OperationResult<DockerStatusAnswer>>((resolve) => {
          release = resolve;
        });
      }),
      dockerUp: vi.fn(() => Promise.resolve(ok({ outcome: 'done' as const, body }))),
    });
    await user.click(upButton());
    await waitFor(() => expect(bridge.dockerStatus).toHaveBeenCalledTimes(2));
    await new Promise((resolve) => window.setTimeout(resolve, 30));
    expect(downButton()).not.toHaveFocus();
    await act(async () => {
      release(ok(answer()));
      await Promise.resolve();
    });
    await waitFor(() => expect(upButton()).toBeDisabled());
    await waitFor(() => expect(downButton()).toHaveFocus());
  });

  it('[spec:docker-integration#S76] places focus on the tab heading after the last Down, once the reload has landed', async () => {
    const body = { engine: ENGINE, project: 'app', working_dir: '/p', worktree: null, config_files: ['/p/compose.yaml'], stopped: ['web'], failed: [], volumes_kept: true };
    let release: (value: OperationResult<DockerStatusAnswer>) => void = () => undefined;
    let calls = 0;
    const { bridge, user } = await open(answer(), {
      dockerStatus: vi.fn(() => {
        calls += 1;
        if (calls === 1) return Promise.resolve(ok(answer()));
        return new Promise<OperationResult<DockerStatusAnswer>>((resolve) => {
          release = resolve;
        });
      }),
      dockerDown: vi.fn(() => Promise.resolve(ok({ outcome: 'done' as const, body }))),
    });
    await user.click(downButton());
    await waitFor(() => expect(bridge.dockerStatus).toHaveBeenCalledTimes(2));
    await new Promise((resolve) => window.setTimeout(resolve, 30));
    expect(screen.getByRole('heading', { name: 'Stacks' })).not.toHaveFocus();
    await act(async () => {
      release(ok(answer({ stacks: [] }, false)));
      await Promise.resolve();
    });
    await waitFor(() => expect(screen.getByRole('heading', { name: "This project doesn't use Docker" })).toHaveFocus());
  });

  it('[spec:docker-integration#S76] returns focus to the button that opened a dialog that was cancelled', async () => {
    const { bridge, user } = await open(answer({ stacks: [stopped()] }));
    await user.click(upButton());
    await waitFor(() => expect(bridge.dockerUp).toHaveBeenCalled());
    await waitFor(() => expect(upButton()).toHaveFocus());
    expect(bridge.dockerStatus).toHaveBeenCalledTimes(1);
  });

  it('[spec:docker-integration#S77] offers an Up button, not the agent-session text alone, when there is no stack', async () => {
    const { bridge, user } = await open(answer({ stacks: [] }, true));
    expect(screen.getByText('No stack exists for this project')).toBeInTheDocument();
    expect(screen.getByText('/devteam:up')).toBeInTheDocument();
    expect(noStackUp()).toBeEnabled();
    await user.click(noStackUp());
    await waitFor(() => expect(bridge.dockerUp).toHaveBeenCalledWith('proj-1', null, expect.any(String)));
  });

  it('[spec:docker-integration#S77] offers no Up when the project has no compose file', async () => {
    await open(answer({ stacks: [] }, false));
    expect(screen.queryByRole('button', { name: /^Up this project's stack/ })).not.toBeInTheDocument();
  });

  it('[spec:docker-integration#S78] disables Up when every service runs and says so, but leaves Down enabled', async () => {
    await open(answer());
    expect(upButton()).toBeDisabled();
    expect(upButton()).toHaveAccessibleName('Up app — disabled: All services are running.');
    expect(screen.getByText('All services are running.')).toBeInTheDocument();
    expect(downButton()).toBeEnabled();
  });

  it('[spec:docker-integration#S78] disables both for a shared name and for a stack folder with no compose file, with the reason as text', async () => {
    await open(answer({ stacks: [stopped({ shared_name: true })] }));
    expect(upButton()).toBeDisabled();
    expect(downButton()).toBeDisabled();
    expect(screen.getByText('Disabled: another checkout uses this compose project name.')).toBeInTheDocument();
    cleanup();
    await open(answer({ stacks: [stopped({ config_files: [] })] }));
    expect(upButton()).toBeDisabled();
    expect(downButton()).toBeDisabled();
    expect(screen.getByText("Disabled: no compose file was found in this stack's folder.")).toBeInTheDocument();
  });

  it('[spec:docker-integration#S78] disables Up and Down for a remote context and a missing Compose, never calling the bridge', async () => {
    const { bridge, user } = await open(answer({ engine: { ...ENGINE, remote: true }, stacks: [stopped()] }));
    expect(upButton()).toBeDisabled();
    expect(downButton()).toBeDisabled();
    expect(screen.getAllByText('Disabled: this project uses a remote Docker context.').length).toBeGreaterThan(0);
    await user.click(upButton());
    await user.click(downButton());
    expect(bridge.dockerUp).not.toHaveBeenCalled();
    expect(bridge.dockerDown).not.toHaveBeenCalled();
    cleanup();
    await open(answer({ engine: { ...ENGINE, compose_version: null }, stacks: [stopped()] }));
    expect(upButton()).toBeDisabled();
    expect(screen.getAllByText('Disabled: Docker Compose v2 was not found.').length).toBeGreaterThan(0);
    cleanup();
    await open(answer({ engine: { ...ENGINE, remote: true }, stacks: [] }, true));
    expect(noStackUp()).toBeDisabled();
  });

  it('[spec:docker-integration#S78] disables every action while one runs, and only the running button shows its label', async () => {
    let release: () => void = () => undefined;
    const pending = new Promise<ReturnType<typeof ok<{ outcome: 'cancelled' }>>>((resolve) => {
      release = () => resolve(ok({ outcome: 'cancelled' as const }));
    });
    const onRunningChange = vi.fn();
    installBridge(fakeBridge({ dockerStatus: vi.fn(() => Promise.resolve(ok(answer({ stacks: [stopped(), stopped({ project: 'wt_stack', worktree: '/wt' })], orphans: [orphan()] })))), dockerUp: vi.fn(() => pending) }));
    render(<ProjectDockerEnvironment project={project()} active onRunningChange={onRunningChange} />);
    const user = userEvent.setup();
    await screen.findByRole('heading', { name: 'Stacks' });
    await user.click(upButton());
    expect((await screen.findByText('Starting…')).closest('button')).toBeDisabled();
    expect(screen.getAllByText('Starting…')).toHaveLength(1);
    for (const button of [stopButton(), cleanButton(), downButton(), downButton('wt_stack'), upButton('wt_stack')]) expect(button).toBeDisabled();
    expect(onRunningChange).toHaveBeenLastCalledWith(1);
    release();
    await waitFor(() => expect(upButton()).toBeEnabled());
    await waitFor(() => expect(onRunningChange).toHaveBeenLastCalledWith(0));
  });

  it('[spec:docker-integration#S76] names no build, restart or run control: Up and Down are the only lifecycle buttons', async () => {
    await open(answer({ stacks: [stopped()] }));
    for (const name of [/restart/i, /^build/i, /^run/i, /recreate/i, /pull/i]) expect(screen.queryByRole('button', { name })).not.toBeInTheDocument();
  });
});

describe('disabled controls', () => {
  it('[spec:docker-integration#S59] disables Stop with its reason for a remote context, a shared name and nothing running', async () => {
    await open(answer({ engine: { ...ENGINE, remote: true } }));
    expect(stopButton()).toBeDisabled();
    expect(screen.getAllByText('Disabled: this project uses a remote Docker context.').length).toBeGreaterThan(0);
    cleanup();
    await open(answer({ stacks: [stack({ shared_name: true })] }));
    expect(stopButton()).toBeDisabled();
    expect(screen.getAllByText(/another checkout uses this compose project name/).length).toBeGreaterThan(0);
    cleanup();
    await open(answer({ stacks: [] }));
    expect(stopButton()).toBeDisabled();
  });

  it('[spec:docker-integration#S59] disables Clean for a remote context and when every orphan shares its name, and warns about the remote context', async () => {
    await open(answer({ engine: { ...ENGINE, remote: true }, orphans: [orphan()] }));
    expect(cleanButton()).toBeDisabled();
    expect(screen.getByText('Remote Docker context')).toBeInTheDocument();
    cleanup();
    await open(answer({ orphans: [orphan('a', { shared_name: true })] }));
    expect(cleanButton()).toBeDisabled();
    expect(screen.getByText('Will be skipped')).toBeInTheDocument();
  });

  it('[spec:docker-integration#S59] never calls the bridge from a disabled Stop or Clean', async () => {
    const { bridge, user } = await open(answer({ engine: { ...ENGINE, remote: true }, orphans: [orphan()] }));
    await user.click(stopButton());
    await user.click(cleanButton());
    expect(bridge.dockerStop).not.toHaveBeenCalled();
    expect(bridge.dockerCleanOrphans).not.toHaveBeenCalled();
  });
});

describe('Stop and Clean orphans go through the bridge', () => {
  it('[spec:docker-integration#S56] [spec:docker-integration#S60] Stop sends only the project id and does not reload after a cancelled dialog', async () => {
    const { bridge, user } = await open(answer());
    await user.click(stopButton());
    await waitFor(() => expect(bridge.dockerStop).toHaveBeenCalledWith('proj-1'));
    expect(vi.mocked(bridge.dockerStop).mock.calls[0]).toEqual(['proj-1']);
    expect(bridge.dockerStatus).toHaveBeenCalledTimes(1);
  });

  it('[spec:docker-integration#S56] Stop reloads the status once the stop is done', async () => {
    const done = { outcome: 'done' as const, body: { engine: ENGINE, stopped: [{ project: 'app', services: 1 }], failed: [], volumes_kept: true, nothing_running: false } };
    const { bridge, user } = await open(answer(), { dockerStop: vi.fn(() => Promise.resolve(ok(done))) });
    await user.click(stopButton());
    await waitFor(() => expect(bridge.dockerStatus).toHaveBeenCalledTimes(2));
  });

  it('[spec:docker-integration#S57] Clean sends the project id and the volumes choice, defaulting to keeping volumes', async () => {
    const { bridge, user } = await open(answer({ orphans: [orphan()] }));
    await user.click(cleanButton());
    await waitFor(() => expect(bridge.dockerCleanOrphans).toHaveBeenCalledWith('proj-1', false));
    await user.click(screen.getByRole('checkbox', { name: 'Also remove volumes' }));
    await user.click(cleanButton());
    await waitFor(() => expect(bridge.dockerCleanOrphans).toHaveBeenLastCalledWith('proj-1', true));
  });

  it('[spec:docker-integration#S57] names the orphan stacks but passes no project name or path to the bridge', async () => {
    const { bridge, user } = await open(answer({ orphans: [orphan('old_a'), orphan('old_b')] }));
    expect(screen.getByText('old_a')).toBeInTheDocument();
    expect(screen.getByText('old_b')).toBeInTheDocument();
    await user.click(cleanButton());
    await waitFor(() => expect(bridge.dockerCleanOrphans).toHaveBeenCalled());
    expect(JSON.stringify(vi.mocked(bridge.dockerCleanOrphans).mock.calls)).not.toMatch(/old_a|old_b|\/gone/);
  });

  it('[spec:docker-integration#S59] disables both actions while one is running', async () => {
    let release: () => void = () => undefined;
    const pending = new Promise<ReturnType<typeof ok<{ outcome: 'cancelled' }>>>((resolve) => {
      release = () => resolve(ok({ outcome: 'cancelled' as const }));
    });
    const onRunningChange = vi.fn();
    installBridge(fakeBridge({ dockerStatus: vi.fn(() => Promise.resolve(ok(answer({ orphans: [orphan()] })))), dockerStop: vi.fn(() => pending) }));
    render(<ProjectDockerEnvironment project={project()} active onRunningChange={onRunningChange} />);
    const user = userEvent.setup();
    await screen.findByRole('heading', { name: 'Stacks' });
    await user.click(stopButton());
    expect(await screen.findByRole('button', { name: /Stopping/ })).toBeDisabled();
    expect(cleanButton()).toBeDisabled();
    expect(onRunningChange).toHaveBeenLastCalledWith(1);
    release();
    await waitFor(() => expect(stopButton()).toBeEnabled());
  });
});

describe('ports', () => {
  it('[spec:docker-integration#S54] makes a loopback TCP port a button that asks main to open it by service and port', async () => {
    const { bridge, user } = await open(answer());
    await user.click(screen.getByRole('button', { name: /Open localhost:8080 in your browser/ }));
    expect(bridge.dockerOpenPort).toHaveBeenCalledWith('proj-1', 'web', 8080);
    expect(document.querySelector('a[href]')).toBeNull();
  });

  it('[spec:docker-integration#S54] shows a port without a url as plain text, never a link', async () => {
    await open(answer());
    expect(screen.getByText('5432/tcp')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /5432/ })).not.toBeInTheDocument();
  });

  it('[spec:docker-integration#S54] shows a non-TCP port as plain text even when it carries a url', async () => {
    const base = stack();
    const udp = stack({ services: [{ ...base.services[0]!, ports: [{ host_ip: null, host_ips: [], host_port: 53, container_port: 53, protocol: 'udp', all_interfaces: false, url: 'http://localhost:53' }] }] });
    await open(answer({ stacks: [udp] }));
    expect(screen.getByText('53/udp')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /53/ })).not.toBeInTheDocument();
  });

  it('[spec:docker-integration#S54] keeps the link of a web port bound on all interfaces and flags it', async () => {
    const base = stack();
    const wide = stack({ services: [{ ...base.services[0]!, ports: [{ host_ip: '0.0.0.0', host_ips: ['0.0.0.0'], host_port: 8080, container_port: 80, protocol: 'tcp', all_interfaces: true, url: 'http://localhost:8080' }] }] });
    await open(answer({ stacks: [wide] }));
    expect(screen.getByRole('button', { name: /Open localhost:8080/ })).toBeInTheDocument();
    expect(screen.getByText('All interfaces')).toBeInTheDocument();
  });

  it('[spec:docker-integration#S2] [spec:docker-integration#S54] flags a non-web port bound on all interfaces without making it a link', async () => {
    const base = stack();
    const wide = stack({ services: [{ ...base.services[0]!, ports: [{ host_ip: '0.0.0.0', host_ips: ['0.0.0.0'], host_port: 5432, container_port: 5432, protocol: 'tcp', all_interfaces: true, url: null }] }] });
    await open(answer({ stacks: [wide] }));
    expect(screen.getByText('5432/tcp')).toBeInTheDocument();
    expect(screen.getByText('All interfaces')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /5432/ })).not.toBeInTheDocument();
  });

  it('[spec:docker-integration#S54] builds the link text from host_port and never from the url the CLI gave', async () => {
    const base = stack();
    const hostile = stack({ services: [{ ...base.services[0]!, ports: [{ host_ip: null, host_ips: [], host_port: 8080, container_port: 80, protocol: 'tcp', all_interfaces: false, url: 'http://evil.example/phish' }] }] });
    const { bridge, user } = await open(answer({ stacks: [hostile] }));
    expect(screen.queryByText(/evil\.example/)).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /Open localhost:8080/ }));
    expect(JSON.stringify(vi.mocked(bridge.dockerOpenPort).mock.calls)).not.toMatch(/evil/);
  });
});

describe('merged ports', () => {
  it('[spec:docker-integration#S72] renders one row per published port even when it is bound on both address families', async () => {
    const base = stack();
    const merged = stack({
      services: [{ ...base.services[0]!, ports: [{ host_ip: '0.0.0.0', host_ips: ['0.0.0.0', '::'], host_port: 8080, container_port: 80, protocol: 'tcp', all_interfaces: true, url: 'http://localhost:8080' }] }],
    });
    await open(answer({ stacks: [merged] }));
    expect(screen.getAllByRole('button', { name: /Open localhost:8080/ })).toHaveLength(1);
    expect(screen.getAllByText('All interfaces')).toHaveLength(1);
    expect(screen.getByTitle('Bound on 0.0.0.0, ::')).toBeInTheDocument();
  });
});

describe('logs', () => {
  const HOSTILE = ['<script>window.__pwned = 1</script>', '\u001b[31mred\u001b[0m <img src=x onerror="window.__pwned=2">', '**bold** [link](http://x)'];

  it('[spec:docker-integration#S55] opens the logs of a service of this checkout through the bridge with a service name and a tail', async () => {
    const { bridge, user } = await open(answer(), { dockerLogs: vi.fn(() => Promise.resolve(ok(logs(['listening on 80'])))) });
    await user.click(screen.getByRole('button', { name: 'Show logs for web' }));
    expect(await screen.findByText('listening on 80')).toBeInTheDocument();
    expect(bridge.dockerLogs).toHaveBeenCalledWith('proj-1', 'web', 200, false);
  });

  it('[spec:docker-integration#S55] renders log lines as plain text: markup and ANSI escapes are text, never elements', async () => {
    const { user } = await open(answer(), { dockerLogs: vi.fn(() => Promise.resolve(ok(logs(HOSTILE)))) });
    await user.click(screen.getByRole('button', { name: 'Show logs for web' }));
    const region = await screen.findByRole('region', { name: 'Logs of web' });
    expect(region.textContent).toBe(HOSTILE.join('\n'));
    expect(region.children).toHaveLength(0);
    expect(region.querySelector('script, img, a, strong')).toBeNull();
    expect((window as unknown as { __pwned?: number }).__pwned).toBeUndefined();
    expect(region.tagName).toBe('PRE');
  });

  it('[spec:docker-integration#S55] re-reads with the chosen tail and the errors-only switch', async () => {
    const { bridge, user } = await open(answer(), { dockerLogs: vi.fn(() => Promise.resolve(ok(logs(['a'])))) });
    await user.click(screen.getByRole('button', { name: 'Show logs for web' }));
    await screen.findByText('a');
    await user.selectOptions(screen.getByLabelText('Last lines'), '2000');
    await waitFor(() => expect(bridge.dockerLogs).toHaveBeenLastCalledWith('proj-1', 'web', 2000, false));
    await user.click(screen.getByRole('switch', { name: 'Errors only' }));
    await waitFor(() => expect(bridge.dockerLogs).toHaveBeenLastCalledWith('proj-1', 'web', 2000, true));
  });

  it('[spec:docker-integration#S55] shows an empty state, a redaction count and the stale-service message', async () => {
    const { user } = await open(answer(), { dockerLogs: vi.fn(() => Promise.resolve(ok(logs([], { redactions: 3 })))) });
    await user.click(screen.getByRole('button', { name: 'Show logs for web' }));
    expect(await screen.findByText('No log lines.')).toBeInTheDocument();
    expect(screen.getByText(/3 values hidden/)).toBeInTheDocument();
    cleanup();
    const stale = await open(answer(), { dockerLogs: vi.fn(() => Promise.resolve(fail('boom', { reason: 'unknown_service' }))) });
    await stale.user.click(screen.getByRole('button', { name: 'Show logs for web' }));
    expect(await screen.findByText(/no longer in the stack/)).toBeInTheDocument();
  });

  it('[spec:docker-integration#S55] offers no Logs button for a worktree stack', async () => {
    await open(answer({ stacks: [stack({ project: 'wt', worktree: '/wt' })] }));
    expect(screen.queryByRole('button', { name: /Show logs for/ })).not.toBeInTheDocument();
    const row = screen.getByText('web').closest('tr') as HTMLElement;
    expect(within(row).getByLabelText(/Logs are available for this checkout/)).toBeInTheDocument();
  });
});

describe('auto-refresh and running reports', () => {
  const TICK = 10_000;

  async function openWithTimers(overrides: Parameters<typeof fakeBridge>[0] = {}, props: { active?: boolean; onRunningChange?: (n: number) => void } = {}) {
    const bridge = fakeBridge({ dockerStatus: vi.fn(() => Promise.resolve(ok(answer()))), ...overrides });
    installBridge(bridge);
    const onRunningChange = props.onRunningChange ?? vi.fn();
    const view = render(<ProjectDockerEnvironment project={project()} active={props.active ?? true} onRunningChange={onRunningChange} />);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(0);
    });
    return { bridge, view, onRunningChange };
  }

  const setHidden = (hidden: boolean) => {
    Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => (hidden ? 'hidden' : 'visible') });
    act(() => {
      document.dispatchEvent(new Event('visibilitychange'));
    });
  };

  beforeEach(() => {
    vi.useFakeTimers();
  });
  afterEach(() => {
    setHidden(false);
    vi.useRealTimers();
  });

  it('[spec:docker-integration#S53] reads the status again every 10 seconds while the tab is shown and visible', async () => {
    const { bridge } = await openWithTimers();
    expect(bridge.dockerStatus).toHaveBeenCalledTimes(1);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(TICK);
    });
    expect(bridge.dockerStatus).toHaveBeenCalledTimes(2);
  });

  it('[spec:docker-integration#S53] does not auto-refresh while the tab is inactive', async () => {
    const { bridge } = await openWithTimers({}, { active: false });
    const before = vi.mocked(bridge.dockerStatus).mock.calls.length;
    await act(async () => {
      await vi.advanceTimersByTimeAsync(TICK * 3);
    });
    expect(bridge.dockerStatus).toHaveBeenCalledTimes(before);
  });

  it('[spec:docker-integration#S53] does not auto-refresh while the document is hidden', async () => {
    const { bridge } = await openWithTimers();
    setHidden(true);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(TICK * 3);
    });
    expect(bridge.dockerStatus).toHaveBeenCalledTimes(1);
  });

  it('[spec:docker-integration#S59] does not auto-refresh while an action is pending, and reports one running action', async () => {
    let release: () => void = () => undefined;
    const held = new Promise<ReturnType<typeof ok<{ outcome: 'cancelled' }>>>((resolve) => {
      release = () => resolve(ok({ outcome: 'cancelled' as const }));
    });
    const { bridge, onRunningChange } = await openWithTimers({ dockerStop: vi.fn(() => held) });
    fireEvent.click(stopButton());
    await act(async () => {
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(onRunningChange).toHaveBeenLastCalledWith(1);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(TICK * 3);
    });
    expect(bridge.dockerStatus).toHaveBeenCalledTimes(1);
    release();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(onRunningChange).toHaveBeenLastCalledWith(0);
  });

  it('[spec:docker-integration#S59] reports one running action during a clean', async () => {
    let release: () => void = () => undefined;
    const held = new Promise<ReturnType<typeof ok<{ outcome: 'cancelled' }>>>((resolve) => {
      release = () => resolve(ok({ outcome: 'cancelled' as const }));
    });
    const { onRunningChange } = await openWithTimers(
      { dockerStatus: vi.fn(() => Promise.resolve(ok(answer({ orphans: [orphan()] })))), dockerCleanOrphans: vi.fn(() => held) },
    );
    fireEvent.click(cleanButton());
    await act(async () => {
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(onRunningChange).toHaveBeenLastCalledWith(1);
    release();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(onRunningChange).toHaveBeenLastCalledWith(0);
  });
});

describe('logs focus', () => {
  it('[spec:docker-integration#S55] moves focus to the heading on open and keeps it on the Service select after a change', async () => {
    const { user } = await open(answer({ stacks: [stack({ services: [...stack().services, { ...stack().services[0]!, service: 'db', container: 'app-db-1' }] })] }), {
      dockerLogs: vi.fn(() => Promise.resolve(ok(logs(['a'])))),
    });
    await user.click(screen.getByRole('button', { name: 'Show logs for web' }));
    const heading = await screen.findByRole('heading', { name: 'Logs' });
    expect(heading).toHaveFocus();
    const select = screen.getByLabelText('Service');
    await user.selectOptions(select, 'db');
    await screen.findByRole('region', { name: 'Logs of db' });
    expect(select).toHaveFocus();
    await user.click(screen.getByRole('button', { name: 'Show logs for web' }));
    expect(heading).toHaveFocus();
  });
});

describe('worktree groups and a daemon that is still starting', () => {
  const wt = (name: string) => stack({ project: name, working_dir: `/repo/project-1/.worktrees/${name}`, worktree: `/repo/project-1/.worktrees/${name}`, isolated: true });

  it('groups the stacks of a worktree under its path relative to the project root', async () => {
    await open(answer({ stacks: [stack(), wt('feat-a')] }));
    const group = screen.getByRole('region', { name: /Isolated worktree/ });
    expect(group).toHaveTextContent('Isolated worktree · .worktrees/feat-a');
    expect(within(group).getByText('feat-a')).toBeInTheDocument();
  });

  it('scrolls to and highlights the group a caller asks for', async () => {
    const scroll = vi.fn();
    window.HTMLElement.prototype.scrollIntoView = scroll;
    installBridge(fakeBridge({ dockerStatus: vi.fn(() => Promise.resolve(ok(answer({ stacks: [stack(), wt('feat-a')] })))) }));
    render(<ProjectDockerEnvironment project={project()} active onRunningChange={vi.fn()} focusWorktree={{ path: '/repo/project-1/.worktrees/feat-a', token: 1 }} />);
    const group = await screen.findByRole('region', { name: /Isolated worktree/ });
    await waitFor(() => expect(group).toHaveAttribute('data-highlighted', 'true'));
    expect(scroll).toHaveBeenCalled();
  });

  it('retries a daemon that could not list containers, then stops after six tries', async () => {
    vi.useFakeTimers();
    try {
      const status = vi.fn(() => Promise.resolve(fail('could not list containers', { exitCode: 3 })));
      installBridge(fakeBridge({ dockerStatus: status }));
      render(<ProjectDockerEnvironment project={project()} active onRunningChange={vi.fn()} />);
      await act(async () => {
        await vi.advanceTimersByTimeAsync(0);
      });
      expect(screen.getByText(/Docker isn't responding yet, it may still be starting/)).toBeInTheDocument();
      for (let tick = 0; tick < 8; tick += 1) {
        await act(async () => {
          await vi.advanceTimersByTimeAsync(5000);
        });
      }
      expect(status).toHaveBeenCalledTimes(7);
      expect(screen.getByRole('button', { name: 'Retry' })).toBeInTheDocument();
    } finally {
      vi.useRealTimers();
    }
  });
});
