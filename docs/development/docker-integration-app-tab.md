---
spec: docker-integration.md
contract: docker-integration-contract.md
covers: S53, S54, S55, S56, S57, S59, S60, S72, S73, S75, S76, S77, S78, S95, S96, S98, S99, S100, S101
---

## Design spec — the per-project "Docker" tab (F9)

Visual and interaction spec for the desktop app. It adds no design language: every element below is an existing
component, token or pattern. Data shapes and IPC are the ones in `docker-integration-contract.md` (§ Desktop app IPC and the
`status` / `usage` / `logs` / `stop` / `clean` / `up` / `down` bodies); this document never restates them beyond what a layout needs.

### 1. Placement and naming

- **Where.** A fifth trigger in the `TabsList` of `ProjectSettings.tsx` ("Project settings sections"), after Credentials:
  Preferences · Plugins · Integrations · Credentials · **Docker** (S75). The `tab` union and the `onValueChange` cast use
  `'docker'` (renamed from `'environment'` with the label, so the value and the label say the same thing).
- **Mount rule.** Same as Integrations and Credentials: an `environmentVisited` flag, mounted on first visit, then kept
  (`forceMount`, `className="mt-3 data-[state=inactive]:hidden"`). Nothing on this tab is a draft, so keeping it mounted is
  for the last result and the log pane's settings, not for edits.
- **No dirty count.** The trigger carries no `TabCount`; the tab holds no unsaved input.
- **Running guard.** While a Stop, Clean orphans, Up or Down action is in flight the tab reports `onRunningChange(1)`, so leaving the
  screen asks first, exactly as Plugins/Integrations do. It reports 0 when the action settles.
