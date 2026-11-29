/** The words of the file components, apart from any one screen's copy so every screen says the same thing. */
export const FILES_COPY = {
  kind: {
    pdf: 'PDF',
    word: 'Word',
    text: 'Text',
    markdown: 'Markdown',
    image: 'Image',
    audio: 'Audio',
    file: 'File',
  },
  open: (name: string) => `Open ${name}`,
  remove: (name: string) => `Remove ${name}`,
  openRefused: 'The file could not be opened',
  noPreview: {
    title: (name: string) => `${name} has no preview in the app`,
    body: 'Images, audio and PDF files open in the app. This one opens with the program your computer uses for it.',
    openInSystem: 'Open with the default app',
    cancel: 'Cancel',
  },
} as const;
