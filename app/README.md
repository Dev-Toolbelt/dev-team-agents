# The desktop client — running it locally

A pure client of the `devteam` CLI (ADR-0015). It spawns nothing else, bundles no second
CLI, and is **dev-only**: `install.sh`'s `KEEP_ROOT` allowlist drops `app/`, so this tree
never reaches a user's project.

## Install

```bash
cd app
npm ci
```

Use the Node version in `.nvmrc` (`nvm use`): it matches the Node that the pinned Electron
embeds, and Electron 40+ refuses to install on anything below Node 22.12.

**Install scripts are allow-listed.** npm 11+ blocks dependency install scripts unless
`allowScripts` in `package.json` names them. The list pins `esbuild` and
`electron-winstaller` (needed by `dist:win`) to the versions that were reviewed, and
denies `fsevents`, which ships prebuilt. After a bump of one of those packages, review the
new version and re-approve it with `npm install-scripts approve <pkg>`; until then npm
skips its script and warns. CI runs `npm ci --ignore-scripts`
(`.github/scripts/ci/05-app.sh`), which skips them all.

Electron no longer downloads its ~270 MB binary at install time: the first `npm start`
fetches it. To fetch it ahead of time, for example before going offline:

```bash
node node_modules/electron/install.js
```

Confirm with `./node_modules/.bin/electron --version`, which prints a version only when
the binary is actually there.

On macOS, `npm start` and `npm run dev:app` first run `scripts/brand-dev-electron.mjs`,
which gives the `Electron.app` under `node_modules` the app's name and icon (and re-signs
it ad hoc), then renames it to `Dev Team Agents.app` and points the `electron` package's
`path.txt` at it. Without that, the Dock, the menu bar, ⌘-Tab and notifications say
"Electron" in development: macOS reads them from the running bundle, which `app.setName`
cannot change, and the Dock and ⌘-Tab go by the bundle's folder name whatever its
`Info.plist` says. The helper processes keep their stock names, so Activity Monitor still
lists "Electron Helper" rows. A packaged build brands its own bundle and never runs the
script. A fresh `npm ci` restores the stock bundle and the next start brands it again. The
script leaves a bundle alone while an app is running from it: if the Dock still shows
"Electron" or the old icon, quit the app and start it again.

The branded bundle also carries a small entry (`Contents/Resources/app/`) that makes a bare
start, with no app path (the Dock, Finder, `open`, a macOS relaunch, a notification click),
run this checkout's app exactly like `electron .`, instead of Electron's "To run a local app"
window. It is specific to the checkout that branded it, and it asks you to run `npm start`
when `dist/` has not been built yet.

## First-Run Wizard (ADR-0030)

When the app opens for the first time, or when no projects are bound yet, it walks through the first-run setup:

1. **Install the CLI** — Windows: the verified `devteam-setup-*.exe` (ADR-0028). macOS: `brew install dev-toolbelt/devteam/devteam` when Homebrew is found, otherwise the `install-cli.sh` command to copy. Sign-in needs the CLI (ADR-0029), so this comes first.
2. **Sign in** — the existing account screens; the CLI owns the session.
3. **Machine check** — `devteam doctor --machine`. "Fix" appears only for `auto_fixable` findings and runs nothing without a click; provider installs are shown with a copy button, never run. The step skips itself when nothing needs attention.
4. **Choose a folder, then confirm** — `devteam detect` fills in provider, stack and project type; each can be changed. Confirming runs `devteam start`.
5. **Start the first task** — a read-only `audit --report-only` or `review`, opened in Terminal (macOS) or Windows Terminal / cmd (Windows) with the provider's read-only mode from `scripts/lib/first-task.json`. Linux and any launch failure fall back to "Copy command".

After sign-in that is three clicks: folder, confirm, start. Finishing writes `onboardingCompleted` to the app settings.

After the first task completes, **Advanced settings** appears: bind mode, worktree preference, notifications, and Conversation language, the language the agents reply in. It is not the app's language; that is set in Settings.

## New project (ADR-0073)

On the Projects screen, **New project** lists the workflows `devteam workflow list` reports (today: **Static site**), plus **Resume a workflow…**. The button beside it, **Bind project**, binds an existing folder as before.

