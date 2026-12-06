# ADR-0090: The desktop app translates its interface through a typed in-repo catalog and an app-local language setting

**Date:** 2026-12-03  
**Status:** Accepted  
**Deciders:** dev-team-agents maintainers  
**Applies to:** `app/src/shared/i18n/*`, `app/src/main/settings.ts`, `app/src/main/index.ts`, `app/src/main/notifications.ts`, `app/src/main/aboutWindow.ts`, `app/src/preload/*`, `app/src/renderer/account/strings.ts`, `app/src/shared/notificationActions.ts`, `app/eslint-rules/*`, `app/i18n-baseline.json`

## Context

The desktop app (`app/`, Electron + React) is English-only except for two areas: the Account
screens, which carry their own `en`/`ptBR` tables in `app/src/renderer/account/strings.ts` and pick
one from `navigator.language`, and the agent catalog, whose `agents.json` holds `en`/`pt-BR` names
and descriptions. The scope in `docs/backlog/overview-app-i18n.md` makes every screen, native menu,
the tray, the About window, app dialogs and system notifications available in Portuguese (Brasil),
chosen by a machine-wide "App language" setting (Auto / English / Português (Brasil)), with English
as the per-text fallback. Specs: `app-language-setting`, `app-interface-translation`,
`app-native-surfaces-translation`, `app-regional-formats`, `app-translation-completeness`.

Forces:

- About 123 renderer `.tsx` files and the main process (`installMenu`, `refreshTray`, `showNative`,
  dialogs) hold literal English. Main and renderer both need the strings, so the mechanism cannot
  live in the renderer alone.
- The work is delivered area by area over several sprints (D7), in parallel, and must not conflict
  on one shared file.
- A missing Portuguese text must fail an automated check (D6), and a missing text at runtime must
  fall back to English, never a blank or a key (R4).
- The app is a CLI client (ADR-0011, ADR-0015): preferences belong to the CLI, and its `--json`
  output is a public API (ADR-0014). The app language is not a framework preference; it says how
  this app presents itself, like `onboardingCompleted` (ADR-0030) and `projectFolders` (ADR-0021).
- Notifications reach the app through the machine-local queue (ADR-0017). Their `message` is
  rendered by the hook in the agents' Conversation language (`devteam_msg` in
  `scripts/hooks/lib/notify.sh`), not in English, and variable details (a percentage, a task
  title) exist only inside that text. The app already titles notices and picks click actions from
  the stable `code` (ADR-0078). The scope forbids changing the queue format.
- Dates and numbers follow the OS regional format, not the app language (D4); the two can differ
  on the same machine.

## Decision

1. **One catalog, in-repo and typed, shared by main and renderer** at `app/src/shared/i18n/`. One
   module per app area exports an `en` table and a `ptBR` table; `ptBR` is typed
   `Record<keyof typeof en, string>`, so a key without a Portuguese text is a compile error. An
   index module merges the areas into one `MessageKey` union and exposes
   `createTranslator(language)`. The translator interpolates `{name}` variables, picks
   `key.one` / `key.other` through `Intl.PluralRules` when a `count` is passed, and falls back to
   the `en` text for any key whose Portuguese text is absent or empty at runtime. No i18n library is
   added. A glossary (the "você" form, terms kept in English, product names) is kept beside the
   catalog.
2. **The Account tables move into the catalog** as its `account` area, and `currentTranslator()` /
   `currentLocale()` stop reading `navigator.language`. The agent catalog keeps `agents.json` as it
   is and picks the entry by the resolved language.
3. **The main process owns the language.** It reads the saved choice, the OS languages
   (`app.getPreferredSystemLanguages()`) and the OS regional locale (`app.getSystemLocale()`) at
   startup, resolves the interface language (any `pt*` → `pt-BR`, everything else → `en`), and
   publishes one state object to every window over IPC. Renderers wait for it before their first
   render and re-render on each change event. On a change, the main process rebuilds the
   application menu and the tray menu; dialogs and system notifications read the translator at the
   moment they are created. An OS language change while the app runs is picked up at the next
   start.
4. **The choice is persisted in the app's own `settings.json`**, the file `app/src/main/settings.ts`
   already owns, under `app.getPath('userData')`. `index.ts` sets that path to
   `<appData>/dev-team-agents-app/` before `whenReady`, outside the CLI store
   (`docs/wiki/electron/userdata-collides-with-the-cli-store.md`). The new key is `appLanguage`,
   read forgivingly (missing or unknown → `auto`) and written read-modify-write with
   `replaceFile`. No CLI command, `--json` field, store record or `MACHINE_LOCAL_RECORDS` entry is
   added, and the agents' `language` preference is untouched.
5. **A build-time constant gates the release.** `APP_LANGUAGE_ENABLED` in `shared/i18n` stays
   `false` until every area is translated. While it is `false`, the selector is hidden, a write is
   refused, the resolved interface language is always `en`, and the Account area and agent catalog
   keep resolving from the OS language as they do today, through one helper. Enabling Portuguese
   is flipping that constant.
