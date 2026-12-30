// @vitest-environment jsdom
/**
 * The project settings screen. What it must never do: write to a layer other than the
 * project's, send a value that failed validation, save while `prefs set` is withheld,
 * lose edits silently on the way out, or hide that a batch was only partly written.
 */
import './setup.js';
import '@testing-library/jest-dom/vitest';

import { act, cleanup, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { Projects } from '../../src/renderer/screens/Projects.js';
import type { OperationResult, PreferenceChange, PreferenceUpdateReport } from '../../src/shared/api.js';
import { DEFAULT_NAVIGATION_STATE } from '../../src/shared/navigationState.js';
import { projectTab, projectTabButton, renderProject, Shell, sectionButton } from './projectShell.js';
import { deferred, environment, fakeBridge, installBridge, ok, project, projectPreferences } from './support.js';

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

/** The project's tab on Preferences; `setActive(false)` leaves it for the All projects tab. */
function renderSettings(overrides: Parameters<typeof fakeBridge>[0] = {}, env = environment()) {
  const { bridge } = renderProject({ section: 'preferences', overrides, environment: env });
  const setActive = (next: boolean) =>
    act(() => {
      (next ? projectTabButton() : screen.getByRole('tab', { name: 'All projects' })).click();
    });
  return { bridge, setActive };
}

/** Waits for the tab's sidebar, which shows once the shell is up. */
const sidebar = () => screen.findByRole('navigation', { name: 'Sections' });

/** The fixture's preferences with some values and origins replaced. */
function prefsWith(values: Record<string, unknown>, origin: Record<string, string> = {}, inherited: Record<string, unknown> = {}) {
  const base = projectPreferences();
  return vi.fn(() =>
    Promise.resolve(
      ok({
        ...base,
        values: { ...base.values, ...values },
        origin: { ...base.origin, ...origin },
        inherited: { ...base.inherited, ...inherited },
      }),
    ),
  );
}

describe('ProjectSettings — the project’s sections', () => {
  it('[spec:project-cost-metrics#S4] lists Metrics as the first project section', async () => {
    renderSettings();
    const items = within(await sidebar()).getAllByRole('button').map((item) => item.textContent);
    expect(items[0]).toBe('Metrics');
  });

  it('[spec:docker-integration#S75] lists Docker as a section of its own, and has no Environment section', async () => {
    renderSettings();
    const items = within(await sidebar()).getAllByRole('button').map((item) => item.textContent);
    expect(items).toContain('Docker');
    expect(items).not.toContain('Environment');
  });
});

describe('ProjectSettings — header', () => {
  it('no longer carries the inheritance notice', async () => {
    renderSettings();
    await screen.findByRole('heading', { level: 2, name: 'Preferences' });
    expect(screen.queryByText(/Changes are saved to this project only/)).not.toBeInTheDocument();
  });

  async function openProjectMenu(mode: string | null) {
    renderProject({ project: project({ mode }) });
    await userEvent.setup().click(await screen.findByRole('button', { name: 'Project menu for project-1' }));
    return screen.findByRole('dialog', { name: 'Project menu for project-1' });
  }

  it.each([
    ['link', 'Link'],
    ['auto', 'Auto'],
    ['copy', 'Copy'],
    ['vendored', 'Vendored'],
    ['future', 'future'],
  ])('shows the %s bind mode in the project menu', async (mode, text) => {
    const menu = await openProjectMenu(mode);
    expect(within(menu).getByText(text, { exact: true })).toBeInTheDocument();
  });

  it('describes the bind mode in text', async () => {
    const menu = await openProjectMenu('link');
    expect(menu).toHaveTextContent('Updates reach the project automatically.');
  });

  it('shows no bind mode when the project has none recorded', async () => {
    const menu = await openProjectMenu(null);
    expect(within(menu).getByText('—')).toBeInTheDocument();
  });
});

describe('ProjectSettings — opening another project does not carry the previous one over', () => {
  it('shows nothing of project 1 while project 2 loads, then project 2’s own values, nothing unsaved', async () => {
    const projects = [project(), project({ project_id: 'proj-2', path: '/repo/project-2' })];
    const second = deferred<OperationResult<ReturnType<typeof projectPreferences>>>();
    const projectPreferencesFn = vi.fn((projectId: string) =>
      projectId === 'proj-2' ? second.promise : Promise.resolve(ok(projectPreferences())),
    );
    renderSettings({
      listProjects: vi.fn(() => Promise.resolve(ok({ current: '2.48.0', projects }))),
      projectPreferences: projectPreferencesFn,
    });
    const user = userEvent.setup();
    expect(await screen.findByLabelText('Conversation language')).toHaveValue('en');

    await user.click(screen.getByRole('button', { name: 'project-1, switch project' }));
    await user.click(await screen.findByRole('option', { name: /project-2/ }));
    await screen.findByRole('button', { name: 'project-2, switch project' });

    // Project 1's form is gone the moment project 2 is asked for.
    expect(screen.queryByLabelText('Conversation language')).not.toBeInTheDocument();
    // The tab lands on Metrics after the switch (ADR-0124).
    await user.click(sectionButton('Preferences'));

    second.resolve(ok(projectPreferences({ project_id: 'proj-2', values: { ...projectPreferences().values, language: 'es' } })));
    expect(await screen.findByLabelText('Conversation language')).toHaveValue('es');
    // Nothing is dirty, so there is nothing to save.
    expect(screen.queryByRole('region', { name: 'Unsaved changes' })).not.toBeInTheDocument();
  });
});

describe('ProjectSettings — one group per tab', () => {
  const tabList = () => screen.findByRole('tablist', { name: 'Settings sections' });
  const groupTab = async (name: RegExp) => within(await tabList()).getByRole('tab', { name });
  /** jsdom applies no CSS: a group off show is the one whose panel is marked inactive. */
  const shownPanel = () => screen.getByLabelText('Conversation language').closest('[role="tabpanel"][data-state]');

  it('shows the groups as tabs, General first with the project icon', async () => {
    renderSettings();
    const tabs = within(await tabList()).getAllByRole('tab');
    expect(tabs.map((each) => each.textContent)).toEqual(['General', 'Context & session', 'Memory & docs', 'Worktrees', 'Notifications', 'Review, QA & CI']);
    expect(tabs[0]).toHaveAttribute('aria-selected', 'true');
    const panel = document.getElementById(tabs[0]!.getAttribute('aria-controls')!)!;
    expect(panel).toHaveAttribute('data-state', 'active');
    expect(within(panel).getByRole('button', { name: 'Upload an icon for project-1' })).toBeInTheDocument();
  });

  it('keeps a hidden tab’s draft, counts it on its tab, and saves it with ⌘S from another', async () => {
    const { bridge } = renderSettings();
    const user = userEvent.setup();
    await user.click(await screen.findByRole('switch', { name: 'Mute notifications' }));
    await user.click(await groupTab(/^Worktrees/));
    await user.click(screen.getByRole('switch', { name: 'Use a worktree per task' }));

    expect(await groupTab(/^Notifications/)).toHaveAccessibleName(/^Notifications, changed:\s?1$/);
    expect(await groupTab(/^Worktrees/)).toHaveAccessibleName(/^Worktrees, changed:\s?1$/);
    expect(shownPanel()).toHaveAttribute('data-state', 'inactive');
    expect(screen.getByRole('switch', { name: 'Mute notifications' })).toBeChecked();

    await user.keyboard('{Meta>}s{/Meta}');
    expect(bridge.updateProjectPreferences).toHaveBeenCalledWith('proj-1', [
      { key: 'worktree_active', action: 'set', value: true },
      { key: 'suppress_notifications', action: 'set', value: true },
    ]);
  });

  it('marks the tab that holds a validation error while another is on show', async () => {
    renderSettings();
    const user = userEvent.setup();
    const input = await screen.findByLabelText('Remind to commit after');
    await user.clear(input);
    await user.type(input, '0');
    await user.click(await groupTab(/^Worktrees/));

    expect(await groupTab(/^Context & session/)).toHaveAccessibleName(/^Context & session, changed:\s?1, has a value to fix$/);
    expect(await groupTab(/^General/)).toHaveAccessibleName('General');
  });

  it('gives each workspace tab its own group ids', async () => {
    renderProject({ section: 'preferences' });
    await tabList();
    expect(document.getElementById('settings-general--tab-1')).toBeInTheDocument();
    expect(document.getElementById('settings-general')).not.toBeInTheDocument();
  });
});

describe('ProjectSettings — navigation', () => {
  it('opens a tab from the project name in the list, moves focus to it, and focuses it again next time', async () => {
    installBridge(fakeBridge({ listProjects: vi.fn(() => Promise.resolve(ok({ current: '2.48.0', projects: [project()] }))) }));
    const user = userEvent.setup();
    render(<Shell environment={environment()} initialState={DEFAULT_NAVIGATION_STATE} />);

    await user.click(await screen.findByRole('button', { name: 'project-1 — open project' }));
    await vi.waitFor(() => expect(projectTab()).toHaveFocus());
    expect(projectTab()).toHaveAttribute('aria-selected', 'true');

    await user.click(screen.getByRole('tab', { name: 'All projects' }));
    await user.click(await screen.findByRole('button', { name: 'project-1 — open project' }));
    expect(screen.getAllByRole('tab')).toHaveLength(2);
  });

  it('refetches the project list when its tab becomes visible again', async () => {
    installBridge(fakeBridge({ listProjects: vi.fn(() => Promise.resolve(ok({ current: '2.48.0', projects: [project()] }))) }));
    const view = render(<Projects environment={environment()} active />);
    await screen.findByText('project-1');
    view.rerender(<Projects environment={environment()} active={false} />);
    view.rerender(<Projects environment={environment()} active />);
    await vi.waitFor(() => expect(window.devteam.listProjects).toHaveBeenCalledTimes(2));
  });

});

describe('ProjectSettings — grouping and origin', () => {
  it('renders every group and says where each value comes from', async () => {
    renderSettings();
    for (const title of ['General', 'Context & session', 'Memory & docs', 'Worktrees', 'Notifications', 'Review, QA & CI']) {
      expect(await screen.findByRole('heading', { name: title, level: 3 })).toBeInTheDocument();
    }
    expect(screen.getAllByText('Not opted in').length).toBe(1);
    expect(screen.getAllByLabelText(/^This project:/)).toHaveLength(2);
    // The retired key is not offered at all — not as a field, not under "other keys".
    expect(screen.queryByText(/transcript/i)).not.toBeInTheDocument();
    // Neither is `auto_update`, which the CLI lists but which does nothing in a bound project.
    expect(screen.queryByText(/auto_update/)).not.toBeInTheDocument();
    expect(screen.queryByText(/update automatically/i)).not.toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: 'Other' })).not.toBeInTheDocument();
  });

  it('never renders a hidden key, in its group or under Other', async () => {
    renderSettings();
    await screen.findByRole('heading', { name: 'General', level: 3 });
    expect(screen.queryByText('Prompt recall pointers')).not.toBeInTheDocument();
    expect(screen.queryByText('recall_active')).not.toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: 'Other' })).not.toBeInTheDocument();
  });

  it('masks the context window with digit grouping and draws both thresholds in tokens', async () => {
    renderSettings();
    expect(await screen.findByLabelText('Model context window')).toHaveValue('200,000');
    expect(screen.getByText(/110,000 tokens/)).toBeInTheDocument();
    expect(screen.getByText(/130,000 tokens/)).toBeInTheDocument();
  });

  it('shows a stored 0 or null context window as Auto, with no token counts on the meter', async () => {
    for (const stored of [0, null]) {
      renderSettings({ projectPreferences: prefsWith({ model_max_tokens: stored }) });
      const input = await screen.findByLabelText('Model context window');
      expect(input, String(stored)).toHaveValue('');
      expect(input).toHaveAttribute('placeholder', 'Auto');
      expect(screen.getByRole('button', { name: 'Auto' })).toHaveAttribute('aria-pressed', 'true');
      expect(screen.queryByText(/tokens\)/)).not.toBeInTheDocument();
      cleanup();
    }
  });

  it('writes 0 for Auto or an emptied field, keeps 200K explicit, and steps up from 200K', async () => {
    const { bridge } = renderSettings();
    const user = userEvent.setup();
    const input = await screen.findByLabelText('Model context window');
    expect(screen.getByRole('button', { name: '200K' })).toHaveAttribute('aria-pressed', 'true');

    await user.clear(input);
    await user.tab();
    expect(input).toHaveValue('');
    expect(screen.getByRole('button', { name: 'Auto' })).toHaveAttribute('aria-pressed', 'true');
    await user.click(screen.getByRole('button', { name: /Save changes/ }));
    expect(bridge.updateProjectPreferences).toHaveBeenCalledWith('proj-1', [
      { key: 'model_max_tokens', action: 'set', value: 0 },
    ]);
  });

  it('steps from Auto starting at the 200K preset, not at the minimum', async () => {
    renderSettings({ projectPreferences: prefsWith({ model_max_tokens: 0 }) });
    const user = userEvent.setup();
    const input = await screen.findByLabelText('Model context window');
    await user.click(input);
    await user.keyboard('{ArrowUp}');
    expect(input).toHaveValue('201,000');
  });

  it('shows keys the table does not know as read-only under Other', async () => {
    renderSettings({
      projectPreferences: vi.fn(() => {
        const base = projectPreferences();
        return Promise.resolve(
          ok({
            ...base,
            values: { ...base.values, future_key: 3 },
            origin: { ...base.origin, future_key: 'project' },
            unknown: ['future_key'],
          }),
        );
      }),
    });
    expect(await screen.findByRole('heading', { name: 'Other' })).toBeInTheDocument();
    expect(screen.getByText('future_key')).toBeInTheDocument();
    expect(screen.getByText('unknown key')).toBeInTheDocument();
  });
});

