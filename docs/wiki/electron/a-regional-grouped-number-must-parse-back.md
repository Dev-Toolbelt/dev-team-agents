# A Regionally Grouped Number Must Parse Back

**Origin:** app-i18n sprint 1, regional formats for editable integer drafts | 2026-12-03
**Tags:** ungroupDigits, groupSeparator, decimalSeparator, parseDraft, pt-BR grouping, regional number, integer draft, useGrouping, en-IN grouping

> Read this first: an integer draft must accept the locale's own group separator (pt-BR `200.000`) and must never strip the locale's decimal mark. A blanket strip of `[,.\s_]` turned pt-BR `1,5` into `15` without any error.

---

## What it is
The app formats integers with regional grouping, so a user can type the same grouped form back. `parseDraft` in `app/src/renderer/preferences/schema.ts` reads an integer draft through `ungroupDigits` in `app/src/renderer/i18n/format.ts`, which knows the locale's `groupSeparator` and `decimalSeparator`.

## How it works
1. Plain digits pass.
2. Otherwise the value passes only as 1 to 3 digits, then groups of exactly 3 digits, joined by one separator: the locale's group separator.
3. Anything else is refused with a validation message: `1,5`, `1.2.3`, mixed separators, a group of two or four digits.
4. Tokens, bytes and durations are formatted with `useGrouping: false`. They never show a separator, so they need no parsing rule.

## Gotchas
- A naive strip of `[,.\s_]` reads pt-BR `1,5` as `15`. The decimal mark is data, and an integer draft refuses it.
- The parser follows the locale's grouping, not a fixed `,` or `.`. The same text means different values in `pt-BR` and `en-US`.
- Known gap: Indian grouping (`en-IN`, `2,00,000`) is refused, although the app formats that way. This is an open suggestion, not a shipped fix.

## References
- `app/src/renderer/i18n/format.ts` (`ungroupDigits`, `groupSeparator`, `decimalSeparator`)
- `app/src/renderer/preferences/schema.ts` (`parseDraft`)
