---
spec: app-native-surfaces-translation.md
---

## Contract — Native surfaces and notification translation

Mechanism and rationale: ADR-0090. Language state, IPC and the translator come from
`docs/specs/app-language-setting-contract.md` and are cited, not restated: `AppLanguageState`,
`createTranslator`, `devteam:app-language-changed`. Notification records keep the shape in
`app/src/shared/api.ts` (`QueuedNotification`, `AppNotification`) and ADR-0017; titles and click
actions stay as ADR-0078 decides.

### Interfaces

**Main-process language subscription** (`app/src/main/index.ts`) — covers S1, S2, S3, S7 — new
- The main process keeps the current `Translate` for `state.resolved` and replaces it on each successful write, before the change event is sent
- On each change it calls `installMenu()` and `refreshTray(center.snapshot())` again; both build their templates with the current `Translate`
- Labels from Electron `role` items (`editMenu`, `services`, `quit`, …) are left to the OS (S1)
- The About window renders through the shared catalog and re-renders on `devteam:app-language-changed`; version and build identifiers are interpolated values, never catalog text (S3)

**Catalog areas used by the main process** (`app/src/shared/i18n/`) — covers S1–S4 — new
- `menu.*`: the app-defined menu items (`About {app}`, the Windows `Help` menu)
- `tray.*`: `Open {app}`, `Recent notifications`, `None yet`, `Pause notifications`, `Quit {app}`, the tooltip text
- `dialog.*`: title, message, detail and button labels of every `dialog.showMessageBox` / `showOpenDialog` / `showSaveDialog` the app defines (`ipc.ts`, `gitIpc.ts`, `dockerIpc.ts`, `index.ts`); button order and `defaultId` / `cancelId` do not change with the language
- `{app}` is the product name, passed as a variable, never translated
- Dialogs and their buttons read the current `Translate` when they open (S4)

**`notificationText(item: AppNotification, t: Translate): string`** (`app/src/shared/notificationActions.ts`) — covers S5, S6 — new
- Returns the catalog text for `item.code` when the `notification.<code>` key exists in the catalog; else returns `item.message` unchanged
- A `notification.<code>` entry may interpolate only fields the record carries as fields: `{projectName}` and `{level}`. A code whose text embeds a detail found only inside `message` (a percentage, a task title, a tip) gets no entry and always shows `message`
- `notificationTitle` keeps its ADR-0078 rule; its fixed product name is not translated
- The catalog holds only codes whose entry exists in both `en` and `ptBR`; adding a code is adding both texts in the same change

**Where `notificationText` is applied** — covers S5, S6, S7
- System notification body: `showNative` / the `NativeNotice` builder in `app/src/main/notifications.ts`, with the `Translate` current when the notice is created. Notices already on screen are never updated (S7)
- Tray recent list: the `label` in `refreshTray`, rebuilt on each language change (S7)
- Notification bell: `app/src/renderer/NotificationBell.tsx` through `useT()`, re-rendered on the change event

**Messages written by the app's own process** (`app/src/main`) — covers S8 — added 2026-12-04 (D-019)
- Scope: every user-visible refusal or error message the main process composes and returns to a renderer or shows natively: today `accountIpc.ts` and the 18 files of the `dialog` entry in `app/i18n-baseline.json` (`ipc.ts`, `dockerIpc.ts`, `gitIpc.ts`, `taskBoardIpc.ts`, `taskGraphIpc.ts`, `workflowIpc.ts`, `projectFolderIpc.ts`, `notificationIpc.ts`, `cliInstaller.ts`, `appUpdater.ts`, `background.ts`, `filePreview.ts`, `firstTaskLauncher.ts`, `machineFix.ts`, `taskBoard.ts`, `taskGraph.ts`, `workflowPreview.ts`, `workflowSupervisor.ts`)
- Language: the main process uses the language state it already owns, the same one `devteam:app-language` returns: the saved choice resolved by `resolveUiLanguage` with the OS languages and `APP_LANGUAGE_ENABLED`. It is read when the message is built, never from the requesting window, and the language is machine-wide. One accessor in `app/src/main/appLanguageIpc.ts` gives every caller the `Translate` for that language; the `refuse` helper there is the existing model. While `APP_LANGUAGE_ENABLED` is `false` the result is `en`, so the text equals today's literal
- Keys: catalog areas named after their owner (`account.*` for `accountIpc.ts`, `dialog.*` or a per-file area for the rest); values that come from the request or the system (a path, a branch, a command, a count) are `{name}` variables, never catalog text
- Pass-through stays as received (overview D5): text the CLI returns (its `message`, stderr, `--json` error fields) and any message the app only forwards is not translated. When the app wraps it, only the app's own words go through the catalog and the CLI text is a variable inserted unchanged
- Account messages keep the generic-by-design rule of ADR-0029 SR-10: the translated text never echoes an address or the CLI's own text
- Shape: answers keep their current form, `{ ok: false; message: string }` and every existing answer type in `app/src/shared/api.ts`; no field is added, renamed or removed, and the renderer shows `message` as it does today

**Consequence recorded (accepted)**
- `message` is written by the hook in the agents' Conversation language (`devteam_msg` in `scripts/hooks/lib/notify.sh`), not in English. With an English app and a Portuguese Conversation language, a code without a catalog entry shows a Portuguese message, and the reverse. This is the accepted behaviour (ADR-0090 § Consequences)

### Schema
none — the notification queue, its record format, the hooks and the CLI `--json` output do not change.

### Error Format
No new error path, and no change to the existing answer shape `{ ok: false; message: string }`
(S8 translates the `message` text only). A rebuild of the menu or tray that throws is logged and
leaves the previous menu in place; a dialog, notification or main-process message never fails
because of a missing text, since the translator falls back to English
(`app-language-setting-contract.md` § Interfaces, `createTranslator`).

### Dependency Order
1. `app-language-setting` contract steps 1–3 (catalog core, main-process state, change event)
2. Catalog areas `menu`, `tray`, `dialog`, `notification` and the About window's area, with `en` texts equal to today's literals (no visible change while `APP_LANGUAGE_ENABLED` is `false`)
3. `installMenu`, `refreshTray`, `showNative` and the dialogs switched to the translator, plus the re-build on change
4. `notificationText` wired into the native notice, the tray list and the bell
5. Main-process messages (S8, TASK-021, sprint 3): the shared accessor first, then `accountIpc.ts` and the `dialog` baseline files, each file removed from `app/i18n-baseline.json` as it is migrated
6. Counts toward `app-language-setting` S13 together with `app-interface-translation` and the completeness check

### Open Points
- none

### Amendment Log
- 2026-12-04 | software-architect | § Interfaces: added "Messages written by the app's own process" for new spec scenario S8: refusal and error messages built in `app/src/main` (`accountIpc.ts` and the 18 `dialog` baseline files) use the main-process translator for the resolved machine-wide language; CLI text passed through stays as received; answers keep `{ok:false,message}`; § Error Format and § Dependency Order (step 5, TASK-021) updated | D-019: messages the app writes itself are interface text the app controls, and S1–S7 did not cover the ones returned over IPC
