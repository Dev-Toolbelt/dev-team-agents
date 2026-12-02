# A lazy screen needs a find query before any synchronous query

**Origin:** App renderer tests for screens split into their own chunks with React.lazy | 2026-12-02
**Tags:** React.lazy, lazyScreen, Suspense, findBy, getBy, fillIntake, Choose folder, lazy chunk, renderer test

> A screen loaded with `lazyScreen` renders its Suspense fallback first, so wait for one of its elements with `findBy…` before any synchronous `getBy…` or helper that starts with one.

---

## What it is

Some screens are split into their own chunk with `lazyScreen` in `app/src/renderer/ErrorBoundary.tsx`. The current set is Canvas, NewProjectFlow, Catalog and Skills. The screen loads on demand and shows a fallback until the chunk arrives.

## How it works

1. The test opens the screen, for example by clicking a navigation item.
2. The fallback renders synchronously. The screen's elements do not exist yet.
3. A `getBy…` query runs at once and throws.
4. A `findBy…` query waits until the element appears, then returns it.

## Gotchas

- A helper such as `fillIntake` that begins with `getByRole` fails for the same reason. Wait first, then call the helper.
- Use the first stable element of the screen as the wait target. For the intake, that is the "Choose folder…" button.
- A `findBy…` before a `getBy…` is enough; do not add fixed sleeps.

```ts
await screen.findByRole('button', { name: 'Choose folder…' });
fillIntake(); // now safe to use getBy… queries
```

## References

- `app/src/renderer/ErrorBoundary.tsx` (`lazyScreen`)
- `docs/wiki/testing/wait-for-the-data-a-control-depends-on.md` (waiting on data a control depends on)
