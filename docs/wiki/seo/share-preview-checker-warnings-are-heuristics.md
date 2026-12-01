# A share-preview checker warning is a vendor heuristic

**Origin:** Social share image step (`/devteam:og-image`) | 2026-11-30
**Tags:** share preview, opengraph.xyz, og:description length, og:image, conversion text, heuristic, share-preview-rules, og:title, twitter card

> A warning from a share-preview checker is a vendor rule of thumb. Only the crawler block is a share-preview BLOCKER.

---

## What it is

Third-party checkers such as opengraph.xyz flag things like "Description is too long" or "Image is missing conversion text". No platform publishes those limits.

## Gotchas

- Every row in `skills/design/seo-optimization/references/share-preview-rules.md` is marked **Official** or **Heuristic**. Heuristic rows never block a step.
- X's card documentation no longer lives on docs.x.com. Its numbers come from legacy pages, so treat them as the last published values.
- Do not raise a checker warning to a blocker because it looks like a platform rule. Check the row's marker first.

## References

- `skills/design/seo-optimization/references/share-preview-rules.md`
- `skills/design/seo-optimization/references/share-preview-check.md`
