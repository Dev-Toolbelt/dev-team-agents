// @vitest-environment jsdom
/**
 * Regression: a dialog with a data-driven middle (the Unbind quarantine list, a skill's file list)
 * must scroll that middle inside `DialogBody`, so the header and footer stay on screen. jsdom
 * cannot measure layout, so these assert structure: the long content is inside the body, the
 * footer buttons are siblings of the body under `dialog-content`, never inside it.
 */
import './setup.js';
import '@testing-library/jest-dom/vitest';

import { cleanup, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { Dialog, DialogBody, DialogContent, DialogDescription, DialogTitle } from '../../src/components/ui/dialog.js';

import { ProjectCredentials } from '../../src/renderer/credentials/ProjectCredentials.js';
import { IntegrationDialog } from '../../src/renderer/integrations/IntegrationDialog.js';
import { SaveBar } from '../../src/renderer/SaveBar.js';
import { PinDialog, UnbindDialog } from '../../src/renderer/screens/ProjectDialogs.js';
import { Skills } from '../../src/renderer/screens/Skills.js';
import { credentialsView, environment, fakeBridge, installBridge, ok, project, unbindReport } from './support.js';

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

function slots() {
  const content = document.querySelector<HTMLElement>('[data-slot="dialog-content"]');
  const bodies = document.querySelectorAll<HTMLElement>('[data-slot="dialog-body"]');
  const footer = document.querySelector<HTMLElement>('[data-slot="dialog-footer"]');
  expect(content).not.toBeNull();
  expect(bodies).toHaveLength(1);
  expect(footer).not.toBeNull();
  return { content: content!, body: bodies[0]!, footer: footer! };
}

/**
 * The body must own the scrolling. `DialogContent` itself legitimately carries `overflow-y-auto` and a
 * `max-h-[calc(100dvh-2rem)]` cap (the primitive's fallback for body-less dialogs, and the cap that lets
 * the body shrink), so asserting "no overflow on content" would fail on the primitive. What guards the
 * regression is: the body keeps `overflow-y-auto min-h-0 flex-1`, the content stays a flex column, and
 * no dialog adds its own height cap or a competing scroller on top of the primitive's.
 */
function expectScrollClasses(content: HTMLElement, body: HTMLElement) {
  expect(body.className).toMatch(/\boverflow-y-auto\b/);
  expect(body.className).toMatch(/\bmin-h-0\b/);
  expect(body.className).toMatch(/\bflex-1\b/);
  expect(body.tabIndex).toBe(0);
  const tokens = content.className.split(/\s+/);
  expect(tokens).toContain('flex-col');
  expect(tokens.filter((token) => /(^|:)max-h-/.test(token))).toEqual(['max-h-[calc(100dvh-2rem)]']);
  expect(tokens.filter((token) => /(^|:)overflow-/.test(token))).toEqual(['overflow-y-auto']);
}

function skillList() {
  return {
    provider: 'all',
    roots: [{ id: 'claude', path: '/home/u/.claude/skills', exists: true, providers: ['claude'], install_target_for: ['claude'] }],
    skills: [
      {
        name: 'alpha',
        description: 'Does alpha things',
        root: 'claude',
        root_path: '/home/u/.claude/skills',
        path: '/home/u/.claude/skills/alpha',
        providers: ['claude'],
        is_symlink: false,
        link_target: null,
        managed: false,
        status: 'ok',
        error: null,
      },
    ],
  };
}

function expectBodyScrollsFooterStays(content: HTMLElement, body: HTMLElement, footer: HTMLElement) {
  expect(body.parentElement).toBe(content);
  expect(footer.parentElement).toBe(content);
  expect(body.contains(footer)).toBe(false);
  expect(footer.contains(body)).toBe(false);
  expect(content.querySelector('[data-slot="dialog-header"]')?.parentElement).toBe(content);
  expect(body.compareDocumentPosition(footer) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expectScrollClasses(content, body);
}

describe('dialog scrolling structure', () => {
  it('Unbind result: the long quarantine list is in the body, the Done button is not', async () => {
    const user = userEvent.setup();
    const quarantined = Array.from({ length: 60 }, (_, index) => ({ to: `/q/entry-${index}` }));
    installBridge(fakeBridge({ unbindProject: vi.fn(() => Promise.resolve(ok(unbindReport({ quarantined })))) }));
    render(<UnbindDialog open onOpenChange={() => {}} project={project()} name="demo" onUnbound={() => {}} />);

    await user.click(screen.getByRole('checkbox'));
    await user.click(screen.getByRole('button', { name: 'Unbind' }));
    await screen.findByText('/q/entry-59');

    const { content, body, footer } = slots();
    expect(within(body).getByText('/q/entry-0')).toBeInTheDocument();
    expect(within(body).getByText('/q/entry-59')).toBeInTheDocument();
    expect(within(body).queryByRole('button')).toBeNull();
    expect(within(footer).getByRole('button', { name: 'Done' })).toBeInTheDocument();
    expectBodyScrollsFooterStays(content, body, footer);
  });

  it('Unbind confirm state: the body holds the acknowledgement, the footer holds the actions', () => {
    installBridge(fakeBridge({}));
    render(<UnbindDialog open onOpenChange={() => {}} project={project()} name="demo" onUnbound={() => {}} />);

    const { content, body, footer } = slots();
    expect(within(body).getByRole('checkbox')).toBeInTheDocument();
    expect(within(footer).getByRole('button', { name: 'Unbind' })).toBeInTheDocument();
    expectBodyScrollsFooterStays(content, body, footer);
  });

  it('Pin: the version field is in the body and the Set pin button is in the footer', () => {
    installBridge(fakeBridge({}));
    render(<PinDialog open onOpenChange={() => {}} projectId="proj-1" name="demo" currentPin="1.2.3" onChanged={() => {}} />);

    const { content, body, footer } = slots();
    expect(within(body).getByRole('textbox')).toBeInTheDocument();
    expect(within(footer).getByRole('button', { name: 'Set pin' })).toBeInTheDocument();
    expect(within(footer).getByRole('button', { name: 'Release pin' })).toBeInTheDocument();
    expect(within(body).queryByRole('button')).toBeNull();
    expectBodyScrollsFooterStays(content, body, footer);
  });

  it('Skills detail: a long file list is in the body, the footer buttons are not', async () => {
    const user = userEvent.setup();
    const record = {
      name: 'alpha',
      description: 'Does alpha things',
      root: 'claude',
      root_path: '/home/u/.claude/skills',
      path: '/home/u/.claude/skills/alpha',
      providers: ['claude'],
      is_symlink: false,
      link_target: null,
      managed: false,
      status: 'ok',
      error: null,
    } as const;
    const files = Array.from({ length: 80 }, (_, index) => `refs/file-${index}.md`);
    installBridge(
      fakeBridge({
        listSkills: vi.fn(() =>
          Promise.resolve(
            ok({
              provider: 'all',
              roots: [{ id: 'claude', path: '/home/u/.claude/skills', exists: true, providers: ['claude'], install_target_for: ['claude'] }],
              skills: [record],
            } as never),
          ),
        ),
        showSkill: vi.fn(() => Promise.resolve(ok({ ...record, body: 'body', files, files_truncated: false } as never))),
      }),
    );
    render(<Skills environment={environment()} />);

    await user.click(await screen.findByRole('button', { name: 'alpha' }));
    await screen.findByText('refs/file-79.md');

    const { content, body, footer } = slots();
    expect(within(body).getByText('refs/file-0.md')).toBeInTheDocument();
    expect(within(body).getByText('refs/file-79.md')).toBeInTheDocument();
    expect(within(footer).getAllByRole('button').length).toBeGreaterThan(0);
    expectBodyScrollsFooterStays(content, body, footer);
  });
  it('Integration editor: the card children live in the body', () => {
    installBridge(fakeBridge({}));
    render(
      <IntegrationDialog
        open
        onClose={() => {}}
        title="Jira"
        icon={null}
        description="Tracker"
        standing={'ready' as never}
        dirtyCount={0}
        running={false}
        onDiscard={() => {}}
      >
        <section aria-label="card one">one</section>
        <section aria-label="card two">two</section>
      </IntegrationDialog>,
    );

    const content = document.querySelector<HTMLElement>('[data-slot="dialog-content"]')!;
    const body = document.querySelector<HTMLElement>('[data-slot="dialog-body"]')!;
    expect(within(body).getByLabelText('card one')).toBeInTheDocument();
    expect(within(body).getByLabelText('card two')).toBeInTheDocument();
    expect(body.parentElement).toBe(content);
    expect(content.querySelector('[data-slot="dialog-header"]')?.parentElement).toBe(content);
    expect(body).toHaveAttribute('role', 'region');
    expectScrollClasses(content, body);
  });

  it('Skills remove: the outcome is in the body, the buttons are in the footer', async () => {
    const user = userEvent.setup();
    const removeSkill = vi.fn(() =>
      Promise.resolve(
        ok({ name: 'alpha', root: 'claude', path: '/p', providers: ['claude'], action: 'quarantined' as const, quarantined_to: '/store/quarantine/alpha-1', link_target: null }),
      ),
    );
    installBridge(fakeBridge({ listSkills: vi.fn(() => Promise.resolve(ok(skillList() as never))), removeSkill }));
    render(<Skills environment={environment()} />);

    await user.click(await screen.findByRole('button', { name: /remove alpha from claude/i }));
    await user.click(within(await screen.findByRole('dialog')).getByRole('button', { name: 'Remove' }));
    await screen.findByText('/store/quarantine/alpha-1');

    const { content, body, footer } = slots();
    expect(within(body).getByText('/store/quarantine/alpha-1')).toBeInTheDocument();
    expect(within(body).queryByRole('button')).toBeNull();
    expect(within(footer).getAllByRole('button').length).toBeGreaterThan(0);
    expectBodyScrollsFooterStays(content, body, footer);
  });

  it('Skills install: the options are in the body, the Install action is in the footer', async () => {
    const user = userEvent.setup();
    installBridge(fakeBridge({ listSkills: vi.fn(() => Promise.resolve(ok(skillList() as never))) }));
    render(<Skills environment={environment()} />);

    await user.click(await screen.findByRole('button', { name: 'Install skill' }));
    await screen.findByRole('dialog');

    const { content, body, footer } = slots();
    expect(within(body).getAllByRole('checkbox').length).toBeGreaterThan(0);
    expect(within(footer).getAllByRole('button').length).toBeGreaterThan(0);
    expectBodyScrollsFooterStays(content, body, footer);
  });

  it('Move secrets: the long secret list is in the body, the confirm button is in the footer', async () => {
    const user = userEvent.setup();
    const found = Array.from({ length: 40 }, (_, index) => ({ pointer: `/svc/secret-${index}`, production: false }));
    installBridge(
      fakeBridge({
        credentialsLocalShow: vi.fn(() =>
          Promise.resolve(
            ok(credentialsView({ data: { svc: { $secrets: ['password'], password: { secret: true, set: true, marked: true, stored: null }, host: 'h.test' } } })),
          ),
        ),
        credentialsLocalSecureList: vi.fn(() => Promise.resolve(ok({ path: 'p', secrets: found, hash: 'hash-1' }))),
      }),
    );
    render(<ProjectCredentials project={project()} environment={environment()} onDirtyChange={vi.fn()} onRunningChange={vi.fn()} />);

    await screen.findByText('Stored as plain text in the file.');
    await user.click(screen.getByRole('button', { name: 'Secure plaintext secrets' }));
    await screen.findByRole('dialog');

    const { content, body, footer } = slots();
    expect(within(body).getByText('/svc/secret-0')).toBeInTheDocument();
    expect(within(body).getByText('/svc/secret-39')).toBeInTheDocument();
    expect(within(footer).getByRole('button', { name: 'Move out of the file' })).toBeInTheDocument();
    expectBodyScrollsFooterStays(content, body, footer);
  });

  it('Pin: initial focus lands on the field, not on the focusable body', async () => {
    installBridge(fakeBridge({}));
    render(<PinDialog open onOpenChange={() => {}} projectId="proj-1" name="demo" currentPin="1.2.3" onChanged={() => {}} />);
    await screen.findByRole('dialog');
    expect(document.activeElement).not.toBe(slots().body);
    expect(within(slots().body).getByRole('textbox')).toHaveFocus();
  });

  function Probe({ onOpenAutoFocus, withBody = true, withField = true }: { onOpenAutoFocus?: (event: Event) => void; withBody?: boolean; withField?: boolean }) {
    return (
      <Dialog open>
        <DialogContent showCloseButton={false} onOpenAutoFocus={onOpenAutoFocus}>
          <DialogTitle>Probe</DialogTitle>
          <DialogDescription>d</DialogDescription>
          {withBody ? <DialogBody>{withField ? <input aria-label="field" /> : <p>text</p>}</DialogBody> : null}
        </DialogContent>
      </Dialog>
    );
  }

  it('a caller onOpenAutoFocus runs first and preventDefault skips the redirect', async () => {
    const calls: string[] = [];
    const prevent = vi.fn((event: Event) => {
      calls.push('caller');
      event.preventDefault();
    });
    const { unmount } = render(<Probe onOpenAutoFocus={prevent} />);
    await screen.findByRole('dialog');
    expect(prevent).toHaveBeenCalledTimes(1);
    expect(screen.getByLabelText('field')).not.toHaveFocus();
    unmount();

    const passive = vi.fn((_event: Event) => {});
    render(<Probe onOpenAutoFocus={passive} />);
    await screen.findByRole('dialog');
    expect(passive).toHaveBeenCalledTimes(1);
    expect(screen.getByLabelText('field')).toHaveFocus();
  });

  it('with nothing tabbable, focus falls back to the dialog itself', async () => {
    render(<Probe withField={false} />);
    const dialog = await screen.findByRole('dialog');
    expect(dialog).toHaveFocus();
    expect(document.querySelector('[data-slot="dialog-body"]')).not.toHaveFocus();
  });

  it('an explicit aria-label on the body wins over the dialog title', async () => {
    installBridge(fakeBridge({}));
    render(
      <IntegrationDialog open onClose={() => {}} title="Jira" icon={null} description="Tracker" standing={'ready' as never} dirtyCount={0} running={false} onDiscard={() => {}}>
        <p>x</p>
      </IntegrationDialog>,
    );
    const dialog = await screen.findByRole('dialog');
    await waitFor(() => expect(within(dialog).getByRole('region')).toHaveAccessibleName('Jira settings'));
  });

  it('without any name the body keeps its tab stop but has no region role', () => {
    render(
      <DialogBody>
        <p>x</p>
      </DialogBody>,
    );
    const body = document.querySelector<HTMLElement>('[data-slot="dialog-body"]')!;
    expect(body.tabIndex).toBe(0);
    expect(body).not.toHaveAttribute('role');
  });

  it('inline Save bar is sticky only when asked to be', () => {
    const props = { dirtyCount: 1, invalid: 0, status: 's', saving: false, canSave: true, withheld: null, onDiscard: () => {}, onSave: () => {}, inline: true };
    const { rerender } = render(<SaveBar {...props} sticky />);
    expect(screen.getByRole('region')).toHaveClass('sticky', 'bottom-0');
    rerender(<SaveBar {...props} />);
    expect(screen.getByRole('region').className).not.toMatch(/\bsticky\b/);
  });

  it('the body is a region named after the dialog title', async () => {
    installBridge(fakeBridge({}));
    render(<PinDialog open onOpenChange={() => {}} projectId="proj-1" name="demo" currentPin="1.2.3" onChanged={() => {}} />);
    const dialog = await screen.findByRole('dialog');
    const region = within(dialog).getByRole('region');
    await waitFor(() => expect(region).toHaveAccessibleName(within(dialog).getByRole('heading').textContent!));
  });
});
