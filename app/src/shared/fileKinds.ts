/**
 * What a file is, decided from its name alone. Shared by the main process, which chooses how a
 * file may be opened, and the renderer, which chooses its icon: one table, so the two cannot
 * disagree about what a `.pdf` is.
 */

/** The family a file belongs to, for its icon and its short label. Anything unknown is `file`. */
export type FileKind = 'pdf' | 'word' | 'text' | 'markdown' | 'image' | 'audio' | 'file';

/** What the app's own preview window can show. Everything else is handed to the operating system. */
export type FilePreviewKind = 'image' | 'audio' | 'pdf';

/** How a file is opened: in the app's preview window, or by the operating system's default program. */
export type FileOpenMode = 'preview' | 'system';

const BY_EXTENSION: Readonly<Record<string, FileKind>> = {
  pdf: 'pdf',
  docx: 'word',
  doc: 'word',
  txt: 'text',
  md: 'markdown',
  markdown: 'markdown',
  png: 'image',
  jpg: 'image',
  jpeg: 'image',
  gif: 'image',
  webp: 'image',
  svg: 'image',
  bmp: 'image',
  mp3: 'audio',
  wav: 'audio',
  m4a: 'audio',
  ogg: 'audio',
  oga: 'audio',
  aac: 'audio',
  flac: 'audio',
};

/** The lowercase extension of a file name, without the dot; empty when there is none. */
export function extensionOf(name: string): string {
  const dot = name.lastIndexOf('.');
  return dot <= 0 || dot === name.length - 1 ? '' : name.slice(dot + 1).toLowerCase();
}

export function fileKind(extension: string): FileKind {
  return Object.hasOwn(BY_EXTENSION, extension) ? (BY_EXTENSION[extension] ?? 'file') : 'file';
}

export function kindOfName(name: string): FileKind {
  return fileKind(extensionOf(name));
}

/** Whether the app's preview window can show this file, and as what; `null` means it cannot. */
export function filePreviewKind(name: string): FilePreviewKind | null {
  const kind = kindOfName(name);
  return kind === 'image' || kind === 'audio' || kind === 'pdf' ? kind : null;
}

/** Only an image gets a thumbnail on its card; every other file shows the icon of its kind. */
export function wantsThumbnail(name: string): boolean {
  return kindOfName(name) === 'image';
}