6. **Notifications are translated by `code` only when structured fields build the whole text.** A
   catalog entry for a code may use only fields the record carries as fields (`projectName`,
   `level`). Any code without such an entry, including every code whose text embeds a detail, is
   shown with its `message` exactly as received. The queue format, the hooks and the CLI output do
   not change.
7. **Formats follow the regional locale, not the interface language.** Date, number and USD
   formatting take the published `regionalLocale`; the currency is always `USD`.
8. **Provider Parity does not apply.** The desktop app is not provider-facing: nothing here changes
   what `bind`, `sync`, the installers, the render engine or any provider install observes.

## Consequences

### Positive
- No new runtime dependency; the pattern is the one the Account area already ships.
- A missing Portuguese key fails `tsc`, so part of the completeness check comes for free.
- One module per area lets sprints translate areas in parallel without merge conflicts.
- Main and renderer translate from the same tables, so a menu and a screen cannot disagree.
- The CLI contract and the store stay untouched.

### Negative
- An app in English, used by someone whose Conversation language is Portuguese, can show a
  notification in Portuguese: the fallback is the message as the hook wrote it, and the hook writes
  it in the Conversation language. The reverse holds too.
- Notification codes whose text embeds a detail stay untranslated by the app until the queue
  carries that detail as a field, which needs its own decision.
- Text written outside the catalog is not caught by the compiler; a lint rule over JSX text and
  visible attributes (`title`, `aria-label`, `placeholder`, `alt`) and over strings passed to
  `Menu`, `Tray`, `dialog` and `Notification` is needed (`app-translation-completeness`).
- "Per computer" is per OS user account, because `userData` is.

### Neutral
- Adding a third language is one more table per area plus a widening of the resolution rule.
- The renderer waits for one IPC round trip before its first render.

## Implementation Notes

**Added 2026-12-03** during sprint `app-i18n-1`. The decision above is unchanged.

- The completeness lint (`app/eslint-rules/no-untranslated-text.mjs`) also reports text held in data: visible keys (`label`, `help`, `title`, `description`, `message`, `placeholder`, `hint`, `detail`, `note`) in object literals, JSX-expression literals, and toast helper arguments.
- `app/i18n-baseline.json` lists every unmigrated path, one area per line. Step S13 requires it to be empty.
- Exact product names in `app/src/shared/i18n/productNames.json` are skipped by the lint.
- The Account area and the agent catalog follow `legacyAreaLanguage`, so they use the OS language while the App language is locked.
- Open before S13: unowned messages in `src/main/accountIpc.ts`; an app-level home for the App language setting (today in the project Preferences tab); and the agent-catalog helper, which has no screen consumer yet.
- 2026-12-04: D-020 moves the App language control to an app-level Settings screen (TASK-022) and D-019 has main-process messages in `src/main` translated with the main-process translator (TASK-021); both amend the contracts, not this decision.

**2026-12-04, sprints app-i18n-2 and -3.** The decision is unchanged.

- The baseline is empty (`app/i18n-baseline.json`: `{ "areas": {} }`), so the lint enforces every area. S13 is gated only on the lock flip.
- "One module per area lets sprints translate areas in parallel without merge conflicts" held except where both sprints touched the same file: `shell.ts` (shell and bell keys), the baseline, `GLOSSARY.md` and the sprints index.
- Main-process messages use `currentMainTranslator()`. Shared validators take an optional translator, so callers pass it. Malformed-IPC shape guards stay English: they are programmer errors and outside S11.

**2026-12-04, sprint app-i18n-4.** The decision is unchanged.

- The returned-text lint (`app/eslint-rules/no-untranslated-text.mjs`) reports strings returned from `...Problem`, `...Message` and `...Error` functions. Programmer-error guards are exempt through the `programmerErrors` option, read from `app/i18n-programmer-errors.json`.
- Tests fail on a stale allowlist entry (its file or function no longer exists) and on a repeated reason. Code-returning functions are allowlisted; no one-word code exemption exists.
- The launch lock flipped on in TASK-018 (`APP_LANGUAGE_ENABLED`). The locked Conversation language help keeps its pre-scope text as `preferences.field.language.helpLocked` (TASK-022).

## Alternatives Considered

| Alternative | Why rejected |
|-------------|-------------|
| i18next + react-i18next with JSON catalogs | Two new dependencies; JSON keys are not checked by the compiler, so completeness needs a separate script; its plural and fallback features exceed what two languages need (A3) |
| FormatJS / react-intl (ICU messages) | Heavier runtime and an ICU syntax the scope does not need |
| Store the choice as a framework preference via `devteam prefs` | Makes a display choice of one app a CLI preference, adds a field to the public `--json` output, and ties it to the per-project cascade although the setting is machine-wide |
| Add structured `params` to the notification queue record | Changes the hook and CLI output format, which the scope forbids |
| Parse the English or Portuguese `message` per code to extract details | Couples the app to hook wording in two languages; breaks silently when a hook text changes |
| Keep `navigator.language` as the only source | Cannot honour an explicit choice, and Chromium's language is not the OS regional format |
