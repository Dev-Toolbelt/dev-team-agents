// @vitest-environment jsdom
/** Repair access: offered only for the CLI's `repair` mark, run only after the confirmation, and its outcome said. */
import './setup.js';
import '@testing-library/jest-dom/vitest';

import { cleanup, render as plainRender, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { toast } from 'sonner';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { PreRunQuestions } from '../../src/renderer/tools/PreRunQuestions.js';
import { clarifyReducer, initialClarifyState, type ClarifyState } from '../../src/renderer/tools/clarifyModel.js';
import type { StoreAccessReport } from '../../src/shared/api.js';
import { render, RunScreen } from './newProjectSupport.js';
import { fail, fakeBridge, installBridge, ok, workflowDefinition, workflowSnapshot, workflowStep } from './support.js';

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const failedCheck = (repair: boolean): ClarifyState =>
  [
    { type: 'begin' as const, key: 'k' },
    { type: 'outcome' as const, outcome: { status: 'failed' as const, message: 'Codex cannot read devteam', signin: null, ...(repair ? { repair: 'store-access' as const } : {}) } },
  ].reduce(clarifyReducer, initialClarifyState('k'));

const noop = () => undefined;
const screenOf = (state: ClarifyState) => <PreRunQuestions state={state} activity={null} disabled={false} notReady={false} onEdit={noop} onUseRecommendation={noop} onCheckAgain={noop} onRunAnyway={noop} onCancel={noop} onDismiss={noop} onRetry={noop} />;
const check = (state: ClarifyState) => plainRender(screenOf(state));

const report = (state: StoreAccessReport['state'], extra: Partial<StoreAccessReport> = {}): StoreAccessReport => ({ state, changed: false, detail: null, fix: null, problems: [], problemCount: 0, ...extra });

function bridge(answer: () => unknown) {
  const storeAccessRepair = vi.fn(answer);
  installBridge(fakeBridge({ storeAccessRepair: storeAccessRepair as never }));
  return storeAccessRepair;
}

async function confirm(user: ReturnType<typeof userEvent.setup>) {
  await user.click(screen.getByRole('button', { name: 'Repair access' }));
  const dialog = screen.getByRole('dialog', { name: 'Repair access for Codex?' });
  expect(dialog).toHaveAccessibleDescription(/read-only access.*not credentials or projects.*approval/);
  expect(dialog).toHaveTextContent('The access stays and also covers files from earlier runs.');
  await user.click(screen.getByRole('button', { name: 'Repair access' }));
}

describe('the pre-run check', () => {
  it('offers the button only for a failure marked for repair', () => {
    bridge(() => Promise.resolve(ok(report('repaired'))));
    check(failedCheck(false));
    expect(screen.queryByRole('button', { name: 'Repair access' })).not.toBeInTheDocument();
    cleanup();
    check(failedCheck(true));
    expect(screen.getByRole('button', { name: 'Repair access' })).toBeInTheDocument();
  });

  it('runs nothing when the confirmation is cancelled, and gives focus back', async () => {
    const user = userEvent.setup();
    const repair = bridge(() => Promise.resolve(ok(report('repaired'))));
    check(failedCheck(true));
    await user.click(screen.getByRole('button', { name: 'Repair access' }));
    await user.click(screen.getByRole('button', { name: 'Cancel' }));
    expect(repair).not.toHaveBeenCalled();
    expect(screen.getByRole('button', { name: 'Repair access' })).toHaveFocus();
  });

  it('shows progress, cannot be started twice, then points at the check-again button', async () => {
    const user = userEvent.setup();
    let finish!: (value: unknown) => void;
    const repair = bridge(() => new Promise((resolve) => { finish = resolve; }));
    check(failedCheck(true));
    await confirm(user);

    const busy = screen.getByRole('button', { name: 'Repairing access…' });
    expect(busy).toHaveAttribute('aria-disabled', 'true');
    await user.click(busy);
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(screen.getByText(/Windows may ask for your approval/)).toBeInTheDocument();

    finish(ok(report('repaired', { changed: true })));
    await waitFor(() => expect(screen.getByText(/^Access repaired\. Use “.+” to try again\.$/)).toBeInTheDocument());
    expect(screen.queryByRole('button', { name: /Repair/ })).not.toBeInTheDocument();
    expect(repair).toHaveBeenCalledTimes(1);
  });

  it('shows the detail and the fix of a repair that did not work, and offers it again', async () => {
    const user = userEvent.setup();
    bridge(() => Promise.resolve(ok(report('not-set-up', { detail: 'No sandbox group.', fix: 'Run codex once.' }), { outcome: 'findings' })));
    check(failedCheck(true));
    await confirm(user);
    expect(await screen.findByText('No sandbox group.')).toBeInTheDocument();
    expect(screen.getByText('Run codex once.')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Repair access' })).toBeInTheDocument();
  });

  it('names the folders with a problem as plain text, capped, and counts the rest', async () => {
    const user = userEvent.setup();
    const reasons = ['no-grant', 'hard-link', 'something-new', 'deny', 'link', 'network', 'not-a-folder'];
    const problems = reasons.map((reason, index) => ({ path: `C:\\store\\${index} <b>`, reason }));
    bridge(() => Promise.resolve(ok(report('failed', { problems, problemCount: 12 }), { outcome: 'findings' })));
    check(failedCheck(true));
    await confirm(user);

    const listed = await screen.findAllByRole('listitem');
    const named = listed.filter((item) => item.textContent.startsWith('C:'));
    expect(named.map((item) => item.textContent)).toEqual([
      'C:\\store\\0 <b>: no read access',
      'C:\\store\\1 <b>: is a hard link to another file',
      'C:\\store\\2 <b>: has another problem',
      'C:\\store\\3 <b>: a rule denies access',
      'C:\\store\\4 <b>: is a link or junction',
    ]);
    expect(screen.getByText('and 7 more')).toBeInTheDocument();
  });

  it('translates the reasons of a parent folder and of a folder too large to check', async () => {
    const user = userEvent.setup();
    const problems = [{ path: 'C:\\a', reason: 'no-attributes' }, { path: 'C:\\b', reason: 'too-large' }];
    bridge(() => Promise.resolve(ok(report('failed', { problems, problemCount: 2 }), { outcome: 'findings' })));
    check(failedCheck(true));
    await confirm(user);
    expect(await screen.findByText('C:\\a: the attributes of this parent folder cannot be read')).toBeInTheDocument();
    expect(screen.getByText('C:\\b: has too many items to check')).toBeInTheDocument();
  });

  it('holds Check again while the repair runs', async () => {
    const user = userEvent.setup();
    let finish!: (value: unknown) => void;
    bridge(() => new Promise((resolve) => { finish = resolve; }));
    check(failedCheck(true));
    const recheck = screen.getByRole('button', { name: 'Check again' });
    await confirm(user);
    expect(recheck).toBeDisabled();
    finish(ok(report('failed')));
    await waitFor(() => expect(recheck).toBeEnabled());
  });

  it('reports by toast a repair that ends after the screen went away', async () => {
    const user = userEvent.setup();
    const success = vi.spyOn(toast, 'success');
    const error = vi.spyOn(toast, 'error');
    let finish!: (value: unknown) => void;
    bridge(() => new Promise((resolve) => { finish = resolve; }));
    const first = check(failedCheck(true));
    await confirm(user);
    first.unmount();
    finish(ok(report('repaired')));
    await waitFor(() => expect(success).toHaveBeenCalledWith('Access repaired.', expect.objectContaining({ id: 'store-access-repair' })));

    const second = check(failedCheck(true));
    await confirm(user);
    second.unmount();
    finish(ok(report('failed', { detail: 'Denied.' })));
    await waitFor(() => expect(error).toHaveBeenCalledWith('The access was not repaired.', expect.objectContaining({ id: 'store-access-repair' })));
  });

  it('shows a CLI error as any other failed operation', async () => {
    const user = userEvent.setup();
    bridge(() => Promise.resolve(fail("invalid choice: 'access'", { kind: 'usage', exitCode: 2 })));
    check(failedCheck(true));
    await confirm(user);
    expect(await screen.findByText("invalid choice: 'access'")).toBeInTheDocument();
  });
});

describe('a failed run', () => {
  const definition = workflowDefinition({ name: 'logo-kit', kind: 'tool', title: 'Logo Kit', steps: [{ id: 'logo-kit', title: 'Logo kit', approx_minutes: 3, kind: 'command' }] });
  const snapshot = (repair: boolean) =>
    workflowSnapshot({
      projectPath: '/work/acme',
      workflow: 'logo-kit',
      run_id: 'r1',
      state: 'ended',
      end: { reason: 'failed', failed_step: 'logo-kit' },
      steps: [workflowStep({ id: 'logo-kit', title: 'Logo kit', status: 'failed', ...(repair ? { repair: 'store-access' as const } : {}) })],
    });
  const show = (repair: boolean) => {
    bridge(() => Promise.resolve(ok(report('repaired'))));
    render(
      <RunScreen snapshot={snapshot(repair)} definition={definition} projectName="acme" projectId="p1" record={null} provider={null} onMinimize={undefined} onBack={noop} onResumed={noop} onRunAgain={noop} />,
    );
  };

  it('offers the button only for a failed step marked for repair, and keeps Run again', async () => {
    const user = userEvent.setup();
    show(false);
    expect(screen.queryByRole('button', { name: 'Repair access' })).not.toBeInTheDocument();
    cleanup();
    show(true);
    await confirm(user);
    expect(await screen.findByText('Access repaired. Use “Run again” to try again.')).toBeInTheDocument();
    expect(screen.getAllByRole('button', { name: 'Run again' }).length).toBeGreaterThan(0);
  });
});
