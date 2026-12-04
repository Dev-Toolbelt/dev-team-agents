---
status: implemented
touches: [backend, frontend] # backend = the app's main process (native menus, tray, system notifications, About window); frontend = the notification bell list
depends_on: [app-language-setting]
ai: false
---

## Spec — Native surfaces and notification translation

### User Story
As a Portuguese-speaking user, I want the app's menus, tray, system notifications, About window and the messages its own process writes in Portuguese, so that the app reads in one language outside its main window too.

### Context
Covers requirement 3 (native surfaces) and decision D5 of `docs/backlog/overview-app-i18n.md`: the app translates a notification by its stable code only when the notification's structured fields build the whole text; otherwise it shows the message exactly as received. Notifications arrive from the dev-team-agents hooks with a stable code and a message the hooks write in the agents' conversation language, so an English app with a Portuguese conversation language may show a Portuguese notification. Their format does not change.

### Links
- **PRD rules**: none — development layout, no PRD
- **Contract**: `docs/specs/app-native-surfaces-translation-contract.md` (the spec-gate Gate Rule fires: two layers share the notification-code translations)
- **Flow**: none — existing surfaces, no new flow

### Acceptance Criteria

**Scenario S1: Application menu**
- Given the interface language is Portuguese
- When the user opens the app's native menus
- Then every menu item the app defines is in Portuguese; items the operating system supplies follow the operating system

**Scenario S2: Tray menu**
- Given the interface language is Portuguese
- When the user opens the tray menu
- Then its items (open the app, recent notifications, the empty state, pause notifications, quit) are in Portuguese

**Scenario S3: About window**
- Given the interface language is Portuguese
- When the user opens the About window
- Then all interface text is in Portuguese; version numbers and build identifiers stay as they are

**Scenario S4: App dialogs**
- Given the interface language is Portuguese
- When the app opens a native dialog it defines (a confirmation, a folder picker title, an error box)
- Then the dialog's title, message and buttons the app defines are in Portuguese

**Scenario S5: Known notification**
- Given the interface language is Portuguese and a notification arrives with a code that has a Portuguese translation and structured fields that build the whole text
- When it is shown as a system notification, in the tray's recent list or in the notification bell
- Then its text is the Portuguese translation, keeping any project name or other detail the notification carries

**Scenario S6: Notification the app cannot build in full**
- Given a notification arrives whose code has no translation, or whose structured fields do not build the whole text
- When it is shown anywhere in the app
- Then its message is shown exactly as received, in whatever language the hooks wrote it

**Scenario S7: Language change on native surfaces**
- Given the app is running
- When the user changes App language
- Then the native menus, tray menu and About window use the new language without a restart, notifications shown from then on use it, and system notifications already on screen are left as they were

**Scenario S8: Messages written by the app's own process**
- Given the interface language is Portuguese
- When an operation the app runs in its background process (account sign-in and sign-up, Git, Docker, task board, workflows, project folders, updates, CLI installation, file preview) is refused or fails with a message the app itself writes
- Then that message is in Portuguese wherever it is shown, while a message the app passes through from the command-line tool stays exactly as received (overview D5)

### Out of Scope
- The text of notifications produced by the hooks or the command-line tool, and their format
- Menu items the operating system supplies itself
- The main window's screens (`app-interface-translation`)

### Dependencies
- **Depends on**: `app-language-setting`
- **Blocks**: `app-language-setting` S13 (enabling Portuguese)

### Amendment Log
- 2026-12-03 | product-analyst | Context, S5 and S6: a notification is translated by code only when its structured fields build the whole text; otherwise the message is shown as received, in the language the hooks wrote it | User decision: the hooks write messages in the agents' conversation language, not always English
- 2026-12-04 | product-analyst | User Story and new S8: messages written by the app's own background process are translated; command-line tool messages passed through stay as received | User decision D-019: these messages had no owning scenario
