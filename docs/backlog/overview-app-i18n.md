# Scope: Desktop App in Two Languages (Portuguese BR + English)

**Status:** Implemented — all four sprints are `Done` and merged into `main`: sprint 1 (last commit 24a4321), sprints 2 and 3 (merge 8415f64), the validator follow-up (d5a30a1) and sprint 4 (last commit 9765a9e). Portuguese is enabled in code (`APP_LANGUAGE_ENABLED = true`) but not yet released: no app version bump (`app/package.json` stays 0.9.0) and nothing pushed. Scope approved by the user on 2026-12-03 via `/devteam:plan`; A5 confirmed the same day. Specs: `docs/specs/app-language-setting.md`, `docs/specs/app-interface-translation.md`, `docs/specs/app-native-surfaces-translation.md`, `docs/specs/app-regional-formats.md`, `docs/specs/app-translation-completeness.md`. Backlog: `docs/backlog/epics-app-i18n.md`, sprints `docs/backlog/sprints/app-i18n-sprint-1.md` to `app-i18n-sprint-4.md` (index: `docs/backlog/sprints/sprints.md`)

## Objective

The dev-team-agents desktop app is shown only in English today, apart from the Account area and the agent catalog, which already have Portuguese text. Brazilian users, who are a large part of the audience, work in a tool whose screens are in a second language while their agents already talk to them in Portuguese. This scope makes every screen of the desktop app available in Portuguese (Brazil), with English as the fallback, and lets each user choose the app language. Success means a user who picks Portuguese, or whose computer is set to Portuguese with "Auto", sees no English interface text that the app itself controls.

## Stakeholders

| Role | Name / Team | Responsibility |
|------|-------------|----------------|
| Product Owner | Repository maintainer | Prioritization, acceptance, final review of Portuguese wording |
| Tech Lead | Repository maintainer | Mechanism decision (ADR), review |
| Dev Team | Frontend agents | Implementation and translation of each app area |
| Users | Desktop app users (Portuguese and English speakers) | Daily use of the app in their language |

## Constraints

- **Deadline**: not defined
- **Platform scope**: the desktop app only (all of its screens, dialogs, native menus, tray menu, system notifications and the About window)
- **Public contract**: the information the app receives from the `devteam` command-line tool must not change shape for this scope (existing public-contract decision, ADR-0011)
- **Compliance**: none specific; no personal data is involved

## Decisions

| # | Decision |
|---|----------|
| R1 | Only the desktop app is translated. The command-line tool, installers, hook messages, user documentation and agent/skill/command instructions stay as they are |
| R2 | The app has its own language selector with three choices: **Auto**, **English**, **Português (Brasil)** |
| R3 | **Auto** follows the computer's language. Any language other than Portuguese falls back to English |
| R4 | Any text without a Portuguese translation is shown in English, never as a blank or a raw key |
| D1 | The selector is shown in an app-level **Settings** screen, opened from the navigation menu next to Catalog and Global Skills and reachable with no project, in its own "App" group, labeled **App language**. It is saved as soon as it is chosen, for this computer, and applies to every project. Default value: Auto (amended 2026-12-04, D-020) |
| D2 | App language and the agents' **Conversation language** stay independent. The Preferences screen shows both with labels and help text that tell them apart; changing one never changes the other |
| D3 | A language change takes effect immediately across all open windows, native menus, tray menu and new notifications, without restarting the app |
| D4 | Dates and numbers follow the computer's regional format, not the app language. Money is always shown in US dollars everywhere in the app, metrics included, and is never converted to another currency |
| D5 | Untranslated content: agent output, user content and file contents; messages and errors coming from the command-line tool; technical identifiers (commands, file paths, branch names, preference keys, agent and skill IDs). A notification is translated by its stable code only when its structured fields build the whole text; otherwise the message is shown exactly as received. The hooks write that message in the agents' conversation language, so an English app with a Portuguese conversation language may show a Portuguese notification |
| D6 | Every new or changed interface text ships in both languages in the same change. The automated checks fail when an English text has no Portuguese counterpart; the English fallback is a runtime safety net, not an allowed state |
| D7 | Built area by area over several sprints. The selector stays hidden and the app stays in English (Auto included) until every area is translated; Portuguese is then enabled in a single release |
| D8 | Validation messages that the app's screens and its background process share (for example "A project needs a name.") are interface text: they are shown in the app language, and in English when no language is given. Checks on malformed data passed inside the app stay in English (added 2026-12-04, D-019) |
| D9 | The automated checks also catch messages returned by the app's validation and error helpers, not only text placed on a screen. Helpers that only report malformed data from inside the app are exempt by name, on one documented list. A one-time sweep of the app's background process and shared code fixes every such message already in place (added 2026-12-04, D-027) |

