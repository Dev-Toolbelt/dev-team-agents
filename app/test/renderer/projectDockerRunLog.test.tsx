// @vitest-environment jsdom
/**
 * The live output of an Up or Down and the compose-files strip of the Docker tab (S91, S92, S94-S96, S98, S99): the log panel
 * under the stack card, what it keeps and what it says it dropped, the strip that names the files in use and where they come
 * from, and the mapping dialog's root-file and stack-running paths. The bridge is a fake; its `onDockerOutput` is driven by hand.
 */
import './setup.js';
import '@testing-library/jest-dom/vitest';

import { act, cleanup, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { FLUSH_MS, RUN_LOG_KEEP } from '../../src/renderer/docker/useRunLog.js';
import { ProjectDockerEnvironment } from '../../src/renderer/screens/ProjectDockerEnvironment.js';
import type {
  DockerDownBody,
  DockerEngine,
  DockerOutputMessage,
  DockerProject,
  DockerStack,
  DockerStatusAnswer,
  DockerUpBody,
} from '../../src/shared/api.js';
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
});

const ENGINE: DockerEngine = { available: true, reason: null, product: 'docker-desktop', context: 'desktop-linux', endpoint: null, remote: false, server_version: '27.3', compose_version: '2.29' };

function stack(overrides: Partial<DockerStack> = {}): DockerStack {
  return {
    project: 'app',
    working_dir: '/repo/project-1',
    worktree: null,
    isolated: false,
    orphan: false,
    shared_name: false,
    config_files: ['/repo/project-1/compose.yaml'],
    services: [{ service: 'web', container: 'app-web-1', state: 'exited', health: null, started_at: null, uptime_seconds: null, ports: [] }],
    ...overrides,
  };
}

function compose(overrides: Partial<DockerProject> = {}): DockerProject {
  return { has_compose: true, files_source: 'root', mapped_files: [], mapping_error: null, candidates: ['compose.yaml'], files_in_use: ['compose.yaml'], root_file: 'compose.yaml', ...overrides };
}

function answer(stacks: DockerStack[], overrides: Partial<DockerProject> = {}): DockerStatusAnswer {
  return { status: { engine: ENGINE, stacks, orphans: [], warnings: [] }, project: compose(overrides) };
}

const UP_BODY: DockerUpBody = {
  engine: ENGINE, applied: true, project: 'app', new_stack: false, working_dir: '/repo/project-1', worktree: null, config_files: [], services: [],
  risks: [], config_digest: null, included_files: [], started: ['web'], failed: [],
};
const DOWN_BODY: DockerDownBody = { engine: ENGINE, project: 'app', working_dir: null, worktree: null, config_files: [], stopped: ['web'], failed: [], volumes_kept: true };

/** A bridge whose Up and Down push `lines` while they run and settle when `release` is called. */
function rig(status: DockerStatusAnswer, options: { lines?: readonly string[]; up?: () => ReturnType<typeof ok> | ReturnType<typeof fail>; map?: ReturnType<typeof vi.fn> } = {}) {
  let emit: (message: DockerOutputMessage) => void = () => undefined;
  let release: () => void = () => undefined;
  const gate = new Promise<void>((resolve) => {
    release = resolve;
  });
  const push = (operationId: string, lines: readonly string[], projectId = 'proj-1') => {
    act(() => {
      for (const line of lines) emit({ projectId, operationId, line });
    });
  };
  const operationIds: string[] = [];
  const bridge = fakeBridge({
    dockerStatus: vi.fn(() => Promise.resolve(ok(status))),
    onDockerOutput: vi.fn((listener: (message: DockerOutputMessage) => void) => {
      emit = listener;
      return () => undefined;
    }),
    dockerUp: vi.fn(async (_id: string, _name: string | null, operationId: string) => {
      operationIds.push(operationId);
      push(operationId, options.lines ?? []);
      await gate;
      return (options.up?.() ?? ok({ outcome: 'done' as const, body: UP_BODY })) as never;
    }),
    dockerDown: vi.fn(async (_id: string, _name: string, operationId: string) => {
      operationIds.push(operationId);
      push(operationId, options.lines ?? []);
      await gate;
      return ok({ outcome: 'done' as const, body: DOWN_BODY });
    }),
    ...(options.map !== undefined ? { dockerMap: options.map } : {}),
  } as Parameters<typeof fakeBridge>[0]);
  installBridge(bridge);
  return { bridge, push, release: () => release(), operationIds };
}

