/** The tray menu's and tooltip's text. An empty `ptBR` value falls back to the `en` text. */

export const en = {
  'tray.open': 'Open {app}',
  'tray.recent': 'Recent notifications',
  'tray.none': 'None yet',
  'tray.pause': 'Pause notifications',
  'tray.quit': 'Quit {app}',
  'tray.tooltip.unread.one': '{count} new notification',
  'tray.tooltip.unread.other': '{count} new notifications',
  'tray.tooltip.paused': 'notifications paused',
} as const;

export const ptBR: Record<keyof typeof en, string> = {
  'tray.open': 'Abrir o {app}',
  'tray.recent': 'Notificações recentes',
  'tray.none': 'Nenhuma ainda',
  'tray.pause': 'Pausar notificações',
  'tray.quit': 'Sair do {app}',
  'tray.tooltip.unread.one': '{count} nova notificação',
  'tray.tooltip.unread.other': '{count} novas notificações',
  'tray.tooltip.paused': 'notificações pausadas',
};
