---
status: implemented
touches: [frontend]
depends_on: [app-language-setting]
ai: false
---

## Spec — App interface translation

### User Story
As a Portuguese-speaking user, I want every screen of the desktop app in Portuguese (Brasil), so that I never have to read interface text the app controls in a second language.

### Context
Covers decisions D5 and the terminology rules of `docs/backlog/overview-app-i18n.md`. Built area by area (D7); each scenario below is one area so sprint tasks can deliver them in parallel. "Interface text" in every scenario means headings, labels, buttons, help text, placeholders, empty states, confirmation prompts, error messages written by the app, tooltips and accessibility labels.

### Links
- **PRD rules**: none — development layout, no PRD
- **Contract**: none — single layer and no new integration point; the language comes from `app-language-setting`
- **Flow**: none — existing screens, no new flow

### Acceptance Criteria

**Scenario S1: Onboarding and new project**
- Given the interface language is Portuguese
- When the user goes through onboarding, the mode choice or the new-project flow
- Then all interface text is in Portuguese

**Scenario S2: Project list and project pages**
- Given the interface language is Portuguese
- When the user opens the project list or a project's settings, folders, path, health check or metrics
- Then all interface text is in Portuguese

**Scenario S3: Task board and canvas**
- Given the interface language is Portuguese
- When the user opens the task board, its tabs, task cards or the canvas with its toolbar and outline
- Then all interface text is in Portuguese

**Scenario S4: Git and Docker**
- Given the interface language is Portuguese
- When the user opens a project's Git or Docker environment pages
- Then all interface text is in Portuguese

**Scenario S5: Integrations, credentials, plugins and providers**
- Given the interface language is Portuguese
- When the user opens integrations, credentials, plugins or providers, at app or project level
- Then all interface text is in Portuguese

**Scenario S6: Preferences**
- Given the interface language is Portuguese
- When the user opens the Preferences screen
- Then every group, setting name, help text and choice label is in Portuguese, while the stored values and preference keys shown as identifiers stay as they are

**Scenario S7: Catalog and skills**
- Given the interface language is Portuguese
- When the user opens the Catalog or the Global Skills pages
- Then all interface text is in Portuguese, while the names and descriptions of agents, skills and commands, which come from the command-line tool, stay as received (S9)

**Scenario S8: App shell and shared elements**
- Given the interface language is Portuguese
- When the user sees the navigation menu, back navigation, toasts, the update banner, the save bar, the notification bell's own labels, the CLI install button or the app's problem and error screens
- Then all interface text is in Portuguese

**Scenario S9: Content the app does not control stays as is**
- Given the interface language is Portuguese
- When a screen shows agent output, user-written content, file contents, messages or errors returned by the command-line tool, or technical identifiers (commands, file paths, branch names, preference keys, agent and skill IDs)
- Then that content is shown exactly as received, untranslated

**Scenario S10: Terminology and tone**
- Given the interface language is Portuguese
- When any translated text is shown
- Then it addresses the user as "você" and keeps in English the terms listed in the glossary (sprint, backlog, branch, commit, merge, pull request, worktree, deploy, plugin, hook, skill, prompt) and every product name

**Scenario S11: English unchanged**
- Given the interface language is English
- When the user opens any screen
- Then the English text is the same as before this scope, except where a wording fix is part of the same change and is reviewed

### Out of Scope
- Native menus, tray menu, system notifications, notification messages and the About window (`app-native-surfaces-translation`)
- Date, number and currency formats (`app-regional-formats`)
- The Account area, already translated (it only changes to follow the setting, `app-language-setting` S10)
- Translating anything listed in S9

### Dependencies
- **Depends on**: `app-language-setting`
- **Blocks**: `app-language-setting` S13 (enabling Portuguese)

### Amendment Log
- 2026-12-04 | product-analyst | S7: agent names and descriptions are no longer translated; they come from the command-line tool and stay as received | User decision D-021
