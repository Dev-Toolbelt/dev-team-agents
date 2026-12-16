// @vitest-environment jsdom
/**
 * The shell. What it must never do: sit on "Looking for a devteam CLI…" after a startup
 * call rejected, or let one screen's render error take the header, tabs and bell with it.
 */
import './setup.js';
import '@testing-library/jest-dom/vitest';

import { cleanup, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { App } from '../../src/renderer/App.js';
import { isPrerelease } from '../../src/shared/appVersion.js';
import { buildInfo, cliResolutionFound, cliResolutionNotFound, fakeBridge, handshakeView, installBridge, ok } from './support.js';

const state = vi.hoisted(() => ({ catalogThrows: true }));

vi.mock('../../src/renderer/screens/Catalog.js', () => ({
  Catalog: () => {
    if (state.catalogThrows) throw new Error('catalog exploded');
    return <p>catalog is fine</p>;
  },
}));

async function openFromMenu(user: ReturnType<typeof userEvent.setup>, item: string) {
  await user.click(await screen.findByRole('button', { name: 'Menu' }));
  await user.click(await screen.findByRole('menuitem', { name: item }));
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  state.catalogThrows = true;
});

describe('App — start-up', () => {
  it('shows the failure and a retry when a start-up call rejects, and recovers on retry', async () => {
    const user = userEvent.setup();
    const resolveCli = vi
      .fn()
      .mockRejectedValueOnce(new Error('main process gone'))
      .mockResolvedValue(cliResolutionFound());
    installBridge(fakeBridge({ resolveCli }));

    render(<App />);

    expect(await screen.findByText(/could not finish its start-up checks/i)).toBeInTheDocument();
    expect(screen.getByText(/main process gone/)).toBeInTheDocument();
    expect(screen.queryByText(/running the first-run checks/i)).not.toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: /try again/i }));

    expect(await screen.findByRole('tab', { name: 'Projects' })).toBeInTheDocument();
    expect(screen.queryByText(/could not finish its start-up checks/i)).not.toBeInTheDocument();
  });
});