- **Naming clash to avoid.** The app already has `EnvironmentReport` / `EnvironmentBanner` (the app's own preconditions).
  The tab label is "Docker" (user decision, 2026-11-30) and the code identifiers use `Docker`: component
  `ProjectDockerEnvironment` in `app/src/renderer/screens/ProjectDockerEnvironment.tsx`, helpers under
  `app/src/renderer/docker/`. Never name a type `Environment…` here.
- **Active prop.** Receives `active={active && tab === 'docker'}` like Integrations; it drives (re)loading and the
  auto-refresh (§ 8).

### 2. Layout (top to bottom, one column, `space-y-5`)

```
[Engine bar ]  Docker Desktop · context "desktop-linux" · Docker 27.3 · Compose 2.29     [Refresh] Updated 14:32:05
[Warnings   ]  (Alert, only when status.warnings is non-empty or the engine is remote)
[Compose    ]  Compose files  compose.yaml · docker-compose.override.yml   Project root      [Change]   (§ 4.8)
[Stacks     ]  Section "Stacks"                                   [Stop]   (disabled reason, when disabled)
               one Card per stack (checkout stacks first, then worktree stacks)
                 └ header: project name · badges · working dir                    [Up] [Down]
                 └ services table: Service | State | Health | Ports | Uptime | Logs
                 └ live log of the last Up or Down on this stack, until closed (§ 4.9)
               no stack of this checkout: empty state with [Up] (§ 7.5), its live log below it
[Orphans    ]  Section "Orphan stacks"  (only when status.orphans is non-empty)
               list of orphan stacks     [x] Also remove volumes (unchecked)        [Clean orphans]
[Logs       ]  Section "Logs" — inline panel (opened from a service's Logs button)
[Disk       ]  Section "Disk usage" — Card
```

Section headings are `<h3 className="text-sm font-semibold">`, matching the sub-headings in the Preferences panel, each
`<section aria-labelledby>`. Cards are the existing `Card` (`components/ui/card.tsx`). Nothing in this tab uses a page
modal: confirmations are native main-process dialogs (§ 6), and the logs viewer is an in-page panel, not a dialog.

### 3. Component reuse map

| Need | Reuse | Note |
|---|---|---|
| Tab trigger and panel | `Tabs`, `TabsTrigger`, `TabsContent` (`ProjectSettings.tsx`) | `forceMount` + `data-[state=inactive]:hidden` |
| Load and reload | `useOperation` (`useOperation.ts`) | `refreshing` keeps the table on screen during a reload; first load only blanks |
| Stop / Clean / Up / Down calls | `useAction` | `pending` disables every action button; result drives toasts |
| First-load and failure | `Loading what="devteam docker status"`, `Problem` + `Button variant="outline" size="sm"` "Try again" | Same pair as `ProjectPlugins`; a failed reload keeps the last good data (`lastGood` ref pattern) |
| Engine unavailable / remote / warnings | `Alert`, `AlertTitle`, `AlertDescription` with `lucide` icon | Warning look = `className="border-warning text-foreground"` (as `Board.tsx`); destructive only for real failures |
| Empty states | `Empty` + dashed box `flex flex-col items-center gap-2 rounded-xl border border-dashed py-10 text-center` with a 24px muted icon | Same markup as `ProjectPlugins` "no plugins" |
| Inline command hint | `code` class `rounded bg-muted px-1 py-0.5 font-mono text-xs text-foreground` | As `NoPlugins` |
| Stack and disk containers | `Card` | |
| Services table | `Table`, `TableHeader`, `TableRow`, `TableHead scope="col"`, `TableBody`, `TableCell` (`CatalogListing.tsx`) | Wrapped in `overflow-x-auto` |
| State / health / flags | `Badge variant="outline"` (+ `border-warning text-foreground` for warnings; `variant="destructive"` only for `dead`, `unhealthy`) | Each badge carries an icon and its word, never colour alone |
| Select (service, tail size) | `SELECT_CLASS` (`formStyles.ts`) on native `<select>` | |
| Errors-only toggle | `Switch` + `Label` | |
| "Also remove volumes" | `Checkbox` + `Label` (as `ProjectDialogs.tsx`) | Controlled; default unchecked |
| Disabled-with-reason | `Hint` (`components/ui/tooltip`) around a `<span className="inline-flex">` wrapping the disabled `Button`, plus `aria-label` carrying the reason, **plus** the reason as visible text (§ 5) | The `WriteButton` mechanics, without its `withheld` lookup |
| Result feedback | `toastResult`, `toastFailure`, `toastPartialFailure`, `toastInfo` (`toasts.tsx`) | Failures stay until closed; `id` per action so a retry replaces the earlier toast |
| Dates and sizes | `Intl.DateTimeFormat(undefined, …)` as `IntegrationCard.tsx`; one new pure helper `formatBytes` | |
| Icons | `lucide-react` only: `RefreshCw`, `Square` (Stop), `Play` (Up), `PowerOff` (Down), `Trash2`, `ExternalLink`, `TriangleAlert`, `ScrollText`, `HardDrive`, `Container`, `Loader2`, `CircleCheck`, `CircleAlert`, `Clock`, `Pause` | `aria-hidden="true"` when a label is beside them |
| Withheld gating | **Not** `WriteButton` / `isWithheld` | Stop, Clean, Up and Down are `STORE_NEUTRAL`: they never write the app's schema, so the app's `withheld` list does not apply. A plain `Button` with the disable rules of § 5 |

New files (suggested, frontend-developer decides final split, all small): `ProjectDockerEnvironment.tsx` (owner: loads,
refresh, actions), `docker/StackCard.tsx`, `docker/PortLink.tsx`, `docker/LogsPanel.tsx`, `docker/DiskUsageCard.tsx`,
`docker/OrphansSection.tsx`, `docker/format.ts` (`formatBytes`, `formatUptime`, state/health presentation maps).

### 4. Content

#### 4.1 Engine bar

One muted line (`text-sm text-muted-foreground`): `<product label> · context "<context>" · Docker <server_version> · Compose <compose_version>`.
Product labels: `docker-desktop` → "Docker Desktop", `orbstack` → "OrbStack", `colima` → "Colima", `rancher-desktop` → "Rancher Desktop",
`native` → "Docker Engine", `unknown` → "Docker". A `null` field is omitted with its separator. Compose absent (`compose_version`
null) adds `Compose v2 not found` with a warning icon (Stop would fail; the disable rule in § 5 treats this as unavailable
for Stop only). The bar is not rendered when `engine.available` is false (the alert of § 7 replaces it).

Right side: **Refresh** (`Button variant="outline" size="sm"`, `RefreshCw` icon; spins while `refreshing`) and
`Updated HH:MM:SS` in `text-xs text-muted-foreground tabular-nums`.

#### 4.2 Stack card (S53)

- **Header:** project name in `font-medium font-mono text-sm`; badges: `This checkout` (outline) or `Worktree` (outline) with the
  worktree path in a `title` and, for worktree stacks, as a second muted line (`working_dir`, truncated middle, full text in
  `title`); `Isolated` (outline) when `isolated`; `Orphan` (outline, warning border) when `orphan` (only seen in the Orphans section);
  `Shared name` (outline, warning border, `Hint`: "Another checkout uses this compose project name. devteam will not start, stop or clean it.") when `shared_name`.
- **Actions (S76):** at the right of the header, **Up** (`Button variant="outline" size="sm"`, `Play`,
  `aria-label="Start <project>"`) and **Down** (`Button variant="outline" size="sm"`, `PowerOff`,
  `aria-label="Bring <project> down"`), on every card, worktree stacks included. Each sends only the card's `project` to its
  channel; the files and services the dialog lists are the main process's. Down is not `destructive`: volumes and images are
  kept. Disable rules in § 5.
- **Order:** stacks with `worktree === null` first, then worktree stacks sorted by `worktree`. Orphans are not repeated here
  (the contract guarantees it).
- **Services table** columns, left to right:

| Column | Content | Rules |
|---|---|---|
| Service | `service` in `font-mono text-sm`; container name below in `text-xs text-muted-foreground` | Truncate with `title`; never wraps the table |
| State | Badge: icon + engine state word | `running` → `CircleCheck` with `text-success`; `restarting` → `Loader2` spinning, warning border; `paused` → `Pause`; `created` → `Clock`; `exited` → `Square`; `dead` → `CircleAlert`, `variant="destructive"` |
| Health | `healthy` (`CircleCheck`) / `unhealthy` (`CircleAlert`, destructive) / `starting` (`Clock`) / `—` when `null` | `—` has `aria-label="No health check"` |
| Ports | One `PortLink` per port, wrapped (`flex flex-wrap gap-x-3 gap-y-1`); `—` when none | See 4.3 |
| Uptime | `formatUptime(uptime_seconds)`: `45s`, `12m`, `3h 20m`, `2d 4h` (two units max); `—` when `null` | `tabular-nums`, `title` carries `started_at` in the user's locale |
| Logs | `Button variant="ghost" size="sm"` "Logs" with `ScrollText`; opens the Logs panel on that service | `aria-label="Show logs for <service>"`; disabled with the engine-unavailable reason like the others |

- Table `caption` (visually hidden): `Services of <project>`.
- Row order is the CLI's (sorted by `service`); the app does not re-sort.

#### 4.3 Port links (S54)

- Each port renders from one `port` object. The CLI already merged the IPv4 and IPv6 bindings of one published port into
  that object (S72), so a port appears once; the page never merges or splits entries itself. A TCP port with a `url`: a text button styled as a link
  (`inline-flex items-center gap-1 text-sm text-primary underline-offset-4 hover:underline focus-visible:ring-[3px] focus-visible:ring-ring/50 rounded-sm`):
  `localhost:<host_port>` followed by `→ <container_port>/<protocol>` in `text-muted-foreground`, then an `ExternalLink` icon (12px, `aria-hidden`).
  `Hint` content: `Opens <url> in your browser`.
- **It is a `<button type="button">`, not an `<a href>`.** The window hardening denies in-page navigation and window
  opens (`security.ts`), so a real anchor would do nothing. The click calls a main-process open (see Open Decision 1);
  the renderer never receives the right to open an arbitrary URL.
- The visible text is always `localhost:<host_port>` built from `host_port`, never the `host_ip`, never `url` verbatim from a
  non-loopback source. A port without a `url` (UDP, or any non-TCP) is plain text, `<host_port>/<protocol>`, with no link and
  no icon; its `title`: `Not a web port: no link`.
- **All-interfaces flag (S54, S2):** when `all_interfaces` is true the port keeps its loopback link and gains a trailing
  `Badge variant="outline"` `className="border-warning text-foreground"` with `TriangleAlert` and the word **All interfaces**;
  `Hint`: `This port is published on every network interface, so other machines on your network can reach it.`
  The same fact reaches the Warnings alert from `status.warnings` (the CLI's sanitized line), so it is stated twice: per port
  (where the eye is) and once in aggregate. The page never builds the warning text itself.
- A port with `host_ip` set to a specific non-loopback address (not `all_interfaces`) renders the link as above (the CLI
  gives `url` only when loopback-safe); if `url` is `null` it falls under the "no link" rule.

#### 4.4 Orphan stacks (S57)

Rendered only when `status.orphans` is a non-empty array. A `Card` with the section heading "Orphan stacks" and one line of
muted copy: `These stacks belong to worktrees that no longer exist. Cleaning removes their containers and networks; their volumes are kept unless you choose otherwise below.`

- One row per orphan: project name (mono), worktree path (muted, truncated middle, `title`), `<n> services` and a
  `Shared name` badge when `shared_name` (skipped by the CLI; the row says `Will be skipped`).
- Below the rows, a form row: `Checkbox` + `Label` **Also remove volumes**, unchecked by default, with muted help text under it:
  `Removes the data volumes of these stacks. You will be asked to confirm this separately.` Beside it,
  **Clean orphans** (`Button variant="destructive" size="sm"`, `Trash2`).
- The checkbox only sets `wantVolumes` on the request. It confirms nothing: the native dialogs do (§ 6). It resets to
  unchecked after any Clean orphans run completes (done, cancelled or failed) so a later click starts from the safe default.
- Clean orphans acts on exactly the stacks the native dialog lists; the page does not pass names (contract: main runs the
  preview and the confirmed list is main's).
- When every orphan has `shared_name`, Clean orphans is disabled with `Every orphan shares its project name with another checkout, so devteam will not clean it.`

#### 4.5 Logs panel (S55)

Opened by a service's Logs button; a `Card` under the Stacks section, headed "Logs" with a close button (`Button variant="ghost" size="sm"` "Close logs").
One panel for the tab; choosing another service's Logs button retargets it. Opening it scrolls it into view and moves focus
to the panel heading (`tabIndex={-1}`), the pattern `settings-heading` uses.

- **Controls row** (`flex flex-wrap items-end gap-3`):
  - **Service** `<select>` (`SELECT_CLASS`, `w-auto`) listing the services of the stacks that belong to this checkout
    (`worktree === null`) only, because `docker logs` resolves against this checkout's attributed stack. Label "Service".
  - **Lines** `<select>`: `50`, `200` (default), `500`, `1000`, `2000`. Label "Last lines". The renderer never offers
    more than 2000 (the main process clamps to 1–2000 anyway).
  - **Errors only** `Switch` + `Label`. Help `Keeps lines that mention error, fatal, panic, exception, traceback or critical.`
  - **Refresh logs** `Button variant="outline" size="sm"`. Logs load on open and when service, lines or the toggle change;
    otherwise only on this button. They never auto-refresh.
- **Pane:** `<pre>` with `className="max-h-[min(24rem,50vh)] overflow-auto whitespace-pre-wrap break-words rounded-md border bg-muted/40 p-3 font-mono text-xs"`,
  `tabIndex={0}`, `role="region"`, `aria-label="Logs of <service>"`. **Content is `lines.join('\n')` as a text child. Never `dangerouslySetInnerHTML`, never an ANSI parser, never markdown.**
  The CLI has already stripped control characters; the renderer does not try to restore colour. Selectable text, no line numbers,
  no live follow, no clipboard button (the app's CSP blocks outbound features; selection plus Cmd/Ctrl-C is enough).
- **Meta line** under the pane (`text-xs text-muted-foreground`): `Showing <lines.length> lines` + `· cut to the last 2000` when `tail_capped`
  + `· <redactions> values hidden` when `redactions > 0` + `· some long lines were shortened` when `truncated`. Wording always
  plain; the numbers come from the body.
- **Untrusted text:** a one-line muted note in the panel header, always shown: `Log text comes from your containers and is shown as plain text.`
- States: loading (`Loading what="devteam docker logs"` inside the pane area, pane height reserved to avoid layout jump);
  empty (`No log lines.`; with Errors only on: `No error lines in the last <n> lines.`); failure → inline `Problem` plus "Try again"
  (exit 3 `no_stack`: replace the CLI message by `This service no longer has a running stack. Refresh the tab.`; exit 2 with `details.valid_services`: refresh status, the service list changed).
  A failed reload keeps the previous lines on screen under the `Problem`.

#### 4.6 Disk usage (S55, S73)

A `Card` "Disk usage" (`HardDrive` icon in the heading) from `docker usage --path` in its default fast mode; the app never
passes `--full`. Layout: a two-column definition grid (`dl`, `grid grid-cols-[auto_1fr] gap-x-6 gap-y-1 text-sm`, values
`tabular-nums`):

| Group | Rows |
|---|---|
| **This project** (the `projects[0]` entry) | Containers · Images built by Compose · Volumes (`<volumes_count> volumes`, then the size or `size not measured`) · Reclaimable |
| **Not attributed to any project** (`unattributed`) | Containers · Images · Volumes · Build cache |
| **Total on this Docker engine** (`totals`) | Containers · Images · Volumes · Build cache · Reclaimable |

A `null` byte value renders `Not measured` in `text-muted-foreground`, never `0 B` and never `—` (a dash would read as
"nothing"). Under the grid one muted note, shown when `mode` is `fast`: `Volume sizes, build cache and reclaimable space
are not measured here because reading them can take minutes. Ask your agent to run devteam docker usage --full for them.`
Under the unattributed group a muted note: `devteam only reports these. It never removes anything that is not tied to a project in this checkout.`
`formatBytes`: base 1024, units `B KB MB GB TB` labelled as such, one decimal above 1 KB (`1.4 GB`), `0 B` for zero.
Usage is read-only, loaded once per tab activation and on explicit Refresh, with its own `Refresh` icon button inside the
card (`aria-label="Refresh disk usage"`). While it loads the card shows `Loading what="devteam docker usage"` and the rest
of the tab stays usable. A usage failure (including `timeout`) shows `Problem` inside the card only; it never hides the
Stacks section.

#### 4.7 Worktree groups

Stacks with a `worktree` are grouped under the heading `Isolated worktree · <path relative to the project root>`, with a
git-branch icon. The groups use the existing `worktree` and `isolated` fields, so the CLI changes nothing for them. A
Docker icon in the Git tab's Worktrees sub-tab opens this tab focused on that group (`focusWorktree`), which scrolls to and
highlights it. Stacks whose folder is a mapped subfolder are attributed to their checkout (ADR-0085).

#### 4.8 Compose files strip (S96, S98, S99)

Shown whenever the last `docker project` read has `files_source` `root` or `mapped`, above the Stacks section and with or
without a stack. With `invalid` or `none` the tab keeps its existing cards instead (§ 7.4, and the invalid-mapping message of S90).

- **Row** (`flex flex-wrap items-center gap-x-3 gap-y-1 text-sm`): label `Compose files` (`font-medium`); then each entry of
  `files_in_use` in `font-mono text-xs`, separated by `·`, truncated with the full path in `title`; then a source label
  (`text-xs text-muted-foreground`): `root` → `Project root`, `mapped` → `Mapped in project.json`; then **Change**
  (`Button variant="outline" size="sm"`, `aria-label="Change the compose files"`) at the right.
- **Change** opens `MapComposeDialog` (§ 7.4). It is disabled while a stack of this checkout itself (`worktree === null`)
  has a running service, with the visible reason `Take this checkout's stack down before changing its compose files`
  beside it and in its `aria-label`. Worktree stacks do not disable it. The CLI refuses the same case (`stack_running`),
  so the disabled state is a convenience, not the guard.
- The strip reflects the cached project read (§ 8); it does not change on a status poll.

#### 4.9 Live log of Up and Down (S95)

A `StackRunLog` panel opens below the stack card the action ran on (below the no-stack Up of § 7.5 for a first start)
when the user confirms Up or Down in the native dialog. Cancelling the dialog opens nothing.

- **Header:** `Starting <project>…` for Up, `Taking down <project>…` for Down, with `Loader2` while it runs. When the run
  ends the header keeps the project name and the result summary replaces the spinner (the success or failure text of the
  § 6 toast for that outcome), and a **Close** button (`Button variant="ghost" size="sm"`, `aria-label="Close the log of <project>"`) appears.
- **Pane:** `role="log"`, `aria-live="polite"`, `font-mono text-xs`, same box classes as the Logs pane (§ 4.5), lines as a
  text child only (no HTML, no ANSI parser). Lines arrive from `onDockerOutput` events whose `operationId` matches the run;
  others are ignored. It follows the newest line unless the user has scrolled up, and follows again once they scroll back
  to the bottom.
- **Bounds:** the panel keeps the last 500 lines. When lines were trimmed here or the `result` reports `output_dropped > 0`,
  a muted line above the pane says `<n> earlier lines not shown`.
- **Lifetime:** the panel stays after the run ends, until Close or until another Up or Down on the same card replaces it.
  It does not survive leaving the project screen or an app restart. One panel per card; a status reload does not clear it.
- A refusal before Compose starts produces no lines: the panel shows the refusal text from § 6 as its summary.

### 5. Disabling and the "why" (S59)

Buttons in play: **Stop**, **Clean orphans**, per-stack **Up** and **Down**, the no-stack **Up**, per-service **Logs**, **Refresh**.

| Condition | Stop | Clean orphans | Up | Down | Logs | Visible reason (always text, not only a tooltip) |
|---|---|---|---|---|---|---|
| `engine.available` false | disabled | disabled | disabled | disabled | disabled | The engine alert (§ 7) already states why; each disabled button also has the reason in its `aria-label` and `Hint` |
| `engine.remote` true | disabled | disabled | disabled | disabled | enabled (read only) | Warning alert (§ 7.3) states it; the muted line beside the actions: `Disabled: this project uses a remote Docker context.` |
| `compose_version` null | disabled | enabled | disabled | disabled | enabled | `Disabled: Docker Compose v2 was not found.` |
| No stack of this checkout (`worktree === null`) | disabled | n/a | the no-stack Up (§ 7.5) | n/a | n/a | `Nothing to stop: no stack of this checkout exists.` |
| Any checkout stack has `shared_name` | disabled | n/a | n/a | n/a | n/a | `Disabled: another checkout uses this compose project name, so devteam refuses to stop it.` |
| This card's stack has `shared_name` | n/a | n/a | disabled | disabled | enabled | On the card: `Disabled: another checkout uses this compose project name.` |
| This card's `config_files` is empty | n/a | n/a | disabled | disabled | enabled | On the card: `Disabled: no compose file was found in this stack's folder.` |
| Every service of this card is `running` | n/a | n/a | disabled | enabled | enabled | On the card: `All services are running.` (Up would only recreate changed containers; that stays in the agent session) |
| Action pending (Stop, Clean, Up or Down) | disabled | disabled | disabled | disabled | disabled | The pending button shows `Loader2` and `Stopping…` / `Cleaning…` / `Starting…` / `Bringing down…`; the other labels are unchanged |
| Auto-refresh or Refresh in flight | enabled | enabled | enabled | enabled | enabled | An action started during a refresh queues behind it (the hook ignores a stale response, see § 8) |

- Every disabled state shows its reason as a **visible** `text-xs text-muted-foreground` line next to the group (not only a
  tooltip), and the same text in the button's `aria-label` (`Stop — disabled: <reason>`), because a disabled control is not
  focusable.
- **Stop** acts on the stacks of *this checkout*, not on worktree stacks. The Stack section's subtitle under the Stop button
  says so once: `Stop stops this checkout's stacks and keeps their volumes. Worktree stacks are not touched.` (S34–S44 boundary.)
- **Up and Down act on one stack** (S76), the card's, worktree stacks included; Stop stays the section-level action for
  every stack of this checkout. The Up the app offers runs plain `docker compose up -d`; the dialog says so, because a
  project whose docs start it through a wrapper still starts that way only through `/devteam:up`.

### 6. Actions and native confirmations (S56, S57, S76, S77, S79–S84)

Every action button calls its IPC channel with `useAction`. The confirmation is a **native dialog opened by the main process**
(contract § Desktop app IPC); the page renders nothing for it and holds no confirm state. Spec of what the user sees,
for the dialog author (main process, `confirmConsent` pattern):

| Dialog | Title | Message | Buttons |
|---|---|---|---|
| Stop | `Stop <n> stack(s)?` | `<project names, one per line, max 5 then "and <k> more">` / `Containers and networks are stopped and removed. Volumes are kept.` | `Stop` · `Cancel` (Cancel is default and Escape) |
| Clean orphans | `Remove <n> orphan stack(s)?` | the stacks and, per stack, containers and networks counted; `Volumes are kept.` (or, when `wantVolumes`, nothing about volumes here) | `Remove` · `Cancel` (Cancel default) |
| Clean orphans, volumes (only when `wantVolumes`) | `Also remove <v> volume(s)?` | the volume names, `This deletes their data and cannot be undone.` | `Remove volumes` · `Cancel` (Cancel default) |
| Up (S76, S77, S84) | `Start <project>?` | `Folder: <working_dir>`; `Compose files:` one per line, relative to that folder; when `included_files` is not empty, `Included files:` one per line, relative to the folder when inside it, else absolute; `Services:` one per line, max 10 then `and <k> more`; when `risks` is not empty, `Check before starting:` one line per risk, `<service>: <phrase>` from § 6.1; last line `Runs docker compose up -d. Missing images are pulled or built; volumes are kept.` Dialog type `warning` when there are risks | `Start` · `Cancel` (Cancel default) |
| Down (S76) | `Bring <project> down?` | `Folder: <working_dir>`; `Compose files:` and `Services:` as Up; `Containers and networks are removed. Volumes and images are kept.` | `Down` · `Cancel` (Cancel default) |

Cancel on the second dialog still runs the clean without volumes only if the user confirmed the first; this is main's
behaviour, and the renderer treats the final result the same way (the response says `volumes` applied or not, § below).
Cancelling the first dialog ends the action with no side effect and **no toast** (cancelling is not an error).

Outcome handling in the page (after the IPC resolves):

| Result | Feedback | Then |
|---|---|---|
| Cancelled in a dialog | none | Re-enable buttons; focus returns to the button that was clicked |
| Stop ok, `nothing_running` | `toastInfo("Nothing was running.")` | Reload status |
| Stop ok | `toastResult(…, "Stopped <n> stack(s). Volumes were kept.")` | Reload status and usage |
| Stop exit 1 (`failed` non-empty) | `toastPartialFailure("<k> stack(s) could not be stopped", <name: reason lines>)` | Reload status and usage |
| Clean ok | `toastResult(…, "Removed <n> orphan stack(s).")` plus, when volumes ran, `" Volumes removed: <v>."`; skipped entries add `" <s> skipped."` | Reload status and usage; reset the checkbox |
| Clean exit 1 | `toastPartialFailure("<k> orphan stack(s) could not be removed", <name: reason lines>)` | Reload; reset checkbox |
| Up ok | `toastResult(…, "Started <project>: <n> service(s) running.")` | Reload status and usage |
| Up exit 1 (`failed` non-empty, `timeout` included) | `toastPartialFailure("<project> did not start", <name: reason lines>)` | Reload status and usage |
| Down ok | `toastResult(…, "Brought <project> down. Volumes were kept.")` | Reload status and usage |
| Down exit 1 | `toastPartialFailure("<project> could not be brought down", <name: reason lines>)` | Reload status and usage |
| Down refused, `files_changed` (S100) | `toastFailure` titled `<project> was not brought down`, body `The compose files changed since this stack started. Restore project.json to the files it started with, or take it down from its own folder in your agent session.` | Reload status |
| Stop with a `files_changed` skip | The skipped stack is a `<name: message>` line of the partial-failure toast, as other skips are | Reload status and usage |
| Up refused, `shared_project_name` (`details.cause`) | `toastFailure` titled `<project> was not started`, body by cause: `containers` → `Another checkout has containers under this compose project name.`; `checkout` → `Another checkout or worktree uses the same compose project name.` | Reload status |
| Up refused, `worktree_not_started` | `toastFailure` titled `<project> was not started`, body `This worktree's stack has not been created yet. Start it from your agent session (worktree Docker isolation).` | Reload status |
| Up refused, `remote_include` | `toastFailure` titled `<project> was not started`, body `A compose file includes or extends a remote file (<references>). devteam does not fetch remote compose files.` | none |
| Up refused, `config_changed` | `toastFailure` titled `<project> was not started`, body `The compose configuration changed after you confirmed. Click Up again to review it.` | Reload status |
| Up refused, `config_unreadable` | `toastFailure` titled `<project> was not started`, body `The compose files could not be read. Run docker compose config in that folder to see why.` | none |
| Refusal (`not_bound`, `remote_context`, `daemon_down`, …) or any CLI failure | `toastFailure(result, "docker-<action>")` (kept until closed) | Reload status so the alert reflects the new state |

`toast` ids: `docker-stop`, `docker-clean`, `docker-up`, `docker-down` so a retry replaces the earlier toast. Success toasts use the default 4 s; anything
with `failed`/`skipped` content uses the failure path (kept until closed), per `toastPartialFailure`'s rule.

#### 6.1 Up risk lines

One line per `risks[]` entry, `<service>: <phrase>`, in the order the CLI sorted them. `<detail>` is the entry's `detail`. An entry with `service: null` is about the whole project and is shown without the `<service>:` prefix.

| `flag` | Phrase |
|---|---|
| `privileged` | `runs privileged` |
| `docker_socket_mount` | `mounts the Docker socket` |
| `host_root_mount` | `mounts the host's root folder` |
| `socket_mount` | `mounts the socket <detail>` |
| `npipe_mount` | `mounts the named pipe <detail>` |
| `sensitive_mount` | `mounts the host folder <detail>` |
| `bind_outside_checkout` | `mounts <detail> from outside the project folder` |
| `volume_driver_bind` | `volume <detail> binds a folder or device of this computer` |
| `devices` | `gets the host devices <detail>` |
| `cap_add` | `adds capabilities <detail>` |
| `security_opt_unconfined` | `turns off a security confinement (<detail>)` |
| `network_mode_host` | `uses the host network` |
| `pid_host` | `shares the host's process list` |
| `ipc_host` | `shares the host's IPC namespace` |
| `uts_host` | `shares the host's hostname namespace` |
| `userns_host` | `shares the host's user namespace` |
| `cgroup_host` | `shares the host's cgroup namespace` |
| `shared_namespace` | `shares a namespace with <detail>` |
| `build` | `builds an image from <detail> (its Dockerfile steps run)` |
| `build_ssh` | `builds with access to this computer's SSH agent or keys` |
| `build_network_host` | `builds on the host network` |
| `build_entitlements` | `builds with the entitlements <detail>` |
| `privileged_hook` | `runs a lifecycle hook privileged` |
| `reuses_volumes` | `Reuses existing volumes or networks under this project name (<detail>); they may hold another checkout's data` |
| `root_file_ignored` | `Uses the compose files mapped in project.json; the compose file at the project root is not used (<detail>)` |
| `all_interfaces_port` | `publishes port <detail> on every network interface` |
| any other value | `<flag>` and, when present, ` <detail>` (a newer CLI's flag is still shown, never dropped) |

The confirm runs `up --apply` with the preview's `config_digest` as `--expect` (contract § Desktop app IPC), so a compose
file edited while the dialog was open is refused (`config_changed`) instead of started.

### 7. States

#### 7.1 Loading and failure

- First load: `Loading what="devteam docker status"` (existing text: `Running devteam docker status…`, `aria-live="polite"`).
- A reload (`refreshing`) never blanks: the tables stay, the Refresh icon spins and its button is `aria-busy`.
- CLI failure with no earlier data: `Problem` + `Try again`. With earlier data: `Problem` above the stale content (the
  `reloadProblem` pattern in `ProjectPlugins.tsx`) and the data stays; auto-refresh stops until the next manual Refresh (§ 8).

#### 7.2 Engine unavailable (S59)

When `engine.available` is false the tab shows one `Alert` (default variant, `TriangleAlert`, warning border) and no engine
bar, no Stacks table, no Disk card; the buttons Stop and Clean orphans still render, disabled, under the alert with the reason
text of § 5 (the person sees what exists and why it is off). No `usage` call is made.

| `engine.reason` | Title | Body |
|---|---|---|
| `not_installed` | `Docker is not installed` | `devteam could not find the docker command. Install Docker Desktop, OrbStack or Colima, then press Refresh.` |
| `daemon_down` | `Docker is not running` | `Docker is installed but its engine did not answer. Start Docker, then press Refresh.` |
| `permission_denied` | `Docker refused access` | `This user is not allowed to talk to the Docker engine. Add your user to the docker group (Linux) or check Docker Desktop's access settings, then press Refresh.` |
| `timeout` | `Docker did not answer in time` | `The engine took too long to respond. Check that it is healthy, then press Refresh.` |

**Docker starting.** When the CLI reports exit 3 with `could not list containers`, the tab shows `DockerStarting` instead of
this alert: the copy `Docker isn't responding yet, it may still be starting`, a retry every 5 s (up to 6 tries) and a **Retry**
button. After the last try the card stays, with the same button.

The CLI's own `hint`/message, when the status body carries one, is shown under the body in `text-muted-foreground` (it is
sanitized by contract and written to be actionable). A `doctor` link is out of scope here: the body ends with
`For a full check, ask your agent to run devteam docker doctor.` in `text-xs text-muted-foreground`.

#### 7.3 Remote context (S59)

Status still renders (read-only). Above it, a warning `Alert`: title `Remote Docker context`, body `This project uses the Docker context "<context>" (<endpoint>), which is not on this computer. devteam only reads from it. Stop, Clean orphans, Up and Down are disabled.`
`endpoint` comes from the sanitized `engine.endpoint`. Orphans are empty on a remote engine by contract, so the Orphans
section does not render.

#### 7.4 No Docker in the project (S59)

Requires `has_compose` (Open Decision 2). When `has_compose` is false, there are no stacks and nothing is mapped, the tab shows a
neutral info card (`Container` icon) titled `This project doesn't use Docker`, with a secondary **Map compose files** link. The
engine-unavailable alert of § 7.2 is suppressed in this state, so an absent engine does not read as a problem here. Disk usage
still renders when the engine is available (images and volumes exist regardless).

**Map compose files.** The dialog (`MapComposeDialog`) lists the `candidates` from `devteam docker project` as checkboxes,
the root compose files first, and offers a browse picker restricted to the project root. It opens with the files in use
checked: `mapped_files` when `files_source` is `mapped`, `root_file` when it is `root`. When a mapping exists and
`root_file` is set, it also offers `Use the project root file`, which clears the mapping (`--clear`). Candidates are
suggestions only: nothing is used until the user maps it. Saving runs `devteam docker map --apply`, which writes the
mapping to `project.json`; the user commits that file. A valid mapping is used even when the root holds a compose file
(S97). A `stack_running` refusal is shown in the dialog as `This checkout's stack is running. Take it down with Down, then
change its compose files.`, and nothing is saved. The validation, resolution order and candidate folders are in [ADR-0085](adrs/0085-compose-files-outside-the-project-root-are-mapped-in-project-json-and-stacks-are-attributed-to-the-deepest-containing-checkout.md).

#### 7.5 No stacks

Compose file present (or `has_compose` unknown, see Open Decision 2), engine available, `stacks` empty. Empty state:
title `No stack exists for this project`, body `Start it here with Up, or in your agent session with <code>/devteam:up</code> when the project starts through a script.`
and an **Up** button (`Button size="sm"`, `Play`, `aria-label="Start this project's stack"`) in place of the former
"run /devteam:up" text (S77). It calls `docker:up` with `null` as the stack name; the dialog is the Up row of § 6. Disabled
for an unavailable or remote engine and a missing Compose v2, with the reasons of § 5.
Disk usage and (if any) Orphans still render below it.

#### 7.6 Orphans only

Stacks empty but orphans exist: the no-stacks empty state sits above the Orphans card.

### 8. Refresh behaviour

| Trigger | What reloads |
|---|---|
| Tab first visited, and every time it becomes the active tab again | `status` and `usage` (both) |
| **Refresh** button | `status` and `usage` |
| After Stop, Clean orphans, Up or Down settles (any outcome except cancel) | `status` and `usage` |
| **Auto-refresh**, **every 10 s**, **status only** | Only while `active` (this tab is shown **and** the project screen is shown) **and** `document.visibilityState === 'visible'` **and** no action is pending **and** the previous reload is not in flight **and** the last reload did not fail |
| `docker project` read (compose files strip, mapping dialog) | When the tab opens, after a mapping is saved and after each Up or Down ends; reused between status polls, never read on a poll |
| Logs | On open, on changing service/lines/errors-only, and on **Refresh logs** only |
| Usage | Never automatic after the activation load (it reads container and image sizes, which grow with the engine) |

- The interval timer is created in an effect keyed on the above conditions and cleared on cleanup, so a hidden tab, a
  blurred window or a pending action stops it with no extra code. A failed auto-refresh stops the timer and shows the
  `Problem`; the next manual Refresh restarts it. 10 s is deliberately modest: `docker ps` + `inspect` is cheap, and a
  faster rate would make `uptime` look live without being useful.
- Auto-refresh is silent: no spinner on the page, no toast, no live-region announcement. Only `Updated HH:MM:SS` changes.
  A manual Refresh announces through the spinning icon plus a visually hidden `role="status"` that says `Status updated` on completion.
- If a reload brings back a service list that no longer contains the Logs panel's service, the panel keeps its last lines,
  shows `This service is no longer in the stack.` and disables Refresh logs until another service is chosen.

### 9. Accessibility

- One `<h2>`-level context exists (the screen's `settings-heading`); the tab's section titles are `<h3>`.
- The services table uses real table semantics (`<caption class="sr-only">`, `scope="col"`). State and health are conveyed by
  icon shape **and** word; colour is secondary. Warning is never expressed as warning-coloured text alone: icon + `text-foreground` text + `border-warning`.
- Every icon-only control has an `aria-label`; decorative icons are `aria-hidden`. Port buttons' accessible name:
  `Open localhost:8080 in your browser — service web, container port 80`.
- Disabled controls: reason in `aria-label` and as visible text (§ 5); the `Hint` is a bonus, not the only carrier.
- Focus order follows the layout (engine bar, warnings, Stop, stack tables, Orphans, Logs, Disk). After a native dialog closes
  focus returns to the button that opened it; after the Logs panel closes, to the Logs button that opened it.
- The logs `<pre>` is a keyboard-scrollable region (`tabIndex={0}`, labelled). It is plain text: nothing in it is interactive, so a hostile log line cannot create a control.
- Live regions: `Loading` (polite) on first load; toasts (Sonner) for action results; one `role="status"` for the manual-refresh completion. Auto-refresh announces nothing.
- Contrast and focus use the existing tokens (`ring-ring/50`, `border-input`); no colour is introduced. Verify state badges at
  4.5:1 in both light and dark (`success` icon on `card` is an icon, 3:1 applies; its word is `foreground`).
- Reduced motion: the `animate-spin` on `Loader2`/`RefreshCw` inherits the app's existing handling; the spec adds no other animation.
- Touch/pointer: this is a desktop-only app; minimum control height is the existing `size="sm"` button (32px) and the 44px rule applies to the mobile docs, not here.

### 10. Responsive behaviour

The app's minimum window is **1024 × 680** (`windowSize.ts`); there is no mobile or tablet layout. Design target: the tab
content column at 1024 px window width minus the app's own chrome and padding (assume about 880 px wide, test at 760 px for margin).

- Engine bar and every control row use `flex flex-wrap gap-x-3 gap-y-2`; at narrow widths the Refresh group wraps under the engine text.
- The services table sits in `overflow-x-auto` with `min-w-[44rem]` on the `Table`; at 880 px it fits without scrolling, below
  about 720 px it scrolls horizontally inside its Card (the page never scrolls sideways). Service and container names truncate
  with `title`; the Ports column wraps its links.
- At 680 px window height: the logs pane uses `max-h-[min(24rem,50vh)]`, so it never exceeds half the viewport and the controls
  stay on screen; the panel scrolls into view on open.
- Stack Cards, Orphans, Logs and Disk stack in one column at every width; Disk's definition grid is a single `dl` that wraps naturally.
- At 200 % text zoom everything wraps; nothing is clipped (no fixed heights except the logs pane's `max-h`).

### 11. Copy strings (all English; one place for the frontend to lift)

| Key | String |
|---|---|
| tab | `Docker` |
| refresh | `Refresh` / `Refresh disk usage` / `Refresh logs` |
| updated | `Updated {time}` |
| stop | `Stop` · pending `Stopping…` |
| stopSubtitle | `Stop stops this checkout's stacks and keeps their volumes. Worktree stacks are not touched.` |
| clean | `Clean orphans` · pending `Cleaning…` |
| volumesCheckbox | `Also remove volumes` |
| volumesHelp | `Removes the data volumes of these stacks. You will be asked to confirm this separately.` |
| orphansIntro | `These stacks belong to worktrees that no longer exist. Cleaning removes their containers and networks; their volumes are kept unless you choose otherwise below.` |
| up | `Up` · pending `Starting…` · aria `Start {project}` / `Start this project's stack` |
| down | `Down` · pending `Bringing down…` · aria `Bring {project} down` |
| upAllRunning | `All services are running.` |
| composeFiles | `Compose files` · source `Project root` / `Mapped in project.json` · button `Change` |
| composeChangeDisabled | `Take this checkout's stack down before changing its compose files` |
| mapUseRoot | `Use the project root file` |
| mapStackRunning | `This checkout's stack is running. Take it down with Down, then change its compose files.` |
| runLogHeader | `Starting {project}…` / `Taking down {project}…` · close `Close` |
| runLogTrimmed | `{n} earlier lines not shown` |
| downFilesChanged | `The compose files changed since this stack started. Restore project.json to the files it started with, or take it down from its own folder in your agent session.` |
| riskRootFileIgnored | `Uses the compose files mapped in project.json; the compose file at the project root is not used (<detail>)` |
| disabledNoComposeFile | `Disabled: no compose file was found in this stack's folder.` |
| disabledCardShared | `Disabled: another checkout uses this compose project name.` |
| noStack | `No stack exists for this project` / `Start it here with Up, or in your agent session with /devteam:up when the project starts through a script.` |
| notMeasured | `Not measured` / `Volume sizes, build cache and reclaimable space are not measured here because reading them can take minutes. Ask your agent to run devteam docker usage --full for them.` |
| disabledRemote | `Disabled: this project uses a remote Docker context.` |
| disabledNoCompose | `Disabled: Docker Compose v2 was not found.` |
| disabledNothing | `Nothing to stop: no stack of this checkout exists.` |
| disabledShared | `Disabled: another checkout uses this compose project name, so devteam refuses to stop it.` |
| disabledCleanShared | `Every orphan shares its project name with another checkout, so devteam will not clean it.` |
| allInterfaces | `All interfaces` / `This port is published on every network interface, so other machines on your network can reach it.` |
| portHint | `Opens {url} in your browser` |
| portNoLink | `Not a web port: no link` |
| sharedName | `Shared name` / `Another checkout uses this compose project name. devteam will not start, stop or clean it.` |
| logsUntrusted | `Log text comes from your containers and is shown as plain text.` |
| logsEmpty | `No log lines.` / `No error lines in the last {n} lines.` |
| logsMeta | `Showing {n} lines` · `cut to the last 2000` · `{k} values hidden` · `some long lines were shortened` |
| logsGone | `This service is no longer in the stack.` / `This service no longer has a running stack. Refresh the tab.` |
| usageNote | `devteam only reports these. It never removes anything that is not tied to a project in this checkout.` |
| engine alerts | Table in § 7.2, remote in § 7.3, no compose in § 7.4, no stacks in § 7.5 |
| dialogs | Up and Down rows of § 6 (main process) |
| toasts | Table in § 6 |

### 12. Testing hooks for the implementer

Render tests (the existing `app/test/renderer` pattern with `window.devteam` stubbed) should cover at least: each § 7 state;
Stop and Clean disabled for unavailable, remote, no-Compose, no-stack and shared-name, with the reason visible; Up and Down
on every card with the § 5 rules, Up disabled when every service runs, and the no-stack Up (S76–S78); the tab trigger reads
"Docker" (S75); a `null` usage value renders `Not measured` (S73); a port with `all_interfaces` shows the flag and a non-TCP port shows no button;
the logs `<pre>` holds a string containing `<script>` and `\u001b[31m` as literal text (S55); the checkbox is unchecked on
mount and after each Clean run and is sent as `wantVolumes`; auto-refresh does not fire while the tab is inactive, hidden or an
action is pending.
Live output and compose files (S95, S96, S98, S99): `output` events append to the panel of the matching `operationId` only and
render `<script>` and escape sequences as literal text; the panel keeps 500 lines and shows the trimmed count; it stays
after the result until Close; the strip shows `files_in_use` and the source label for `root` and `mapped` and is absent for
`invalid` and `none`; Change is disabled while an own stack runs and enabled when only a worktree stack runs; the dialog
pre-checks the files in use and offers `Use the project root file` only with a mapping and a `root_file`.

### Open Decisions

Decisions 1–4 were resolved in the contract on 2026-11-30 (`docker:openPort`, `{status, project}` from `docker:status`,
`{outcome}` results, checkout-only logs); they are kept for the record.

1. **Opening a port link needs an IPC channel the contract does not list.** The renderer cannot open URLs (window opens are denied; `shell.openExternal` is reachable only through allow-listed main-process handlers). Recommended: add `docker:openPort` (renderer sends project id, service, host port) whose main handler looks the port up in the last `status` body for that project, requires `url` to be exactly `http://localhost:<host_port>` for a TCP port, then `shell.openExternal`. Without it the "links" of S54 cannot work. Needs the software-architect to add it to the contract and the `compat`/IPC tests. Searched: `docker-integration-contract.md` § Desktop app IPC, `app/src/main/security.ts`, `taskBoardIpc.ts`.
2. **The "no compose file" state needs `has_compose`, which `docker status` does not return.** Recommended: `docker:status` also runs `docker project --path <root> --json` (only when `stacks` is empty) and returns both bodies. If the architect declines, this spec falls back to the single "No stacks are running" empty state and drops § 7.4. Searched: contract `status` and `project` bodies.
3. **How the renderer tells "cancelled in a native dialog" from "done".** Recommended: the `docker:stop` / `docker:cleanOrphans` results are `{ outcome: 'cancelled' }` or `{ outcome: 'done', body }` inside the usual `OperationResult`, so a cancel never becomes a failure toast. § 6 assumes this.
4. **Whether the Logs list should include worktree stacks.** The contract's `docker logs <service> --path <dir>` resolves against the checkout's own attributed stack only, so this spec lists checkout services only. If worktree stacks should be inspectable, `logs` needs a project/worktree argument; out of scope here unless the architect adds it.

### Screens to check

- `ProjectSettings` → Docker tab: stack present (Up and Down on each card, the native Up and Down dialogs), stack empty, no compose file, Docker not installed, daemon down, permission denied, remote context, an all-interfaces port, an orphan stack, the Logs panel with errors-only, Disk usage, the compose files strip (root and mapped, Change disabled
  while the stack runs), the live log during and after Up and Down; at 1024 × 680, light and dark.
