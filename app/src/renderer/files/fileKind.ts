import { File, FileAudio, FileCode, FileImage, FileText, FileType, ScrollText, type LucideIcon } from 'lucide-react';

import { fileKind, type FileKind } from '../../shared/fileKinds.js';
import { createTranslator, type MessageKey, type Translate } from '../../shared/i18n/index.js';

export { extensionOf, fileKind, filePreviewKind, kindOfName, wantsThumbnail, type FileKind, type FilePreviewKind } from '../../shared/fileKinds.js';

/** One icon per kind, each a different shape, so a card is told apart by more than its label. */
export const KIND_ICONS: Readonly<Record<FileKind, LucideIcon>> = {
  pdf: FileType,
  word: FileText,
  text: ScrollText,
  markdown: FileCode,
  image: FileImage,
  audio: FileAudio,
  file: File,
};

/** The short type label under the icon: "PDF", "Word", "Image"…, or the extension for anything else. */
export function kindLabel(kind: FileKind, extension: string, t: Translate = createTranslator('en')): string {
  return kind === 'file' && extension !== '' ? extension.toUpperCase() : t(KIND_KEYS[kind]);
}

const KIND_KEYS: Readonly<Record<FileKind, MessageKey>> = {
  pdf: 'projects.files.kind.pdf',
  word: 'projects.files.kind.word',
  text: 'projects.files.kind.text',
  markdown: 'projects.files.kind.markdown',
  image: 'projects.files.kind.image',
  audio: 'projects.files.kind.audio',
  file: 'projects.files.kind.file',
};

/** The icon family of a group of files, from what it accepts and not from its name. */
export function sectionIconKind(extensions: readonly string[]): 'image' | 'document' {
  return extensions.some((extension) => fileKind(extension) === 'image') ? 'image' : 'document';
}

const PNG_DATA_URL = /^data:image\/png;base64,[A-Za-z0-9+/]+={0,2}$/;

/** Only a PNG data URL is drawn; anything else the bridge returns is treated as no thumbnail. */
export function isPreviewUrl(value: unknown): value is string {
  return typeof value === 'string' && PNG_DATA_URL.test(value);
}
