---
status: implemented
touches: [backend, frontend] # backend = the app's main process, which saves the app's own settings; frontend = the app-level Settings screen and every renderer view
depends_on: []
ai: false
---

## Spec — App language setting

### User Story
As a desktop app user, I want to choose the language of the app's interface (Auto, English or Português (Brasil)), so that I can work in the language I read best, independently of the language my agents talk to me in.

### Context
Foundation of the scope in `docs/backlog/overview-app-i18n.md` (decisions R2–R4, D1–D3, D7). Every other spec of this scope reads the language this one resolves. Until the release that enables Portuguese, the setting stays hidden and nothing a user sees changes.

### Links
- **PRD rules**: none — development layout, no PRD
- **Contract**: `docs/specs/app-language-setting-contract.md` (the spec-gate Gate Rule fires: two layers and a new saved setting)
- **Flow**: none — a single new field in an existing screen, no new flow

### Acceptance Criteria

**Scenario S1: Selector in the app's Settings screen**
- Given Portuguese has been enabled for the app, with or without any project added
- When the user opens "Settings" from the sidebar foot, beside Runs and Account (ADR-0124; defined in `app/src/renderer/navigation/sections.ts`)
- Then an "App" group shows an "App language" setting with exactly three choices, Auto, English and Português (Brasil), saved as soon as it is chosen, with help text that says it changes the app's screens, not the agents' replies; the setting no longer appears in a project's Preferences tab

**Scenario S2: First run defaults to Auto**
- Given the user has never chosen an app language on this computer
- When the app starts
- Then the App language setting is Auto

**Scenario S3: Auto on a Portuguese computer**
- Given App language is Auto and the computer's language is any Portuguese variant
- When the app shows any screen
- Then the interface is in Portuguese (Brasil)

**Scenario S4: Auto on any other computer language**
- Given App language is Auto and the computer's language is not Portuguese
- When the app shows any screen
- Then the interface is in English

**Scenario S5: Explicit choice wins over the computer language**
- Given the computer's language is Portuguese
- When the user sets App language to English
- Then the interface is in English, and the reverse holds for Português (Brasil) on a non-Portuguese computer

**Scenario S6: Change applies immediately**
- Given the app has one or more windows open
- When the user changes App language
- Then every open window shows the new language without a restart, and no unsaved input on screen is lost

**Scenario S7: Choice is remembered per computer**
- Given the user chose a language
- When the app is restarted, or the user switches to another project
- Then the same language is used; the choice applies to every project on this computer and is not stored in any project

**Scenario S8: Unusable saved choice**
- Given the saved choice is missing, damaged or an unknown value
- When the app starts
- Then the app opens normally and behaves as Auto

**Scenario S9: Missing translation falls back per text**
- Given the interface language is Portuguese and one text has no Portuguese translation
- When that text is shown
- Then it appears in English, never blank and never as an internal key, and the rest of the screen stays in Portuguese

**Scenario S10: Already-translated areas follow the setting**
- Given Portuguese has been enabled and App language resolves to a language different from the computer's language
- When the user opens the Account area
- Then it appears in the App language, not in the computer's language

**Scenario S11: Independent of Conversation language**
- Given a project's Conversation language is set
- When the user changes App language, or changes Conversation language
- Then the other setting keeps its value, and the help text of each one names the other, so the two are told apart although they are on different screens

**Scenario S12: Hidden until Portuguese is enabled**
- Given the release that enables Portuguese has not shipped
- When any user opens the app, whatever the computer's language
- Then neither the Settings menu item nor the App language setting is shown, and every screen looks exactly as before this scope, the Account area included

**Scenario S13: Enabling Portuguese**
- Given every scenario of `app-interface-translation` and `app-native-surfaces-translation` is delivered and the completeness check of `app-translation-completeness` passes
- When the release that enables Portuguese ships
- Then the App language setting appears and S3–S10 apply to every user

### Out of Scope
- Translating individual screens (`app-interface-translation`) and native menus, tray, notifications and About window (`app-native-surfaces-translation`)
- Date, number and currency formats (`app-regional-formats`)
- Any change to the agents' Conversation language or to how it is stored
- The agent catalog: its names and descriptions come from the command-line tool and stay as received (overview D5)
- Languages other than English and Portuguese (Brasil)

### Dependencies
- **Depends on**: none
- **Blocks**: `app-interface-translation`, `app-native-surfaces-translation`, `app-translation-completeness`

### Amendment Log
- 2026-12-04 | product-analyst | S1: the App language setting moves to an app-level Settings screen opened from the navigation menu, reachable with no project, saved immediately, and leaves the project Preferences tab; S11: each setting's help text names the other; S12: the Settings item is also hidden while locked | User decision D-020: a machine-wide setting inside a project tab is unreachable without a project
- 2026-12-04 | product-analyst | S10, S12 and Out of Scope: the agent catalog is dropped; only the Account area follows the setting | User decision D-021: no screen shows the app's own agent names, and the Catalog screen shows command-line tool content (D5)
- 2026-12-24 | technical-writer | S1: Settings is a sidebar-foot section (footer group of `SECTIONS` in `app/src/renderer/navigation/sections.ts`), beside Runs and Account, per ADR-0124 | Navigation redesign; no behavior change
