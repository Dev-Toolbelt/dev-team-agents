// @vitest-environment jsdom
/** The project's mark and the field that changes it (ADR-0124). */
import './setup.js';
import '@testing-library/jest-dom/vitest';

import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { ProjectIcon } from '../../src/renderer/navigation/ProjectIcon.js';
import { ProjectIconField } from '../../src/renderer/navigation/ProjectIconField.js';
import { ProjectsDirectoryProvider } from '../../src/renderer/navigation/ProjectsDirectory.js';
import { TabScope } from '../../src/renderer/navigation/tabScope.js';
import type { DevteamBridge } from '../../src/shared/api.js';
import { fakeBridge, installBridge, ok, project } from './support.js';

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const IMAGE = 'data:image/png;base64,AAAA';
const WITH_IMAGE = { ok: true as const, icon: { color: 'teal' as const, image: IMAGE } };

function mount(overrides: Partial<DevteamBridge> = {}) {
  installBridge(
    fakeBridge({
      listProjects: vi.fn(() => Promise.resolve(ok({ current: '2.48.0', projects: [project()] }))),
      projectIcons: vi.fn(() => Promise.resolve({ 'proj-1': { color: 'teal' as const, image: null } })),
      ...overrides,
    }),
  );
  return render(
    <ProjectsDirectoryProvider>
      <ProjectIconField projectId="proj-1" name="My app" />
    </ProjectsDirectoryProvider>,
  );
}

const uploadButton = () => screen.getByRole('button', { name: 'Upload an icon for My app' });
const image = () => uploadButton().querySelector('img');

describe('ProjectIcon', () => {
  it('shows the initials on the color, hidden from assistive technology', () => {
    const { container } = render(<ProjectIcon icon={{ color: 'blue', image: null }} name="my-app" />);
    const mark = container.querySelector('[data-project-icon]')!;

    expect(mark).toHaveTextContent('MA');
    expect(mark).toHaveAttribute('aria-hidden', 'true');
    expect(mark).toHaveStyle({ backgroundColor: '#1d4ed8' });
  });

  it('shows the image instead of the initials', () => {
    const { container } = render(<ProjectIcon icon={{ color: 'blue', image: IMAGE }} name="my-app" />);

    expect(container.querySelector('img')).toHaveAttribute('src', IMAGE);
    expect(container).not.toHaveTextContent('MA');
  });
});

describe('ProjectIconField', () => {
  it('opens the picker from the keyboard and shows the chosen image', async () => {
    const user = userEvent.setup();
    const chooseProjectIcon = vi.fn(() => Promise.resolve(WITH_IMAGE));
    mount({ chooseProjectIcon });

    await user.tab();
    expect(uploadButton()).toHaveFocus();
    await user.keyboard('{Enter}');

    await waitFor(() => expect(image()).toHaveAttribute('src', IMAGE));
    expect(chooseProjectIcon).toHaveBeenCalledWith('proj-1');
    expect(screen.getByRole('status')).toHaveTextContent('Icon updated');
  });

  it('says nothing when the picker is closed', async () => {
    const user = userEvent.setup();
    const chooseProjectIcon = vi.fn(() => Promise.resolve({ ok: false as const, reason: 'cancelled' as const }));
    mount({ chooseProjectIcon });

    await user.click(uploadButton());

    await waitFor(() => expect(screen.getByRole('status')).toBeEmptyDOMElement());
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  });

  it('sends a dropped file as bytes', async () => {
    const setProjectIcon = vi.fn(() => Promise.resolve(WITH_IMAGE));
    mount({ setProjectIcon });
    const file = new File([new Uint8Array([1, 2, 3])], 'logo.png', { type: 'image/png' });
    const dataTransfer = { types: ['Files'], files: [file] };

    // `false`: the default is prevented, so the window does not open the file.
    expect(fireEvent.dragOver(uploadButton(), { dataTransfer })).toBe(false);
    expect(fireEvent.drop(uploadButton(), { dataTransfer })).toBe(false);

    await waitFor(() => expect(image()).toHaveAttribute('src', IMAGE));
    expect(setProjectIcon).toHaveBeenCalledWith('proj-1', new Uint8Array([1, 2, 3]));
  });

  it('refuses a dropped file over 1 MB without reading it', async () => {
    const setProjectIcon = vi.fn(() => Promise.resolve(WITH_IMAGE));
    mount({ setProjectIcon });
    const file = new File([new Uint8Array(1024 * 1024 + 1)], 'huge.png', { type: 'image/png' });
    const arrayBuffer = vi.spyOn(file, 'arrayBuffer');

    fireEvent.drop(uploadButton(), { dataTransfer: { types: ['Files'], files: [file] } });

    expect(await screen.findByRole('alert')).toHaveTextContent('That file is larger than 1 MB. Choose a smaller image.');
    expect(arrayBuffer).not.toHaveBeenCalled();
    expect(setProjectIcon).not.toHaveBeenCalled();
  });

  it('shows the message it received when the file is refused', async () => {
    const user = userEvent.setup();
    const chooseProjectIcon = vi.fn(() =>
      Promise.resolve({ ok: false as const, reason: 'too-large' as const, message: 'The image is larger than 1 MB.' }),
    );
    mount({ chooseProjectIcon });

    await user.click(uploadButton());

    expect(await screen.findByRole('alert')).toHaveTextContent('The image is larger than 1 MB.');
    expect(image()).toBeNull();
  });

  it('removes the image, goes back to the initials and keeps the focus in the field', async () => {
    const user = userEvent.setup();
    const removeProjectIcon = vi.fn(() => Promise.resolve({ ok: true as const, icon: { color: 'teal' as const, image: null } }));
    mount({ projectIcons: vi.fn(() => Promise.resolve({ 'proj-1': WITH_IMAGE.icon })), removeProjectIcon });

    await user.click(await screen.findByRole('button', { name: 'Remove image' }));

    await waitFor(() => expect(image()).toBeNull());
    expect(removeProjectIcon).toHaveBeenCalledWith('proj-1');
    expect(uploadButton()).toHaveTextContent('MA');
    expect(uploadButton()).toHaveFocus();
    expect(screen.queryByRole('button', { name: 'Remove image' })).not.toBeInTheDocument();
  });

  it('scopes its ids to the workspace tab', () => {
    installBridge(fakeBridge());
    render(
      <ProjectsDirectoryProvider>
        <TabScope tabId="one">
          <ProjectIconField projectId="proj-1" name="My app" />
        </TabScope>
        <TabScope tabId="two">
          <ProjectIconField projectId="proj-1" name="My app" />
        </TabScope>
      </ProjectsDirectoryProvider>,
    );
    const ids = Array.from(document.querySelectorAll('[id^="project-icon"]'), (element) => element.id);

    expect(ids).toHaveLength(4);
    expect(new Set(ids).size).toBe(4);
  });
});
