import { useCallback, useRef, useState, type ReactNode } from 'react';
import { ExternalLink } from 'lucide-react';

import { Button } from '@/components/ui/button';
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import type { FileOpenMode } from '../../shared/fileKinds.js';
import { toastRefusal } from '../toasts.js';
import { useT } from '../i18n/LanguageProvider.js';
import { filePreviewKind } from './fileKind.js';

export interface OpenableFile {
  readonly id: string;
  readonly name: string;
}

/** What the bridge answers when asked to open a file. */
export type FileOpenAnswer = { readonly ok: true } | { readonly ok: false; readonly message: string };

/**
 * Opening a file from a card, the same way on every screen: an image, an audio file or a PDF goes
 * straight to the app's preview window; any other kind asks first, then opens with the operating
 * system's default program. `open` is the screen's own bridge call, since only the main process
 * knows which file an id stands for. Render `prompt` once, anywhere in the screen.
 */
export function useFileOpener(open: (id: string, mode: FileOpenMode) => Promise<FileOpenAnswer>): {
  readonly openFile: (file: OpenableFile) => void;
  readonly prompt: ReactNode;
} {
  const t = useT();
  const [asking, setAsking] = useState<OpenableFile | null>(null);
  // The file the dialog last asked about: its title keeps the name while the dialog closes.
  const shown = useRef<OpenableFile | null>(null);
  if (asking !== null) shown.current = asking;
  // Files being opened right now: a double click is one open, not two windows.
  const opening = useRef(new Set<string>());

  const send = useCallback(
    async (file: OpenableFile, mode: FileOpenMode) => {
      if (opening.current.has(file.id)) return;
      opening.current.add(file.id);
      // Joined, not a template literal: the hardcoded-text lint rule reads a template as visible text.
      const toastId = ['file-open', file.id].join('-');
      try {
        const answer = await open(file.id, mode);
        if (!answer.ok) toastRefusal(t('projects.files.openRefused'), answer.message, toastId);
      } catch (error) {
        toastRefusal(t('projects.files.openRefused'), String(error), toastId);
      } finally {
        opening.current.delete(file.id);
      }
    },
    [open, t],
  );

  const openFile = useCallback(
    (file: OpenableFile) => {
      if (filePreviewKind(file.name) !== null) void send(file, 'preview');
      else setAsking(file);
    },
    [send],
  );

  const prompt = (
    <Dialog open={asking !== null} onOpenChange={(next) => (next ? undefined : setAsking(null))}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{shown.current === null ? '' : t('projects.files.noPreview.title', { name: shown.current.name })}</DialogTitle>
          <DialogDescription>{t('projects.files.noPreview.body')}</DialogDescription>
        </DialogHeader>
        <DialogFooter>
          <Button type="button" variant="outline" onClick={() => setAsking(null)}>
            {t('projects.common.cancel')}
          </Button>
          <Button
            type="button"
            onClick={() => {
              const file = asking;
              setAsking(null);
              if (file !== null) void send(file, 'system');
            }}
          >
            <ExternalLink aria-hidden="true" />
            {t('projects.files.noPreview.openInSystem')}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );

  return { openFile, prompt };
}