describe('ProjectSettings — validation', () => {
  it('shows an out-of-range number inline and keeps Save disabled', async () => {
    renderSettings();
    const user = userEvent.setup();
    const input = await screen.findByLabelText('Remind to commit after');
    await user.clear(input);
    await user.type(input, '0');

    expect(input).toHaveAttribute('aria-invalid', 'true');
    expect(screen.getByText('Between 1 and 200 turns.')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Save changes/ })).toBeDisabled();
    expect(within(screen.getByRole('region', { name: 'Unsaved changes' })).getByText('1 value needs fixing before you can save')).toBeInTheDocument();
  });

  it('refuses a warning at or above the critical level', async () => {
    renderSettings();
    const user = userEvent.setup();
    const warning = await screen.findByLabelText('Warn at');
    await user.clear(warning);
    await user.type(warning, '70');

    expect(screen.getByText('The warning has to come before the critical level.')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Save changes/ })).toBeDisabled();
  });

  it('shows a pasted non-integer as an error instead of rewriting it into another number', async () => {
    renderSettings();
    const user = userEvent.setup();
    const input = await screen.findByLabelText('Keep session summaries for');
    await user.clear(input);
    await user.click(input);
    await user.paste('1e6');
    expect(input).toHaveValue('1e6');
    expect(screen.getByText('Whole numbers only.')).toBeInTheDocument();
  });

  it('refuses a reserved word in a free-text field before it reaches the CLI', async () => {
    renderSettings();
    const user = userEvent.setup();
    await user.selectOptions(await screen.findByLabelText('QA browser'), '__other__');
    await user.type(screen.getByLabelText('QA browser, custom value'), 'none');
    expect(screen.getByText('"none" is a reserved word here.')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Save changes/ })).toBeDisabled();
  });

  it('checks a reset against the inherited value it will bring back', async () => {
    // Warning is 55 in the project layer and 70 inherited; limit becomes 65. Resetting the
    // warning would store 70 ≥ 65, which the pair rule has to catch before the save.
    renderSettings({
      projectPreferences: prefsWith(
        { context_window_percent_warning: 55 },
        { context_window_percent_warning: 'project' },
        { context_window_percent_warning: 70 },
      ),
    });
    const user = userEvent.setup();
    const limit = await screen.findByLabelText('Critical at');
    await user.clear(limit);
    await user.type(limit, '65');
    expect(screen.queryByText('The critical level has to be above the warning.')).not.toBeInTheDocument();

    const warningRow = screen.getByLabelText('Warn at').closest('[class*="grid"]')!.parentElement!;
    await user.click(within(warningRow).getByRole('button', { name: /Reset to inherited/ }));
    expect(screen.getByText('reverts to 70 on save')).toBeInTheDocument();
    expect(screen.getByText('The critical level has to be above the warning.')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Save changes/ })).toBeDisabled();
  });

  it('does not let a pair that was already invalid in the store block an unrelated edit', async () => {
    const { bridge } = renderSettings({
      projectPreferences: prefsWith({ context_window_percent_warning: 80, context_window_percent_limit: 60 }),
    });
    const user = userEvent.setup();
    expect(await screen.findByText('The warning has to come before the critical level.')).toBeInTheDocument();

    await user.click(screen.getByRole('switch', { name: 'Mute notifications' }));
    await user.click(screen.getByRole('button', { name: /Save changes/ }));
    expect(bridge.updateProjectPreferences).toHaveBeenCalledWith('proj-1', [
      { key: 'suppress_notifications', action: 'set', value: true },
    ]);
  });
});

