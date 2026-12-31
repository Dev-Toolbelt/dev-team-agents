# ADR-0015: The desktop app's stack and its operating rules as a CLI client

**Date:** 2026-09-28
**Status:** Accepted
**Deciders:** dev-team-agents maintainers
**Amended by:** ADR-0024 (app runs `devteam cred local` commands for credentials editing); ADR-0046 (§ 7: a hidden value of the local credentials file enters the main process, never the renderer, to be copied); the app's follow-up to ADR-0071 (`auto_update` does nothing in a bound project, so the app neither shows nor writes it); ADR-0073 (the app runs `workflow run` and `workflow export`, and the main process reads project files at CLI-returned paths); ADR-0087 (the native About panel is replaced by a sandboxed custom About window with a separate application updater)

## Context

[ADR-0011](0011-two-distribution-channels-and-the-desktop-app-as-a-cli-client.md) decides that the
desktop app is a **pure client of the CLI** and names Electron once, in a `### Neutral` line that says
the choice was made "in D1" and that the ADR "records the distribution consequences of that choice,
not the choice itself." Nothing below that is decided anywhere: not the renderer stack, not where the
source lives, not which process may spawn a subprocess, not which `devteam` binary the app invokes, and
not what the app does when it cannot find one.

**This ADR narrows ADR-0011; it does not reverse it.** ADR-0011's Decision — two channels, the app as a
pure client, the JSON contract as public API, the app never a prerequisite — stands unchanged and is not
restated here. The compatibility mechanism is
[ADR-0014](0014-store-schemas-as-the-normative-write-gate-and-the-json-contract-deprecation-policy.md)
and the credential split is
[ADR-0010](0010-credential-values-in-the-os-keychain-with-non-secret-reference-files.md); both are
referenced below and neither is restated.

### Why these are open, and why now

Two of them are open *by ADR-0011's own record*. Its Risks table names "which `devteam` does the app
invoke" as "the case where the check is load-bearing, and it is the case nothing currently prevents,"
and instructs: "Settle 'which CLI does the app call' before the app ships; it is a precondition for
`compat` meaning anything." ADR-0014 § 3 then decided that the framework will **not** refuse a caller
that declares nothing — so honouring the handshake is the app's obligation, and that obligation has to
be written down on the app's side or it exists nowhere.

### State of the tree while this was written

