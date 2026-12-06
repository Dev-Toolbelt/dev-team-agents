# Code Outside a Component Reads the Language From the Store

**Origin:** app-i18n sprints 2 and 3, translating renderer helpers and main-process menus | 2026-12-04
**Tags:** storeTranslator, useT, currentMainTranslator, mainTranslator, onLanguageChanged, setAppLanguageState, gateFor, LanguageProvider, non-hook translator, native menu

> Read this first: code that is not a React component takes its translator from `storeTranslator()` or from a `t` parameter, never from `useT()`. The store is written in an effect, so code that runs during a child's first mount effect still sees English.

---

## What it is
Renderer and main-process code that builds user text outside a component cannot call a hook. Each context has its own translator source.

| Context | Source | File |
|---------|--------|------|
| Renderer, component | `useT()` | Hook |
| Renderer, non-hook code (toast, operation helper, store helper) | `storeTranslator()` | `app/src/renderer/i18n/languageStore.ts` |
| Renderer, pure helper | A `t` parameter (e.g. `gateFor(environment, commands, t)` in `app/src/renderer/cards/gate.ts`) | Caller passes it in |
| Main process, async | `await mainTranslator()` | `app/src/main/appLanguageIpc.ts` |
| Main process, synchronous callback (status line, window title) | `currentMainTranslator()` | `app/src/main/mainTranslator.ts` |

## How it works
1. `LanguageProvider` (`app/src/renderer/i18n/LanguageProvider.tsx`) calls `setAppLanguageState` in a `useEffect`, and again on every change. It clears the value to `null` on unmount.
2. `storeTranslator()` reads that value and returns English while it is `null`.
3. In the main process, `mainTranslator()` resolves the saved language and records it as the latest answer. `currentMainTranslator()` returns that answer. It is synchronous and latest-call-wins: an older call that finishes late does not replace a newer answer.
4. When the user changes the language, `appLanguageIpc.ts` awaits `mainTranslator()` in a try/catch, so a failed refresh does not block the answer. It then calls `onLanguageChanged` (`app/src/main/index.ts`, line 804), which refreshes the tray center, rebuilds the native menus and retitles the About window. The broadcast follows, and a failure there does not skip it.

## Gotchas
- React runs child effects before parent effects. A child's first mount effect that calls `storeTranslator()` runs before `LanguageProvider` writes the store, so it gets English. Pass `t` in, or read the value after the first render.
- `useT()` is a hook. Calling it in a store helper or a plain function is a rules-of-hooks violation.
- At startup the menus are built once with English, then rebuilt after `mainTranslator()` resolves (`app/src/main/index.ts`, after `registerAppLanguageIpc`). Any code that reads `currentMainTranslator()` before that call sees English.

## References
- `app/src/renderer/i18n/languageStore.ts` (`storeTranslator`, `setAppLanguageState`)
- `app/src/renderer/i18n/LanguageProvider.tsx`
- `app/src/main/mainTranslator.ts`, `app/src/main/appLanguageIpc.ts`, `app/src/main/index.ts`
- `docs/development/adrs/0090-the-desktop-app-translates-its-interface-through-a-typed-in-repo-catalog-and-an.md` (Implementation Notes)