describe('ProjectSettings — saving', () => {
  it('sends only the changed keys, then reloads', async () => {
    const { bridge } = renderSettings();
    const user = userEvent.setup();

    await user.click(await screen.findByRole('switch', { name: 'Use a worktree per task' }));
    await user.selectOptions(screen.getByLabelText('Conversation language'), 'pt-BR');
    await user.click(screen.getByRole('button', { name: '1M' }));
    await user.click(screen.getByRole('radio', { name: /Finalize/ }));
    await user.click(screen.getByRole('radio', { name: /Ask each time.*Offer the review/ }));
    await user.selectOptions(screen.getByLabelText('GitHub Actions'), 'false');

    expect(within(screen.getByRole('region', { name: 'Unsaved changes' })).getByText('6 unsaved changes')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /Save changes/ }));

    const expected: PreferenceChange[] = [
      { key: 'language', action: 'set', value: 'pt-BR' },
      { key: 'model_max_tokens', action: 'set', value: 1000000 },
      { key: 'worktree_active', action: 'set', value: true },
      { key: 'worktree_commit_action', action: 'set', value: 'finalize' },
      { key: 'review_gate_mode', action: 'set', value: 'ask' },
      { key: 'ci_cd_detected', action: 'set', value: false },
    ];
    expect(bridge.updateProjectPreferences).toHaveBeenCalledWith('proj-1', expected);
    expect(await screen.findByText(/Saved 6 changes to this project/)).toBeInTheDocument();
    expect(bridge.projectPreferences).toHaveBeenCalledTimes(2);
  });

  it('treats an edit changed back to the original value as no change', async () => {
    renderSettings();
    const user = userEvent.setup();
    const toggle = await screen.findByRole('switch', { name: 'Mute notifications' });
    await user.click(toggle);
    expect(within(screen.getByRole('region', { name: 'Unsaved changes' })).getByText('1 unsaved change')).toBeInTheDocument();
    await user.click(toggle);
    expect(screen.queryByRole('region', { name: 'Unsaved changes' })).not.toBeInTheDocument();
  });

  it('turns Reset to inherited into an unset of the project layer', async () => {
    const { bridge } = renderSettings();
    const user = userEvent.setup();
    // `language` is the one fixture key set in the project layer.
    const resets = await screen.findAllByRole('button', { name: /Reset to inherited/ });
    await user.click(resets[0]!);
    // The badge names the value the reset brings back, and the control already shows it.
    expect(screen.getByText('reverts to “pt-BR” on save')).toBeInTheDocument();
    expect(screen.getByLabelText('Conversation language')).toHaveValue('pt-BR');

    await user.click(screen.getByRole('button', { name: /Save changes/ }));
    expect(bridge.updateProjectPreferences).toHaveBeenCalledWith('proj-1', [{ key: 'language', action: 'unset' }]);
  });

  it('can choose the null option of a select whose current value is set', async () => {
    const { bridge } = renderSettings({
      projectPreferences: prefsWith({ qa_browser: 'chrome', ci_cd_detected: true }, { qa_browser: 'global', ci_cd_detected: 'project' }),
    });
    const user = userEvent.setup();
    const browser = await screen.findByLabelText('QA browser');
    expect(browser).toHaveValue('chrome');
    await user.selectOptions(browser, '__null__');
    await user.selectOptions(screen.getByLabelText('GitHub Actions'), '__null__');

    // The control shows what will be saved — it used to snap back to the old value.
    expect(browser).toHaveValue('__null__');
    expect(screen.getByLabelText('GitHub Actions')).toHaveValue('__null__');
    await user.click(screen.getByRole('button', { name: /Save changes/ }));
    expect(bridge.updateProjectPreferences).toHaveBeenCalledWith('proj-1', [
      { key: 'qa_browser', action: 'set', value: null },
      { key: 'ci_cd_detected', action: 'set', value: null },
    ]);
  });

  it('saves on ⌘S only while its tab is visible', async () => {
    const { bridge, setActive } = renderSettings();
    const user = userEvent.setup();
    await user.click(await screen.findByRole('switch', { name: 'Mute notifications' }));

    setActive(false);
    await user.keyboard('{Meta>}s{/Meta}');
    expect(bridge.updateProjectPreferences).not.toHaveBeenCalled();

    setActive(true);
    await user.keyboard('{Meta>}s{/Meta}');
    expect(bridge.updateProjectPreferences).toHaveBeenCalledOnce();
  });

  it('disables the form while saving, and keeps the saved values on screen until the reload lands', async () => {
    let finish: (value: OperationResult<PreferenceUpdateReport>) => void = () => {};
    const { bridge } = renderSettings({
      updateProjectPreferences: vi.fn(
        () => new Promise<OperationResult<PreferenceUpdateReport>>((resolve) => (finish = resolve)),
      ),
    });
    const user = userEvent.setup();
    const toggle = await screen.findByRole('switch', { name: 'Mute notifications' });
    await user.click(toggle);
    await user.click(screen.getByRole('button', { name: /Save changes/ }));

    expect(toggle).toBeDisabled();
    expect(screen.getByLabelText('Conversation language')).toBeDisabled();

    // The reload answers with the saved value; until then the draft keeps it on screen.
    const afterSave = prefsWith({ suppress_notifications: true }, { suppress_notifications: 'project' });
    vi.mocked(bridge.projectPreferences).mockImplementation(() => afterSave());
    finish(ok({ applied: [{ key: 'suppress_notifications', action: 'set', value: true }], failed: null }));
    expect(toggle).toBeChecked();
    await vi.waitFor(() => expect(toggle).toBeEnabled());
    expect(toggle).toBeChecked();
    expect(screen.queryByRole('region', { name: 'Unsaved changes' })).not.toBeInTheDocument();
  });

  it('keeps Save disabled while prefs set is withheld, and says why', async () => {
    renderSettings({}, environment({ withheld: [{ command: 'prefs set', reason: 'the store is newer than this app' }] }));
    const user = userEvent.setup();
    await user.click(await screen.findByRole('switch', { name: 'Isolated Docker stack per worktree' }));

    expect(screen.getByText('Saving is unavailable right now')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Save changes/ })).toBeDisabled();
  });

  it('says which keys were written when a batch fails part-way, and keeps the rest', async () => {
    const partial: OperationResult<PreferenceUpdateReport> = ok({
      applied: [{ key: 'language', action: 'set', value: 'es' }],
      failed: {
        change: { key: 'worktree_active', action: 'set', value: false },
        problem: {
          ok: false,
          kind: 'usage',
          message: 'worktree_active expects true or false',
          exitCode: 2,
          command: 'devteam prefs set worktree_active false',
          durationMs: 5,
        },
      },
    });
    renderSettings({ updateProjectPreferences: vi.fn(() => Promise.resolve(partial)) });
    const user = userEvent.setup();

    await user.selectOptions(await screen.findByLabelText('Conversation language'), 'es');
    await user.click(screen.getByRole('switch', { name: 'Use a worktree per task' }));
    await user.click(screen.getByRole('button', { name: /Save changes/ }));

    expect(await screen.findByText(/1 change was saved \(Conversation language\) before one failed/)).toBeInTheDocument();
    expect(screen.getByText('worktree_active expects true or false')).toBeInTheDocument();
    // The failed key is still a pending edit once the reload has landed.
    expect(
      await within(screen.getByRole('region', { name: 'Unsaved changes' })).findByText('1 unsaved change'),
    ).toBeInTheDocument();
  });
});