async function open(status: DockerStatusAnswer, options: Parameters<typeof rig>[1] = {}) {
  const made = rig(status, options);
  render(<ProjectDockerEnvironment project={project()} active onRunningChange={vi.fn()} />);
  await screen.findAllByRole('heading', { name: /^(Stacks|This project doesn't use Docker)$/ });
  return { ...made, user: userEvent.setup() };
}

const wait = (ms: number) => act(() => new Promise<void>((resolve) => setTimeout(resolve, ms)));
const upButton = () => screen.getByRole('button', { name: /^Up app/ });
const downButton = () => screen.getByRole('button', { name: /^Down app/ });
const logRegion = () => screen.getByRole('log');

describe('the live output of an Up', () => {
  it('[spec:docker-integration#S91] shows each line as it arrives under the stack, with a header and the result afterwards', async () => {
    const { user, release, push, operationIds } = await open(answer([stack()]), { lines: ['Pulling web', 'Container app-web-1 Started'] });
    await user.click(upButton());
    expect(await screen.findByRole('heading', { name: 'Starting app…' })).toBeInTheDocument();
    await waitFor(() => expect(within(logRegion()).getByText('Container app-web-1 Started')).toBeInTheDocument());
    expect(within(logRegion()).getByText('Pulling web')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Close' })).not.toBeInTheDocument();
    push(operationIds[0]!, ['Network app_default Created']);
    await waitFor(() => expect(within(logRegion()).getByText('Network app_default Created')).toBeInTheDocument());
    release();
    expect(await screen.findByText('Started app: 1 service running.')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Close' })).toBeInTheDocument();
  });

  it('[spec:docker-integration#S91] is the region of a log, a scrollable one that does not announce every line', async () => {
    const { user, release } = await open(answer([stack()]), { lines: ['one'] });
    await user.click(upButton());
    const region = await screen.findByRole('log');
    expect(region).toHaveAttribute('tabindex', '0');
    expect(region).toHaveAttribute('aria-live', 'off');
    expect(region).toHaveAccessibleName('Output of starting app');
    release();
    await screen.findByText(/Started app/);
  });

  it('[spec:docker-integration#S91] renders a line as text: markup in it is never an element', async () => {
    const hostile = '<img src=x onerror=alert(1)> <b>bold</b>';
    const { user, release } = await open(answer([stack()]), { lines: [hostile] });
    await user.click(upButton());
    const region = await screen.findByRole('log');
    await waitFor(() => expect(region).toHaveTextContent(hostile));
    expect(region.querySelector('img, b')).toBeNull();
    release();
    await screen.findByText(/Started app/);
  });

  it('[spec:docker-integration#S91] keeps only lines of its own operation and project', async () => {
    const { user, release, push, operationIds } = await open(answer([stack()]), { lines: ['mine'] });
    await user.click(upButton());
    await waitFor(() => expect(within(logRegion()).getByText('mine')).toBeInTheDocument());
    push('00000000-0000-4000-8000-000000000000', ['someone else']);
    push(operationIds[0]!, ['another project'], 'proj-2');
    release();
    await screen.findByText(/Started app/);
    expect(within(logRegion()).queryByText('someone else')).not.toBeInTheDocument();
    expect(within(logRegion()).queryByText('another project')).not.toBeInTheDocument();
  });

  it('[spec:docker-integration#S91] sends a UUID operation id and nothing else about the run', async () => {
    const { user, release, bridge } = await open(answer([stack()]));
    await user.click(upButton());
    await waitFor(() => expect(bridge.dockerUp).toHaveBeenCalledWith('proj-1', 'app', expect.stringMatching(/^[0-9a-f-]{36}$/)));
    release();
    await screen.findByText(/Started app/);
  });

  it('[spec:docker-integration#S95] stays below the card after the run, through the status reload, until Close', async () => {
    const { user, release, bridge } = await open(answer([stack()]), { lines: ['line a'] });
    await user.click(upButton());
    release();
    await screen.findByText(/Started app/);
    await waitFor(() => expect(vi.mocked(bridge.dockerStatus).mock.calls.length).toBeGreaterThan(1));
    expect(within(logRegion()).getByText('line a')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Close' }));
    expect(screen.queryByRole('log')).not.toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: 'Starting app…' })).not.toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Stacks' })).toHaveFocus();
  });

  it('[spec:docker-integration#S95] a dismissed dialog leaves no panel behind', async () => {
    const { user, release } = await open(answer([stack()]), { up: () => ok({ outcome: 'cancelled' as const }) });
    await user.click(upButton());
    release();
    await waitFor(() => expect(screen.queryByRole('log')).not.toBeInTheDocument());
    expect(screen.queryByRole('button', { name: 'Close' })).not.toBeInTheDocument();
  });

  it('[spec:docker-integration#S94] a refusal before compose starts shows its message, with no output lines', async () => {
    const refusal = fail('The configuration changed after the preview.', { kind: 'conflict', exitCode: 4, reason: 'config_changed' });
    const { user, release } = await open(answer([stack()]), { up: () => refusal });
    await user.click(upButton());
    release();
    expect(await screen.findByText('The configuration changed after the preview, so nothing was started. Try again.')).toBeInTheDocument();
    expect(within(logRegion()).getByText('No output.')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Close' })).toBeInTheDocument();
  });

  it('[spec:docker-integration#S77] also sits in the no-stack Up area', async () => {
    const { user, release } = await open(answer([]), { lines: ['Pulling'] });
    await user.click(screen.getByRole('button', { name: /^Up this project's stack/ }));
    expect(await screen.findByRole('heading', { name: 'Starting the stack…' })).toBeInTheDocument();
    release();
    await screen.findByText(/Started app/);
  });
});

describe('what the panel says it left out', () => {
  it('[spec:docker-integration#S93] keeps the newest lines only and counts the trimmed ones', async () => {
    const lines = Array.from({ length: RUN_LOG_KEEP + 7 }, (_, index) => `line ${index}`);
    const { user, release } = await open(answer([stack()]), { lines });
    await user.click(upButton());
    release();
    await screen.findByText(/Started app/);
    expect(await screen.findByText('7 earlier lines not shown')).toBeInTheDocument();
    const region = logRegion();
    expect(within(region).queryByText('line 6')).not.toBeInTheDocument();
    expect(within(region).getByText('line 7')).toBeInTheDocument();
    expect(within(region).getByText(`line ${RUN_LOG_KEEP + 6}`)).toBeInTheDocument();
  });

  it('[spec:docker-integration#S93] adds the lines the CLI counted without sending', async () => {
    const made = await open(answer([stack()]), { lines: ['a'], up: () => ok({ outcome: 'done' as const, body: { ...UP_BODY, output_lines: 1, output_dropped: 1 } }) });
    await made.user.click(upButton());
    made.release();
    expect(await screen.findByText('1 earlier line not shown')).toBeInTheDocument();
  });
});

describe('the live output of a Down', () => {
  it('[spec:docker-integration#S92] shows the output of a Down under the stack, with its own header and result', async () => {
    const { user, release, bridge } = await open(answer([stack()]), { lines: ['Container app-web-1 Removed'] });
    await user.click(downButton());
    expect(await screen.findByRole('heading', { name: 'Taking down app…' })).toBeInTheDocument();
    await waitFor(() => expect(within(logRegion()).getByText('Container app-web-1 Removed')).toBeInTheDocument());
    expect(bridge.dockerDown).toHaveBeenCalledWith('proj-1', 'app', expect.any(String));
    release();
    expect(await screen.findByText('Brought app down. Volumes were kept.')).toBeInTheDocument();
    expect(logRegion()).toHaveAccessibleName('Output of taking down app');
  });
});

describe('the compose files strip', () => {
  it('[spec:docker-integration#S96] names the files in use and says they come from the project root', async () => {
    await open(answer([stack()], { files_in_use: ['compose.yaml', 'compose.override.yaml'] }));
    const strip = screen.getByRole('region', { name: 'Compose files' });
    expect(within(strip).getByText('compose.yaml')).toBeInTheDocument();
    expect(within(strip).getByText('compose.override.yaml')).toBeInTheDocument();
    expect(within(strip).getByText('Project root')).toBeInTheDocument();
    expect(within(strip).getByRole('button', { name: 'Change compose files' })).toBeEnabled();
  });

  it('[spec:docker-integration#S96] says a mapping is in project.json, and is shown with no stack too', async () => {
    await open(answer([], { files_source: 'mapped', mapped_files: ['infra/compose.yml'], files_in_use: ['infra/compose.yml'] }));
    const strip = screen.getByRole('region', { name: 'Compose files' });
    expect(within(strip).getByText('infra/compose.yml')).toBeInTheDocument();
    expect(within(strip).getByText('Mapped in project.json')).toBeInTheDocument();
  });

  it('[spec:docker-integration#S96] is not drawn for an invalid or missing mapping, which keep their own cards', async () => {
    await open(answer([], { files_source: 'none', has_compose: false, files_in_use: [], root_file: null, candidates: [] }));
    expect(screen.queryByRole('region', { name: 'Compose files' })).not.toBeInTheDocument();
  });

  it('[spec:docker-integration#S96] reads the project when the tab opens and after an Up, and a poll leaves it alone', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      const { bridge, user, release } = await open(answer([stack()]));
      expect(bridge.dockerStatus).toHaveBeenLastCalledWith('proj-1', true);
      await act(async () => {
        await vi.advanceTimersByTimeAsync(10_000);
      });
      expect(bridge.dockerStatus).toHaveBeenLastCalledWith('proj-1', false);
      await user.click(upButton());
      release();
      await screen.findByText(/Started app/);
      await waitFor(() => expect(bridge.dockerStatus).toHaveBeenLastCalledWith('proj-1', true));
    } finally {
      vi.useRealTimers();
    }
  });

  it('[spec:docker-integration#S98] is off while one of this checkout\'s stacks runs, with the reason beside it', async () => {
    const running = stack({ services: [{ ...stack().services[0]!, state: 'running', uptime_seconds: 5 }] });
    const { bridge } = await open(answer([running]));
    const strip = screen.getByRole('region', { name: 'Compose files' });
    const change = within(strip).getByRole('button', { name: /^Change compose files/ });
    expect(change).toBeDisabled();
    expect(change).toHaveAccessibleName("Change compose files — disabled: Take this checkout's stack down before changing its compose files");
    expect(within(strip).getByText("Take this checkout's stack down before changing its compose files.")).toBeInTheDocument();
    expect(bridge.dockerMap).not.toHaveBeenCalled();
  });

  it('[spec:docker-integration#S98] a stack of another worktree does not turn it off', async () => {
    const other = stack({ project: 'wt_app', worktree: '/wt', services: [{ ...stack().services[0]!, state: 'running', uptime_seconds: 5 }] });
    await open(answer([stack(), other]));
    expect(screen.getByRole('button', { name: 'Change compose files' })).toBeEnabled();
  });
});

describe('the mapping dialog with root files', () => {
  async function openDialog(status: DockerStatusAnswer, map = vi.fn(() => Promise.resolve(ok({ project_file: 'p', cleared: false, files_source: 'mapped', mapped_files: ['infra/compose.yml'], config_files: [] })))) {
    const made = await open(status, { map });
    await made.user.click(screen.getByRole('button', { name: 'Change compose files' }));
    return { ...made, map, dialog: await screen.findByRole('dialog', { name: /^Map compose files/ }) };
  }

  it('[spec:docker-integration#S99] lists the root files among the candidates and checks the one in use', async () => {
    const { dialog } = await openDialog(answer([], { candidates: ['compose.yaml', 'compose.dev.yml', 'infra/compose.yml'] }));
    expect(within(dialog).getByRole('checkbox', { name: 'compose.yaml' })).toBeChecked();
    expect(within(dialog).getByRole('checkbox', { name: 'compose.dev.yml' })).not.toBeChecked();
    expect(within(dialog).getByRole('checkbox', { name: 'infra/compose.yml' })).not.toBeChecked();
    expect(within(dialog).queryByRole('button', { name: 'Use the project root file' })).not.toBeInTheDocument();
  });

  it('[spec:docker-integration#S99] checks the mapped files when a mapping is in use, and offers the root file back', async () => {
    const { dialog, user, map } = await openDialog(
      answer([], { files_source: 'mapped', mapped_files: ['infra/compose.yml'], files_in_use: ['infra/compose.yml'], candidates: ['compose.yaml', 'infra/compose.yml'] }),
    );
    expect(within(dialog).getByRole('checkbox', { name: 'infra/compose.yml' })).toBeChecked();
    expect(within(dialog).getByRole('checkbox', { name: 'compose.yaml' })).not.toBeChecked();
    await user.click(within(dialog).getByRole('button', { name: 'Use the project root file' }));
    expect(map).toHaveBeenCalledWith('proj-1', { clear: true });
  });

  it('[spec:docker-integration#S97] keeps the plain Clear mapping when no root file exists to go back to', async () => {
    const { dialog } = await openDialog(answer([], { files_source: 'mapped', mapped_files: ['infra/compose.yml'], files_in_use: ['infra/compose.yml'], root_file: null, candidates: ['infra/compose.yml'] }));
    expect(within(dialog).getByRole('button', { name: 'Clear mapping' })).toBeInTheDocument();
  });

  it('[spec:docker-integration#S98] says to take the stack down when the CLI refuses a change while it runs', async () => {
    const refused = vi.fn(() => Promise.resolve(fail('A stack of this checkout is running.', { kind: 'conflict', exitCode: 4, reason: 'stack_running' })));
    const { dialog, user } = await openDialog(answer([], { candidates: ['compose.yaml', 'infra/compose.yml'] }), refused);
    await user.click(within(dialog).getByRole('checkbox', { name: 'infra/compose.yml' }));
    await user.click(within(dialog).getByRole('button', { name: 'Save mapping' }));
    expect(await within(dialog).findByText("Take this checkout's stack down before changing its compose files, then try again.")).toBeInTheDocument();
    expect(screen.getByRole('dialog', { name: /^Map compose files/ })).toBeInTheDocument();
  });
});

describe('the panel around its lines', () => {
  /** jsdom has no layout: give the log region a scrollable geometry and watch what the panel does to scrollTop. */
  function geometry(region: HTMLElement, state: { top: number }) {
    Object.defineProperty(region, 'scrollHeight', { configurable: true, get: () => 1000 });
    Object.defineProperty(region, 'clientHeight', { configurable: true, get: () => 100 });
    Object.defineProperty(region, 'scrollTop', { configurable: true, get: () => state.top, set: (value: number) => void (state.top = value) });
  }

  it('[spec:docker-integration#S91] follows new lines, stops following when the user scrolls up, and follows again on the next run', async () => {
    const { user, release, push, operationIds, bridge } = await open(answer([stack()]), { lines: ['first'] });
    await user.click(upButton());
    const region = await screen.findByRole('log');
    const state = { top: 0 };
    geometry(region, state);
    push(operationIds[0]!, ['second']);
    await waitFor(() => expect(state.top).toBe(1000));
    state.top = 100;
    act(() => {
      region.dispatchEvent(new Event('scroll', { bubbles: false }));
    });
    push(operationIds[0]!, ['third']);
    await waitFor(() => expect(within(region).getByText('third')).toBeInTheDocument());
    expect(state.top).toBe(100);
    release();
    await screen.findByText(/Started app/);
    // A second run is a new panel: it follows from its first line.
    vi.mocked(bridge.dockerDown).mockImplementationOnce((async (_id: string, _name: string, operationId: string) => {
      operationIds.push(operationId);
      await new Promise<void>(() => undefined);
    }) as never);
    await user.click(downButton());
    await waitFor(() => expect(operationIds).toHaveLength(2));
    push(operationIds[1]!, ['one']);
    const second = await screen.findByRole('log');
    const next = { top: 0 };
    geometry(second, next);
    push(operationIds[1]!, ['again']);
    await waitFor(() => expect(next.top).toBe(1000));
  });

  it('[spec:docker-integration#S91] renders the screen once per run event, not once per flush', async () => {
    const { user, release, push, operationIds, bridge } = await open(answer([stack()]), { lines: ['a'] });
    await user.click(upButton());
    await screen.findByRole('log');
    const reads = vi.mocked(bridge.dockerStatus).mock.calls.length;
    for (let round = 0; round < 3; round += 1) {
      push(operationIds[0]!, [`r${round}`]);
      await wait(FLUSH_MS + 20);
    }
    expect(vi.mocked(bridge.dockerStatus).mock.calls.length).toBe(reads);
    expect(within(screen.getByRole('log')).getByText('r2')).toBeInTheDocument();
    release();
    await screen.findByText(/Started app/);
  });

  it('[spec:docker-integration#S95] always has the status region, empty until the result, and the log is a div region of text rows', async () => {
    const { user, release } = await open(answer([stack()]), { lines: ['x'] });
    await user.click(upButton());
    const region = await screen.findByRole('log');
    expect(region.tagName).toBe('DIV');
    const status = region.parentElement!.querySelector('[role="status"]')!;
    expect(status).toBeEmptyDOMElement();
    release();
    await waitFor(() => expect(status).toHaveTextContent('Started app'));
  });

  it('[spec:docker-integration#S91] unsubscribes from the output when the screen goes away', async () => {
    const unsubscribe = vi.fn();
    const { bridge } = rig(answer([stack()]));
    vi.mocked(bridge.onDockerOutput).mockImplementation(() => unsubscribe);
    const view = render(<ProjectDockerEnvironment project={project()} active onRunningChange={vi.fn()} />);
    await screen.findByRole('heading', { name: 'Stacks' });
    view.unmount();
    expect(unsubscribe).toHaveBeenCalled();
  });

  it('[spec:docker-integration#S96] asks for the project again after a status read that failed', async () => {
    const made = rig(answer([stack()]));
    const status = vi.mocked(made.bridge.dockerStatus);
    status.mockImplementationOnce(() => Promise.resolve(fail('Docker did not answer')));
    render(<ProjectDockerEnvironment project={project()} active onRunningChange={vi.fn()} />);
    await screen.findByText('Docker did not answer');
    await userEvent.setup().click(screen.getByRole('button', { name: 'Try again' }));
    await screen.findByRole('heading', { name: 'Stacks' });
    expect(status.mock.calls.map((call) => call[1])).toEqual([true, true]);
  });

  it('[spec:docker-integration#S100] tells the user a Down was refused because the compose files changed', async () => {
    const made = await open(answer([stack()]));
    vi.mocked(made.bridge.dockerDown).mockImplementationOnce(() => Promise.resolve(fail('raw', { kind: 'conflict', exitCode: 4, reason: 'files_changed' })));
    await made.user.click(downButton());
    expect(await screen.findByText(/^The compose files changed since this stack started/)).toBeInTheDocument();
  });
});
