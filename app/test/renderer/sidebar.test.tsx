// @vitest-environment jsdom
/** The sidebar, its project switcher and the status bar (ADR-0124). */
import './setup.js';
import '@testing-library/jest-dom/vitest';

import { cleanup, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { LanguageProvider } from '../../src/renderer/i18n/LanguageProvider.js';
import { ProjectSwitcher, type ProjectSwitcherProps } from '../../src/renderer/navigation/ProjectSwitcher.js';
import { ProjectsDirectoryProvider } from '../../src/renderer/navigation/ProjectsDirectory.js';
import { Sidebar, type SidebarProps } from '../../src/renderer/navigation/Sidebar.js';
import { StatusBar, type StatusBarProps } from '../../src/renderer/navigation/StatusBar.js';
import { sectionsFor } from '../../src/renderer/navigation/sections.js';
import { createTranslator } from '../../src/shared/i18n/index.js';
import { buildInfo, cliResolutionFound, cliResolutionNotFound, fakeBridge, installBridge, ok, project } from './support.js';

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const t = createTranslator('en');

function sidebar(props: Partial<SidebarProps> = {}) {
  const spies = { onSelect: vi.fn(), onCollapsedChange: vi.fn() };
  const element = (extra: Partial<SidebarProps>) => <Sidebar scope="project" current="board" collapsed={false} {...spies} {...props} {...extra} />;
  const view = render(element({}));
  return { ...spies, rerender: (extra: Partial<SidebarProps>) => view.rerender(element(extra)) };
}

const sectionNames = () => within(screen.getByRole('navigation', { name: 'Sections' })).getAllByRole('button').map((each) => each.getAttribute('aria-label'));

describe('Sidebar', () => {
  it.each(['all', 'project'] as const)('lists the sections of the %s scope, in the table order', (scope) => {
    sidebar({ scope, current: 'runs' });

    expect(sectionNames()).toEqual(sectionsFor(scope).map((each) => t(each.labelKey)));
    expect(screen.getByRole('button', { name: 'Runs' })).toHaveAttribute('aria-current', 'page');
  });

  it('groups the sections under headings and selects one', async () => {
    const { onSelect } = sidebar();

    expect(screen.getByRole('group', { name: 'Project' })).toContainElement(screen.getByRole('button', { name: 'Git' }));
    expect(screen.getByRole('group', { name: 'Configure' })).toContainElement(screen.getByRole('button', { name: 'Credentials' }));
    expect(screen.queryByRole('tab')).toBeNull();
    await userEvent.click(screen.getByRole('button', { name: 'Git' }));
    expect(onSelect).toHaveBeenCalledWith('git');
  });

  it('counts the unsaved edits of a section, in its name too', () => {
    sidebar({ unsaved: { preferences: 2, git: 0 } });

    expect(screen.getByRole('button', { name: 'Preferences, 2 unsaved changes' })).toHaveTextContent('2');
    expect(screen.getByRole('button', { name: 'Git' })).toBeInTheDocument();
  });

  it('collapses to icons that keep their names, and focus stays on the control', async () => {
    const { onCollapsedChange, rerender } = sidebar();
    const toggle = screen.getByRole('button', { name: 'Collapse sidebar' });
    await userEvent.click(toggle);
    expect(onCollapsedChange).toHaveBeenCalledWith(true);

    rerender({ collapsed: true });

    expect(screen.getByRole('button', { name: 'Expand sidebar' })).toBe(toggle);
    expect(toggle).toHaveFocus();
    expect(screen.getByRole('button', { name: 'Git' })).toHaveTextContent('');
    screen.getByRole('button', { name: 'Git' }).focus();
    expect(await screen.findByRole('tooltip')).toHaveTextContent('Git');
  });

  it('puts the toggle on the window-button row, ahead of the logo, in one element for both widths', () => {
    const { rerender } = sidebar({ windowButtons: true });
    const toggle = screen.getByRole('button', { name: 'Collapse sidebar' });
    const logo = screen.getByRole('heading', { name: 'dev-team-agents' });

    expect(toggle.compareDocumentPosition(logo)).toBe(Node.DOCUMENT_POSITION_FOLLOWING);
    expect(toggle.parentElement).toHaveAttribute('data-window-buttons');

    rerender({ collapsed: true });

    expect(screen.getByRole('button', { name: 'Expand sidebar' })).toBe(toggle);
    expect(toggle.parentElement).not.toHaveAttribute('data-window-buttons');
    expect(document.querySelectorAll('[data-window-buttons]')).toHaveLength(1);
  });

  it('keeps the same top row where there are no window buttons', () => {
    sidebar();

    expect(screen.getByRole('button', { name: 'Collapse sidebar' }).parentElement).toHaveClass('h-8', 'justify-end');
    expect(document.querySelector('[data-window-buttons]')).toBeNull();
  });

  it('shows the switcher and leaves room for the window buttons when asked', () => {
    sidebar({ switcher: <button type="button">Switcher</button>, windowButtons: true });

    expect(screen.getByRole('button', { name: 'Switcher' })).toBeInTheDocument();
    expect(document.querySelector('[data-window-buttons]')).not.toBeNull();
    expect(screen.getByRole('heading', { name: 'dev-team-agents' })).toBeInTheDocument();
  });

  it('is translated, and leaves Settings out while the language lock is on', () => {
    const locked = { choice: 'pt-BR', resolved: 'pt-BR', systemLanguage: 'pt-BR', regionalLocale: 'pt-BR', enabled: false } as const;
    render(
      <LanguageProvider initial={locked} subscribe={() => () => undefined}>
        <Sidebar scope="all" current="projects" collapsed={false} onSelect={() => undefined} onCollapsedChange={() => undefined} />
      </LanguageProvider>,
    );

    expect(screen.getByRole('button', { name: 'Projetos' })).toHaveAttribute('aria-current', 'page');
    expect(screen.queryByRole('button', { name: 'Configurações' })).toBeNull();
    expect(screen.getByRole('button', { name: 'Conta' })).toBeInTheDocument();
  });
});

function switcher(props: Partial<ProjectSwitcherProps> = {}) {
  installBridge(
    fakeBridge({
      listProjects: vi.fn(() => Promise.resolve(ok({ current: '2.48.0', projects: [project({ project_id: 'alpha', path: '/work/alpha' })] }))),
    }),
  );
  const spies = { onPick: vi.fn(), onPickAll: vi.fn() };
  render(
    <ProjectsDirectoryProvider>
      <ProjectSwitcher projectId="alpha" collapsed={false} menu={<button type="button">Menu</button>} {...spies} {...props} />
    </ProjectsDirectoryProvider>,
  );
  return spies;
}

describe('ProjectSwitcher', () => {
  it('names the project on show, keeps the menu beside it and switches', async () => {
    const { onPick, onPickAll } = switcher();
    const trigger = await screen.findByRole('button', { name: 'alpha, switch project' });
    expect(trigger).toHaveTextContent('alpha');
    expect(screen.getByRole('button', { name: 'Menu' })).toBeInTheDocument();

    await userEvent.click(trigger);
    await userEvent.click(screen.getByRole('option', { name: 'alpha' }));
    expect(onPick).toHaveBeenCalledWith('alpha');

    await userEvent.click(trigger);
    await userEvent.click(screen.getByRole('option', { name: 'All projects' }));
    expect(onPickAll).toHaveBeenCalledOnce();
  });

  it('is icon-only when collapsed, with the menu still there', async () => {
    switcher({ collapsed: true, projectId: null });

    expect(await screen.findByRole('button', { name: 'All projects, switch project' })).toHaveTextContent('');
    expect(screen.getByRole('button', { name: 'Menu' })).toBeInTheDocument();
  });
});

function statusBar(props: Partial<StatusBarProps> = {}) {
  const onRetry = vi.fn();
  render(<StatusBar build={buildInfo({ appVersion: '1.2.0' })} resolution={cliResolutionFound()} busy={false} onRetry={onRetry} {...props} />);
  return onRetry;
}

describe('StatusBar', () => {
  it('shows both versions in the page footer', () => {
    statusBar();

    expect(screen.getByRole('contentinfo')).toHaveTextContent('app 1.2.0');
    expect(screen.getByRole('contentinfo')).toHaveTextContent('harness 2.48.0');
    expect(screen.queryByText('beta')).toBeNull();
  });

  it('badges a pre-release and hides the harness version on the first run', () => {
    statusBar({ build: buildInfo({ appVersion: '1.2.0-beta.1' }), hideHarness: true });

    expect(screen.getByText('beta')).toBeInTheDocument();
    expect(screen.queryByText(/harness/)).toBeNull();
  });

  it('says it is looking, and offers to look again without a CLI', async () => {
    statusBar({ busy: true });
    expect(screen.getByText('Looking for a devteam CLI…')).toBeInTheDocument();
    cleanup();

    const onRetry = statusBar({ resolution: cliResolutionNotFound() });
    await userEvent.click(screen.getByRole('button', { name: 'Look again' }));
    expect(onRetry).toHaveBeenCalledOnce();
  });
});
