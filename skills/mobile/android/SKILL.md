---
name: android
description: Android engineering rules — permissions, release signing, Kotlin/Compose. Load for Android.
disable-model-invocation: true
---

## Scope

This skill is the **engineering** half of Android support: platform rules that apply to any Android task — permissions, release signing, distribution, and native code standards.

The **design** half lives in `.dev-team-agents/skills/mobile/material-design/SKILL.md` (color system, typography scale, components, motion, adaptive layout, accessibility). Load it **only when the task touches UI** — screen layout, navigation, visual or interaction design. A signing, build, or non-UI logic task does not need it.

## Design & UX (non-negotiable, applies even to non-UI tasks)

- Support **edge-to-edge** layout — use `WindowInsets` to avoid overlap with system bars
- Use **adaptive icons** (`mipmap-anydpi-v26/`) — required for Android 8.0+
- Support **back gesture** (predictive back on Android 14+) — register `OnBackPressedCallback` instead of overriding `onBackPressed()`
- Test on both small screens (< 5") and large screens / foldables

## Permissions & Privacy

- Declare only the permissions you actually use in `AndroidManifest.xml`
- Request runtime permissions with `ActivityResultContracts.RequestPermission`
- Handle `shouldShowRequestPermissionRationale()` — show an explanation before re-requesting
- Before any Play submission, run `.dev-team-agents/skills/mobile/store-submission-compliance/SKILL.md` — it owns the store-review rules (target API, Data safety, sensitive permissions, billing)

## Device Networking

- On a physical Android device `localhost` is the device itself
- Reach a dev server on the host with `adb reverse tcp:<port> tcp:<port>` (USB), or the host's LAN IP with the dev API listening on the LAN interface only in development and on a trusted network
- Cleartext HTTP to a LAN IP needs a debug-only network security config
- Applies to Flutter and React Native Android targets too (Flutter projects load this skill through their `android/` directory)

## Code Signing & Release

- The upload keystore must be stored securely (EAS Credentials, 1Password, or CI secret store) — **never commit it to the repository**
- Use **Android App Bundle (AAB)** for Play Store submissions — not APK
- Enable **R8/ProGuard** for release builds; test the release build locally before submitting to catch missing keep rules
- `versionCode` must be monotonically increasing — Play Store rejects builds with the same or lower version code

## Native Kotlin / Jetpack Compose Standards

- Prefer **Jetpack Compose** for new screens; use **Views/XML** only when Compose cannot achieve the required behavior or when maintaining existing View-based code
- Use `ViewModel` + `StateFlow`/`SharedFlow` for UI state — never hold state in Activities or Fragments
- Use **Room** for local persistence; **DataStore** for preferences (not SharedPreferences for new code)
- `suspend` functions and `Flow` over callbacks for all new async code
- Never run network or database operations on the main thread
