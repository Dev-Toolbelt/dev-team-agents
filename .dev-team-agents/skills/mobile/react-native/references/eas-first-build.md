---
name: react-native-eas-first-build
description: Expo project identity, first EAS build checklist, Apple API key auth, device registration, dev server on a device.
---

# EAS First Build

EAS Build and Submit basics (profiles, commands) live in `expo-vs-bare.md`; this file covers what goes wrong before and during the first build. Values below are placeholders; never write a real project ID, slug, key ID, issuer ID, team ID or UDID into a skill, spec or commit.

## 1. Project Identity

Run before pinning `extra.eas.projectId` / `owner` in app config or running `eas init`.

| Check | Rule |
|---|---|
| Slug | Treat the Expo project slug as fixed once the project exists on Expo (not confirmed in the docs). Confirm it (`eas project:info`, or ask the user) matches `slug` in app config before pinning `projectId`; a field report says a mismatch makes EAS refuse and forces a new Expo project (not verified, see Volatile Facts) |
| Owner | A project under an Expo organization needs `owner` set to the org in app config; without it `owner` defaults to the current user's account |
| Existing project | Link with `eas init --id <project-id>` instead of creating a second project |
| Monorepo | The Expo to GitHub integration needs its base directory set to the app folder (not confirmed in the docs) |
| Consent | Creating or pinning the project is hard to reverse: confirm the slug/owner pair with the user first (`AskUserQuestion`) |

## 2. Before the First Build

- [ ] `eas-cli` installed; `eas whoami` shows the expected account. Login is interactive: hand it over per `.dev-team-agents/skills/shared/interaction-patterns/SKILL.md` § Command Run Plan
- [ ] Any profile with `"developmentClient": true` has `expo-dev-client` installed (`npx expo install expo-dev-client`); without it the build fails
- [ ] Export compliance set: the `ITSAppUsesNonExemptEncryption` fact and its review rule are owned by `.dev-team-agents/skills/mobile/store-submission-compliance/references/apple.md`. Expo-specific part: on the first iOS build the CLI offers to write `ios.infoPlist.ITSAppUsesNonExemptEncryption: false` into app config; with a dynamic config (`app.config.ts` / `app.config.js`) assume it cannot edit the file, so set the key yourself under `ios.infoPlist` (the Expo reference also documents `ios.config.usesNonExemptEncryption`; check which one your SDK honors)
- [ ] Apple auth chosen (section 3); bundle identifier and `projectId` match section 1
- [ ] If a `.easignore` exists, it replaces `.gitignore` for the upload (see Volatile Facts), so it excludes `.dev-team-agents/credentials.local.json`, `.env*` and any key file

## 3. Apple Authentication

App Store Connect API key first; Apple ID + 2FA is the fallback: an interactive step in the user's own terminal per `.dev-team-agents/skills/shared/interaction-patterns/SKILL.md` § Command Run Plan; the 2FA code never goes through chat.

- Apple identities, key creation and the credentials group shape: `.dev-team-agents/skills/mobile/ios/references/apple-developer-access.md`
- The key must be a team key; an individual key cannot manage certificates or provisioning profiles
- Key ID and Issuer ID never go into `eas.json`, app config or the repo

| EAS variable | Group field (env var from `cred local exec`) |
|---|---|
| `EXPO_APPLE_TEAM_ID` | `team_id` (`DEVTEAM_TEAM_ID`) |
| `EXPO_ASC_KEY_ID` | `key_id` (`DEVTEAM_KEY_ID`) |
| `EXPO_ASC_ISSUER_ID` | `issuer_id` (`DEVTEAM_ISSUER_ID`) |
| `EXPO_ASC_API_KEY_PATH` | `key_path` (`DEVTEAM_KEY_PATH`) |

```bash
devteam cred local exec <group-pointer> -- sh -c '
  EXPO_APPLE_TEAM_ID="$DEVTEAM_TEAM_ID" EXPO_ASC_KEY_ID="$DEVTEAM_KEY_ID" \
  EXPO_ASC_ISSUER_ID="$DEVTEAM_ISSUER_ID" EXPO_ASC_API_KEY_PATH="$DEVTEAM_KEY_PATH" \
  eas build --platform ios --profile <profile>'
```

Exec rules, the pointer form and what never to echo: `.dev-team-agents/skills/shared/credentials/SKILL.md` § 3b. The Expo docs also list `EXPO_APPLE_TEAM_TYPE` (`IN_HOUSE`, `COMPANY_OR_ORGANIZATION`, `INDIVIDUAL`) for the same flow.

