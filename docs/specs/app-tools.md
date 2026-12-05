---
status: draft
touches: [backend, frontend]
depends_on: []
ai: false
---

## Spec — App Tools menu: logo kit, SEO guide and design system on their own

### User Story
As an agency user of the desktop app, I want to run the logo kit, the SEO guide or the design system on a project I already have, without creating a new site project, so that a client who needs only one of these gets it in minutes.

### Context
The three activities exist today only as steps of the Static site workflow. This spec offers each one alone from a **Tools** button left of **New project**, reusing the workflow screens and producing the same files in the same places. Decision record: ADR-0092. Interface: `docs/specs/app-tools-contract.md`.

### Links
- **PRD rules**: none — no PRD
- **Contract**: `docs/specs/app-tools-contract.md`
- **Flow**: none — the screens reuse the New project flow's intake and run screens

### Acceptance Criteria

**Scenario S1: Tools button and its items**
- Given the Projects screen with a CLI that offers the three tools
- When the user opens the **Tools** button, placed immediately left of **New project**
- Then it lists **Logo Kit**, **SEO guide** and **Design system**, each with its own icon, and no tool appears in the **New project** menu

**Scenario S2: Tools button when no tool is available**
- Given the tool list is loading, failed to load, or is empty (an older CLI)
- When the user hovers or focuses the **Tools** button
- Then the button does nothing and says why, the way **New project** does in the same states

**Scenario S3: Choosing the project**
- Given the user picked a tool
- When the tool screen opens
- Then it asks for one of the projects this app has bound (the project selected in the list, if any, comes preselected), or a folder the user chooses; a folder that is not a bound project is refused with how to bind it

**Scenario S4: Choosing the AI tool**
- Given a project is chosen
- When the user picks the AI tool that runs the activity
- Then a tool that cannot run unattended, is not signed in, or is not set up in that project is shown as a problem with its fix, and Start stays disabled

**Scenario S5: Client files per tool**
- Given the tool screen
- When the user adds the client files
- Then Logo Kit asks for one or more logo references (image, PDF or vector), SEO guide asks for the client's briefing files, and Design system asks for one brand image; Start stays disabled until the minimum is met

**Scenario S6: Running and following progress**
- Given every check passes
- When the user presses Start
- Then the run screen shows each step's state, elapsed time and activity as the Static site run does, and the user may stop it

**Scenario S7: Results**
- Given a tool run finished
- When the user opens its step
- Then the files it produced are shown with the same preview, copy, reveal, open and save actions as the Static site run, and they are in the same locations a Static site run would put them in that project

**Scenario S8: The project's site run is untouched**
- Given a project that holds a Static site run, finished or stopped
- When a tool runs in that project
- Then the Static site run can still be resumed, and its results are still shown, as before the tool ran

**Scenario S9: One run at a time per project**
- Given a workflow or a tool is running in a project
- When the user tries to start a tool in the same project
- Then Start stays disabled and says a run is in progress there

**Scenario S10: A second run of the same tool**
- Given the project already has the output of that tool
- When the tool runs again
- Then the earlier output is kept as a numbered earlier version and the new one takes its place; nothing is deleted

**Scenario S11: The SEO guide needs a briefing**
- Given the SEO guide tool
- When it runs with the client's briefing files
- Then it first writes the client briefing and then the SEO guide, and both are shown as results

**Scenario S12: Every supported AI tool**
- Given each AI tool the app supports for workflows
- When it is chosen for any of the three tools
- Then the run behaves as in S6 and S7, or the checks of S4 say why it cannot

**Scenario S13: Interface language**
- Given the app language is Portuguese
- When the user opens the Tools button and a tool screen
- Then every new text is in Portuguese

### Out of Scope
- Other steps of the Static site workflow as tools (social share image, content map, layouts, prototype)
- Committing or pushing what a tool writes (see the open decision in the contract)
- Listing unfinished tool runs to resume after the app restarts; a failed tool is run again
- Running a tool on a project that is not bound on this machine

### Dependencies
- **Depends on**: none
- **Blocks**: none

### Amendment Log
- 2026-12-04 | software-architect | drafted from the user's request; S10, S11 and the commit rule follow the recommended options and change if the user chooses otherwise | open decisions pending

---
Review the criteria above — tell me if anything needs to change before this becomes a sprint task.