describe('App — the status bar names this app’s version', () => {
  it('shows the app version before the harness’s, in the footer, with a beta badge while it is a pre-release', async () => {
    installBridge(fakeBridge({ buildInfo: vi.fn(() => Promise.resolve(buildInfo({ appVersion: '0.0.0' }))) }));
    render(<App />);
    const version = await screen.findByText('app 0.0.0');
    expect(version).toHaveTextContent('beta');
    const harness = await screen.findByText(/^harness /);
    expect(version.compareDocumentPosition(harness) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    const footer = screen.getByRole('contentinfo');
    expect(footer).toContainElement(version);
    expect(footer).toContainElement(harness);
    expect(screen.queryByText(/^store /)).not.toBeInTheDocument();
  });

  it('drops the badge at a stable version', async () => {
    installBridge(fakeBridge({ buildInfo: vi.fn(() => Promise.resolve(buildInfo({ appVersion: '1.2.0' }))) }));
    render(<App />);
    expect(await screen.findByText('app 1.2.0')).not.toHaveTextContent('beta');
  });

  it('calls 0.x, suffixed and unparseable versions pre-releases, and plain ≥1 versions stable', () => {
    for (const version of ['0.0.0', '0.9.3', '1.0.0-beta.1', 'v2.0.0-rc.1', 'dev', '']) {
      expect(isPrerelease(version), version).toBe(true);
    }
    for (const version of ['1.0.0', 'v1.4.2', '2.0.0+build.7']) {
      expect(isPrerelease(version), version).toBe(false);
    }
  });
});

describe('App — the footer and the versions around the Board', () => {
  const boardBridge = (appVersion = '0.0.0') =>
    installBridge(fakeBridge({ buildInfo: vi.fn(() => Promise.resolve(buildInfo({ appVersion }))) }));

  it('hides the status bar while the Board tab is active and brings it back on the other tabs', async () => {
    const user = userEvent.setup();
    boardBridge();
    render(<App />);
    await screen.findByRole('tab', { name: 'Projects' });
    expect(screen.getByRole('contentinfo')).toBeInTheDocument();

    await openFromMenu(user, 'Board');
    expect(screen.queryByRole('contentinfo')).not.toBeInTheDocument();

    await openFromMenu(user, 'Projects');
    expect(screen.getByRole('contentinfo')).toBeInTheDocument();
  });

  it('keeps focus in the Board when ArrowRight activates it from the tab strip', async () => {
    const user = userEvent.setup();
    boardBridge();
    render(<App />);
    (await screen.findByRole('tab', { name: 'Projects' })).focus();
    await user.keyboard('{ArrowRight}');

    const panel = await screen.findByRole('tabpanel', { name: 'Board' });
    expect(screen.queryByRole('tab', { name: 'Board' })).not.toBeInTheDocument();
    await waitFor(() => expect(document.activeElement).not.toBe(document.body));
    expect(panel).toContainElement(document.activeElement as HTMLElement);
  });

  it('[spec:app-run-center#S27] drops the Projects, Board, Runs and Integrations tab bar on the Board and offers them in the menu', async () => {
    const user = userEvent.setup();
    boardBridge();
    render(<App />);
    expect(await screen.findByRole('tab', { name: 'Projects', selected: true })).toBeInTheDocument();
    expect(screen.getByRole('tab', { name: 'Integrations' })).toBeInTheDocument();

    await openFromMenu(user, 'Board');
    for (const name of ['Projects', 'Board', 'Runs', 'Integrations']) {
      expect(screen.queryByRole('tab', { name })).not.toBeInTheDocument();
    }

    await user.click(screen.getByRole('button', { name: 'Menu' }));
    const items = (await screen.findAllByRole('menuitem')).map((item) => item.textContent);
    expect(items.slice(0, 4)).toEqual(['Projects', 'Board', 'Runs', 'Integrations']);
    expect(screen.getByRole('menuitem', { name: 'Board' })).toHaveAttribute('aria-current', 'page');
    await user.click(screen.getByRole('menuitem', { name: 'Projects' }));
    expect(await screen.findByRole('tab', { name: 'Projects', selected: true })).toBeInTheDocument();
  });

  it('shows the app version with its beta badge and the harness line at the foot of the menu', async () => {
    const user = userEvent.setup();
    boardBridge('0.0.0');
    render(<App />);
    await screen.findByRole('tab', { name: 'Projects' });
    await openFromMenu(user, 'Board');

    await user.click(screen.getByRole('button', { name: 'Menu' }));
    const menu = await screen.findByRole('menu');

    expect(within(menu).getByText('app 0.0.0')).toHaveTextContent('beta');
    expect(await within(menu).findByText(/^harness /)).toBeInTheDocument();
  });

  it('leads back from the Board overview to the tab the person came from, and to Projects by default', async () => {
    const user = userEvent.setup();
    boardBridge();
    render(<App />);
    await screen.findByRole('tab', { name: 'Projects' });
    await openFromMenu(user, 'Board');
    await user.click(await screen.findByRole('button', { name: 'Back to Projects' }));
    expect(screen.getByRole('tab', { name: 'Projects', selected: true })).toBeInTheDocument();

    await openFromMenu(user, 'Global Skills');
    await openFromMenu(user, 'Board');
    await user.click(await screen.findByRole('button', { name: 'Back to Global Skills' }));
    expect(screen.queryByRole('tab', { name: 'Board', selected: true })).not.toBeInTheDocument();
    expect(screen.getByRole('contentinfo')).toBeInTheDocument();
  });
});

describe('App — pending project handshake', () => {
  it('still renders when takePendingProject rejects', async () => {
    installBridge(fakeBridge({ takePendingProject: vi.fn(() => Promise.reject(new Error('untrusted sender'))) }));
    render(<App />);
    expect(await screen.findByRole('tab', { name: 'Projects' })).toBeInTheDocument();
  });
});

describe('App — a failing screen', () => {
  it('keeps the shell, names the screen, and recovers on Try again', async () => {
    const user = userEvent.setup();
    vi.spyOn(console, 'error').mockImplementation(() => undefined);
    installBridge(fakeBridge());

    render(<App />);
    await openFromMenu(user, 'Catalog');

    expect(await screen.findByText(/The Catalog screen hit an unexpected error/)).toBeInTheDocument();
    expect(screen.getByText('catalog exploded')).toBeInTheDocument();
    // The shell is still there: the tabs and the menu work.
    expect(screen.getByRole('tab', { name: 'Integrations' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Menu' })).toBeInTheDocument();

    state.catalogThrows = false;
    await user.click(screen.getByRole('button', { name: /try again/i }));

    expect(await screen.findByText('catalog is fine')).toBeInTheDocument();
  });

  it('moves focus to the fallback when a screen throws', async () => {
    const user = userEvent.setup();
    vi.spyOn(console, 'error').mockImplementation(() => undefined);
    installBridge(fakeBridge());

    render(<App />);
    await openFromMenu(user, 'Catalog');

    const fallback = await screen.findByRole('alert');
    await waitFor(() => expect(fallback).toHaveFocus());
  });
});

describe('App — the Integrations tab', () => {
  it('keeps a typed token when closing the editor is declined', async () => {
    const user = userEvent.setup();
    const notConnected = {
      name: 'github', title: 'GitHub', description: '', homepage: null,
      auth: { kind: 'token', label: 'Personal access token', help: null, has_token: false, stale: false, backend: null },
      fields: [], account: {}, project: null, detected: {}, connected: false, project_configured: false,
      status: { state: 'not_connected', checked_at: null, summary: '', facts: [] },
    };
    const integrationList = vi.fn(() => Promise.resolve({ ok: true as const, data: { project_id: null, integrations: [notConnected] }, command: 'devteam integration list', durationMs: 0 }));
    installBridge(fakeBridge({ integrationList } as never));
    render(<App />);
    await user.click(await screen.findByRole('tab', { name: 'Integrations' }));
    await user.click(await screen.findByRole('button', { name: 'Open GitHub settings' }));
    await user.type(await screen.findByLabelText('Personal access token'), 'ghp_draft');
    await user.keyboard('{Escape}');
    await user.click(within(await screen.findByRole('dialog', { name: 'Discard unsaved changes?' })).getByRole('button', { name: 'Keep editing' }));
    expect(screen.getByLabelText('Personal access token')).toHaveValue('ghp_draft');
  });
});

describe('App — the no-CLI screen offers to install the CLI on Windows (ADR-0028)', () => {
  const onWindows = () => vi.spyOn(window.navigator, 'platform', 'get').mockReturnValue('Win32');

  it('installs, then looks again — and finds the CLI the installer placed', async () => {
    onWindows();
    const user = userEvent.setup();
    const resolveCli = vi.fn().mockResolvedValueOnce(cliResolutionNotFound()).mockResolvedValue(cliResolutionFound());
    const installCli = vi.fn(() => Promise.resolve({ outcome: 'installed' as const, message: 'devteam 2.49.0 is installed.', version: '2.49.0' }));
    installBridge(fakeBridge({ resolveCli, installCli }));

    render(<App />);
    await user.click(await screen.findByRole('button', { name: 'Install the CLI' }));

    expect(installCli).toHaveBeenCalledTimes(1);
    expect(await screen.findByRole('tab', { name: 'Projects' })).toBeInTheDocument();
    expect(resolveCli).toHaveBeenCalledTimes(2);
  });

  it('says why when nothing was installed, and does not look again', async () => {
    onWindows();
    const user = userEvent.setup();
    const resolveCli = vi.fn(() => Promise.resolve(cliResolutionNotFound()));
    const installCli = vi.fn(() =>
      Promise.resolve({ outcome: 'checksum-mismatch' as const, message: 'devteam-setup-2.49.0-x64.exe does not match the SHA-256 its release lists, so it was not run.' }),
    );
    installBridge(fakeBridge({ resolveCli, installCli }));

    render(<App />);
    await user.click(await screen.findByRole('button', { name: 'Install the CLI' }));

    expect(await screen.findByRole('status')).toHaveTextContent(/does not match the SHA-256/);
    expect(resolveCli).toHaveBeenCalledTimes(1);
  });

  it('says what went wrong when the install call itself rejects', async () => {
    onWindows();
    const user = userEvent.setup();
    const installCli = vi.fn(() => Promise.reject(new Error('main process gone')));
    installBridge(fakeBridge({ resolveCli: vi.fn(() => Promise.resolve(cliResolutionNotFound())), installCli }));

    render(<App />);
    await user.click(await screen.findByRole('button', { name: 'Install the CLI' }));

    expect(await screen.findByRole('status')).toHaveTextContent(/could not be started.*main process gone/);
    expect(screen.getByRole('button', { name: 'Install the CLI' })).toBeEnabled();
  });

  it('says so when the install succeeded but the CLI is still not found', async () => {
    onWindows();
    const user = userEvent.setup();
    const installCli = vi.fn(() => Promise.resolve({ outcome: 'installed' as const, message: 'devteam 2.49.0 is installed.', version: '2.49.0' }));
    installBridge(fakeBridge({ resolveCli: vi.fn(() => Promise.resolve(cliResolutionNotFound())), installCli }));

    render(<App />);
    await user.click(await screen.findByRole('button', { name: 'Install the CLI' }));

    expect(await screen.findByRole('status')).toHaveTextContent(/is installed\. The app has not found it yet/);
  });

  it('is offered on macOS too (ADR-0030), alongside the remedy, and shows the command it could not run', async () => {
    vi.spyOn(window.navigator, 'platform', 'get').mockReturnValue('MacIntel');
    const user = userEvent.setup();
    const installCli = vi.fn(() =>
      Promise.resolve({ outcome: 'manual' as const, message: 'Homebrew was not found.', command: 'curl -fsSL https://example.test/i.sh | bash' }),
    );
    installBridge(fakeBridge({ resolveCli: vi.fn(() => Promise.resolve(cliResolutionNotFound())), installCli }));

    render(<App />);
    expect(await screen.findByText('No devteam CLI on this host')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Install the CLI' }));
    expect(await screen.findByLabelText('Command')).toHaveTextContent('curl -fsSL https://example.test/i.sh | bash');
  });

  it('is not offered on other systems', async () => {
    vi.spyOn(window.navigator, 'platform', 'get').mockReturnValue('Linux x86_64');
    installBridge(fakeBridge({ resolveCli: vi.fn(() => Promise.resolve(cliResolutionNotFound())) }));

    render(<App />);
    expect(await screen.findByText('No devteam CLI on this host')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Install the CLI' })).not.toBeInTheDocument();
  });
});

describe('App — the read-only compatibility banner', () => {
  const tooOld = () => Promise.resolve(ok(handshakeView({ mayWrite: false, summary: 'The store uses a shape this app does not know.' })));

  it('offers the updated app and opens the download page on click', async () => {
    const user = userEvent.setup();
    const bridge = fakeBridge({ handshake: vi.fn(tooOld) });
    installBridge(bridge);
    render(<App />);

    const button = await screen.findByRole('button', { name: 'Download the updated app' });
    expect(bridge.openReleasesPage).not.toHaveBeenCalled();
    await user.click(button);
    expect(bridge.openReleasesPage).toHaveBeenCalledOnce();
  });

  it('says so when the page could not be opened', async () => {
    const user = userEvent.setup();
    installBridge(fakeBridge({ handshake: vi.fn(tooOld), openReleasesPage: vi.fn(() => Promise.reject(new Error('no browser'))) }));
    render(<App />);

    await user.click(await screen.findByRole('button', { name: 'Download the updated app' }));
    expect(await screen.findByText(/Could not open the download page/)).toBeInTheDocument();
  });

  it('offers nothing while the app may write', async () => {
    installBridge(fakeBridge());
    render(<App />);
    await screen.findByRole('tab', { name: 'Projects' });
    expect(screen.queryByRole('button', { name: 'Download the updated app' })).not.toBeInTheDocument();
  });
});

describe('App — the unsigned-build banner', () => {
  const packagedUnsigned = () => buildInfo({ packaged: true, codeSigned: false });

  it('does not repeat the unsigned state on Windows', async () => {
    vi.spyOn(window.navigator, 'platform', 'get').mockReturnValue('Win32');
    installBridge(fakeBridge({ buildInfo: vi.fn(() => Promise.resolve(packagedUnsigned())) }));
    render(<App />);
    await screen.findByRole('tab', { name: 'Projects' });
    expect(screen.queryByText('This build is not signed')).not.toBeInTheDocument();
    expect(screen.queryByText('This build is not signed or notarised')).not.toBeInTheDocument();
  });

  it('keeps the Apple wording on macOS', async () => {
    vi.spyOn(window.navigator, 'platform', 'get').mockReturnValue('MacIntel');
    installBridge(fakeBridge({ buildInfo: vi.fn(() => Promise.resolve(packagedUnsigned())) }));
    render(<App />);
    const banner = (await screen.findByText('This build is not signed or notarised')).closest('[role="alert"]')!;
    expect(banner).toHaveTextContent(/Apple Developer ID/);
  });
});

describe('App — the header menu', () => {
  it('reads as pressed only while a non-tab screen is open', async () => {
    state.catalogThrows = false;
    const user = userEvent.setup();
    installBridge(fakeBridge());
    render(<App />);
    await screen.findByRole('tab', { name: 'Projects', selected: true });
    expect(screen.getByRole('button', { name: 'Menu' })).toHaveAttribute('data-active', 'false');

    await openFromMenu(user, 'Catalog');
    await screen.findByText('catalog is fine');
    expect(screen.getByRole('button', { name: 'Menu' })).toHaveAttribute('data-active', 'true');

    await openFromMenu(user, 'Board');
    expect(screen.getByRole('button', { name: 'Menu' })).toHaveAttribute('data-active', 'false');
  });

  it('lists Catalog and Global Skills instead of tabs, and opens them', async () => {
    state.catalogThrows = false;
    const user = userEvent.setup();
    installBridge(fakeBridge());
    render(<App />);
    await screen.findByRole('tab', { name: 'Projects' });
    for (const gone of ['Catalog', 'Global Skills', 'Diagnosis', 'Account']) {
      expect(screen.queryByRole('tab', { name: gone })).not.toBeInTheDocument();
    }
    expect(screen.queryByText('unsigned build')).not.toBeInTheDocument();

    await openFromMenu(user, 'Catalog');
    expect(await screen.findByText('catalog is fine')).toBeInTheDocument();
    // The app's own tab strip; the Board screen keeps a tab strip of its own, mounted while hidden.
    expect(within(screen.getAllByRole('tablist')[0]!).queryByRole('tab', { selected: true })).not.toBeInTheDocument();
    await waitFor(() => expect(screen.getByRole('tabpanel', { name: 'Catalog' })).toHaveFocus());
    await user.click(screen.getByRole('button', { name: 'Menu' }));
    expect(await screen.findByRole('menuitem', { name: 'Catalog' })).toHaveAttribute('aria-current', 'page');
    await user.click(screen.getByRole('menuitem', { name: 'Global Skills' }));
    expect(screen.queryByText('catalog is fine')).not.toBeInTheDocument();
    await waitFor(() => expect(screen.getByRole('tabpanel', { name: 'Global Skills' })).toHaveFocus());

    await user.click(screen.getByRole('tab', { name: 'Projects' }));
    expect(screen.getByRole('tab', { name: 'Projects', selected: true })).toBeInTheDocument();
  });
});
