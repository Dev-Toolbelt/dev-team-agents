# pt-BR Plural "one" Includes Zero

**Origin:** app-i18n sprints 2 and 3, plural keys in the catalog | 2026-12-04
**Tags:** Intl.PluralRules, pt-BR, plural, zero, one, other, count, PluralBase, catalog plural, agentsOne, agentsMany

> Read this first: `Intl.PluralRules('pt-BR').select(0)` returns `'one'`, so pt-BR zero takes the singular text. The separate `…One` / `…Many` keys use `count === 1` and give zero the plural text.

---

## What it is
The catalog has two plural styles. Both live in `app/src/shared/i18n/`.

| Style | Keys | Chosen by | Used by |
|-------|------|-----------|---------|
| `.one` / `.other` pair | `dialog.docker.stop.message.one`, `…message.other` | `createTranslator`, from `vars.count` | Sprint 3 (`PluralBase` in `index.ts`) |
| Separate keys | `catalog.count.agentsOne`, `catalog.count.agentsMany` | The caller, with `count === 1` | Sprint 2 (`app/src/renderer/screens/Catalog.tsx`, line 72) |

## How it works
1. For the `.one` / `.other` style, `createTranslator` computes `new Intl.PluralRules(language).select(count)` when `vars.count` is a number.
2. A result of `'one'` uses the `.one` key. Any other result uses `.other`. A key with no matching owner falls back to the base key.
3. The `MessageKey` type accepts the base name through `PluralBase`, so `t('dialog.docker.stop.message', { count })` type-checks.

## Results for pt-BR
| Count | `PluralRules('pt-BR')` | `.one` / `.other` style | Separate-key style (`count === 1`) |
|-------|------------------------|-------------------------|------------------------------------|
| 0 | `one` | singular text | plural text |
| 1 | `one` | singular text | singular text |
| 2 | `other` | plural text | plural text |

## Gotchas
- For new keys, use the `.one` / `.other` pair with `count`. It follows the locale's own rule, including pt-BR zero.
- The separate-key style does not follow `PluralRules` at zero. If you copy `Catalog.tsx`, zero in pt-BR shows the plural form.
- `en` has no zero form, so `PluralRules('en').select(0)` returns `other`. Only pt-BR differs in this table.

## References
- `app/src/shared/i18n/index.ts` (`createTranslator`, `PluralBase`)
- `app/src/shared/i18n/catalog.ts` (`catalog.count.*`)
- `app/src/shared/i18n/dialog.ts` (`dialog.docker.stop.message.*`)
