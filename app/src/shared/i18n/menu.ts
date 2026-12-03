/** The app-defined native menu items' text. Portuguese is empty until its sprint fills it; the translator shows English meanwhile. */

export const en = {
  'menu.about': 'About {app}',
  'menu.help': 'Help',
} as const;

export const ptBR: Record<keyof typeof en, string> = {
  'menu.about': '',
  'menu.help': '',
};
