---
name: ios-apple-developer-access
description: Apple identities, App Store Connect API key auth for CLI tools, device registration, physical-device dev.
---

# Apple Developer Access

Applies to every iOS path: native, Flutter, React Native/Expo, fastlane. Placeholders only: `<TEAM_ID>`, `<KEY_ID>`, `<ISSUER_ID>`, `<UDID>`.

## 1. Apple Identities

Explain these before any tool prompts for them. Never treat an Apple ID as a Team ID.

| Identity | What it is | Where to find it |
|---|---|---|
| Apple ID | An email address; the account a person signs in with | The user's own account |
| Team ID | 10-character identifier of the developer team | Apple Developer account → Membership details |
| Team type | Individual or Organization; decides who can create keys and register devices | Apple Developer account → Membership details |

## 2. Authenticating CLI Tools

| Option | Use when | Notes |
|---|---|---|
| App Store Connect API key (first option) | Builds and submissions from EAS, fastlane, `xcodebuild`, `altool`, `notarytool` where supported | No password, no 2FA prompt; works when the trusted device is unavailable |
| Apple ID + password + 2FA (fallback) | The tool cannot take an API key | Run only as an interactive step in the user's own terminal; see `.dev-team-agents/skills/shared/interaction-patterns/SKILL.md` § Command Run Plan |

The user creates the key in the browser: App Store Connect → Users and Access → Integrations → Team Keys → Generate API Key.

- The Account Holder must first request API access on the Integrations page.
- A team key needs the Account Holder or Admin role; an individual key (Edit Profile → Individual API Key) is open to roles such as Developer or App Manager, one active key per user.
- The `.p8` downloads once. A lost or exposed file (committed, pasted, uploaded, in a synced folder) means a new key and revoking the old one.
- Move the downloaded `.p8` out of `~/Downloads` into the private key directory (directory mode 700, file mode 600).
- Key ID is listed per key; Issuer ID is shown at the top of the Integrations page.

## 3. Credentials Group Shape

One group in `.dev-team-agents/credentials.local.json`, placeholders only:

| Key | Injected as | Placeholder | Notes |
|---|---|---|---|
| `team_id` | `DEVTEAM_TEAM_ID` | `<TEAM_ID>` | May appear in committed config where the tool expects it |
| `key_id` | `DEVTEAM_KEY_ID` | `<KEY_ID>` | Stays in this group |
| `issuer_id` | `DEVTEAM_ISSUER_ID` | `<ISSUER_ID>` | Stays in this group |
| `key_path` | `DEVTEAM_KEY_PATH` | `<P8_PATH>` | Absolute path outside the repository, e.g. `/Users/<user>/.appstoreconnect/private_keys/<file>.p8`, mode 600; `cred local exec` injects the string unchanged, so `~` is not expanded |

- Use the group only through `devteam cred local exec <group-pointer> -- <cmd>` (`.dev-team-agents/skills/shared/credentials/SKILL.md` § 3b).
- Each tool maps the injected `DEVTEAM_*` variables to its own env var names; the EAS mapping is in `.dev-team-agents/skills/mobile/react-native/references/eas-first-build.md`.
- Key ID and Issuer ID never go into committed config (`eas.json`, fastlane files). The commit-time secret guard (ADR-0059) may not catch them because they are not secret-shaped.

## 4. Device Registration

| Step | Command or place |
|---|---|
| iPhone UDID when Finder does not show the device | `xcrun xctrace list devices`; also `xcrun devicectl list devices` (commands not verified, see § 6) |
| Mac UDID (only when building for the Mac itself) | `system_profiler SPHardwareDataType \| grep "Provisioning UDID"`, so the serial number and hardware UUID stay out of the transcript |
| Register | Apple Developer → Certificates, Identifiers & Profiles → Devices → add (+); needs Account Holder or Admin |
| After registering | Regenerate or re-download the provisioning profiles that must include the device |

- UDIDs and device names stay out of committed files, the session summary and the wiki.
- An Apple silicon Mac is always registered with its provisioning UDID.
- With automatic signing, Xcode registers connected devices itself.

## 5. Physical-Device Development

| Concern | Rule |
|---|---|
| Developer Mode | Enable on the iPhone: Settings → Privacy & Security → Developer Mode; reportedly required since iOS 16 (not verified, see § 6) |
| Local Network | Allow the prompt when the app reaches a dev server on the LAN; the Info.plist key is reportedly `NSLocalNetworkUsageDescription` (not verified, see § 6) |
| `localhost` / `127.0.0.1` | On the device this is the device itself; point the app at the host machine's LAN IP |
| Dev API binding | Listen on the LAN interface (or `0.0.0.0`) only in development and on a trusted network; never in a production config |
| App Transport Security | No global exception (`NSAllowsArbitraryLoads`). An exception for reaching the local API (e.g. `NSAllowsLocalNetworking`) is limited to development builds (with a dynamic config, set it per profile), mirroring Android's debug-only network config |

## 6. Volatile Facts

Re-read the source when `Verified` is more than 60 days old or reads `Not verified`.

| Fact | Value | Source | Verified |
|---|---|---|---|
| API access prerequisite | Account Holder requests access once on Integrations | https://developer.apple.com/help/app-store-connect/get-started/app-store-connect-api/ | 2026-12-05 |
| Team key role | Account Holder or Admin | https://developer.apple.com/help/app-store-connect/get-started/app-store-connect-api/ | 2026-12-05 |
| Individual key roles | Account Holder, Admin, App Manager, Customer Support, Developer, Marketing; one active key per user | https://developer.apple.com/help/app-store-connect/get-started/app-store-connect-api/ | 2026-12-05 |
| `.p8` download | Downloadable once; lost means generate a new key and revoke the old | https://developer.apple.com/help/app-store-connect/get-started/app-store-connect-api/ | 2026-12-05 |
| Key ID and Issuer ID locations | Issuer ID at top of Integrations, Key ID in the keys list | https://developer.apple.com/help/app-store-connect/get-started/app-store-connect-api/ | Not verified (page does not cover it) |
| Device registration | Account Holder or Admin; Apple silicon Mac needs the provisioning UDID; automatic signing registers connected devices | https://developer.apple.com/help/account/register-devices/register-a-single-device | 2026-12-05 |
| Profile regeneration after adding a device | Profiles must be regenerated or re-downloaded | https://developer.apple.com/help/account/ | Not verified (page not read) |
| Developer Mode | Settings → Privacy & Security → Developer Mode, iOS 16 and later | https://developer.apple.com/documentation/xcode/enabling-developer-mode-on-a-device | Not verified (page did not render on 2026-12-05) |
| UDID commands | `xcrun xctrace list devices`, `xcrun devicectl list devices` | https://developer.apple.com/documentation/xcode/devices-and-simulator | Not verified (no official page read) |
| Local Network key | `NSLocalNetworkUsageDescription`, iOS 14 and later | https://developer.apple.com/documentation/bundleresources/information-property-list/nslocalnetworkusagedescription | Not verified (page did not render on 2026-12-05) |
| 2FA behavior of Apple ID auth in CLI tools | Prompts for a code from a trusted device | https://support.apple.com/en-us/102660 | Not verified |
