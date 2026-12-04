# A fresh worktree's app opens blank until the preload is built

**Origin:** Visual check of the redesigned desktop app from a fresh linked worktree | 2026-12-03
**Tags:** electron, preload, dist/preload, build:preload, build:about-preload, dev-app.mjs, npm run dev:app, blank window, npm ci, git worktree

> In a fresh worktree, `npm run dev:app` opens a blank window with no error in the log, because `dist/preload` is never built: run `npm run build:preload` and `npm run build:about-preload` once, or use `npm start`.

---

## What it is

The desktop app loads its preload scripts from `app/dist/preload`. That folder is build output and is not committed, so a new checkout or worktree has none of it.

## How it works

1. `node scripts/dev-app.mjs` (`npm run dev:app`) runs only the `build:node` step.
2. The main process starts and opens its window.
3. The preload script is missing, so the bridge never attaches and the renderer stays blank.
4. The log shows no error, so the blank window looks like a rendering bug.

Fix it once per worktree:

```bash
npm run build:preload
npm run build:about-preload
```

Or run `npm start`, which performs the full build first.

## Gotchas

- Electron in a worktree needs that worktree's own dependencies. Run `npm ci` in the worktree before the first launch; the main checkout's `node_modules` does not apply.
- A blank window with a clean log is the signature of a missing preload build, not of a broken component.

## References

- `app/package.json` (`build:preload`, `build:about-preload`, `dev:app`)
- `scripts/dev-app.mjs`
