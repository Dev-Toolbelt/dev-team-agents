# Flip the Shared Test Bridge With the Launch Lock

**Origin:** app-i18n sprint 4, TASK-018 (lock flip) | 2026-12-04
**Tags:** fakeBridge, launch lock, APP_LANGUAGE_ENABLED, test bridge, renderer tests, DEFAULT_STATE, enabled default, shipped default

> Read this first: when a launch lock flips to its shipped state, change the shared test bridge default to match. Otherwise most renderer tests silently run in a locked state that no longer ships.

---

## What it is
`fakeBridge` in `app/test/renderer/support.ts` is the shared bridge every renderer test gets. Its `appLanguage` default must follow the shipped value of `APP_LANGUAGE_ENABLED`.

## How it works
1. TASK-018 set `APP_LANGUAGE_ENABLED` to `true`.
2. `DEFAULT_STATE.enabled` in `app/src/renderer/i18n/LanguageProvider.tsx` reads the constant, so the app starts enabled.
3. `fakeBridge` still returned `enabled: false`, so tests ran locked. It now returns `enabled: true`.
4. Tests of locked behavior (S12) stub `enabled: false` explicitly.

## Gotchas
- A test that passes on the old default can fail after the flip without a visible cause. Check the bridge default first.
- A locked-state test must state `enabled: false` itself. Do not rely on the default.

## References
- Commits `3e5d48a`, `fbfb7ae`, `e3d0526`
- `app/test/renderer/support.ts`
- `app/src/renderer/i18n/LanguageProvider.tsx`
