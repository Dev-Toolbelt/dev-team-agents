// @vitest-environment jsdom
/**
 * The Docker tab's states for a project whose compose files are not (all) in the root, and for a daemon that is still
 * starting (ADR-0085): the "doesn't use Docker" card and its two siblings, the mapping dialog, the retry and the
 * worktree groups. What the older CLI cannot do (`files_source: null`) draws no mapping control.
 */
import './setup.js';
import '@testing-library/jest-dom/vitest';

import { act, cleanup, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { ProjectDockerEnvironment } from '../../src/renderer/screens/ProjectDockerEnvironment.js';
import type { DockerEngine, DockerMapBody, DockerProject, DockerStack, DockerStatusAnswer } from '../../src/shared/api.js';
import { toastAnswer } from '../../src/renderer/toasts.js';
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
  vi.useRealTimers();
  vi.restoreAllMocks();
  vi.mocked(toastAnswer).mockClear();
});

const ENGINE: DockerEngine = { available: true, reason: null, product: 'docker-desktop', context: 'desktop-linux', endpoint: null, remote: false, server_version: '27.3', compose_version: '2.29' };
const DOWN: DockerEngine = { ...ENGINE, available: false, reason: 'not_installed', product: null, context: null, server_version: null, compose_version: null };

function stack(overrides: Partial<DockerStack> = {}): DockerStack {
  return { project: 'app', working_dir: '/repo/project-1', worktree: null, isolated: false, orphan: false, shared_name: false, config_files: ['/repo/project-1/compose.yaml'], services: [], ...overrides };
}

function compose(overrides: Partial<DockerProject> = {}): DockerProject {
  return { has_compose: false, files_source: 'none', mapped_files: [], mapping_error: null, candidates: [], files_in_use: [], root_file: null, ...overrides };
}

function answer(options: { stacks?: DockerStack[]; engine?: DockerEngine; project?: DockerProject | null } = {}): DockerStatusAnswer {
  return { status: { engine: options.engine ?? ENGINE, stacks: options.stacks ?? [], orphans: [], warnings: [] }, project: options.project === undefined ? compose() : options.project };
}

const MAPPED: DockerMapBody = { project_file: '.dev-team-agents/project.json', cleared: false, files_source: 'mapped', mapped_files: ['infra/compose.yml'], config_files: ['/repo/project-1/infra/compose.yml'] };

async function open(status: DockerStatusAnswer, overrides: Parameters<typeof fakeBridge>[0] = {}) {
  const bridge = fakeBridge({ dockerStatus: vi.fn(() => Promise.resolve(ok(status))), ...overrides });
  installBridge(bridge);
  render(<ProjectDockerEnvironment project={project()} active onRunningChange={vi.fn()} />);
  await screen.findAllByRole('heading', { name: /^(Stacks|This project doesn't use Docker|Found compose files in subfolders|The compose mapping does not work)$/ });
  return { bridge, user: userEvent.setup() };
}

describe('the project that does not use Docker', () => {
  it('says so when no file was found, no folder offers one and no stack exists, with no engine alert', async () => {
    await open(answer({ engine: DOWN }));
    expect(screen.getByRole('heading', { name: "This project doesn't use Docker" })).toBeInTheDocument();
    expect(screen.queryByText('Docker is not installed')).not.toBeInTheDocument();
    expect(screen.queryByText('Docker engine')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /^Up this project/ })).not.toBeInTheDocument();
  });

  it('is not shown when a subfolder holds compose files: it offers to map them instead', async () => {
    await open(answer({ project: compose({ candidates: ['infra/compose.yml', 'docker/compose.dev.yml'] }) }));
    expect(screen.queryByRole('heading', { name: "This project doesn't use Docker" })).not.toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Found compose files in subfolders' })).toBeInTheDocument();
    expect(screen.getByText(/devteam found 2 in subfolders \(infra\/compose\.yml, docker\/compose\.dev\.yml\)/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /^Map compose files/ })).toBeInTheDocument();
  });

  it('is not shown when a stack exists, even without a compose file in the root', async () => {
    await open(answer({ stacks: [stack()] }));
    expect(screen.queryByRole('heading', { name: "This project doesn't use Docker" })).not.toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Stacks' })).toBeInTheDocument();
  });

  it('is not shown when the project has compose files', async () => {
    await open(answer({ project: compose({ has_compose: true, files_source: 'root' }) }));
    expect(screen.queryByRole('heading', { name: "This project doesn't use Docker" })).not.toBeInTheDocument();
  });

  it('shows an invalid mapping with the CLI\'s reason and a way to fix or clear it', async () => {
    await open(answer({ project: compose({ files_source: 'invalid', mapped_files: ['gone/compose.yml'], mapping_error: 'gone/compose.yml does not exist' }) }));
    expect(screen.getByRole('heading', { name: 'The compose mapping does not work' })).toBeInTheDocument();
    expect(screen.getByText('gone/compose.yml does not exist')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Fix or clear the mapping' })).toBeInTheDocument();
  });

  it('keeps the plain card, with no mapping control, for a CLI that reports no files_source', async () => {
    await open(answer({ project: compose({ files_source: null }) }));
    expect(screen.getByRole('heading', { name: "This project doesn't use Docker" })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /map compose files/i })).not.toBeInTheDocument();
  });

  it('offers the mapping from the plain card when the CLI can map', async () => {
    await open(answer());
    expect(screen.getByRole('button', { name: /^Map compose files/ })).toBeInTheDocument();
  });
});

