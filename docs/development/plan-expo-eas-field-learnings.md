**Status:** Implemented — 2026-12-05 on branch docs/expo-eas-field-learnings (commits d9bc67b, 7a16532, 4e11485, a16dd6a); lints clean, scoped review (code-reviewer, software-architect, security-specialist) applied. Not merged.

## Plan — Expo/EAS and physical-device field learnings

### Context
A user set up Expo/EAS and the first iOS development build of a React Native/Expo app on a physical iPhone with the harness and reported seven stumbles. The reusable lessons go into the mobile and credentials skills so agents avoid them in any similar project. No new canonical rule is created; existing homes are referenced, never restated.

### Triage

| # | Point | Decision | Target |
|---|---|---|---|
| 1 | Expo slug is immutable; organization projects need `owner`; monorepo GitHub integration needs the app base directory | Adopt | `skills/mobile/react-native/references/eas-first-build.md` § Project identity |
| 2 | App Store Connect API key before Apple ID + 2FA; Apple ID vs Team ID vs team type | Adapt (Apple-generic content in `ios`, Expo env-var mapping in the EAS reference; credentials group shape lives only in the iOS reference, pointing at `credentials` § 3b) | `skills/mobile/ios/references/apple-developer-access.md` |
| 3 | Device UDIDs from the terminal; the Mac is not registered for iPhone builds; EAS "Developer Portal" import | Adapt | `apple-developer-access.md` § Device registration; `eas-first-build.md` § Devices |
| 4 | Ready-for-first-EAS-build checklist (`expo-dev-client`, `ITSAppUsesNonExemptEncryption` with a dynamic app config, `eas-cli` + `eas whoami`) | Adopt; encryption fact delegated to `store-submission-compliance/references/apple.md` | `eas-first-build.md` § Before the first build |
| 5 | Physical device + local API (`localhost` is the device; LAN IP; listen on the LAN interface only on a trusted network; iOS Developer Mode and Local Network; manual dev-server URL when the QR fails) | Adopt, iOS + EAS + Android | `apple-developer-access.md`, `eas-first-build.md`, `skills/mobile/android/SKILL.md` |
| 6 | Interactive commands in the user's terminal, pre-commit sweep, docs in the same commit | Already covered (interaction-patterns § Command Run Plan, ADR-0059, docs-sync § Task Closure Rule); one line on Key ID / Issuer ID never in `eas.json` | `apple-developer-access.md` |
| 7 | Test-account credentials in a temporary file | Adapt, no schema change | `skills/shared/credentials/SKILL.md` § Structure |

### Scope
**In scope:**
- Two new references with dated volatile facts (`Source`, `Verified`), following `store-submission-compliance`
- One routing line each in `skills/mobile/ios/SKILL.md` and `skills/mobile/react-native/SKILL.md`
- One physical-device line in `skills/mobile/android/SKILL.md` (`adb reverse` or the LAN IP)
- One sentence in `skills/shared/credentials/SKILL.md`

**Out of scope:**
- Agent bodies, the `credentials.local.json` template and schema, README, README.pt-BR, CLAUDE.md, ADRs, provider wiring (skills ship identically to every provider)

### Steps

| # | Action | Files / areas | Complexity | Par. |
|---|---|---|---|---|
| 1 | iOS reference: Apple identities, ASC API key as first option and its credentials group shape, device registration, physical-device development; verify each volatile fact at the Apple source before dating it | `skills/mobile/ios/references/apple-developer-access.md`, `skills/mobile/ios/SKILL.md` | Medium | A |
| 2 | EAS reference: project identity, first-build checklist, device import, dev server on a device; verify facts in the Expo docs; point at step 1 and `store-submission-compliance` | `skills/mobile/react-native/references/eas-first-build.md`, `skills/mobile/react-native/SKILL.md` | Medium | A |
| 3 | Test-account sentence in credentials; Android physical-device line | `skills/shared/credentials/SKILL.md`, `skills/mobile/android/SKILL.md` | Low | A |
| 4 | Re-verify: `helpers/agent-lint.sh`, `helpers/size-limits.sh`, `helpers/orphan-skill-scan.sh`, `helpers/canonical-facts.py` | — | Low | — |
| 5 | Scoped review: `code-reviewer`, `software-architect`, `security-specialist` | the diff | Low | — |

### Risks
- Expo and Apple facts change → dated table with source URL; verified before writing.
- Listening on `0.0.0.0` exposes the API → development only, trusted network, prefer the LAN interface.

### Definition of Done
- [ ] Both references routed from their SKILL.md, no restated rule
- [ ] No secret value or identifier in examples; placeholders only
- [ ] Lints and scans pass
- [ ] Scoped review done and fixes applied
