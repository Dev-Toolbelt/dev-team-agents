---
status: approved
touches: [backend, frontend]
depends_on: []
ai: false
---

## Spec — Auto Pilot readiness settings

### User Story

As a desktop app user preparing a long Auto Pilot run, I want one place to keep the computer awake and review provider-specific setup, so that the run is less likely to stop while I am away.

### Links

- **PRD rules**: none — development layout and direct user request
- **Contract**: `docs/specs/autopilot-readiness-settings-contract.md`
- **Flow**: `docs/design/previews/autopilot-readiness-settings.png`

### Acceptance Criteria

**Scenario S1: Temporary keep-awake control**

- Given the desktop app is running on macOS or Windows and no keep-awake request is active
- When the user enables Keep this computer awake in the global Settings screen
- Then the app starts one operating-system sleep-prevention request, reports the confirmed active state, and leaves display sleep available

**Scenario S2: Release the keep-awake request**

- Given the app's keep-awake request is active
- When the user disables it or the app exits
- Then that request is released and a later app launch starts with the setting off

**Scenario S3: Recover from a control failure**

- Given the app cannot read, start, or stop the keep-awake request
- When the Settings screen receives the failure
- Then it shows a recoverable error, keeps the last confirmed state, and allows the user to retry

**Scenario S4: Explain operating-system limits**

- Given the user opens Auto Pilot preparation in Settings
- When the app runs on macOS or Windows
- Then the screen shows system-specific guidance for external power, lid closure and forced sleep, and says the app must remain open

**Scenario S5: Provider preparation**

- Given the user selects Claude Code, OpenAI Codex, or OpenCode
- When the provider guide is shown
- Then it gives the provider's exact Auto Pilot entry command, identifies where to configure permissions, and limits the requested permissions to edits and commands required by the approved plan

**Scenario S6: Copy does not execute**

- Given a provider guide is visible
- When the user activates Copy command
- Then the exact displayed start command is copied to the clipboard and no provider process or Auto Pilot run starts

**Scenario S7: Global and localized access**

- Given no project is open and the interface language is English or Brazilian Portuguese
- When the user opens Settings
- Then the Auto Pilot preparation section is available, localized, keyboard accessible, and leaves the existing language and automatic-update controls unchanged

### Out of Scope

- Writing provider configuration files or changing provider permissions
- Running privileged power commands or changing persistent operating-system power plans
- Starting, monitoring, or stopping an Auto Pilot run
- Keeping the computer awake after the desktop app exits
- Preventing sleep caused by a closed lid, forced hibernation, restart, shutdown, or critical battery level

### Dependencies

- **Depends on**: none
- **Blocks**: none

### Amendment Log

- 2026-12-12 | user | Initial approved scope and visual direction | Approved plan and preview