## 4. Devices (Internal Distribution and Development Builds)

| Step | Action |
|---|---|
| 1 | Collect the iPhone UDID and register it with the Apple Developer account: `.dev-team-agents/skills/mobile/ios/references/apple-developer-access.md` |
| 2 | Add it to EAS with `eas device:create`; pick the Developer Portal import if the CLI offers it (option name not confirmed in the docs), or the Website option, which gives a URL/QR to open on the device |
| 3 | Build with `--refresh-ad-hoc-provisioning-profile` when devices were added after the last build |

- Registering with Expo does not register with Apple: the device reaches the Developer Portal when a provisioning profile that includes it is created
- A newly added device on a new or recently renewed membership can fail the first build
- The Mac needs no registration for iPhone builds

## 5. Dev Server on a Physical Device

| Rule | Detail |
|---|---|
| `localhost` is the device | The generic rule lives in `.dev-team-agents/skills/mobile/ios/references/apple-developer-access.md`; use the Mac's LAN address for the bundler and the API |
| Bundler reachable on the LAN | `npx expo start` serves over LAN by default (`--localhost` restricts it, `--tunnel` is the fallback when the LAN blocks it; tunnel mode exposes the bundler on a public URL: development only, never with non-public values in the bundle, stop it after use); a `--host lan` flag is not documented |
| Local API | LAN binding rule (development only, trusted network): `.dev-team-agents/skills/mobile/ios/references/apple-developer-access.md` § 5. Android devices: `.dev-team-agents/skills/mobile/android/SKILL.md` § Device Networking, which a managed project without an `android/` folder does not load on its own |
| QR scan fails with a shared URI scheme error | Open the development build and enter the dev server URL (`http://<lan-ip>:<port>`) manually; message wording and the entry path are not confirmed in the docs |

## 6. Volatile Facts

Re-read the source when `Verified` is more than 60 days old or reads `Not verified`.

| Fact | Value | Source | Verified |
|---|---|---|---|
| ASC API key variables | `EXPO_ASC_API_KEY_PATH`, `EXPO_ASC_KEY_ID`, `EXPO_ASC_ISSUER_ID`, `EXPO_APPLE_TEAM_ID` (also `EXPO_APPLE_TEAM_TYPE`); key must be a team key | https://docs.expo.dev/build/building-on-ci/ | 2026-12-05 |
| `developmentClient` | `true` requires `expo-dev-client` installed and configured, or the build fails | https://docs.expo.dev/eas/json/ | 2026-12-05 |
| Export compliance prompt | First iOS build: answering yes adds `ios.infoPlist.ITSAppUsesNonExemptEncryption: false` to app config; answering no leaves config unchanged | https://docs.expo.dev/tutorial/eas/ios-production-build/ | 2026-12-05 |
| Dynamic config and the key | Reported: the CLI cannot write it into `app.config.ts` / `.js` | https://docs.expo.dev/versions/latest/config/app/ | Not verified |
| `owner` default | The current user's account when unset | https://docs.expo.dev/versions/latest/config/app/ | 2026-12-05 |
| Slug immutability and mismatch refusal | Slug fixed after creation; mismatch with `projectId` refused | https://docs.expo.dev/eas/cli/ | Not verified |
| Monorepo GitHub base directory | Set to the app folder | https://docs.expo.dev/ | Not verified |
| Device registration | `eas device:create` Website option gives a URL/QR; registering with Expo does not register with Apple until a profile includes the device; `--refresh-ad-hoc-provisioning-profile` picks up later devices | https://docs.expo.dev/build/internal-distribution/ · https://docs.expo.dev/build/building-on-ci/ | 2026-12-05 |
| Developer Portal import option | Name and behavior in `eas device:create` | https://docs.expo.dev/eas/cli/ | Not verified |
| `.easignore` | When the file exists, EAS CLI uses it instead of all `.gitignore` files | https://docs.expo.dev/build-reference/easignore/ | 2026-12-05 |
| Dev server flags | LAN is the default; `--localhost` and `--tunnel` documented; `--host lan` not documented | https://docs.expo.dev/more/expo-cli/ | 2026-12-05 |
| Shared URI scheme error and manual URL entry | Message text and entry path | https://docs.expo.dev/develop/development-builds/ | Not verified |
