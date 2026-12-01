// @vitest-environment jsdom
/**
 * The Environment tab (ADR-0081, S53-S60): what it shows for each engine and stack state, which
 * controls are disabled and why, that logs are plain text, and that every action is a call on the
 * bridge (the CLI door) that carries a project id and nothing else about where to act.
 */
import './setup.js';
import '@testing-library/jest-dom/vitest';

import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { ProjectDockerEnvironment } from '../../src/renderer/screens/ProjectDockerEnvironment.js';
import type { DockerEngine, DockerLogs, DockerStack, DockerStatus, DockerStatusAnswer } from '../../src/shared/api.js';
import { fail, fakeBridge, installBridge, ok, project } from './support.js';

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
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
    services: [
      {
        service: 'web',
        container: 'app-web-1',
        state: 'running',
        health: 'healthy',
        started_at: null,
        uptime_seconds: 125,
        ports: [
          { host_ip: '127.0.0.1', host_port: 8080, container_port: 80, protocol: 'tcp', all_interfaces: false, url: 'http://localhost:8080' },
          { host_ip: '0.0.0.0', host_port: 5432, container_port: 5432, protocol: 'tcp', all_interfaces: true, url: null },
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
    project: hasCompose === null ? null : { has_compose: hasCompose },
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
  await screen.findByRole('heading', { name: 'Stacks' });
  return { bridge, user };
}

const stopButton = () => screen.getByRole('button', { name: /^Stop/ });
const cleanButton = () => screen.getByRole('button', { name: /^Clean orphans/ });

describe('what is shown', () => {
  it('[spec:docker-integration#S53] loads the status of the registered project id and lists the stack and its services', async () => {
    const { bridge } = await open(answer());
    expect(bridge.dockerStatus).toHaveBeenCalledWith('proj-1');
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

  it('[spec:docker-integration#S53] says there is no compose file when has_compose is false', async () => {
    await open(answer({ stacks: [] }, false));
    expect(screen.getByText('This project has no compose file')).toBeInTheDocument();
    expect(screen.queryByText('No stacks are running for this project')).not.toBeInTheDocument();
  });

  it('[spec:docker-integration#S53] says no stacks are running when there is a compose file, or when it is unknown', async () => {
    await open(answer({ stacks: [] }, true));
    expect(screen.getByText('No stacks are running for this project')).toBeInTheDocument();
    cleanup();
    await open(answer({ stacks: [] }, null));
    expect(screen.getByText('No stacks are running for this project')).toBeInTheDocument();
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
      projects: [{ images_bytes: 1024 ** 3, volumes_bytes: 0, reclaimable_bytes: null }],
      unattributed: { images_bytes: null, volumes_bytes: null, build_cache_bytes: null },
      totals: { images_bytes: null, volumes_bytes: null, build_cache_bytes: null, reclaimable_bytes: null },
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

describe('what the tab never offers', () => {
  it('[spec:docker-integration#S58] has no Start, Up, Restart or Build control and points to the agent session instead', async () => {
    await open(answer({ orphans: [orphan()] }));
    for (const name of [/start/i, /^up$/i, /restart/i, /build/i, /run/i]) expect(screen.queryByRole('button', { name })).not.toBeInTheDocument();
    expect(screen.getByText(/Starting a stack is done in your agent session/)).toBeInTheDocument();
    cleanup();
    await open(answer({ stacks: [] }));
    expect(screen.queryByRole('button', { name: /start/i })).not.toBeInTheDocument();
    expect(screen.getByText('/devteam:up')).toBeInTheDocument();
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
    expect(screen.getByText(/another checkout uses this compose project name/)).toBeInTheDocument();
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
    const udp = stack({ services: [{ ...base.services[0]!, ports: [{ host_ip: null, host_port: 53, container_port: 53, protocol: 'udp', all_interfaces: false, url: 'http://localhost:53' }] }] });
    await open(answer({ stacks: [udp] }));
    expect(screen.getByText('53/udp')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /53/ })).not.toBeInTheDocument();
  });

  it('[spec:docker-integration#S54] keeps the link of a web port bound on all interfaces and flags it', async () => {
    const base = stack();
    const wide = stack({ services: [{ ...base.services[0]!, ports: [{ host_ip: '0.0.0.0', host_port: 8080, container_port: 80, protocol: 'tcp', all_interfaces: true, url: 'http://localhost:8080' }] }] });
    await open(answer({ stacks: [wide] }));
    expect(screen.getByRole('button', { name: /Open localhost:8080/ })).toBeInTheDocument();
    expect(screen.getByText('All interfaces')).toBeInTheDocument();
  });

  it('[spec:docker-integration#S2] [spec:docker-integration#S54] flags a non-web port bound on all interfaces without making it a link', async () => {
    const base = stack();
    const wide = stack({ services: [{ ...base.services[0]!, ports: [{ host_ip: '0.0.0.0', host_port: 5432, container_port: 5432, protocol: 'tcp', all_interfaces: true, url: null }] }] });
    await open(answer({ stacks: [wide] }));
    expect(screen.getByText('5432/tcp')).toBeInTheDocument();
    expect(screen.getByText('All interfaces')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /5432/ })).not.toBeInTheDocument();
  });

  it('[spec:docker-integration#S54] builds the link text from host_port and never from the url the CLI gave', async () => {
    const base = stack();
    const hostile = stack({ services: [{ ...base.services[0]!, ports: [{ host_ip: null, host_port: 8080, container_port: 80, protocol: 'tcp', all_interfaces: false, url: 'http://evil.example/phish' }] }] });
    const { bridge, user } = await open(answer({ stacks: [hostile] }));
    expect(screen.queryByText(/evil\.example/)).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /Open localhost:8080/ }));
    expect(JSON.stringify(vi.mocked(bridge.dockerOpenPort).mock.calls)).not.toMatch(/evil/);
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