1. **One intake screen** — numbered cards: **1** the project folder, its name in this app (saved once the run has bound the folder, like the **Bind project** name) and the GitHub repository, **2** the AI tool (detected, preselected) and the bind type (the same four modes as **Bind project**, Link preselected), then one card per input the workflow asks for, and an **Options** card with one choice per intake option the workflow declares (Static site: whether the site uses NuviCMS), sent as `--option key=value` (ADR-0086). The repository is an account picker (two groups, **Personal** with the signed-in account and **Organizations** with the ones the connected token belongs to, each in alphabetical order, from `integration resources github owners`) plus the repository's name, new or existing; the line under it says what the check found (it will be created, or it exists and will be reused). Without a connected GitHub the field takes `owner/name` as text. Each added file is a square card: an image shows a small thumbnail that the main process renders (the renderer still holds an id, never a path) and every other file shows the icon of its type. Clicking a card opens the file: an image, an audio file or a PDF in a preview window of the app, anything else, after a confirmation, with the operating system's default program. Client files are copied into the project and kept out of git. There is no list of checks: `workflow preflight` runs as soon as a folder is chosen, and **each card validates itself**, with a mark in its title and, only when something failed, the message and its fix inside the card. Start stays disabled until every card is ready. A failed `github` check links to the Integrations tab. The AI tool card also says when the chosen tool is not signed in on this computer (`provider-auth`), with the steps to sign in and the command to copy, so nothing is created before the tool can run. A failed check no card owns is listed above Start; today that is `core`, when the installed devteam is older than the workflow needs.
2. **A run screen** — titled with the project's name, the steps with status, time and activity, driven by `workflowSnapshot` plus `onWorkflowEvent`. A step that has not started is locked and does not open. A step the CLI runs by itself (project setup) shows its parts as a list, one row each with its state, its name and what happened, and no activity log or documents. Messages about the run as a whole (an `activity` event with no `step`, such as preparing the AI tool in the run folder) are listed under **Run messages**, and a run that failed before any step shows its last such error as the reason; the CLI's run record does not keep them, so a run reopened after the app restarts shows that it failed without the reason. An export has its own deadline (five minutes). The activity log of an agent step says what each call did; a line with more behind it (the command of a shell line, a file's full path) is cut to one row and opens when clicked. The log follows new lines until you scroll up or open a line, and follows again once you scroll back to the end. A finished step that an AI tool ran shows its documents: Markdown is rendered in the app (tables included, no raw HTML, links inert, images omitted), with **Show in folder** and **Copy**; a web page gets **Preview**, which opens it in an app-owned window with no network access and no file outside the project; a folder of generated images (the logo kit) is a gallery of cards, each with a thumbnail and a **Download**, plus **Download all (.zip)**. Both downloads go through the system's "Save as" dialog and are written by `devteam workflow export`, so the chosen path never reaches the renderer. **Stop** asks first; a failed, stopped or needs-input run offers **Resume**. A run that stopped at an **approval** step (ADR-0086) shows the choices the CLI validated, as plain text, a **Preview** of the layouts page, an optional notes field (2000 characters) and **Approve and continue**, which runs `devteam workflow answer` and then resumes; plain **Resume** is hidden until an answer is saved. The layouts preview window blocks the network, so the web fonts the prototype loads fall back to system fonts there; the page shows them when opened in a browser.
3. **The run belongs to the main process.** Leaving the run screen does not stop it; the Projects screen shows a banner with a **View** button until the run ends.

Code and copy live in `src/renderer/newProject/` (strings in `copy.ts`, pure logic in `intakeModel.ts` and `runModel.ts`). The event stream is reduced by one function, `src/shared/workflowReducer.ts`, which the main process and the screen both call, and the bind type options are one component, `src/renderer/ModeChoice.tsx`, shared with the Bind project dialog. Tests are one file per screen: `test/renderer/newProjectMenu.test.tsx`, `newProjectIntake.test.tsx` and `newProjectRun.test.tsx`, with what they share in `newProjectSupport.tsx`.

### Rules behind it

- **The CLI owns the run.** The app only starts it, draws it and stops it by closing the stream's
  stdin. The same workflow runs from a terminal.
- **The main process owns the stream**, so a run survives leaving the screen and ends with a desktop
  notification. One run per project folder; every run is stopped when the app quits.
- **Paths never come from the renderer.** The folder and each client file are picked in main-process
  dialogs; the renderer holds ids. A document is revealed, opened or copied only from a path the CLI
  returned for that step, re-checked to be a regular `.md` or `.html` file inside the project. A
  directory of generated files (the logo kit) can be revealed in the file manager, never opened.
- **A chosen file is previewed in a window of its own** (`src/main/filePreview.ts`): sandboxed, an
  empty in-memory session, a dead proxy, and a request filter that lets through that one file and,
  for a PDF, Chromium's built-in viewer. Nothing else on disk and nothing on the network. Only
  images, audio and PDF are shown there; any other file is handed to the operating system, and only
  after the user says so.
- **File cards are shared components** in `src/renderer/files/` (`FileCard`, `FileGrid`, `ThumbCard`,
  `useFileOpener`, the kind table in `src/shared/fileKinds.ts`). A screen supplies its own bridge call,
  since only the main process knows which file an id stands for.
- **The tools of a workflow folder come from `workflowDetect`**, not from the bind flow's
  `detectProject`: main keeps one set of offered folders per flow, and each call checks its own.
- **A generated page never reaches the browser.** It was written by an unattended session from
  client files, so **Preview** shows it in a sandboxed window with its own empty session: every
  request that is not a file inside the project is cancelled, and it cannot navigate or open windows.
- **Resume.** A run that failed, stopped or needs a decision is resumed from the run screen, or later
  through **New project > Resume a workflow…**, which lists the registered projects whose run can continue
  (`devteam workflow status --all`, by the project's name in this app). A run recorded by an earlier version of
  the workflow is listed too and continues from the first new step (ADR-0086 § 4). A reopened run shows what
  each step reported, from the record.
- **Markdown is rendered without raw HTML**, with inert links and no images; the CSP is unchanged.
- **A tool that cannot run workflows is refused at preflight** with the CLI's reason. Today that is
  opencode, whose bounded mode cannot run shell commands.
- **A tool that is not signed in is refused at preflight** too, with how to sign in. Being signed
  in to a tool's desktop app does not sign in its command-line tool. If a session still stops on a
  sign-in mid-run, the failed step says the same and **Resume** continues from that step.

## Run

The app has to find a `devteam` CLI, and it will not invent one. In a checkout where the
CLI is not installed on `PATH`, point at the one in this repository:

```bash
DEVTEAM_CLI_PATH=/absolute/path/to/dev-team-agents/scripts/cli/devteam npm start
```

`DEVTEAM_CLI_PATH` is the first step of the resolution order in `src/cli/resolve.ts`
(configured path → `PATH` → this platform's channel locations). It is scoped to the one
process and leaves nothing to undo, which is why it beats putting `devteam` on `PATH` for
a one-off run.

The CLI checkout and installed cores are separate. `DEVTEAM_CLI_PATH` changes the executable.
The **Plugins** catalog (All projects scope) reads global manifests from the store's current core; a project's
**Plugins** section reads its selected core and shows project-scoped entries. Rebuilding the app alone
cannot add plugins to an older installed core. For unpublished plugins, install a distinct
pre-release following [the versioning policy](../CLAUDE-md/versioning.md#builds-ahead-of-a-release-are-pre-releases),
then select it without overwriting an existing release. `devteam plugin global list --json` and
`devteam plugin list --path <project> --json` expose the catalogs used by the app.

RTK and Context Mode are global plugins. They are listed in the **Plugins** section (All projects scope). Their settings apply
across bound projects on this machine; CodeGraph remains project-scoped. Install, verification,
success and failure stay visible in the details dialog. Global reconciliation problems are shown
so an unsupported pinned project is not mistaken for a successfully updated one.

Finding a file named `devteam` is not enough: the app runs `devteam version --json` on
each candidate and rejects anything that answers without a `compat` block, so another
program with the same name cannot be mistaken for the CLI.

The status bar at the foot of every screen, the Board included, shows the app's own version
(`app 0.1.0`, from `app/package.json`) and the harness's (`harness 2.49.0-dev.1`, the store
version the CLI reports). Both are semantic versions on separate lines;
the app's is bumped
with the app change it describes (`CLAUDE-md/versioning.md`). While the app version is a pre-release — `0.x`, or any version
with a suffix such as `-beta.1` — a **beta** badge sits next to it; the first stable
version the release step stamps drops it with no other change (`src/shared/appVersion.ts`).

## Verify

```bash
npm run verify   # typecheck + lint + test
```

The suite spawns real fake-CLI fixtures rather than mocking the spawn layer. On Windows
those fixtures cannot be POSIX shebang scripts, so `test/fixtures/launcher.c` is compiled
at test time into a real PE — see its header, and `launcher-build.ts` for the compiler
probe. No compiler means those tests skip; it never fails the suite for a toolchain
reason.

`test/real-cli.test.ts` runs against `scripts/cli/devteam` and skips when the CLI or python3
is missing — locally. Under `CI=true` a missing CLI fails the file instead, so the contract
cannot go untested behind a green run. The CI gate (`.github/scripts/ci/05-app.sh`) also runs
`npm run build` and checks the three entry points it must emit.

## The window

The window opens at about 85% × 88% of the screen's work area (capped at 1600 × 1000), centred,
and does not shrink below 1024 × 680 — the size the kanban and the project table are laid out
for. Each figure is clamped to the work area, so a small display still gets a window that fits
(`src/main/windowSize.ts`).

## Navigation (ADR-0124)

The window has a sidebar on the left and one strip of tabs on top. There is no menu button and
no tab bar inside a project. A tab is **All projects**, one project, one global section, one tool
or Static site form, or one run.

### Sidebar and scopes

- The sidebar lists the sections of the tab on show.
- A project tab shows the **Project** group (Metrics, Board, Library, Git, Docker) and the
  **Configure** group (Preferences, Plugins, Integrations, Credentials).
- The **All projects** tab and the global section tabs show **Projects** and **Extensions**
  (Integrations, Plugins, Catalog, Global Skills).
- **Runs**, **Settings** and **Account** sit at the foot of the sidebar in both menus.
- The sidebar collapses to icons. Its state is kept across restarts.
- A visit to **Board** collapses the sidebar, and leaving it brings back the saved state. A visit is
  one tab on the Board, so changing tabs starts or ends one. Expanding it there holds until the visit
  ends. Nothing done with the toggle on the Board is saved.

### Tabs

- **All projects** is always the first tab. It cannot be closed, and it shows only **Projects**.
- A project tab holds one project and one section. The same project may be open in several tabs.
  Each tab keeps its own section, Board or Canvas view and unsaved edits.
- **Integrations**, **Plugins**, **Catalog**, **Global Skills**, **Runs**, **Settings** and
  **Account** each open in their own tab, at most one per section. Selecting one again shows that
  tab. Selecting **Runs**, **Settings** or **Account** from a project tab leaves that tab as it was.
  These tabs close, move and are restored like project tabs.
- A new project tab opens on **Metrics**. The same applies to a tab that changes project. Showing a
  tab that is already open keeps its section.
- The **+** button opens the project picker. The bell sits at the right end of the strip.
- The app keeps at most 50 project, tool and run tabs together; section tabs do not count. A new tab
  past that limit is refused with a message.
- A dot marks a tab with unsaved edits. Changing section keeps the edits. Closing or reloading the
  tab, or changing its project, asks first. A running action in the tab also makes the app ask
  first. Leaving does not stop the action; it keeps running in the background.
- When a project is unbound, its tabs close and a message says so. If one of them was on show,
  **All projects** opens. A failed project list closes no tab. A bound project whose folder is missing
  keeps its tab.

### Tool and run tabs

- Opening a tool, or the Static site form, opens it in its own tab, one per tool. Opening it again
  shows that tab. Every run also opens in its own tab, one per run, from the Runs list, the run
  panel, a notification or a project. **Runs** itself always shows the list.
- **Start** turns the form's tab into the run's tab, in the same place. A run queued for a busy
  project closes the form's tab and shows its card in the run panel.
- A run's tab shows the run's name, the tool's icon and its state. Closing it never stops the run.
  **Minimize** closes it, returns to where the run was opened from and opens the panel.
- Closing a form that holds files, options or answers, or whose check or start is in flight, asks
  first and discards it. **Run again** on an open form that holds something asks before filling it.
- These tabs are not restored after a restart and have no tab menu.

### Tab menu and pinned tabs

Right-click a project tab, or press Shift+F10 or the menu key on it:

| Entry | What it does |
|---|---|
| New tab to the right / left | Opens the project picker and puts the chosen project on that side |
| Reload | Mounts the tab's sections again and reads the data again |
| Duplicate | Copies the tab (project, section, Board view) to the right; the copy is not pinned |
| Pin / Unpin | A pinned tab shows its icon only and sits right after **All projects** |
| Close other tabs | Closes every other tab that is not pinned, section tabs included |
| Close | Closes the tab, pinned or not |

A pinned tab has no close button, and Cmd/Ctrl+W, Delete and a middle click do not close it. Pinned
and unpinned tabs cannot be moved past each other. The pin is kept across restarts.

### Project switcher and project menu

- The switcher at the top of the sidebar shows the project of the tab on show. Choosing another project
  changes that tab's project.
- In the **All projects** tab and in a section tab, the switcher focuses the project's tab if one is
  open, or opens one.
- The project picker lists the bound projects. It has a search field. Its keyboard keys are arrows and
  Enter.
- The project menu sits beside the project's name. It shows the folder, the bind mode and the harness
  version. It also has **Rename**, **Health check**, **Pin…** (the harness version) and **Unbind…**.

### Project icon

- The icon is shown in the project switcher, the project picker, the tab strip and the Projects table.
- With no image, the icon shows the project's initials on a color. The app picks the color at random
  once, and keeps it.
- Initials use the first letters of the first two words (`my-app` gives MA). A name with one word uses
  its first two letters (`nuvicms` gives NU).
- An image is PNG or JPEG, up to 1 MB. Click the icon, or drop an image on it, to upload. The app
  re-encodes it to a square 128 px PNG. **Remove image** returns the icon to its initials.
- The field sits at the top of the first tab of **Preferences**, below the **Project name** field
  (the same rename as in the project menu).
- The icon is app-local. The color is stored in `settings.json`, and the image in the app's data
  folder. Teammates do not see it. It is kept after an unbind, so binding the project again restores it.

### Preferences tabs

- **Preferences** shows one group at a time, as line tabs like the ones on **Git**. Unknown keys get an
  **Other** tab.
- A tab shows how many of its fields have unsaved changes, and a warning mark while one of them holds
  a value to fix.
- Every group stays mounted, so drafts, the save bar and Cmd/Ctrl+S work from any tab. The save bar
  sits above the status bar, beside the sidebar.

### Restored after a restart

- The app restores the open tabs, their order and pins, the tab on show, each tab's section, each
  Board or Canvas view, and the sidebar state. State saved by an earlier version is converted: a
  project tab saved on Runs, Settings or Account opens on Metrics.
- Drafts and unsaved edits are not restored.
- Only the tab on show loads at start. Another tab loads its section when the user first opens it.
- Tabs of projects that are no longer bound are dropped once the project list has been read. A failed
  read drops nothing.

### Shortcuts

| Action | macOS | Windows and Linux |
|---|---|---|
| New tab (opens the project picker) | Cmd+T | Ctrl+T |
| Close the tab on show | Cmd+W | Ctrl+W |
| Next tab | Ctrl+Tab | Ctrl+Tab |
| Previous tab | Ctrl+Shift+Tab | Ctrl+Shift+Tab |

Close asks first when the tab holds unsaved edits or a running action. On **All projects** it does
nothing. The tab shortcuts do nothing while a dialog is open. On Windows and Linux, Ctrl+W no longer
closes the window; Alt+F4 still does.

Inside the tab strip:

- Left and Right arrows move the focus. Home and End go to the first and last tab.
- Enter or Space opens the focused tab.
- Delete or a middle click closes it, unless it is pinned.
- Shift+F10 or the menu key opens the menu of a project tab.
- Ctrl or Cmd with Shift and the arrow keys moves the tab.

## The Integrations screens

The **Integrations** tab (Extensions group) lists every integration the CLI knows about (GitHub, Jira) in
account mode. You see the token status (stored in the OS keychain), the account fields (API URL,
site, email, etc.), and buttons to test the connection and disconnect. Each card is rendered
generically from the adapter's descriptor in the CLI, so adding a new integration means adding
one Python adapter to `scripts/lib/devteam/integrations/`.

Per-project bindings (which repository, which Jira project) appear in the project's
**Integrations** section, in the Configure group next to Preferences. It identifies the account on one line — "Signed in
as …" and the person's name (GitHub) or account and email (Jira) — and lists the project fields
with each control under its label. A `connect-here` hint appears when an integration is not yet connected
at the account level.

**Token input via stdin only.** When connecting an account, the app prompts for the token in a
write-only password field that is never pre-filled and shows only "Stored in <backend>" once
saved. The main process passes it to the CLI through stdin — never argv — so it does not land
in a shell history or a process listing. See ADR-0023.

## The Account screens

Accounts are mandatory (ADR-0029). The app asks the CLI `devteam auth check` once a CLI is found,
and the answer decides what the window shows. **The CLI owns the session**: the app only calls
named `devteam auth` commands, so no token, refresh token or licence ever reaches the renderer,
and the renderer's CSP stays `connect-src 'none'` / `img-src 'self' data:` (the avatar is a picture
the main process hands over as a `data:` URL, or the person's initials when there is none).

- **Sign in** — Google and GitHub (the CLI opens the system browser and waits up to five minutes
  for its loopback callback; **Cancel** ends the wait, and so does quitting the app), an emailed 8-digit code, or email and password, with sign-up
  (the password, then the emailed code, as two CLI runs) and a forgotten-password reset (send a code, then the code
  and a new password).
- **Blocked** — a signed-in account that is not entitled (`trial_expired`, `banned`,
  `needs_online_check`, `invalid`) sees one plain sentence, "Check again" and "Sign out", and that
  their projects are untouched.
- **Gate mode** — in `enforce` the sign-in or blocked screen **replaces** the app; in `warn` the
  app stays usable under a dismissible banner that opens the Account screen. `gate_mode` is compiled
  into the CLI's `auth-config.json` and reported in the `auth status` and `auth check` documents;
  the app reads it from there and acts as `warn` until the first document arrives. The check
  re-runs when the window regains focus (at most once a minute) and every 15 minutes, so a trial
  that ends or a ban is seen without a restart. A check that fails before any answer shows the blocked
  screen: "Your account could not be checked", "Try again in a moment.", with **Check again** and
  **Sign out**. A failed background check keeps an entitled view as it is. The sidebar's **Account**
  item shows only its icon and label.
- **Account screen** (the Account item at the foot of the sidebar; it opens in its own tab) — display name, email change (a code to
  the new address, optionally one to the old), linked providers (link and unlink, which asks for a
  second click; the last one cannot be removed), password change, sign out, and account deletion, which needs the typed word
  "delete" and a fresh emailed code before anything is sent.

**Secrets travel on stdin only.** A code or a password is written to the child's stdin for that one
call (`src/cli/accountOperations.ts`) — no `devteam auth` flag can carry one, and
`COMMAND_SHAPES` refuses an operand that tries — and is redacted from everything the child
returns. Password **sign-up** is two non-interactive runs, like the other
two-step flows: `auth login --email … --password --signup --send-code` (password on stdin; the
CLI creates the account and sends the code, then exits) and `… --signup --finish` (the code on
stdin). Nothing secret is held between them; the main process remembers only the address
(`src/main/accountIpc.ts`, `SignUpFlow`), so a wrong code can be retyped, and the provider keeps
the unconfirmed account. Fields are validated on submit with the CLI's own rules
(`src/shared/accountRules.ts`); failures are generic sentences chosen from the CLI's
`details.reason`, never its text (which carries the address), and never say whether an address is
registered. A browser sign-in or link, a sign-up and a deletion never run twice at once (a double
click or a second window is refused). The Account screens are in English and Brazilian Portuguese and follow the App language setting in
Settings, under the App group: Auto follows the operating system's language, and English or Português (Brasil)
forces one. A text without a translation shows in English (`src/renderer/account/strings.ts`).

## The app's own data

`~/Library/Application Support/dev-team-agents-app/` — `settings.json` (`cliPath`) and
`client-schemas.json` (the ADR-0014 declaration). Deliberately **not** the store root:
Electron's default `userData` collided with `dev-team-agents/` exactly, so `main.ts`
calls `app.setPath('userData', …)` to move it aside.

`settings.json` also records `openAtLogin`, the user's start-at-login choice — only the choice;
whether the OS registered it is read live and is what the UI shows. A write never replaces a
`settings.json` that fails to read: fix or remove the file, and the next write recreates it.

Diagnostics go to `main.log` in the OS log directory (`~/Library/Logs/Dev Team Agents/` on
macOS, `%APPDATA%\Dev Team Agents\logs\` on Windows): CLI resolution and stream restarts,
uncaught errors, and a renderer or helper process that died. It rotates to `main.old.log` at
1 MB, so it never holds more than two files.

## Writing UI text

Support text — descriptions, hints, tooltips, notices — follows the reuse guideline
`app_support_copy` in `docs/development/reuse-guidelines.md`: two lines at most, what happens and
what to do next.

## Binding a project that already has dev-team-agents v2

Choosing a directory in the bind dialog asks `devteam migrate` for a plan before anything else. A
directory with no v2 install (exit 2) binds as it always did. One with a v2 install — vendored at
`.dev-team-agents/`, or the pre-v2.1.0 shape at `.claude/dev-team-agents/` — gets **Review migration**
instead of Bind: the plan, with the providers and mode on screen, then **Migrate**, which runs
`migrate --apply --untrack` with exactly those options. The old framework goes to a dated quarantine,
memory is kept, and the old paths leave git's index; the result says so, and the commit is yours. A
pre-v2.1.0 project lands on layout 1 — use Upgrade on its row to move the memory into the store.

A project already in the list can fall out of step with its registration: a v2 tree still vendored
beside a bind, or a `project.json` that is gone. Sync and Upgrade are refused there
(`details.reason` `v2-install` / `not-bound`), and instead of only naming a terminal command they
offer **Repair…** — the same dialog, opened on that project's directory. It migrates a v2 install,
or binds again, which restores `project.json` under the registered id rather than a new one.

## Notifications and running in the background

Hooks queue notifications; this app shows them (ADR-0017). The main process runs one
`devteam notifications watch` and turns each record into a native notification titled with the
project's name, acknowledging it as it is shown. Because the stream lives in the main process:

- **closing the window hides it** — the tray (Windows) / menu-bar icon (macOS) reopens the app,
  shows recent notifications, pauses banners, or quits. Without a tray icon, closing quits on
  Windows (nothing could bring a hidden window back); macOS keeps the Dock;
- **a backlog** of more than three notifications, piled up while the app was closed, arrives as
  one summary banner; every one of them is in the bell;
- **one instance only** — launching it again shows the running one;
- **start at login** is opt-in, from the bell's panel, and shows what the OS actually recorded.

### Manual check, packaged build

Automated tests cover the supervisor, the stream, the bell and the login-item logic against a
simulated OS. What only a packaged build on a real desktop can show is checked by hand —
`npm run dist:mac` (or `npm run dist:win`), install, then:

Every `dist:*` script starts with `clean`, which empties `release/`: running `dist:win` after
`dist:mac` deletes the `.dmg`. To get both, run `npm run dist:all` — one build, one
`electron-builder --mac --win` pass. It needs a macOS host, since a `.dmg` cannot be built
elsewhere. It ends by zipping the four installers into
`release/dev-team-agents-<version>-unsigned.zip` (`scripts/zip-release.mjs`), the single file
to copy to a test machine, and writing their SHA-256 digests to `release/SHA256SUMS.txt`
(`scripts/checksums.mjs`, also `npm run checksums` on its own). Both scripts read the installer
list from `scripts/release-artifacts.mjs`. A build meant for publishing goes through `npm run dist:beta`
instead — see § Direct-download beta.

| # | Do | Expect |
|---|----|--------|
| 1 | Open the app, then close its window | The app keeps running: menu-bar / tray icon present, no Dock icon (macOS) |
| 2 | In a bound project, append a record to its queue (see below), or work in Claude Code until a notice fires | A native notification titled with the project's **name** (never an id) within ~2 s, with `Notification.IM` on Windows or `Ping` on macOS |
| 3 | Click the notification | The window opens on that project's settings |
| 4 | Append a `critical` record | It stays on screen (Windows); on macOS, persistence follows System Settings → Notifications → Banners/Alerts |
| 5 | Quit from the tray, reopen | The notification from step 2 is **not** shown again (acknowledged on display) |
| 6 | Launch the app a second time while it runs | The running window comes forward; no second tray icon |
| 7 | Bell → **Start at login** on, log out and in | The app starts hidden. If macOS refuses the unsigned app, the panel says so (`not-registered` / `requires-approval`) |
| 8 | Bell → **Pause system notifications**, append a record | No banner or sound; the record is in the bell |

A record to append by hand (the project's state directory is the path in its `.dev-team-agents/state-dir`):

```bash
echo '{"id":"'$(date +%s)'-1-1","ts":'$(date +%s)',"project_id":"<id>","session_id":"manual","level":"warning","code":"manual.test","message":"Manual check","dedupe_key":"","expires_at":0}' >> "$(cat .dev-team-agents/state-dir)/notifications.jsonl"
```

**Project preferences are not app data.** The project's Preferences section (clicking a project's name opens or focuses its tab; a new tab starts on Board) reads
`devteam prefs list` and writes through `devteam prefs set|unset --scope project`, so every
change lands in the store's project layer and in the project's `resolved/preferences.json`,
exactly as if it had been made in a terminal. The app keeps no copy of any preference.

The first section of a project is **Metrics**. It reads the bounded `project_metrics` projection from
`devteam insights report --project <id> --json`: completed-activity averages and percentiles,
all-status totals, coverage, a time trend, failed or interrupted cost, provider/model distribution,
cache savings, the five most expensive fully priced completed activities, and agent usage. Costs are
estimates at public API list rates, not an invoice; legacy and partially priced data stay labelled and
never become zero. The dashboard shows the first recorded activity and defaults its full-width trend
chart to the current UTC month; paired date inputs request another inclusive UTC chart period without
changing the full-history KPIs. Its agent table contains the 10 catalog-recognized Dev Team Agents with
the highest known token totals, while providers and models use the same token-descending order. The
renderer receives aggregates and ranked rows, not the project's raw trace history.

## Direct-download beta

The steps for publishing the desktop app are in [`packaging/README.md`](../packaging/README.md#the-macos-app-built-on-the-maintainers-mac).
That is the only release procedure. Do not upload installers to a release by hand, and do not push an `app-v` tag
except as that procedure describes. Pushing an `app-v` tag starts `release.yml`, which refuses a release that is
already published.

[ADR-0027](../docs/development/adrs/0027-the-desktop-app-ships-an-unsigned-direct-download-beta-until-it-is-signed.md)
lets unsigned installers be published as a GitHub Release, linked from the website, until the app is signed.
They are never published to the Homebrew cask or winget. The ADR holds the conditions and the risks. Keep these
conditions:

- GitHub's immutable releases setting must be on, so a published asset cannot be swapped after users have checked its
  digest. It was off on 2026-12-28.
- The release is a pre-release, and it is never marked "Latest". GitHub's "latest release" must stay a framework
  `vX.Y.Z`: `devteam update`, `install.sh` and the update check read it (ADR-0028).
- The Mac files are not part of the beta. Since ADR-0136, a macOS app release needs the Mac files from
  `helpers/mac-release.sh`, so a macOS installer is not published as an unsigned beta.

`npm run dist:beta` still exists. It checks that HEAD carries the `app-v` tag and that the tree is clean, then
runs `dist:all` locally. It builds the installers in `release/` and uploads nothing. Use it to check a local
build. It is not a release path.

Text for the download page — adapt the wording, keep every point. Replace `<release URL>` with the
Release's address:

- **Beta. The Windows installers are unsigned; the macOS app is signed and notarised.** Windows cannot
  confirm who built its installer, so it warns before the first launch. Download only from `<release URL>`.
  The packaged Windows app does not repeat this state in an in-app banner; SmartScreen, About, the build
  log and the signing-gated updater remain authoritative.
- **The app needs the `devteam` CLI** and does nothing without it. No package exists yet, so install
  it from a clone of the repository (Python 3.9+ required):
  - macOS: in the clone, `python3 scripts/cli/devteam store install --from .`, then
    `ln -s "$PWD/scripts/cli/devteam" /usr/local/bin/devteam`. The app finds it there.
  - Windows: in the clone, `py -3 scripts\cli\devteam store install --from .`, then set the user
    environment variable `DEVTEAM_CLI_PATH` to the clone's `scripts\cli\devteam`. Python must be on
    PATH.
- **Check the download before opening it.** If the check fails, delete the file and stop — do not
  continue with the steps below.
  - macOS, in the download folder: `shasum -a 256 -c SHA256SUMS.txt --ignore-missing`. Continue only
    if your file's line ends in `: OK`; "no file was verified" means the file name does not match.
  - Windows PowerShell, in the download folder:
    `(Get-FileHash .\<installer>.exe -Algorithm SHA256).Hash` and compare it with the installer's line
    in `SHA256SUMS.txt`. PowerShell prints uppercase, the file lowercase; the letters are the same.
- **macOS.** Drag the app to Applications and open it. macOS asks once whether to open an app downloaded
  from the internet. If it says instead that the developer cannot be verified or that the app "is damaged",
  delete the file and download it again from `<release URL>`. Do not choose **Open Anyway** and do not clear
  the quarantine flag: a genuine copy needs neither.
- **Windows, only for the verified file.** SmartScreen shows "Windows protected your PC" with
  **Unknown publisher**: choose **More info → Run anyway**. If it names any other publisher, stop. The
  installer is per-user and asks for no administrator rights. Pick the `x64` or `arm64` installer for
  your machine, or the one without a suffix, which carries both.
- **Updates depend on the build you installed.** A signed, packaged build coordinates App, managed CLI,
  and core updates through one modal inside the main App. Enable **Automatic updates** in Settings to allow future
  updates on this machine; existing installations start with that option off. Checks alone do not
  install anything. The updater verifies signed release metadata, waits for active work, updates
  the CLI and core while preserving project pins, then restarts into the prepared App. Custom CLI
  paths remain manual. The modal shares the App logo, semantic colors, and appearance; dismissing it
  does not cancel an active update. Background trust-only restrictions do not raise a warning or
  open a modal. Explicit checks explain them with localized guidance and collapsed diagnostics;
  real failures and partial updates remain actionable. An unsigned beta keeps installation manual: verify the checksum and install
  it from the release page. See the [integrated updater contract](../docs/development/integrated-updater-contract.md)
  for supported channels and partial-failure behavior.

## Shared dialog component

`src/components/AppDialog.tsx` is the reusable branded dialog for new dialogs and gradual migrations.
It builds on the existing Radix dialog primitives and owns the official light/dark logo, semantic
colors, spacing, responsive width, scrolling, accessible title/description, close control and focus
restoration. Feature code supplies controlled `open` / `onOpenChange`, translated `title` and optional
`description`, `children` and optional `footer`; it owns all requests and business actions.

```tsx
<AppDialog open={open} onOpenChange={setOpen} title={t('settings.title')}
  description={t('settings.description')} footer={<Button onClick={save}>{t('save')}</Button>}>
  <SettingsForm />
</AppDialog>
```

The updater uses `titleHidden` because its content has a visible status heading, and `focusContent`
so opening a status view focuses the dialog. Ordinary forms focus their first reachable control.
Existing dialogs can migrate individually; the low-level `ui/dialog.tsx` remains available for
specialized composition. Do not add updater-specific state or IPC to the shared component.

## Project folders

The Projects table shows each project's name (its path is the name's tooltip, and a `missing` badge
sits beside the name when the directory is gone). Projects are sorted by display name in ascending order,
case-insensitive with numeric-aware sorting, at both the root level and inside folders. The table also
shows, from `list --json`'s `preferences`, an On/Off badge for Worktree and Notifications — a dash when
the CLI did not report the value. `auto_update` has no column and no row in Project Settings: it does
nothing in a bound project, where a new version is applied with `devteam update` (ADR-0071). Pin and
Unbind are in the project menu beside the project's name in the sidebar; Unbind asks for an explicit acknowledgement first.

The Projects screen groups bound projects into folders (ADR-0021). Like a project's display name
(ADR-0016), folders are the app's own record — `projectFolders` in `settings.json` — and never
reach the CLI, `project.json` or the store. They are per machine. A project's display name is the
name is edited in **Preferences** or from the project menu beside the project's name in the sidebar (**Rename**), in place: click the name (a text cursor shows on
hover), type, then **Enter** or ✓ saves and **Esc** or ✕ cancels. Saving an empty name goes back to the
folder's basename. Display names are stored app-locally in `settings.json` and never reach the CLI or
`project.json`.

- **New folder** above the table; **Rename…**, **Delete folder…** from a folder's `⋯` menu. Deleting
  a folder moves its projects out to the top level; it never unbinds anything.
- Like a file manager, projects in no folder are listed at the top level below the folders, with
  no header of their own, and projects inside a folder are indented under it.
- **Move** a project by dragging its handle onto a folder, or onto the top-level projects to take it
  out of one; when the top level is empty, a drop strip appears while dragging. The row's folder
  button is the keyboard path to the same result. Dragging a selected row carries the whole
  selection.
- **Select** rows, a whole folder, or everything shown; the bar that appears moves, removes from a
  folder, or syncs the selection one project at a time (**Stop after this one** ends it between
  projects). Bulk actions act only on rows on screen: never on rows a filter hides or a collapsed
  folder holds — selecting a collapsed folder opens it. While any sync runs, every other sync
  button waits.
- A sync's result — a row's, the selection's or **Sync all** — is a toast at the bottom right,
  never text inside the table. A failure stays until it is closed; a success that reported a
  notice keeps it for a while.
- Leaving the Projects section keeps the open project tabs and their unsaved edits.
- A collapsed folder stays collapsed across restarts; a text filter opens it while it has matches,
  and hides folders that have none.

One level of folders today. The model in `src/shared/projectFolders.ts` is a tree
(`parentId`) capped by `MAX_FOLDER_DEPTH`; subfolders mean raising that constant, with no change to
the stored format. The main process validates every save against the same module, writes a copy
rebuilt from the model's own fields, and writes nothing it refuses; the screen then undoes the
change and says why. If the folders cannot be read, the screen shows projects ungrouped and blocks
every folder change until a retry succeeds, so a failed read can never be saved over the real
grouping.

## The Board screen

Agents keep a todo list through their provider's own tool; hooks record it per session
(ADR-0018) and this screen shows it. The main process runs one `devteam tasks watch`, keeps the
latest snapshot per project, and pushes it to the window, so the board is current with the window
closed and reopened. It is read-only: nothing here edits, moves or deletes a task.

- **One project per Board section.** The Board is a section of a project's tab (see
  [Navigation](#navigation-adr-0124)). It shows that project's kanban. The cross-project overview is gone:
  there is no card list, no per-project counts and no percentages across projects. A project with no tasks
  shows an empty state. The tab does not close on its own when the project runs out of tasks.
- **Kanban.** The Board section shows five columns — To do, In progress, **In Review**, **PR/MR Created**, and Done —
  side by side in one row that scrolls horizontally when the window is too narrow for them, never stacking; each
  column scrolls its own cards under a heading that stays in view. The **PR/MR Created** column is always
  there and stays empty until a PR or MR is created; it shows tasks that have reached a pull request
  and are waiting for its merge. The done-retention setting does not hide them.
  Each task shows its session (provider and branch) and the time it has spent in its column,
  kept live between snapshots; the time spent in each step opens on hover **and** on keyboard focus.
  Task badges include PR/MR badges (`#N` for GitHub PR, `!N` for GitLab MR, clickable to open in the browser),
  issue badges (Jira `PROJ-12`, GitHub `owner/repo#45`, clickable), origin badges (plan step, **Agent** for
  spawned agent, or built-in tool list), and review state badges (findings count, **result not read**, **pending**,
  or neutral **In Review**). A **Failed** badge marks a spawned agent run that failed. A worktree mark appears
  only on a task started in a linked worktree; its tooltip (hover or keyboard focus) names the worktree path and branch.
  PR/MR and issue links open in your system browser on the configured tracker host (GitHub, GitLab, or Jira),
  protected by security validation. Filter by session or period, hide done tasks and ended sessions older than the retention, and
  show/hide tasks with findings. Sessions are compact chips — provider, optional PR/MR badge, title or branch,
  status icon — with the counts in the chip's tooltip. The Done column is tinted green.
- **Board settings** (app-local, in `settings.json`, not preferences): `boardStaleAfterMinutes`
  (default 60, 5 to 1440) is passed to the CLI as `--stale-after`; `boardDoneRetentionHours`
  (default 24, 1 to 8760) is how long done tasks and ended sessions stay visible on the kanban and
  the canvas. The earlier `boardDoneRetentionDays` key is no longer read. A session holding a PR/MR
  Created task is never hidden.

### The Canvas view

The Board section has a **Board / Canvas** switch in its page header. The Canvas draws the same project as nested
frames: session → turn → the main session (labelled *Orchestrator* when a turn ran
`/devteam:orchestrate`) → the agents it spawned → their nested sub-agents. It is a client of
`devteam tasks graph --project <id> --json` (ADR-0063): the CLI joins the board with the
execution trace, so the renderer never re-derives a link.

- **Refresh:** the main process re-reads the graph 500 ms after the board reports a change for the
  project and every 10 s while the Canvas is on screen; an older CLI without the command shows an
  "update the CLI" notice.
- **Reading a node:** the border, icon and word give the status; the tint gives the role family;
  the model is a text badge; tokens and estimated list-price cost are shown for activities and roll
  up through groups and sessions. Missing or partial pricing stays `n/a` or partial rather than
  becoming zero. `last_output` is the CLI's redacted excerpt (at most 140 characters) of the agent's
  final report.
- **Layout:** deterministic and locked. Nodes and frames cannot be dragged.
- **Toolbar:** a vertical strip of icon buttons inside the canvas, top-left, each with a tooltip:
  fit, zoom, collapse level (a menu: sessions, turns, top-level agents, everything), focus, token
  heatmap, hide finished (on by default: ended sessions and finished turns older than the board's
  retention are not drawn, unless they hold an open PR/MR; cleared sessions are hidden too) and full screen. **Full screen** is an
  overlay over the app window, not the Fullscreen API (Esc leaves), and it opens with the outline
  collapsed. Ended sessions start collapsed; the Period filter applies.
- **Outline:** a keyboard-navigable `role="tree"` list (the accessible fallback) on the right, with
  search, expand all and collapse all. Each icon names what it means in a tooltip, and a running row
  spins. The button on its title row collapses it to a narrow rail that reopens it. Its left edge
  resizes it, by dragging, by double click (fit the text) or from the keyboard (Left, Right, Home,
  End), from 288 px to the width of the widest open row. A panel left wider by rows folded since
  keeps its width when resized, while End and double click fit the open rows. The width and the
  collapsed state are kept in the app's `settings.json`, one value for every project. Collapsing or
  reopening it in full screen is not saved, and leaving brings the saved state back.
- **Clear idle and ended sessions:** the outline button after collapse all hides every session with
  nothing running, open PR/MR or not. Each returns when it has new activity; turning hide finished off
  shows them all. Kept per project across restarts, never deleted.
- **Focus ring:** a click on an outline row or a toolbar button leaves no ring; Tab and the arrow
  keys show one.
- **Session status:** an ended session's frame has a green border and the word *Ended*; an idle one
  an amber border and *Idle · waiting* (it may need your answer). An idle main node reads the same.
- **Read-only:** nodes carry no actions yet. `canvasActions.ts` is the typed, empty registry a later
  change fills; a node shows its toolbar only when an action exists.

## The Global Skills screen

The **Global Skills** section, in the Extensions group of the All projects scope, manages the *global* (user-level) skills of Claude Code, Codex and opencode:
list, inspect, install and remove. It is a client of `devteam skills list|show|install|remove`
and writes only through `install` and `remove`, both in `compat.MUTATING`, so they are
withheld like every other write action when the schema declaration could not be written.

Two rules keep the renderer out of the filesystem. **The file picker runs in the main
process**, inside the `installSkill` IPC handler: the renderer asks either to `pick` (one
native picker for a folder, a `.md` file, or a `.zip`/`.skill` archive. A `.md` goes to the CLI
as the file, and the CLI decides whether it stands for its folder or is a single-file skill.
On Windows and Linux, where Electron cannot offer files and folders in one dialog, a folder is
chosen through its `SKILL.md`) or to reuse the `previous` pick for a retry after a conflict, and receives only the
result, so it never holds a path it could send back. **Removal is aimed by name and root id**
and the main process checks the pair against a fresh `skills list` before it builds an argv;
a `managed` skill is refused there and not offered in the UI. A removed folder is moved to
the store's quarantine, never deleted, and a symlink is only unlinked.
