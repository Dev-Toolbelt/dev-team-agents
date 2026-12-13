// @vitest-environment jsdom
import './setup.js';
import '@testing-library/jest-dom/vitest';
import { useState } from 'react';
import { cleanup, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, expect, it } from 'vitest';
import { AppDialog } from '../../src/components/AppDialog.js';

afterEach(cleanup);

function Example({ focusContent = false }: { focusContent?: boolean }) {
  const [open, setOpen] = useState(false);
  return <>
    <button onClick={() => setOpen(true)}>Open preferences</button>
    <AppDialog open={open} onOpenChange={setOpen} title="Preferences" description="Choose a display name." focusContent={focusContent}
      footer={<button onClick={() => setOpen(false)}>Save</button>}>
      <label>Display name<input defaultValue="Dev team" /></label>
    </AppDialog>
  </>;
}

it('provides the shared brand, accessible heading, content and footer for an ordinary form', async () => {
  const user = userEvent.setup();
  render(<Example />);
  await user.click(screen.getByRole('button', { name: 'Open preferences' }));
  const dialog = screen.getByRole('dialog', { name: 'Preferences' });
  expect(dialog).toHaveAccessibleDescription('Choose a display name.');
  expect(within(dialog).getByRole('img', { name: 'Dev Team Agents' })).toBeInTheDocument();
  expect(within(dialog).getByRole('textbox', { name: 'Display name' })).toHaveFocus();
  await user.clear(screen.getByRole('textbox'));
  await user.type(screen.getByRole('textbox'), 'New name');
  await user.click(within(dialog).getByRole('button', { name: 'Save' }));
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  expect(screen.getByRole('button', { name: 'Open preferences' })).toHaveFocus();
});

it('supports content focus for status dialogs and restores the opener on Escape or Close', async () => {
  const user = userEvent.setup();
  render(<Example focusContent />);
  const opener = screen.getByRole('button', { name: 'Open preferences' });
  await user.click(opener);
  expect(screen.getByRole('dialog')).toHaveFocus();
  await user.keyboard('{Escape}');
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  expect(opener).toHaveFocus();
  await user.click(opener);
  await user.click(screen.getByRole('button', { name: 'Close' }));
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  expect(opener).toHaveFocus();
});