## Terminology

- Portuguese text addresses the user as "você", in the same tone as the current Account area.
- Common development terms stay in English where Brazilian developers use them as-is: sprint, backlog, branch, commit, merge, pull request, worktree, deploy, plugin, hook, skill, prompt, build. The desktop application is "app" in Portuguese, never "aplicativo". Product names (Docker, Git, GitHub, Jira, Linear) are never translated. Later terminology choices are recorded in `app/src/shared/i18n/GLOSSARY.md`.
- A short glossary of these choices is kept with the translations so later areas stay consistent.

## Requirements

1. The user can choose App language (Auto / English / Português (Brasil)) and the choice is remembered (D1).
2. With Auto, a computer set to any Portuguese variant shows Portuguese; every other language shows English (R3).
3. Every interface text the app controls is available in both languages: screens, onboarding, preferences, providers, Docker, Git, integrations, credentials, plugins, canvas, task cards, toasts, notification bell, update banner, About window, native menus, tray menu, system notifications, dialogs, empty states, error messages written by the app (including its background process), and accessibility labels and tooltips.
4. The Account area, already translated, follows the new app language setting instead of reading the computer language on its own, so the whole app always shows one language. Agent names and descriptions in the Catalog come from the command-line tool and stay as received (D5; amended 2026-12-04, D-021).
5. Dates and numbers follow the computer's regional format everywhere in the app, including places that are fixed to the English format today; money is always in US dollars (D4).
6. Missing translations fall back to English per text, never to an empty label or an internal key (R4).
7. Untranslated content follows D5.
8. Completeness is checked automatically and blocks on a missing Portuguese text (D6).
9. Until every area is translated, the selector is hidden and the app shows English for every user (D7).

## Assumptions

- A1. Portuguese (Brazil) is the only additional language in this scope; the solution should not prevent a third language later, but no work is done for one now.
- A2. The maintainer reviews the Portuguese wording of each area in one batch per sprint, before the sprint branch is merged (amended 2026-12-04: was "before it is considered done").
- A3. No right-to-left or plural-heavy language is planned, so only singular/plural handling needed for Portuguese and English is in scope.
- A4. The "Conversation language" preference keeps its current meaning and storage.
- A5 (confirmed). Dollar amounts use the computer's regional digit separators like every other number (for example `US$ 1.234,56` on a Brazilian computer); only the currency is fixed, not the number format.

## Out of Scope

- Translating the `devteam` command-line tool, its messages, installers or hook messages
- Translating user documentation, README files, or agent/skill/command instructions
- Translating agent-produced text, user content, or project files shown in the app
- Changing the shape of the command-line tool's output used by the app
- Languages other than Portuguese (Brazil) and English
- Linking the app language to the agents' conversation language (D2)

## Notes for Later Steps

- An app-wide translation mechanism is a hard-to-reverse decision that affects every screen: it needs an ADR before implementation (ADR Trigger Rule).
- Provider Parity does not apply: the desktop app is not provider-facing.
- The Auto-Docs and README sync rules apply: the new App language setting is user-visible, so `README.md` and `README.pt-BR.md` (and the user-preferences docs, if they describe the app's Preferences screen) get a matching mention in the same change.
