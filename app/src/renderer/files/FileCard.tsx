import { memo } from 'react';
import { X } from 'lucide-react';

import { Button } from '@/components/ui/button';
import { useT } from '../i18n/LanguageProvider.js';
import { KIND_ICONS, extensionOf, kindLabel, kindOfName } from './fileKind.js';
import { ThumbCard } from './ThumbCard.js';
import type { PreviewState } from './usePreviewQueue.js';

/** What a card needs to know about a file. The path stays in the main process; the id stands for it. */
export interface CardFile {
  readonly id: string;
  readonly name: string;
  readonly size: number;
}

/**
 * A file as a square card: the thumbnail of an image or the icon of any other kind, the type, the
 * name and the size. `onOpen` makes the card open the file; `onRemove` adds Remove in the corner.
 * A card with no thumbnail (or still waiting for one) is the same size as one that has.
 */
export const FileCard = memo(function FileCard({
  file,
  preview,
  disabled = false,
  onOpen,
  onRemove,
}: {
  file: CardFile;
  /** `undefined` for a file that gets no thumbnail at all. */
  preview: PreviewState | undefined;
  disabled?: boolean;
  onOpen?: (file: CardFile) => void;
  onRemove?: (id: string) => void;
}) {
  const t = useT();
  const kind = kindOfName(file.name);
  const showing = preview?.phase === 'ready' ? 'image' : preview?.phase === 'loading' ? 'loading' : 'icon';
  return (
    <ThumbCard
      name={file.name}
      size={file.size}
      kind={kindLabel(kind, extensionOf(file.name), t)}
      showing={showing}
      preview={preview}
      icon={KIND_ICONS[kind]}
      {...(onOpen !== undefined ? { onOpen: () => onOpen(file), openLabel: t('projects.files.open', { name: file.name }) } : {})}
    >
      {onRemove !== undefined ? (
        <Button
          type="button"
          variant="secondary"
          size="icon-xs"
          disabled={disabled}
          aria-label={t('projects.files.remove', { name: file.name })}
          data-remove-id={file.id}
          onClick={() => onRemove(file.id)}
          className="absolute top-1 right-1 opacity-90"
        >
          <X aria-hidden="true" />
        </Button>
      ) : null}
    </ThumbCard>
  );
});
