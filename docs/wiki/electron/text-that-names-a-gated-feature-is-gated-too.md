# Text That Names a Gated Feature Is Gated Too

**Origin:** app-i18n sprint 4, TASK-022 (app-level Settings screen) | 2026-12-04
**Tags:** helpLocked, launch lock, APP_LANGUAGE_ENABLED, appLanguageEnabled, help text, pre-scope wording, ProjectSettings, Conversation language

> Read this first: while a launch lock hides a feature, any static text that names that feature (help, hints, tooltips) must keep its pre-scope wording. Otherwise it points the user at a screen they cannot see.

---

## What it is
The App language setting is hidden while `APP_LANGUAGE_ENABLED` is false (`app/src/shared/i18n`). The project Preferences field for Conversation language had help text saying App language "is set in Settings", but Settings was hidden. S12 requires every screen to look exactly as before while the lock is on.

## How it works
1. `app/src/renderer/screens/ProjectSettings.tsx` renders each field's help text.
2. For the `language` field, while `appLanguageEnabled` is false, it renders `preferences.field.language.helpLocked` instead of `field.help`.
3. `preferences.field.language.helpLocked` (`app/src/shared/i18n/preferences.ts`, English and pt-BR) holds the exact pre-scope text.

## Gotchas
- A new launch lock needs a sweep of every help, hint and tooltip that names a gated screen, not only the controls.
- The locked text must be a separate key. Editing the shared help key would change the text in the shipped build too.

## References
- Commit `a78d1d5`
- `app/src/renderer/screens/ProjectSettings.tsx`
- `app/src/shared/i18n/preferences.ts`
