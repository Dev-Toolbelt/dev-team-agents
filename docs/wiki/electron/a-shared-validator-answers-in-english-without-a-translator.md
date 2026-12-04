# A Shared Validator Answers in English Without a Translator

**Origin:** app-i18n sprints 2 and 3, translating the main-process validator refusals | 2026-12-04
**Tags:** pluginValueProblem, valueProblem, listItemProblem, optional translator, tx, currentMainTranslator, preference refusal, pt-BR refusal

> Read this first: a shared validator in `app/src/shared` answers in English when its caller passes no translator. A main-process caller that forgets `tx` shows English to a pt-BR user, and no test fails unless it asserts the translated text.

---

## What it is
The validators that both the renderer and the main process run take an optional translator. The default is English, so a missing argument is silent.

| Function | File | Translator |
|----------|------|-----------|
| `pluginValueProblem(field, value, t)` | `app/src/shared/pluginRules.ts` | Defaults to `createTranslator('en')` |
| `listItemProblem(item, t)` | `app/src/shared/pluginRules.ts` | Defaults to English |
| `valueProblem(key, value, t?)` | `app/src/shared/preferenceRules.ts` | Optional; `say()` falls back to the inline English |
| `validate*` (`validateBranchName`, `validateRelativePath`, ...) | `app/src/shared/preferenceRules.ts` | Optional `t` |

## How it works
1. Main-process IPC handlers in `app/src/main/ipc.ts` pass `tx` (the translator from `currentMainTranslator()`) to `pluginValueProblem` (line 1336) and `valueProblem` (line 1726).
2. `valueProblem` forwards `t` to every validator it calls.
3. Each refusal goes through `say(t, key, english, vars)`. With a translator it returns the catalog text. Without one it returns the English string.
4. `app/test/i18n/mainValidators.test.ts` has a data-driven drift guard. It asserts that the en-catalog output equals the output with no translator, so a new refusal that is not in the catalog fails the test.

## Gotchas
- Pass `tx` at every main-process call site. The default hides the omission.
- A renderer caller that only tests `pluginValueProblem(field, value) !== null` (`app/src/renderer/plugins/drafts.ts:132`) may omit `t`. Only the message text is English there, and the boolean is correct. Any caller that shows the message to the user must pass `t`.
- The batch-shape guards in `parsePreferenceChanges` (`ipc.ts`, lines 1711 to 1717) stay English on purpose. They reject malformed IPC, which is a programmer error and not user input, so no user reads them.

## References
- `app/src/shared/preferenceRules.ts` (`say`, `valueProblem`)
- `app/src/shared/pluginRules.ts` (`pluginValueProblem`, `listItemProblem`)
- `app/src/main/ipc.ts` (call sites with `tx`)
- `app/test/i18n/mainValidators.test.ts`
- `docs/wiki/electron/code-outside-a-component-reads-the-language-from-the-store.md` (where `tx` and `t` come from)