describe('a running stack whose compose files are not mapped', () => {
  const running = answer({ stacks: [stack({ config_files: [] })], project: compose({ candidates: ['infra/compose.a.yml', 'infra/compose.b.yml'] }) });

  it('offers the mapping in the header and in the stack card, and reloads after saving', async () => {
    const made = await open(running, { dockerMap: vi.fn(() => Promise.resolve(ok(MAPPED))) });
    const buttons = screen.getAllByRole('button', { name: /^Map compose files/ });
    expect(buttons).toHaveLength(2);
    await made.user.click(buttons[1]!);
    const dialog = await screen.findByRole('dialog', { name: /^Map compose files/ });
    await made.user.click(within(dialog).getAllByRole('checkbox')[0]!);
    const before = vi.mocked(made.bridge.dockerStatus).mock.calls.length;
    await made.user.click(within(dialog).getByRole('button', { name: 'Save mapping' }));
    await waitFor(() => expect(vi.mocked(made.bridge.dockerStatus).mock.calls.length).toBeGreaterThan(before));
  });

  it('draws no mapping control for a CLI that cannot map', async () => {
    await open(answer({ stacks: [stack({ config_files: [] })], project: compose({ files_source: null }) }));
    expect(screen.queryByRole('button', { name: /^Map compose files/ })).not.toBeInTheDocument();
  });
});

