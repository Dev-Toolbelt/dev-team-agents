## Plan — Desktop notification sound and Windows unsigned banner

**Status:** Implemented on 2026-12-12 — automated verification complete; packaged audio/manual
screen verification remains platform-dependent

### Context

Dev Team Agents desktop notifications currently use the operating system's generic notification
sound. Packaged unsigned builds also show a persistent in-app warning on both supported desktop
platforms; the Windows warning duplicates the platform warning without controlling any signing or
update trust decision.

### Scope

**In scope:**
- Give Dev Team Agents notifications a recognizable native sound on Windows and macOS.
- Remove the in-app unsigned-build banner on Windows while keeping it on macOS.
- Preserve notification pause, backlog summary, click actions, critical persistence, signing logs,
  About state, updater guards and release verification.
- Update tests and the English/Portuguese documentation mirrors.

**Out of scope:**
- Changing Authenticode, SmartScreen, SSL.com eSigner or release credentials.
- Adding a sound preference, media asset or dependency.
- Changing Linux notification sound behavior; Linux is not a distributed desktop-app target.

### Approach

Use platform-provided native sounds: `ms-winsoundevent:Notification.IM` through Windows Toast XML
and the built-in `Ping` sound through Electron on macOS. A pure Windows XML builder preserves the
existing title, body, click callback and reminder-style persistence for critical notices. The
renderer excludes only `win32` from the unsigned-build alert; every trust decision continues to
read `CODE_SIGNED` independently.

### Steps

| # | Action | Files / Areas Affected | Complexity | Par. |
|---|---|---|---|---|
| 1 | Record the approved decisions and architecture conformance | Plan, ADR-0017, ADR-0027, conformance report | Medium | --- |
| 2 | Build platform-native notification sounds and focused main-process tests | Electron main process and tests | Medium | A |
| 3 | Remove the Windows-only banner and add renderer regression tests | Renderer, i18n catalog and tests | Medium | A |
| 4 | Synchronize contributor and user documentation | CLAUDE, README and notification docs | Low | B |
| 5 | Run scoped validation, architecture review, backend/frontend review and QA | Task delta | Medium | --- |

### Risks & Dependencies

- **Risk:** Custom Windows Toast XML supersedes Electron's generated payload. **Mitigation:** build
  the complete payload in a pure helper and test XML escaping, the sound event and critical dismiss
  behavior.
- **Risk:** Removing the banner could imply the installer became signed. **Mitigation:** retain the
  Windows platform warning, release-page guidance, build log, About state, updater guard and release
  signature verification as the authoritative controls.
- **Dependency:** Final auditory verification needs packaged Windows and macOS builds.
- **Assumption:** Operating-system notification and focus settings remain authoritative; the app
  does not play audio outside the native notification channel.

### Definition of Done

- [x] Native notification options select `Notification.IM` on Windows and `Ping` on macOS.
- [x] Paused notifications never reach the native presenter; a backlog summary reaches it once.
- [x] Critical Windows notices keep reminder-style persistence and a localized dismiss action.
- [x] Windows packaged unsigned builds show no in-app unsigned banner; macOS still does.
- [x] About, updater and release paths continue to use the real `CODE_SIGNED` value.
- [x] Focused tests pass: 49 main-process notification tests and 23 renderer tests.
- [x] App typecheck, scoped lint and diff checks pass.
- [x] English and Portuguese documentation remains synchronized.
- [x] Backend, frontend, architecture and QA reviews completed with zero findings.
- [ ] Hear the selected sound and inspect persistence/dismiss behavior in packaged Windows and
  macOS builds on real desktops; operating-system notification, volume and focus settings cannot be
  proven by automated tests on this host.
