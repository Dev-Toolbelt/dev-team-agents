---
status: implemented
touches: [] # app tooling and its automated checks — no product layer of backend, frontend, database or mobile changes
depends_on: [app-language-setting]
ai: false
---

## Spec — Translation completeness check

### User Story
As the maintainer, I want the app's automated checks to fail when an interface text lacks its Portuguese version, so that the Portuguese app stays complete after the first release.

### Context
Covers decision D6 and the terminology glossary of `docs/backlog/overview-app-i18n.md`. The English fallback (`app-language-setting` S9) is a runtime safety net, not an allowed state.

### Links
- **PRD rules**: none — development layout, no PRD
- **Contract**: none — no product layer and no new integration point
- **Flow**: none — no UI

### Acceptance Criteria

**Scenario S1: Missing Portuguese text fails**
- Given an interface text exists in English with no Portuguese version
- When the app's automated checks run, locally or before a merge
- Then they fail and name each missing text and where it is used

**Scenario S2: Text added outside translation fails**
- Given a change adds visible interface text to the app without registering it for translation
- When the app's automated checks run
- Then they fail and name the text and its location; content listed as untranslated by `app-interface-translation` S9 is not reported

**Scenario S3: Complete translations pass**
- Given every interface text has both versions
- When the app's automated checks run
- Then this check passes

**Scenario S4: Glossary next to the translations**
- Given a contributor adds or changes Portuguese text
- When they look for the terminology rules
- Then a glossary kept with the translations lists the "você" form, the terms kept in English and the product names never translated

**Scenario S5: Message returned by a validation or error helper fails**
- Given a change makes a function whose name ends in `Problem`, `Message` or `Error` return text written in place instead of a catalog entry
- When the app's automated checks run
- Then they fail and name the text and its location; a function on the documented programmer-error list, whose messages only report malformed data from inside the app, is not reported

### Out of Scope
- Judging translation quality or wording (the maintainer's review, assumption A2)
- Checking the command-line tool, hooks or documentation

### Dependencies
- **Depends on**: `app-language-setting`
- **Blocks**: `app-language-setting` S13 (enabling Portuguese)

### Amendment Log
- 2026-12-04 | product-analyst | New S5: text returned by a function whose name ends in Problem, Message or Error is checked like visible text; programmer-error guards on a documented list are not reported. A one-time sweep of the app's main process and shared code fixes the messages already in place (TASK-023) | User decision D-027: shared validators such as the project-name and folder-name checks showed users English sentences and passed the check, because it did not read text a function returns
