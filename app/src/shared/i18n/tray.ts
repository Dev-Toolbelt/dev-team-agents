/** The tray menu's text. An empty `ptBR` value falls back to the `en` text. */

export const en = {
  'tray.open': 'Open {app}',
  'tray.recent': 'Recent notifications',
  'tray.none': 'None yet',
  'tray.pause': 'Pause notifications',
  'tray.quit': 'Quit {app}',
} as const;

export const ptBR: Record<keyof typeof en, string> = {
  'tray.open': '',
  'tray.recent': '',
  'tray.none': '',
  'tray.pause': '',
  'tray.quit': '',
};
