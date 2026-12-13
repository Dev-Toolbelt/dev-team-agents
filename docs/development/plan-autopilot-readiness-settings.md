# Plan — Auto Pilot preparation in desktop Settings

**Status:** Approved — the user approved the plan and layout on 2026-12-12 and chose an isolated worktree from main.

## Context

Long local runs need an awake host and the right provider permissions. Put the preparation steps in global Settings so they are available before opening a project.

## Scope

- Add a temporary, initially off keep-awake switch for macOS and Windows. Show the state confirmed by Electron, let the display sleep and release the request on switch-off or app exit.
- Show power and lid guidance plus copyable start commands and setup instructions for Codex, Claude Code and OpenCode in English and Brazilian Portuguese.
- Use the approved visual reference in docs/design/previews/autopilot-readiness-settings.png for the new section only. Preserve the existing navigation and alerts.
- Leave OS power settings, provider files, permissions, CLI behavior and run authorization unchanged. The app neither starts a run nor tracks its end. No privileged shell commands or new dependencies.

## Approach

The main process owns one prevent-app-suspension request. Expose read and set operations through trusted IPC and the existing preload boundary. The request survives navigation and hiding the window, and starts off after a restart. A provider tab gives scoped instructions and copies its command for the user to run in the provider.

## Steps

| # | Action | Files / areas affected | Complexity | Par. |
|---|---|---|---|---|
| 1 | Record acceptance criteria and the IPC decision | docs/specs, ADR-0089 and index | Medium | --- |
| 2 | Implement the temporary sleep blocker, trusted IPC and cleanup | app/src/main, shared API and preload | Medium | A |
| 3 | Build the settings section and localized provider guides | app/src/renderer and app/src/shared/i18n | Medium | A |
| 4 | Cover lifecycle, failures, accessibility, commands and locale parity | app/test | Medium | --- |
| 5 | Update the English and Portuguese guides | README.md, README.pt-BR.md, CLAUDE.md and related desktop docs | Low | --- |
| 6 | Scoped review and fixes | Changed files, targeted checks and regression tests | Medium | --- |

## Risks and dependencies

The desktop app must remain running. Explain battery use, external power, lid closure, forced hibernation and the need to switch the request off after the run. Keep permission guidance specific to each provider and avoid broad permission grants. A failed read or write must leave a recoverable UI.

## Definition of done

- The switch reflects one live app request and can release it. Restart starts off.
- The three provider tabs give the correct commands and configuration guidance in both languages. Copying does not execute a command.
- The screen works without a project. Both supported systems have relevant guidance.
- Scoped tests, type checking, lint and review pass. Docs and translations agree.
