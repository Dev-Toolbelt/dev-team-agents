/** The app-defined native menu items' text. An empty `ptBR` value falls back to the `en` text. */

export const en = {
  'menu.about': 'About {app}',
  'menu.help': 'Help',
} as const;

export const ptBR: Record<keyof typeof en, string> = {
  'menu.about': 'Sobre o {app}',
  'menu.help': 'Ajuda',
};
