/** The tray menu's text. Portuguese is empty until its sprint fills it; the translator shows English meanwhile. */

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
