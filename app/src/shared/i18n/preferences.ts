/** The preferences screens' text. An empty `ptBR` value falls back to the `en` text. */

export const en = {
  'preferences.appLanguage.unavailable': 'The app language cannot be changed in this build.',
  'preferences.appLanguage.invalid': 'That is not an app language this app offers.',
  'preferences.appLanguage.saveFailed': 'The language could not be saved. Nothing was changed.',
  'preferences.app.title': 'App',
  'preferences.app.description': 'How this app looks and reads on this computer.',
  'preferences.appLanguage.label': 'App language',
  'preferences.appLanguage.help': "Changes the language of this app's screens, for every project on this computer. It does not change the language the agents reply in; that is Conversation language.",
  'preferences.appLanguage.auto': 'Auto',
  'preferences.appLanguage.en': 'English',
  'preferences.appLanguage.ptBR': 'Português (Brasil)',
} as const;

export const ptBR: Record<keyof typeof en, string> = {
  'preferences.appLanguage.unavailable': 'O idioma do app não pode ser alterado nesta versão.',
  'preferences.appLanguage.invalid': 'Esse não é um idioma que o app oferece.',
  'preferences.appLanguage.saveFailed': 'Não foi possível salvar o idioma. Nada foi alterado.',
  'preferences.app.title': 'App',
  'preferences.app.description': 'Como este app aparece e se expressa neste computador.',
  'preferences.appLanguage.label': 'Idioma do app',
  'preferences.appLanguage.help': 'Muda o idioma das telas deste app, em todos os projetos deste computador. Não muda o idioma em que os agentes respondem; isso é o Idioma da conversa.',
  'preferences.appLanguage.auto': 'Automático',
  'preferences.appLanguage.en': 'English',
  'preferences.appLanguage.ptBR': 'Português (Brasil)',
};