Read at the moment of writing, on branch `app/electron-client-skeleton` at `86e2f04`: **there was no
`app/` directory in this repository.** The skeleton was being written in parallel with this document.
When this ADR was committed (commit `b2bc7cc`), the `app/` directory had already existed for three
commits. The ADR's statements were held as decisions the implementation would be bound to at the time
of writing; the existence of code since then is a verification, not a revision. `packaging/homebrew/devteam-app.rb`
states its own corresponding absence in the header ("there is no `app/` directory, no build pipeline,
and no signed artifact"), which is now false in the same way: the app exists in source and is tested,
and nothing about it ships (the cask remains unsigned).

## Decision

### 1. Electron, and the cost of it is the bundle

The app is **Electron**. Two reasons, and the second is weaker than it looks:

- ADR-0011 names Electron, and the M4.2 packaging scaffold is shaped around what an Electron build
  produces — a signed, notarised universal `.dmg` behind a Homebrew cask, and a code-signed Windows
  installer behind winget.
- Reversing the stack would invalidate that scaffold. This is the weaker argument and is recorded as
  weak: the scaffold is unverified by its own headers, and a Tauri build also produces a `.dmg` and a
  Windows installer, so most of `devteam-app.rb` would survive a reversal. What would actually change
  is the macOS floor, the bundle id, the artifact size and the toolchain in CI — not the cask's shape.

**Tauri's advantage is real and is stated plainly, not minimised:** a Tauri bundle is roughly 5–10 MB
against Electron's 100 MB+, and its resident memory is materially lower because it uses the OS webview
instead of shipping Chromium. For an app whose entire job is to spawn a subprocess and render JSON, that
is the correct instinct.

**The cost being accepted, stated as a cost:** every user downloads and stores 100 MB+ for a window that
runs `devteam <command> --json`; the app's baseline memory is Chromium's, not the OS webview's; and the
repository takes on Chromium's CVE cadence, which means the app has a security-driven release rhythm the
framework does not have. That is an ongoing maintenance obligation, not a one-time download.

**What buys it:** ADR-0009 holds the framework at python3 and bash, deliberately, and rejected a compiled
binary because it "adds a cross-compilation matrix and a toolchain to a repository whose contributors
work in bash and markdown." Tauri would add Rust *and* that matrix to the same repository. Electron
confines the new language to TypeScript in one directory, which is the same containment ADR-0011 already
recorded ("Node enters the repository for the first time. It is confined to `app/` and to CI").

### 2. TypeScript + Vite + React in the renderer

TypeScript for the whole app, Vite as the build tool, React for the renderer.

The argument is **contributor review capacity, not output size.** A compile-time framework (Svelte,
Solid) would ship less JavaScript, and in a window this small the difference is invisible next to the
100 MB the previous section already accepted. What is not invisible is review: this is not a JS shop —
the framework is python3 and bash, and the reviewers are the same people. React is the stack a reviewer
with no history in this repository is most likely to already read, and a mis-reviewed client of a store
is a worse outcome than a larger bundle. TypeScript is non-negotiable for the same reason the CLI has a
pinned JSON contract: the payload shapes the app reads are the contract, and an untyped client discovers
a shape change at runtime, in front of a user's store.

### 3. The app source lives in `app/`, in this repository

Not a separate repository. The JSON contract's tests and its only client must move in one commit: a
payload change and the client that reads it are the same change, and ADR-0014 § 2's contributor steps
(update `AppFacingKeySetContractTest.EXPECTED`, bump `json_contract`, open or close a `deprecated`
window) are unperformable across a repository boundary in one review.

**Verified, because the claim is load-bearing:** `scripts/install.sh` → `KEEP_ROOT` is
`(agents scripts skills templates commands)`, and the loop immediately below it `rm -rf`s every
top-level entry not in that list. `app/` is therefore dropped from an installed project by the
allowlist's default behaviour — the same way `packaging/`, `tests/`, `helpers/` and `docs/` are — with
no entry to add and nothing to maintain. Living in this repository costs a user nothing.

### 4. Every CLI invocation happens in the main process

The renderer never spawns a process, never touches the filesystem, and never holds a path it resolved
itself. `contextBridge` exposes **named operations** — one function per screen action, each mapping to
one fixed command path with typed, validated arguments — and never a generic `run(command)` or
`exec(args)`.

The reason is the subprocess: this app shells out to a tool that can mutate a store. A renderer able to
ask for an arbitrary command turns `contextIsolation` into decoration — the sandbox would still hold,
and a compromised or buggy renderer would still be able to request `devteam uninstall`. Named operations
make the reachable command set a property of the main process's source, reviewable in one file, rather
than a property of whatever string the renderer assembled.

Three properties follow and are part of the decision:

- **The main process does not read the store directly either.** Not `project.json`, not `registry.json`,
  not a preferences layer — not even for a read. A file read is a second implementation of the
  resolution rules ADR-0011 exists to keep singular, and it is the form the drift would actually take,
  because reading looks harmless. Reads go through `devteam <command> --json`.
- **Spawn with an argv array, never a shell string.** No `shell: true`. Project paths, branch names and
  credential keys are user data, and a shell string makes them injection surface.
- **`nodeIntegration` off, `contextIsolation` on, `sandbox` on** in every renderer, with no remote
  content loaded in an app window.

### 5. No second CLI is ever bundled

The app resolves exactly one `devteam` on the host. It never ships a copy, and it never falls back to
one.

This answers the question ADR-0011's Risks table left open, and its reasoning is that row's: with the
formula and the cask as independent installs, a bundled older CLI writing a newer store is the case
where the compat check is load-bearing and the case nothing prevented. A bundled CLI also guarantees the
divergence in the direction nobody sees — the user's terminal and the app would be two different
versions of the single source of truth, which is the outcome ADR-0011's Decision exists to forbid.

**Resolution order — a decision, not a reading.** The `app/` skeleton was being written in parallel and
did not exist when this was written; the implementation is held to this order. The table was corrected
before the ADR was committed: the variable name in row 1 is `DEVTEAM_CLI_PATH`, not `DEVTEAM_CLI` as
this text stated. `app/src/cli/resolve.ts` carries the implemented version and takes the corrected
precedence (environment variable before settings file); this ADR's own amendment does not record the
correction, and the implementation's comment claiming it does is inaccurate.

| # | Source | Why it is where it is |
|---|--------|----------------------|
| 1 | `DEVTEAM_CLI_PATH` in the environment | The narrower, more deliberate act: a developer explicitly setting this variable has decided on a path more deliberately than one editing settings. Lets a contributor point the app at a working tree without editing settings |
| 2 | An explicit path the user configured in the app | The only escape hatch for a non-standard install; a user who sets it means it |
| 3 | `devteam` on `PATH` | The normal case on both platforms: the Homebrew formula and the winget package both put it there |
| 4 | Known per-platform channel locations | Homebrew's `bin` on macOS (both Apple-silicon and Intel prefixes), winget's shim directory on Windows. A GUI app launched from Finder or the Start menu does not inherit a login shell's `PATH`, which is the ordinary way step 3 fails for a correctly installed CLI |
| 5 | — | **No step 5.** Resolution fails |

**On failure the app opens and does nothing else.** It shows which locations it tried, the install
command for the platform, and a retry. Every screen is unavailable — this is not the read-only
degradation of § 6, because there is nothing to read: the store is reachable only through the CLI, and
falling back to reading it directly is forbidden by § 4. An app that cannot find a `devteam` is an app
with no data, and saying so is the whole of its behaviour.

### 6. The app declares its schemas and calls the handshake before every write

- **The app declares on every invocation**, read-only ones included, through `--client-schemas` or
  `DEVTEAM_CLIENT_SCHEMAS`. It opts into ADR-0014's gate deliberately: the gate binds only a caller that
  identifies itself, so declaring is how the app buys the framework's refusal. Declaring on read-only
  calls too means a corrupt declaration file is reported on the app's first call rather than on its
  first write.

  *Update 2026-12-01:* the app now declares through `DEVTEAM_CLIENT_SCHEMAS` for every CLI call, set per child
  process and never inherited, because ADR-0032's literal-form checks refuse a leading global option such as
  `--client-schemas`. See the ADR-0014 amendment.
- **The declared schema numbers are the app's own constant, compiled into its source.** The app never
  derives them from the store, from `devteam version --json`, or from a `compat` response. Copying the
  store's numbers into the declaration and sending them back makes the comparison compare a value with
  itself, which passes always — a vacuous check that reports success. The declaration is a statement
  about the app's code, and only the app's code may be its source.
- **On an unsupported shape the app degrades to read-only and says so in plain language** — which shapes
  it does not understand and what to do about it, not an error code. ADR-0011 already requires this; the
  mechanism, the exit codes and the `may_write` computation are ADR-0014 and `CLAUDE-md/cli.md` §
  *The client write gate*, and are not restated here.

### 7. The app never calls `devteam cred get`

It renders credential **references** only, from `devteam cred list --json`. A value never enters the
app's process. ADR-0010 is why: a value must not leave the OS secret store, and `cred get` deliberately
refuses `--json` so a secret cannot ride inside a document a caller would pipe, tee or log wholesale —
a refusal ADR-0011's amendment records as the one hardcoded exception every client needs. The app does
not need that exception for `cred get`, because it never calls it; it still needs it as a *category*,
since any future secret-handling command joins the same list.

> **Amended by ADR-0046:** one read value now enters the app's process. `cred local copy-value`
> returns a hidden value of the local credentials file to the main process, which writes it to the
> clipboard and drops it; it never reaches the renderer, a log or an IPC reply. `cred get` is still
> never called.

A consequence that is part of the decision: the app's subprocess logging is **per-operation and
allow-listed**, never a generic "log every subprocess's stdout." A blanket logger is how a value would
reach a log file the day a command like `cred get` is wired by someone who did not read this section.

**Amendment (2026-09-30, ADR-0023): a write-only path for a secret the user types.** Connecting an
integration needs a token the user pastes into the app, so "a value never enters the app's process"
now holds for *reading* only. The narrower rule: the app may carry a value the user typed, one way,
to the CLI, and never anything else. That path has fixed properties:

- It reaches the CLI on **stdin only** (`secretStdin` in `invoke.ts`), never in argv, so it is not
  in `ps` output or the command shown in the UI.
- It is **redacted** from the child's stdout and stderr, raw and JSON-escaped, before anything is
  parsed, returned or logged.
- It is **never part of a reusable context** (`CliContext`): it exists for one call.
- The renderer holds it only in the input's state, clears it on submit (success or failure), and
  **never receives a value back**: views report `has_token` and the backend's name, nothing else.

`cred get` stays uncalled; nothing here reads a value out of the secret store.

**Amended 2026-12-30.** Main also writes one text file, a run's or a check's log, at the path a save dialog of its own returned. It composes the text from the events and stderr it already holds and from `workflow status`; the renderer sends ids only. The file is written only when the user asks, shows the home folder as `~`, redacts secret-shaped text and warns that it can hold client data. It is a user-requested export, not the blanket subprocess log this section forbids.

### 8. The first slice is read-only, and no mutating command is wired

The first app slice wires **nothing** from `compat.MUTATING`. Not `bind`, not `prefs set`, not
`cred set`. It reads: `devteam version`, `path`, `compat`, `list`, `catalog`, `prefs get`,
`cred list`, `doctor`.

This is a sequencing decision, not a scope cut:

- It proves the whole architecture — resolution, spawn, the JSON envelope, the declaration seam, the
  typed IPC surface, rendering — while **no screen in the app is capable of damaging a store.** The
  worst first-slice bug is a wrong display.
- The write path depends on the handshake, and the handshake is unexercised by any client: ADR-0014's
  gate is asserted by `tests/test_client_gate.py` against fabricated declarations, never against a real
  one. Wiring a write before a real client has driven the declaration seam means discovering the seam's
  defects with a user's store as the test fixture.
- `devteam doctor` is in the read slice although `compat.MUTATING` classifies it as mutating (it
  repairs). It is invoked **without** its repair flag; the classification is the command's, not the
  invocation's, and the app treats the whole command as out of the first slice for writing purposes.

> **Amended by implementation (M4.3, first slice) — § 8's title claim is wrong and is corrected here:
> the first slice is not read-only. It wires exactly one command from `compat.MUTATING`, `devteam
> doctor`, and the Diagnosis screen stays.**
>
> The tree this ADR was written ahead of now exists. `app/` holds the Electron client — TypeScript,
> Vite, React, shadcn/ui, Tailwind v4 — with the invocation layer in `app/src/cli/`, the main process
> in `app/src/main/`, 133 passing tests plus 1 skipped under `app/test/`, and a CI gate at
> `.github/scripts/ci/05-app.sh` (the `app` job in `ci.yml`: preflight, node pin from `app/.nvmrc`,
> `npm ci`, `typecheck`, `lint`, non-vacuous tests). That gate closes the residual of this ADR's
> second Risks row, which said "the gate is not built"; the row is left as written, because it was
> true when written and its reasoning is why the gate exists.
>
> **What § 8 got wrong, and what was decided instead.** § 8 is titled "The first slice is read-only,
> and no mutating command is wired" and then, in its own last bullet, puts `devteam doctor` in the
> read slice while conceding that `compat.MUTATING` classifies it. Both cannot be true. The
> implementation flagged it rather than filing `doctor` quietly under read-only, and the decision
> taken — recorded here, not made here — is to **keep the Diagnosis screen and fix the claim**:
>
> - `doctor` repairs what it finds. `compat.MUTATING` says so in the table itself: it "rewrites the
>   directory pointers, relocates a moved registry entry, and reassigns identity with
>   `--reassign-identity`. Read the actions it returns, not the word 'diagnose', before reclassifying
>   this one." The app does not reclassify it. `app/src/cli/operations.ts` carries it in a separate
>   `GATED_COMMANDS` constant — deliberately not in `READ_ONLY_COMMANDS` — and
>   `app/test/operations.test.ts` asserts both memberships against the framework's own tables, so a
>   later edit cannot move it by accident.
> - **What protects the store is the declaration plus the framework's gate, not the absence of a
>   mutating command.** The app declares its schemas on the invocations that can be gated, so
>   ADR-0014's gate refuses `doctor` at **exit 4** whenever the store is ahead of the app, before
>   anything on disk changes; `app/test/real-cli.test.ts` drives that refusal against the real CLI.
>   `--reassign-identity` is never passed, and a source-level test asserts the string appears in no
>   argument vector. Dropping the most useful screen in the slice to satisfy a label would have been
>   the worse trade, and it would have bought a safety property the label was never the source of.
> - **The distinction this turns on, stated once:** the classification belongs to the **command**, not
>   to the **invocation**. `doctor` without its repair flag is still a mutating command, because what
>   the gate and the classification tables reason about is what the command may do, not what one
>   argument vector happens to ask for. § 8's last bullet states that principle correctly and then
>   files the command in the read slice anyway — which is the step the section title generalises into
>   "read-only", and the step corrected here. Nothing about the invocation changes: the flag was never
>   passed before and is not passed now.
> - Two downstream restatements of the same claim inherit the correction: § 8's "wires **nothing** from
>   `compat.MUTATING`", and § Consequences → Positive's "the first slice cannot corrupt a store". Read
>   both as: the first slice exposes no write action, and the one mutating command it runs is held by
>   the declaration and the framework's gate rather than by its absence.
> - The app therefore says **"no write actions"**, not "read-only": `app/src/main/build-info.ts`
>   exports `NO_WRITE_ACTIONS` with `doctor` named in its docstring, the IPC layer reports the gated
>   command list to the renderer (`mutatingCommandsRun`), and the UI header carries a
>   `no write actions` badge beside an `unsigned build` badge. No screen exposes a write action; one
>   command the app runs can nevertheless change the store, and the app says which.
>
> **Two smaller divergences between this ADR and the shipped slice, recorded so the next reader is not
> misled by the older text.** Neither is a reversal and neither changes a decision:
>
> - § 8 lists `path`, `prefs get` and `cred list` in the read slice. The first slice wires none of
>   them: `ALLOWED_COMMANDS` is `version`, `compat`, `list`, `catalog` (bare and its three kinds),
>   `catalog show` and `doctor`. The slice is **narrower** than § 8 describes, which is the safe
>   direction; § 7's rule stands untouched and is now asserted — no allowed command begins with
>   `cred`, so `cred get` cannot be reached even by a typo.
>
> **And one place where § 6's "declares on every invocation" is literally narrower than it reads.**
> *(Update 2026-12-01: "carries `--client-schemas`" below now reads "carries `DEVTEAM_CLIENT_SCHEMAS`"; the app sets the variable per child for all CLI calls, see the ADR-0014 amendment.)*
> Every *operation* — every call behind a screen — carries `--client-schemas`, because the main
> process attaches the declaration file in one place (`app/src/main/ipc.ts` → `context()`), so no
> operation can forget it and the gate binds all of them. Two calls do not carry the file: the
> resolution probe (`devteam version`) and the handshake (`devteam compat --client <inline>`). Both
> are in `compat.READ_ONLY` and ungated by construction; the handshake declares the same constant
> inline, which is stronger for that call, since an inline declaration cannot be a stale file. The
> substance of § 6 holds — nothing that can be gated runs undeclared — but "every invocation" is not
> what the code does, and an audit that greps for the flag should know which two calls it will not
> find it on.
>
> **Amended 2026-10-19 — the Diagnosis screen is removed from the app.** The shell was reworked
> (status bar for the app and harness versions, a header menu for Catalog and Global Skills) and the
> Diagnosis tab was dropped at the user's request, together with what only it used: the renderer's
> `Doctor` screen, the app self-check (`app/src/cli/selfCheck.ts`) and the `doctor` IPC channel that
> ran `devteam doctor --no-project`. The decision above ("the Diagnosis screen stays") is superseded
> on that point only. `doctor` is still the one `compat.MUTATING` command the app runs, now solely as
> `doctor --machine` from the first-run machine check (ADR-0030), behind the same `gatedContext`
> declaration gate; the command-not-invocation classification and everything else in this amendment
> stand. Store diagnosis is left to the CLI (`devteam doctor`).

## Consequences

### Positive
- One `devteam` per machine, chosen by a stated order, so the terminal and the app cannot be two
  versions of the single source of truth.
- The reachable command set is a reviewable list in the main process, not an emergent property of
  renderer strings.
- The first slice cannot corrupt a store, so the architecture is provable before the risky part exists.
- `app/` in this repository means a payload change and its client move in one commit, under one review,
  with ADR-0014 § 2's steps performable.
- The user pays nothing for `app/` living here: `KEEP_ROOT` already excludes it.

### Negative
- 100 MB+ per user and Chromium's memory baseline, for a window that renders JSON.
- Chromium's CVE cadence becomes a release obligation for this repository.
- Node, npm and a lockfile enter a repository whose CI has no JavaScript job today.
- The resolution order is five branches of platform-specific path logic — exactly the class of code
  ADR-0009 moved into python3 to stop writing twice, now written a third time in TypeScript. It is
  confined to finding one executable and resolves no store path.
- The read-only first slice means the app ships without the actions most users will want first.

### Neutral
- ADR-0011's channels, signing and packaging are untouched. This ADR decides the stack and the client's
  rules only.
- The IPC surface is internal: it is not the `--json` contract, and changing it obliges nothing under
  ADR-0014 § 2.

## Risks

Every row is a condition in the shipped code or in the shipped absence of code.

| Risk | Mitigation | Residual |
|------|-----------|----------|
| **Any build produced now is unsigned, and the cask cannot describe it.** There is no Apple Developer ID and no Authenticode certificate — `packaging/README.md` § Prerequisites lists both as account-level access the repository owner holds and this environment does not; `packaging/homebrew/devteam-app.rb` carries `sha256 "NO_RELEASE_SHA256_DOES_NOT_EXIST_YET"` and a `depends_on macos:` floor its own comment calls "a guess, not a measured value". | The placeholders cannot be mistaken for real values, and `brew audit --cask` would reject the cask on sight rather than install an unsigned artifact. The cask's macOS floor and bundle id are marked as to-be-confirmed from the app's `Info.plist`. | An unsigned Electron app is Gatekeeper-blocked on macOS and SmartScreen-warned on Windows, and the workaround a user finds on their own is to bypass both. Nothing in this ADR or in `packaging/` prevents an unsigned build being handed to someone. `brew style` on the cask already reports four unfixed cask-cop findings. |
| **An Electron dependency tree lands in a repository with no JavaScript gate.** CI's jobs are `tag-name`, `lint` (shellcheck over `scripts` and `helpers`), `python`, `provider-contracts`, `slim-bootstrap` and `packaging`. No `package.json` exists anywhere in the tree today, nothing in `.github/workflows/ci.yml` or `.github/scripts/ci/` mentions node or npm, and the repository's one existing TypeScript file — `opencode/plugin/dev-team-agents.ts` — ships as source with no build, type-check or lint step. ADR-0009 records the precedent: "CI had **no python gate at all**" when python became load-bearing, which is why that ADR added one in the same change. | ADR-0011 confines Node to `app/` and CI, and `KEEP_ROOT` keeps `app/` out of every installed project, so a dependency defect cannot reach a user through the framework's own channel. | The gate is not built. Until a JS job exists, `app/`'s transitive dependencies are unlinted, untested and unaudited in CI, and the first thing to notice a bad one will be a user's machine. The mitigation bounds the blast radius; it does not detect anything. |
| **The app and the CLI are installed through independent channels, and only one channel connects them.** `devteam-app.rb` carries `depends_on formula: "devteam"`, which its own comment describes as making the question "answerable", not answered. winget has no cask-style dependency anywhere under `packaging/winget/` — the word appears once, in a comment — and the three manifests there are for the **CLI** (`DevToolbelt.Devteam`); ADR-0011's channel table promises winget for the app too, and no manifest for it exists. ADR-0011's Risks table also records that the Windows CLI has no decided packaging shape at all (`InstallerType: exe` is "a placeholder, not a decision"). | The resolution order in § 5 is the app's own answer and does not depend on a packager expressing it; step 4 covers a GUI launch that inherits no login-shell `PATH`, and failure is loud and total rather than a silent fallback. | On Windows the resolution order is the *only* thing standing between the app and no CLI, and it is unexercised because neither package exists. A user can also remove or unlink the formula while the app stays installed, at which point a working app becomes the failure screen of § 5 — correct behaviour, and indistinguishable to the user from the app being broken. |
| **A renderer bug cannot corrupt a store, but can misreport one — and the first slice is nothing but reporting.** § 4 puts every invocation in the main process and § 8 wires no mutating command, so the renderer has no write path at all. What it does have is the only path: the user's belief about their projects. | The JSON envelope is pinned for every command by `tests/test_json_contract.py`, and 16 app-facing payloads' key sets by its `AppFacingKeySetContractTest`, so a payload the renderer misreads is at least a payload with a known shape. TypeScript makes a shape change a compile error rather than a blank field. | Nothing compares what a screen renders against what the CLI answered. A misrendered `list` — a bound project shown unbound, a pin shown as the active version — leads a user to a destructive action they take *in the terminal*, where no gate applies. This is the first slice's whole risk surface, and it is unmitigated by anything mechanical. |
| **Nothing on the framework side compels the app to declare or to run the handshake.** ADR-0014 § 3 decided that boundary: the gate binds only a caller that identifies itself, and a caller that declares nothing keeps the entire pre-gate write surface. § 6 is therefore a rule about the app's source, enforced by review. | ADR-0014 § 3 records the reasoning and the reopening condition; declaring on *every* invocation, including read-only ones, means a build that has lost its declaration is detectable from the CLI's own behaviour rather than only from the app's source. | An app build that drops the flag — a refactor, a packaging step that loses an environment variable, a debug branch — silently regains full write access to a store it may not understand, and looks identical from the outside. Reopening this is ADR-0014's decision, not this ADR's, and it is not reopened here. |
| **Every decision above is written ahead of the code it governs.** There was no `app/` directory when this ADR was written, on `86e2f04`. The resolution order, the declaration constant and the read-only slice are stated as decisions, and no test asserts any of them. | ADR-0011's sequencing argument applies here too: retrofitting a refusal path or a spawn rule around a released client means changing behaviour that client already depends on. Deciding first is the cheaper order, and `docs/specs/v4-app-and-distribution.md` marks M4.3 `[UNBUILT]` so nothing reads the criteria as met. | This is the exact failure mode ADR-0011's third risk row names — "the packaging reads as done because it exists" — applied to an ADR instead of a manifest. A reader who finds ADR-0015 `Accepted` may conclude the app follows it. Until `app/` exists and is reviewed against this document, it does not follow anything. |

## Alternatives Considered

| Alternative | Why rejected |
|-------------|-------------|
| **Tauri** | The strongest rejected option, and the argument for it is not weak: 5–10 MB against 100 MB+, lower memory, and an app whose entire job is spawn-and-render is precisely where Electron's ecosystem advantage buys least. Rejected because it adds Rust and a cross-compilation matrix to a repository ADR-0009 deliberately holds at python3 and bash, having rejected a compiled CLI for that same reason — and because the framework's contributors and reviewers are the same people either way. The sunk-cost half of the argument (M4.2's scaffold) is recorded in § 1 as weak: a Tauri build also produces a `.dmg` and a Windows installer. |
| **A native app per platform (SwiftUI + WinUI)** | The best artifact on both platforms and two clients to keep identical — which is the drift ADR-0011 exists to prevent, reintroduced one platform at a time, in two languages neither reviewer group reads. |
| **A local web UI served by the CLI, opened in the user's browser** | No bundle at all and no second runtime. Rejected because it turns the CLI into a long-running local HTTP server with an origin any page in that browser can reach, and the thing behind it mutates a store and lists credential references. Electron's process boundary is the property being bought; a browser tab does not have it. |
| **Svelte or Solid in the renderer** | Smaller output, invisible next to the 100 MB § 1 already accepted, and fewer reviewers here can read it fluently. The constraint is review capacity, not bytes. |
| **A separate repository for the app** | Clean CI separation and an independent release cadence — and it makes a payload change and its client two reviews in two repositories, so ADR-0014 § 2's contributor steps cannot be completed in one commit. `KEEP_ROOT` already means the app costs an installed project nothing, so the separation buys nothing it does not also break. |
| **Bundle a pinned `devteam` inside the app** | Guarantees the app always has a CLI, and guarantees the user's terminal and the app are two different versions of the single source of truth. It is the exact case ADR-0011's second risk row names as "where the check is load-bearing, and the case nothing currently prevents", and ADR-0014's gate would catch it only when the bundled CLI is the *newer* party — a bundled older CLI writing a newer store is caught only because the app declares, which a bundled pairing makes look unnecessary. |
| **Fall back to reading the store directly when no `devteam` resolves** | The obvious way to make the failure screen useful, and it is the second source of truth arriving as a read. A reader needs the path resolver, the layout rules and `is_machine_local_record` — and the moment a screen renders from it, the next screen wants to write. Failing loud and total is the only fallback that cannot grow. |
| **Expose a generic `run(args)` over `contextBridge` and keep the allow-list in the renderer** | One IPC function instead of dozens, and the reachable command set moves into renderer code, where it is a property of assembled strings rather than a reviewable list. `contextIsolation` then protects a renderer that can already ask for `devteam uninstall`. |
| **Derive the declared schemas from `devteam version --json` at startup** | Removes a constant that can go stale, by comparing the store's numbers with themselves — a check that passes always and reports success. A declaration is a statement about the app's own code; any other source makes ADR-0014's gate vacuous for this client. |
| **Ship the first slice with writes, gated behind a preference** | Faster to something users want, and it puts the untested handshake in front of a real store behind a flag somebody will turn on. The flag is also a second code path in the client, which is the structure ADR-0014 § 2 rejected for the contract itself. |

---

> **Amendment — the app's `userData` must never resolve inside the store.** Found while
> fixing the review round, and recorded here rather than only in the changelog because it is
> not deducible from either side on its own. Electron derives `app.getPath('userData')` from
> `productName`, and this app's `productName` is `dev-team-agents` — the same string
> `scripts/lib/devteam/paths.py` uses as `APP_NAME` to derive the store. Both choices are
> individually correct and their collision put Chromium's profile (`Cache`, `Local Storage`,
> `Preferences`, `Trust Tokens`) inside the user's store, next to `core/` and `data/`: a second
> writer in the tree ADR-0011 makes the single source of truth. The fix is one line in
> `src/main/index.ts` — `app.setPath('userData', join(app.getPath('appData'), '<name>-app'))`
> before `whenReady` — and the constraint it encodes is the durable part: **whoever changes
> `productName`, `APP_NAME`, or either platform's store derivation must check the two do not
> resolve to the same directory.** Nothing enforces it; the same collision exists under
> `%APPDATA%` on Windows. Decision § 4's rule that the main process does not read the store
> is what made this a write rather than a read, and therefore worse.

> **Amendment (M4.3 closeout) — the app's Windows target is now decided: NSIS, per-user,
> unsigned by configuration.** This ADR's Risks table names the Windows-side gap twice — "the
> Windows CLI has no decided packaging shape at all" and "winget has no cask-style dependency
> anywhere" for the app — and neither row is closed by this amendment. What changes is narrower:
> `app/electron-builder.yml` previously had no `win` block whatsoever; it now has one, alongside a
> `packaging/winget/manifests/d/DevToolbelt/DevteamApp/0.0.0/` scaffold that expresses the CLI
> dependency the Risks table found missing, via `Dependencies.PackageDependencies: DevToolbelt.Devteam`
> — winget's closest expressible equivalent to the cask's `depends_on formula: "devteam"`, not a
> confirmed winget behaviour (nothing here has run `winget validate` to check winget accepts it).
>
> The choice itself: NSIS over MSI and AppX/MSIX, for the same reason § 1 of this ADR chose Electron
> over Tauri and native toolkits by naming what each alternative costs rather than picking the
> smallest bundle — MSIX requires a trusted signing identity to install outside the Microsoft Store
> at all (refused unsigned, not merely warned), which this repository cannot produce; MSI needs a
> toolchain (WiX) this repository does not otherwise need. NSIS installs unsigned with a SmartScreen
> warning, the same shape of trade-off this app already ships on macOS via an unsigned, Gatekeeper-
> warned `.dmg`. `packaging/README.md`'s "The Windows app installer shape — decided" section carries
> the full comparison table.
>
> This does not touch § 4's resolution order, § 5's failure-screen behaviour, or § 6's declaration
> rule — those govern what the app does once installed, and remain platform-agnostic. It also does
> not sign anything: no Authenticode certificate exists, `app/electron-builder.yml`'s `win` block sets
> no certificate fields, and `forceCodeSigning: false` is the explicit counterpart to `mac.identity:
> null` already in the same file. The Risks table's Windows rows are more precisely describable after
> this amendment, not resolved by it.

---

> **Amendment (M4.3, second slice) — § 8's sequencing condition is met, and the write actions are
> now wired. § 8's title is left standing as the record of what was decided for the *first* slice;
> it no longer describes the app.**
>
> § 8 made wiring a write conditional on one thing: *"the handshake is unexercised by any client…
> Wiring a write before a real client has driven the declaration seam means discovering the seam's
> defects with a user's store as the test fixture."* That condition is discharged. The first slice
> declared on every invocation, `app/test/real-cli.test.ts` drove the framework's exit-4 refusal end
> to end against a real store, and the seam's defects were found there rather than in a user's store.
> So this slice wires the project lifecycle: **`bind`, `unbind`, `sync` (single and `--all`), `pin`
> (set and release), and `upgrade` (plan, then apply)**.
>
> **What is deliberately still not wired, and why each one is a decision rather than a backlog item:**
>
> | Command | Why not |
> |---------|---------|
> | `update` | Fetches over the network and runs long. The invocation layer is request/response with a timeout and has no progress channel; a UI that shows a frozen window for a minute is worse than a terminal |
> | `uninstall` | Destroys the store. A button for it does not belong in a client whose first write actions are days old |
> | `store install` / `store use` / `store gc` | Store administration, not project work. `gc` in particular deletes versions; its `--apply` semantics deserve their own decision |
> | `export` / `import` | Archive handling, with its own failure modes |
> | `migrate` | Superseded for a project by `upgrade`, which is wired |
> | `prefs set` / `prefs unset` | The cascade has three personal layers. A UI that edits one layer without showing which layer answered would misrepresent the model it is editing — that is a screen, not a button |
> | every `cred` command | § 7 stands unchanged: no allowed command so much as starts with `cred`, asserted by test, so no credential value can enter this process by any route the app has |
>
> **Two provenance rules carry the security of this surface, and they are opposites on purpose.**
>
> - **Every write names its target by `project_id`, never by path.** The main process resolves the id
>   against the registry's own `list --json` answer before an argv exists; an id the registry does not
>   know is refused with nothing spawned. This is what stops a renderer from aiming `unbind` at a
>   directory of its choosing — it has no way to name one. Where the CLI takes `--path` rather than
>   `--project-id` (`pin`, `upgrade`), the main process resolves id → path from that same answer, so
>   the path still originates in the registry and not in the renderer.
> - **`bind` is the inverse, because it has no existing project to name.** `chooseProjectDirectory()`
>   opens the native picker **in the main process** and records the chosen path in a session-only
>   offered set; `bindProject` refuses any path not in that set. Two steps rather than one — a `bind()`
>   that opened its own dialog would also be safe — because the UI has to show what was chosen and let
>   the user pick providers and a mode before anything is written. The offered set is what keeps the
>   two-step safe: the renderer is handed a path it may echo back, and nothing else.
>
> **`BuildInfo.noWriteActions: true` is gone, replaced by `hasWriteActions: boolean`.** The old field
> was typed as the literal `true` and named for the claim rather than the question, which meant the
> *type system itself* had to be edited to admit a write action. It was, and that is the shape worth
> recording: a type that encodes a policy will be edited when the policy changes, and the edit is
> invisible in review next to the feature that motivated it. The field is now a plain boolean, and
> `mutatingCommandsRun` is derived from `GATED_COMMANDS` rather than hardcoded, so the UI cannot claim
> a narrower write surface than the app actually has.
>
> **The `withheld` contract got a format, because it had none.** `EnvironmentReport.withheld[].command`
> is the CLI's subcommand words, space-joined. It is the one field both sides of the IPC contract must
> agree on with no type to enforce it — the renderer decides whether an action is available by matching
> that string — and a mismatch silently re-enables a button the app meant to withhold. The renderer
> matches **exactly**, never by prefix, so a future two-word leaf cannot be swallowed by its first word.
> Gating also **fails closed**: before the environment report arrives, write actions are withheld with
> a reason worded as a wait, because reading an unanswered precondition as "no objection" would enable
> writes during precisely the window in which the app has not yet checked whether it can write its own
> declaration.
>
> **One contract gap was found by the implementation and closed rather than worked around.**
> `devteam bind` in a directory that is not a git repository exits **0** with a complete payload and
> says on stderr that the bind artifacts were added to no ignore file — which means they can be
> committed by accident, and the JSON has no field that carries it. `OperationResult`'s success branch
> gained an optional `notice` for exactly this: a succeeding command's stderr, surfaced in the UI as a
> success with something to report, not styled as a failure. Without it the app rendered a clean
> success and dropped the one sentence the user needed.
>
> **What this amendment does not change:** the app still ships to nobody. It is unsigned by
> configuration on both platforms, no cask or winget artifact exists at any version, and `KEEP_ROOT`
> drops `app/` from every installed project. The spec's scenario for this app therefore stays
> `[PARTLY MET]`, and the reason is unchanged — not test coverage, but that a client which ships to
> nobody cannot have satisfied a criterion about what a user who installs it gets.

> **Amendment — the header carries the store version only; the rest moved to an About tab.** The
> M4.3 first-slice amendment records the header as carrying the resolved CLI path, its source, the
> json contract, the app/Electron versions and a write-actions badge beside `unsigned build`. In use
> that crowded every screen with facts the user consults rarely. The header now keeps the brand, the
> `unsigned build` badge (a safety warning, so it stays everywhere) and the store version — the
> value the Projects screen's Version column compares against — plus a "no devteam CLI found"
> line when resolution fails. The answer to "which `devteam` is this?" is unchanged in content and
> one click away: the **About** tab lists the CLI path and source, store version, json contract,
> every mutating command this build runs, and the app build. Nothing was removed from the UI, and the
> write-action enumeration is still derived from `mutatingCommandsRun`, not restated.

> **Amendment — the About tab is replaced by the platform's native About window, and the app is
> named "Dev Team Agents".** The in-app About tab from the previous amendment is gone; the same facts
> (CLI path and source, store version, json contract, mutating commands, app build) are set with
> `app.setAboutPanelOptions` and refreshed each time the renderer re-resolves the CLI. macOS reaches
> it from the app menu; Windows' default menu has no About, so a Help → About item is added. The
> display name is `Dev Team Agents` (`app.setName`, the window title, `CFBundleName`/
> `CFBundleDisplayName` and the NSIS shortcut name) while `productName` stays `dev-team-agents`,
> because the cask, the dmg name and the winget manifests expect it. **`userData` is now a literal
> `dev-team-agents-app`**, no longer derived from `app.getName()`: deriving it would have moved the
> app's settings — the stored project names among them — the moment the name changed. Unpackaged on
> macOS, the bold app-menu title still reads "Electron": it comes from the stock binary's
> `Info.plist`, which no runtime call changes.

> **Amended by ADR-0087 (2026-12-02) — the native About panel is replaced by a custom About
> window.** The native-panel amendment above remains the historical reason for the menu placement,
> display name and pinned `userData` path, but no longer describes the presentation mechanism.
> About is now a singleton, sandboxed `BrowserWindow` with a dedicated local renderer and minimal
> preload. It preserves the same CLI/store diagnostics and adds the desktop application's own
> signed-update state. Framework-store updates remain separate from application updates.


> **Amendment — `prefs set` / `prefs unset` are wired, as the screen the second-slice amendment
> asked for, and only for the project layer.** That amendment kept both unwired because "a UI that
> edits one layer without showing which layer answered would misrepresent the model". The project
> settings screen (opened from a project's name) is that screen: every value carries the layer it
> came from (`Default`, `Global`, `This project`, `Not opted in`), read from `prefs list --json`'s
> `origin`, and a value set in the project layer offers **Reset to inherited** (`prefs unset`).
>
> - **Project scope only.** `--scope project` is fixed in `cli/operations.ts`; no channel reaches the
>   global layer, which would silently change every other bound project on the machine.
> - **Keys are checked against the project's own `prefs list` answer** in the main process before
>   anything is written, and an `unknown` carried key is refused — the renderer cannot create a key.
> - **Values are checked in the main process too**, against `app/src/shared/preferenceRules.ts` —
>   the one table the renderer also validates with — for type, range and format. `_coerce` reads
>   `true`/`false`/`null` before it looks at a key's default, so without this a renderer could store
>   a boolean in an integer key.
> - **Turning a consent key on (`telemetry`, `auto_update`) asks in a native dialog** the renderer
>   can neither draw nor answer; declining writes nothing from the batch.
>   *Amendment, the follow-up ADR-0071 names:* `auto_update` left this rule. The key does nothing
>   in a bound project, the only kind the app manages, so the app does not show it (`INERT_KEYS` in
>   `preferences/schema.ts`, no `Auto-update` column) and the main process refuses every write to it
>   (`readonly` in `preferenceRules.ts`). `telemetry` is the one consent key the dialog covers. A
>   stored `true` is inert too and can stay; `devteam prefs unset auto_update --scope project` (or
>   `--scope global`) removes it.
> - **"Reset to inherited" shows what it resets to.** The main process reads `prefs list` in the
>   app's own `userData` — never a project — and trusts it only when the CLI answers
>   `project_id: null`; that cascade is the value a project key falls back to.
> - **Staged, not per keystroke.** A save is a batch applied in order and **stopped at the first
>   failure**; the result names what was written before it, because the batch is not a transaction.
> - **Not editable here:** `suppress_notifications` as a per-type list (`_coerce` cannot write a list
>   for a key whose default is a boolean; the app offers on/off and shows an existing list), and
>   `transcript_multiplier` (deprecated, shown read-only).

> **Amendment — the app runs `notifications list`, `watch` and `ack`, and keeps running with its
> window closed** ([ADR-0017](0017-notifications-are-delivered-by-the-desktop-app-through-a-machine-local-queue.md)).
> Three rules this ADR set are extended, none relaxed:
> - **A long-lived child.** `notifications watch` is the first command the app does not run to
>   completion. It goes through `cli/stream.ts` under the same rules as `invoke.ts` — no shell, the
>   minimal environment, `--json` appended there, the declaration on every call — and through the
>   same allow-list (`COMMAND_SHAPES`), entered by `watchNotifications`. Stopping it is closing its
>   stdin; the CLI ends on EOF, so an app that dies without cleaning up leaves no orphan polling.
> - **One more gated write.** `notifications ack` joins `GATED_COMMANDS`: it writes one project's
>   seen marks, and it runs only with the declaration written — without one the record stays unseen
>   and reappears next launch, the lesser failure than an ungated write. The id is validated
>   against the hook's shape before it reaches argv; the app never passes `--all`.
> - **The main process outlives the window.** The stream is owned there, so closing the window
>   hides it; a tray / menu-bar icon reopens or quits; a single-instance lock keeps two streams from
>   showing every notification twice; start at login is opt-in and the UI reports what the OS
>   recorded. The renderer receives the feed by a push channel whose listener is handed the payload
>   only — never Electron's `event`.

> **Correction to the About-window amendment above:** it lists `CFBundleName` among the places the
> display name was set. That value made the packaged app abort at launch — Electron locates its
> helper bundles by the bundle name, and electron-builder names them after `productName` — so it is
> removed; `CFBundleDisplayName` alone carries "Dev Team Agents". The bold macOS menu-bar title of a
> packaged build therefore reads `dev-team-agents` until `productName` itself changes, which is a
> packaging decision (cask, dmg and winget names) and not part of this one.

> **Amendment — `migrate` is wired, from the bind dialog, and `--untrack` is the one repository
> operation the app can cause.** The second-slice amendment kept `migrate` unwired as "superseded for a
> project by `upgrade`". That was wrong: `upgrade` moves a bound project's memory into the store;
> `migrate` converts a v2 install into a bind, and without it a user with a v2 project could not use
> the app at all — the bind was refused and the only way on was a terminal. Found binding a real v2
> project.
>
> - **Where:** choosing a directory in the bind dialog asks `migrate <path>` for a plan. Exit 2 means
>   no v2 install and the ordinary bind proceeds; a plan replaces Bind with *Review migration* (the
>   plan with the options on screen) and *Migrate* (`--apply --untrack` with those same options).
> - **Provenance:** `migrate` takes `bind`'s rule and validator — the path must be one the main process
>   handed back through the picker; `pin` is refused.
> - **`--untrack`:** the CLI's rule was "report the `git rm -r --cached`, never run it". With `--untrack`
>   it runs it on exactly the paths the plan listed and nothing else: index entries only, never a file
>   on disk, nothing committed — the commit stays the user's. A named exception, not a precedent: no
>   other command touches the user's repository, and a failure is reported in `untrack_problem` rather
>   than failing a migration that already succeeded.
> - **Both v2 shapes:** `migrate` converts a pre-v2.1.0 install (`.claude/dev-team-agents/`) itself, so
>   the app never needs `migrate-to-root.sh`, a bash tool this client could not run.


> **Amended by ADR-0028 (2026-10-02) — one action that is not a CLI call: installing the CLI.**
> § 4 makes the app a pure client that acts only through `devteam`, and the slice table keeps
> networked, long-running work (`update`) and store administration (`store install`) out of the
> app. "Install the CLI" (Windows, `app/src/main/cliInstaller.ts`) is the one exception, and it
> exists only for the state those rules cannot reach: **there is no CLI to call.** It is bounded:
> - It runs only from the no-CLI screen, and does one thing — download the newest workflow-created
>   CLI installer from GitHub, check its digest, and run its wizard with no shell. The store write
>   (`store install`) is done by the installed CLI, not by the app.
> - Its network calls are the app's only ones, to an exact allow-list of GitHub hosts, with a timeout,
>   a size cap and one install at a time.
> - It never runs once a CLI resolves. Every other operation, `update` included, stays a CLI call,
>   and the slice table's reasons for keeping `update` out of the app are unchanged.
>
> Resolution (§ 5) gains a fourth step after the channel locations: the installers' own `bin`
> directories (`%LOCALAPPDATA%\Programs\devteam\bin`, `~/.local/bin`), so a CLI installed after the
> app started is found without a restart.

> **Amendment (2026-11-28, ADR-0073): the app runs project workflows.** Two more commands are wired:
> `workflow run`, a mutating command that goes through the declaration gate of § 6 like every other
> write and is supervised as one long-lived child per project, and `workflow export`, which writes one
> file where a system dialog of the main process said. § 4 still holds as written: every invocation
> is in the main process and the app never reads the store. What is new is that the main process
> reads **project** files at paths the CLI returned, for three purposes only: an image's thumbnail, a
> `realpath` and `stat` before a path is shown or opened, and the generated HTML page it loads into
> a sandboxed window with no network. The renderer still receives ids and data URLs, never a path.
>
> Two more uses concern a file that did not come from the CLI: one the user picked in a
> main-process dialog as a workflow input. The main process may load it into a preview window of
> its own (`filePreview.ts`: an image, an audio file or a PDF, behind a request filter that admits
> that one file) or hand it to the operating system's default program (`shell.openPath`). The guard
> for both is in the main process: the id must be one the picker returned this session, and the
> file is judged by its real name after links are resolved, which the input must accept and which
> must be a known document, image or audio kind. The confirmation the renderer shows before a
> system open is a courtesy. A PDF preview is the only window with `plugins: true`.

> **Amendment (2026-11-29, ADR-0076): the app runs `store gc --apply` in the background.** The
> slice table above kept `store gc` out because its `--apply` semantics "deserve their own
> decision"; ADR-0076 is that decision. The gated commands gain exactly one leaf, `store gc`, and
> the app runs it with no button: a few minutes after start, then at most once a day, never while a
> workflow runs. It declares its schemas like every other write, so § 6's exit-4 refusal still
> protects a newer store. The app chooses no version: which versions stay is decided only by the
> CLI's keep-set. `store install`, `store use` and `update` stay unwired.

> **Amendment (2026-12-29, ADR-0137): `store access --repair` is a gated command.** The app runs it, gated under the name `store access`, from the **Repair access** button. Nothing else runs it.
