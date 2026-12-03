/** The preferences screens' text. Portuguese is empty until its sprint fills it; the translator shows English meanwhile. */

export const en = {
  'preferences.appLanguage.unavailable': 'The app language cannot be changed in this build.',
  'preferences.appLanguage.invalid': 'That is not an app language this app offers.',
  'preferences.appLanguage.saveFailed': 'The language could not be saved. Nothing was changed.',
} as const;

export const ptBR: Record<keyof typeof en, string> = {
  'preferences.appLanguage.unavailable': 'O idioma do app não pode ser alterado nesta versão.',
  'preferences.appLanguage.invalid': 'Esse não é um idioma que o app oferece.',
  'preferences.appLanguage.saveFailed': 'Não foi possível salvar o idioma. Nada foi alterado.',
} as const;
