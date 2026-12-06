---
status: implemented
touches: [frontend]
depends_on: []
ai: false
---

## Spec — Regional formats for dates, numbers and money

### User Story
As a desktop app user, I want dates and numbers in my computer's regional format and money always in US dollars, so that values read the way I expect and costs are never shown in a currency they were not measured in.

### Context
Covers decision D4 and assumption A5 (confirmed) of `docs/backlog/overview-app-i18n.md`. Formats follow the computer's regional settings, not the App language, so this spec does not depend on the language setting and can ship on its own.

### Links
- **PRD rules**: none — development layout, no PRD
- **Contract**: none — single layer and no new integration point
- **Flow**: none — no new screen or flow

### Acceptance Criteria

**Scenario S1: Dates follow the regional format**
- Given the computer's regional format is Brazilian Portuguese and App language is English
- When the app shows a date or a date and time (task board, notification bell, metrics, any other screen)
- Then it is shown in the regional format, for example 03/12/2026, and the same date is shown 12/03/2026 on a computer set to United States format

**Scenario S2: Numbers follow the regional format everywhere**
- Given the computer's regional format uses a comma for decimals and a dot for thousands
- When the app shows any number, including the ones in preferences and project settings shown in English format today
- Then the number uses the regional separators, for example 1.234,5

**Scenario S3: Money always in US dollars**
- Given any regional format and any App language
- When the app shows a cost or any other money amount, metrics included
- Then the amount is in US dollars with the US dollar symbol and is never converted to another currency

**Scenario S4: Money uses the regional separators**
- Given the computer's regional format is Brazilian Portuguese
- When the app shows a dollar amount
- Then it uses the regional separators, for example US$ 1.234,56, and the same amount shows as $1,234.56 on a computer set to United States format

**Scenario S5: Precision is unchanged**
- Given the app shows an amount or a number with a given number of decimal places today
- When it is shown with the regional format
- Then it keeps the same number of decimal places

### Out of Scope
- Translating text (`app-interface-translation`)
- Values inside agent output, user content, files or command-line tool messages
- Any currency other than US dollars

### Dependencies
- **Depends on**: none
- **Blocks**: none

### Amendment Log
