// @vitest-environment jsdom
/** The file components any screen can use: the card, and how a card opens its file. */
import './setup.js';
import '@testing-library/jest-dom/vitest';

import { cleanup, render as renderScreen, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import type { ReactElement } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { Toaster } from '../../src/components/ui/sonner.js';
import { FileCard, type CardFile } from '../../src/renderer/files/FileCard.js';
import { FileGrid } from '../../src/renderer/files/FileGrid.js';
import { useFileOpener, type FileOpenAnswer } from '../../src/renderer/files/useFileOpener.js';
import type { FileOpenMode } from '../../src/shared/fileKinds.js';

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const render = (ui: ReactElement) =>
  renderScreen(
    <>
      {ui}
      <Toaster />
    </>,
  );

const PNG = 'data:image/png;base64,iVBORw0KGgo=';
const pdf: CardFile = { id: 'd1', name: 'briefing.pdf', size: 72704 };
const image: CardFile = { id: 'i1', name: 'logo.png', size: 4300 };

describe('FileCard', () => {
  it('shows a document as the icon of its kind, with its type, name and size, and never as an image', () => {
    render(
      <FileGrid>
        <FileCard file={pdf} preview={undefined} />
      </FileGrid>,
    );
    const card = screen.getByRole('listitem');
    expect(card).toHaveAttribute('data-preview', 'icon');
    expect(card.querySelector('img')).toBeNull();
    expect(card).toHaveTextContent('PDF');
    expect(card).toHaveTextContent('briefing.pdf');
    expect(card).toHaveTextContent('71 KB');
  });

  it('draws the thumbnail of an image once it is ready', () => {
    render(
      <FileGrid>
        <FileCard file={image} preview={{ phase: 'ready', url: PNG }} />
      </FileGrid>,
    );
    expect(screen.getByRole('listitem')).toHaveAttribute('data-preview', 'image');
    expect(screen.getByRole('listitem').querySelector('img')).toHaveAttribute('src', PNG);
  });

  it('is a plain card with no action, a button when it can be opened, and has Remove apart from it', async () => {
    const user = userEvent.setup();
    const onOpen = vi.fn();
    const onRemove = vi.fn();
    const { rerender } = render(
      <FileGrid>
        <FileCard file={pdf} preview={undefined} />
      </FileGrid>,
    );
    expect(screen.queryByRole('button')).not.toBeInTheDocument();

    rerender(
      <FileGrid>
        <FileCard file={pdf} preview={undefined} onOpen={onOpen} onRemove={onRemove} />
      </FileGrid>,
    );
    await user.click(screen.getByRole('button', { name: 'Open briefing.pdf' }));
    expect(onOpen).toHaveBeenCalledWith(pdf);
    await user.click(screen.getByRole('button', { name: 'Remove briefing.pdf' }));
    expect(onRemove).toHaveBeenCalledWith('d1');
    // Removing is not opening.
    expect(onOpen).toHaveBeenCalledTimes(1);
  });
});

function Opener({ open, files }: { open: (id: string, mode: FileOpenMode) => Promise<FileOpenAnswer>; files: readonly CardFile[] }) {
  const opener = useFileOpener(open);
  return (
    <>
      <FileGrid>
        {files.map((file) => (
          <FileCard key={file.id} file={file} preview={undefined} onOpen={opener.openFile} />
        ))}
      </FileGrid>
      {opener.prompt}
    </>
  );
}

describe('useFileOpener', () => {
  const others: readonly CardFile[] = [
    { id: 'w1', name: 'notes.docx', size: 10 },
    { id: 't1', name: 'services.txt', size: 10 },
  ];

  it('sends an image, an audio file and a PDF straight to the preview window', async () => {
    const user = userEvent.setup();
    const open = vi.fn<(id: string, mode: FileOpenMode) => Promise<FileOpenAnswer>>(() => Promise.resolve({ ok: true }));
    render(<Opener open={open} files={[image, pdf, { id: 'a1', name: 'voice.mp3', size: 10 }]} />);
    for (const name of ['logo.png', 'briefing.pdf', 'voice.mp3']) await user.click(screen.getByRole('button', { name: `Open ${name}` }));
    expect(open.mock.calls).toEqual([
      ['i1', 'preview'],
      ['d1', 'preview'],
      ['a1', 'preview'],
    ]);
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });

  it('asks before handing any other kind to the system, and does nothing on Cancel', async () => {
    const user = userEvent.setup();
    const open = vi.fn<(id: string, mode: FileOpenMode) => Promise<FileOpenAnswer>>(() => Promise.resolve({ ok: true }));
    render(<Opener open={open} files={others} />);

    await user.click(screen.getByRole('button', { name: 'Open notes.docx' }));
    expect(await screen.findByRole('dialog', { name: /notes\.docx has no preview in the app/ })).toBeInTheDocument();
    expect(open).not.toHaveBeenCalled();
    await user.click(screen.getByRole('button', { name: 'Cancel' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(open).not.toHaveBeenCalled();

    await user.click(screen.getByRole('button', { name: 'Open services.txt' }));
    await user.click(await screen.findByRole('button', { name: 'Open with the default app' }));
    expect(open.mock.calls).toEqual([['t1', 'system']]);
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
  });

  it('sends one open for a double click', async () => {
    const user = userEvent.setup();
    const pending: ((answer: FileOpenAnswer) => void)[] = [];
    const open = vi.fn<(id: string, mode: FileOpenMode) => Promise<FileOpenAnswer>>(() => new Promise((resolve) => pending.push(resolve)));
    render(<Opener open={open} files={[image]} />);
    await user.dblClick(screen.getByRole('button', { name: 'Open logo.png' }));
    expect(open).toHaveBeenCalledTimes(1);
    pending[0]?.({ ok: true });
    // Once that open has answered, the card opens again.
    await waitFor(async () => {
      await user.click(screen.getByRole('button', { name: 'Open logo.png' }));
      expect(open).toHaveBeenCalledTimes(2);
    });
  });

  it('says so when the file could not be opened', async () => {
    const user = userEvent.setup();
    const open = vi.fn<(id: string, mode: FileOpenMode) => Promise<FileOpenAnswer>>(() =>
      Promise.resolve({ ok: false, message: 'That file is no longer available. Choose it again.' }),
    );
    render(<Opener open={open} files={[image]} />);
    await user.click(screen.getByRole('button', { name: 'Open logo.png' }));
    expect(await screen.findByText('That file is no longer available. Choose it again.')).toBeInTheDocument();
  });
});