describe('the mapping dialog', () => {
  async function openDialog(status: DockerStatusAnswer, overrides: Parameters<typeof fakeBridge>[0] = {}) {
    const made = await open(status, { dockerMap: vi.fn(() => Promise.resolve(ok(MAPPED))), ...overrides });
    await made.user.click(screen.getByRole('button', { name: /^(Map compose files|Fix or clear the mapping)$/ }));
    const dialog = await screen.findByRole('dialog', { name: /^Map compose files/ });
    return { ...made, dialog };
  }
  const found = answer({ project: compose({ candidates: ['infra/compose.yml', 'docker/compose.dev.yml'] }) });

  it('lists the candidates unchecked and sends only the files that were chosen, relative', async () => {
    const { bridge, user, dialog } = await openDialog(found);
    const boxes = within(dialog).getAllByRole('checkbox');
    expect(boxes).toHaveLength(2);
    boxes.forEach((box) => expect(box).not.toBeChecked());
    expect(within(dialog).getByRole('button', { name: 'Save mapping' })).toBeDisabled();
    await user.click(within(dialog).getByRole('checkbox', { name: 'docker/compose.dev.yml' }));
    await user.click(within(dialog).getByRole('button', { name: 'Save mapping' }));
    expect(bridge.dockerMap).toHaveBeenCalledTimes(1);
    expect(bridge.dockerMap).toHaveBeenCalledWith('proj-1', { files: ['docker/compose.dev.yml'] });
  });

  it('adds a typed relative file, refuses an absolute or non-compose one, and sends the typed file with the chosen ones', async () => {
    const { bridge, user, dialog } = await openDialog(found);
    const typed = within(dialog).getByLabelText('Another file, relative to the project folder');
    await user.type(typed, '/etc/compose.yml');
    await user.click(within(dialog).getByRole('button', { name: 'Add' }));
    expect(within(dialog).getByText('Use a path relative to the project folder.')).toBeInTheDocument();
    await user.clear(typed);
    await user.type(typed, '../compose.yml');
    await user.click(within(dialog).getByRole('button', { name: 'Add' }));
    expect(within(dialog).getByText('A path cannot contain .. or empty folders.')).toBeInTheDocument();
    await user.clear(typed);
    await user.type(typed, 'ops/stack.yml{Enter}');
    expect(within(dialog).getByRole('checkbox', { name: 'ops/stack.yml' })).toBeChecked();
    await user.click(within(dialog).getByRole('checkbox', { name: 'infra/compose.yml' }));
    await user.click(within(dialog).getByRole('button', { name: 'Save mapping' }));
    expect(bridge.dockerMap).toHaveBeenCalledWith('proj-1', { files: ['ops/stack.yml', 'infra/compose.yml'] });
  });

  it('says that project.json changes and must be committed', async () => {
    const { dialog } = await openDialog(found);
    expect(dialog).toHaveTextContent('.dev-team-agents/project.json');
    expect(dialog).toHaveTextContent('Commit it so your team and every worktree use the same files. devteam does not commit it for you.');
  });

  it('closes, reads the status again and tells the user to commit the file after a save', async () => {
    const { bridge, user, dialog } = await openDialog(found);
    const before = vi.mocked(bridge.dockerStatus).mock.calls.length;
    await user.click(within(dialog).getByRole('checkbox', { name: 'infra/compose.yml' }));
    await user.click(within(dialog).getByRole('button', { name: 'Save mapping' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(toastAnswer).toHaveBeenCalledWith({ ok: true }, 'Compose files mapped. Commit .dev-team-agents/project.json to share it.', '', 'docker-map');
    await waitFor(() => expect(vi.mocked(bridge.dockerStatus).mock.calls.length).toBeGreaterThan(before));
  });

  it('keeps the dialog open and shows the CLI\'s refusal when the save fails', async () => {
    const { user, dialog } = await openDialog(found, { dockerMap: vi.fn(() => Promise.resolve(fail('infra/compose.yml is outside the project', { kind: 'usage', exitCode: 2 }))) });
    await user.click(within(dialog).getByRole('checkbox', { name: 'infra/compose.yml' }));
    await user.click(within(dialog).getByRole('button', { name: 'Save mapping' }));
    expect(await within(dialog).findByText('infra/compose.yml is outside the project')).toBeInTheDocument();
    expect(screen.getByRole('dialog', { name: /^Map compose files/ })).toBeInTheDocument();
    expect(toastAnswer).not.toHaveBeenCalled();
  });

  it('offers no Clear mapping while nothing is mapped', async () => {
    const { dialog } = await openDialog(found);
    expect(within(dialog).queryByRole('button', { name: 'Clear mapping' })).not.toBeInTheDocument();
  });

  it('offers Clear mapping over an invalid mapping, and clearing sends no files and says it was cleared', async () => {
    const invalid = answer({ project: compose({ files_source: 'invalid', mapped_files: ['gone/compose.yml'], mapping_error: 'gone/compose.yml does not exist' }) });
    const { bridge, user, dialog } = await openDialog(invalid, { dockerMap: vi.fn(() => Promise.resolve(ok({ ...MAPPED, cleared: true, files_source: 'none' as const, mapped_files: [] }))) });
    expect(within(dialog).getByText('The current mapping does not work')).toBeInTheDocument();
    await user.click(within(dialog).getByRole('button', { name: 'Clear mapping' }));
    expect(bridge.dockerMap).toHaveBeenCalledWith('proj-1', { clear: true });
    await waitFor(() => expect(toastAnswer).toHaveBeenCalledWith({ ok: true }, 'Compose mapping cleared. Commit .dev-team-agents/project.json to share it.', '', 'docker-map'));
  });
});

describe('a daemon that is still starting', () => {
  const starting = () => Promise.resolve(fail('could not list containers', { exitCode: 3 }));

  async function tick(ms: number) {
    await act(async () => {
      await vi.advanceTimersByTimeAsync(ms);
    });
  }

  it('tries again every 5 seconds, up to 6 times, then waits for the person', async () => {
    vi.useFakeTimers();
    const status = vi.fn(starting);
    installBridge(fakeBridge({ dockerStatus: status }));
    render(<ProjectDockerEnvironment project={project()} active onRunningChange={vi.fn()} />);
    await tick(0);
    expect(status).toHaveBeenCalledTimes(1);
    expect(screen.getByText('Trying again every 5 seconds (0 of 6).')).toBeInTheDocument();
    await tick(4_999);
    expect(status).toHaveBeenCalledTimes(1);
    await tick(1);
    expect(status).toHaveBeenCalledTimes(2);
    for (let attempt = 0; attempt < 10; attempt += 1) await tick(5_000);
    expect(status).toHaveBeenCalledTimes(7);
    expect(screen.getByText(/It still did not answer/)).toBeInTheDocument();
  });

  it('starts over when Retry is pressed after the tries ran out, and shows the stacks once Docker answers', async () => {
    vi.useFakeTimers();
    let answered = false;
    const status = vi.fn(() => (answered ? Promise.resolve(ok(answer({ stacks: [stack()], project: compose({ has_compose: true, files_source: 'root' }) }))) : starting()));
    installBridge(fakeBridge({ dockerStatus: status }));
    render(<ProjectDockerEnvironment project={project()} active onRunningChange={vi.fn()} />);
    await tick(0);
    for (let attempt = 0; attempt < 8; attempt += 1) await tick(5_000);
    expect(status).toHaveBeenCalledTimes(7);

    answered = true;
    const retry = screen.getByRole('button', { name: 'Retry' });
    await act(async () => {
      retry.click();
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(status).toHaveBeenCalledTimes(8);
    expect(screen.getByRole('heading', { name: 'Stacks' })).toBeInTheDocument();
    expect(screen.queryByText(/Docker isn't responding yet/)).not.toBeInTheDocument();
  });

  it('does not treat another failure of the same exit code as a starting daemon', async () => {
    installBridge(fakeBridge({ dockerStatus: vi.fn(() => Promise.resolve(fail('engine exploded', { exitCode: 3 }))) }));
    render(<ProjectDockerEnvironment project={project()} active onRunningChange={vi.fn()} />);
    expect(await screen.findByText('engine exploded')).toBeInTheDocument();
    expect(screen.queryByText(/Docker isn't responding yet/)).not.toBeInTheDocument();
  });
});

describe('worktree groups', () => {
  const feat = (name: string) => stack({ project: name, working_dir: `/repo/project-1/.worktrees/${name}`, worktree: `/repo/project-1/.worktrees/${name}`, isolated: true });
  const FEAT_PATH = '/repo/project-1/.worktrees/feat-a';

  it('groups worktree stacks under their path relative to the project root, after the checkout\'s own', async () => {
    await open(answer({ stacks: [feat('feat-a'), stack(), feat('feat-b')], project: compose({ has_compose: true, files_source: 'root' }) }));
    const groups = screen.getAllByRole('region', { name: /Isolated worktree/ });
    expect(groups.map((group) => group.getAttribute('data-docker-worktree'))).toEqual([FEAT_PATH, '/repo/project-1/.worktrees/feat-b']);
    expect(groups[0]).toHaveTextContent('Isolated worktree · .worktrees/feat-a');
    expect(within(groups[0]!).getByText('feat-a')).toBeInTheDocument();
    expect(within(groups[0]!).queryByText('feat-b')).not.toBeInTheDocument();
    expect(screen.getByText('This checkout').compareDocumentPosition(groups[0]!) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it('scrolls to the group, marks it and moves focus to its heading, and asks again with a new token', async () => {
    const scroll = vi.fn();
    window.HTMLElement.prototype.scrollIntoView = scroll;
    installBridge(fakeBridge({ dockerStatus: vi.fn(() => Promise.resolve(ok(answer({ stacks: [stack(), feat('feat-a')], project: compose({ has_compose: true, files_source: 'root' }) })))) }));
    const view = render(<ProjectDockerEnvironment project={project()} active onRunningChange={vi.fn()} focusWorktree={{ path: FEAT_PATH, token: 1 }} />);
    const group = await screen.findByRole('region', { name: /Isolated worktree/ });
    await waitFor(() => expect(group).toHaveAttribute('data-highlighted', 'true'));
    expect(scroll).toHaveBeenCalledTimes(1);
    expect(scroll).toHaveBeenCalledWith({ block: 'center', behavior: 'smooth' });
    expect(within(group).getByRole('heading', { level: 4 })).toHaveFocus();

    view.rerender(<ProjectDockerEnvironment project={project()} active onRunningChange={vi.fn()} focusWorktree={{ path: FEAT_PATH, token: 1 }} />);
    expect(scroll).toHaveBeenCalledTimes(1);
    view.rerender(<ProjectDockerEnvironment project={project()} active onRunningChange={vi.fn()} focusWorktree={{ path: FEAT_PATH, token: 2 }} />);
    await waitFor(() => expect(scroll).toHaveBeenCalledTimes(2));
  });

  it('ignores a focus request for a worktree that has no stack', async () => {
    const scroll = vi.fn();
    window.HTMLElement.prototype.scrollIntoView = scroll;
    installBridge(fakeBridge({ dockerStatus: vi.fn(() => Promise.resolve(ok(answer({ stacks: [stack(), feat('feat-a')], project: compose({ has_compose: true, files_source: 'root' }) })))) }));
    render(<ProjectDockerEnvironment project={project()} active onRunningChange={vi.fn()} focusWorktree={{ path: '/repo/project-1/.worktrees/other', token: 1 }} />);
    const group = await screen.findByRole('region', { name: /Isolated worktree/ });
    expect(group).not.toHaveAttribute('data-highlighted');
    expect(scroll).not.toHaveBeenCalled();
  });
});
