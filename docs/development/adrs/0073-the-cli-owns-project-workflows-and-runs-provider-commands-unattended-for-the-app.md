# ADR-0073: The CLI owns project workflows and runs provider commands unattended for the app

**Date:** 2026-11-28  
**Status:** Accepted  
**Amended by:** [ADR-0086](0086-workflows-pause-for-an-approval-step-and-take-intake-options-static-site-layouts-are-high-fidelity-portable-prototypes.md), [ADR-0092](0092-standalone-tools-are-workflow-definitions-of-kind-tool-run-on-a-bound-project.md), [ADR-0094](0094-the-cli-keeps-a-machine-local-run-history-and-the-app-queues-tool-runs-for-a-busy-project.md) (kept run records `workflow-runs/<run_id>.json`, the machine-wide run history, `--run` on `status` and `artifact`, `label`/`origin`/`stop_cause` on the record), [ADR-0120](0120-tools-ask-their-questions-before-the-run-a-read-only-pre-run-check.md) (`workflow clarify` in § 1, validated pre-run questions in the § 2 stream, a read-only launch entry in § 6), [ADR-0122](0122-static-site-projects-use-a-site-docs-layout-and-the-workflow-commits-every.md) (`setup.docs_layout` in § 4, the `inside` placeholder, a commit for every step that writes documents), [ADR-0137](0137-codex-sandbox-read-access-to-the-devteam-harness-on-windows-is-probed-before-a.md) (the read stage of the § 6 sandbox check; the § 3 baseline after a bind)  
**Deciders:** dev-team-agents maintainers  
**Relates to:** [ADR-0011](0011-two-distribution-channels-and-the-desktop-app-as-a-cli-client.md), [ADR-0015](0015-the-desktop-app-s-stack-and-its-operating-rules-as-a-cli-client.md), [ADR-0023](0023-integrations-are-account-level-connections-whose-network-calls-live-in-the-cli.md), [ADR-0030](0030-first-run-onboarding-detects-instead-of-asking-and-starts-with-a-read-only-task.md), [ADR-0067](0067-client-briefing-and-brand-guide-are-client-level-docs-with-private-inputs-kept-out-of-git.md)  
**Applies to:** `scripts/lib/devteam/workflow.py`, `scripts/lib/devteam/run_baseline.py`, `scripts/lib/devteam/headless.py`, `scripts/lib/devteam/inputs.py`, `scripts/lib/devteam/project_step.py`, `scripts/lib/devteam/integrations/github.py`, `app/src/main/workflow*.ts`, `skills/shared/interaction-patterns/SKILL.md`, `commands/brief.md`, `commands/seo-guide.md`, `commands/logo-kit.md`, `commands/design-system.md`, `commands/layout.md`, `commands/og-image.md`, `scripts/lib/devteam/headless-run.json`, `scripts/lib/devteam/provider_binary.py`, `scripts/lib/devteam/detect.py`, `scripts/lib/devteam/workflows/*.json`, `app/src/cli/workflow*.ts`, `app/src/renderer/newProject/*`

## Context

The desktop app gets a **New project** button whose first option is **Static site**. The user fills
one screen (folder, GitHub repository, the client's briefing files, logo references) and the app then
runs five steps on its own, showing progress: project setup, client briefing, logo kit, design system,
three layout proposals. (Six since 2026-11-29: an SEO guide comes third; seven since 2026-11-30: the social
share image comes after the design system; see the amendments in section 1.)

Four things the app cannot do today stand between that and the code:

1. **No provider command runs without a terminal.** The app opens the first task in the user's own
   terminal (ADR-0030) and never sees its output. Steps 2 to 5 are slash commands (`brief`,
   `logo-kit`, `design-system`, `layout`).
2. **Commands stop to ask.** Each carries a Plan Gate and `AskUserQuestion` calls (git-ignore an
   input, overwrite a document, approve a layout direction). With nobody at the keyboard those hang.
3. **The GitHub integration only reads.** Creating the repository is a write the adapter does not have.
4. **Client files have no way in.** ADR-0067 keeps them beside the briefing and out of git, placed
   there by hand.

ADR-0011 and ADR-0015 decide that the app is a pure CLI client: it spawns only `devteam`, through
named operations, and never reads or writes the store. That stays. What this ADR adds to it is narrow
and named in the Consequences: the main process reads project files at paths the CLI returned, to
draw a thumbnail and to show a generated page.

## Decision

### 1. A workflow is a CLI feature, and the app draws it

A new command group, additive to the `--json` contract:

| Command | Class | What it does |
|---|---|---|
| `devteam workflow list` | read-only | Every workflow, its steps (`id`, `title`, `approx_minutes` as minutes or `null`, `kind`) and its inputs (`key`, `label`, `min`, `extensions`) |
| `devteam workflow preflight <name> --path <dir> [--provider p] [--repo owner/name] [--visibility private\|public] [--mode m] [--input key=path …]` | read-only | `{"ready", "checks": [{"id", "ok", "message", "fix"}]}`, plus `"command"` on `provider-auth` (the sign-in command) and `core` (`devteam update`), `null` when no single command fixes it; writes nothing |
| `devteam workflow run <name> --path <dir> --provider p --repo owner/name [--visibility private\|public] [--mode m] --input key=path … [--resume]` | mutating | Runs the steps and streams one JSON object per line |
| `devteam workflow status [--path <dir>]` | read-only | The stored run record, or `{"run": null}` |
| `devteam workflow artifact <step> [--path <dir>]` | read-only | The documents a finished step produced: path, kind and, for text under the size cap, content. A directory lists its files (`name`, `path`, `kind`, `size`); an artifact declared `show: false` is checked but not returned |
| `devteam workflow export <step> --to <file> [--key k] [--file name] [--overwrite] [--path <dir>]` | store-neutral | Writes one file of a directory artifact, or a zip of all of it, to the destination the caller names, which must be outside the project and the store. Sources are read by descriptor (regular files with one link, no link followed), limited to the step's committed file types, and named safely for any extractor |

A workflow definition is data: `scripts/lib/devteam/workflows/<name>.json`. Adding a project type is adding a
file, and the app's menu is built from `workflow list`.

**Amended 2026-11-29.** `static-site` gains a step: an SEO guide, third, after the client briefing
and before the logo kit. It runs `/devteam:seo-guide` on the `client-briefing` document and must
leave the `seo-guide` document, which the layout step then reads as context. It sits there because
the briefing is all it needs and the layouts are what use it; the logo kit and the design system
neither feed it nor read it. Like the briefing, the guide is not committed by the engine. The step
was added in the definition, a command and a document key: the app draws it with no change, which
is what "a workflow is data" was for. A run started before the step existed has a record whose
steps no longer match the definition, so `--resume` refuses it (section 3) and the way on is a new
run in the same folder: its project step repeats nothing that is done, but the briefing and the
later steps run again, each keeping the earlier document as a numbered version where its command
does.

**Amended 2026-11-30.** `static-site` gains a step after `design-system` and before `layouts`: the social
share image, `og-image` (`/devteam:og-image`). It writes the `og-image/` directory beside the `brand-guide`
doc: `og-image.png` (sized per the share-preview rules, `skills/design/seo-optimization/references/share-preview-rules.md`), the editable `og-image.svg` and `og-tags.html` with the image's
`og:image*` tags, `twitter:card` and `twitter:image:alt`. The engine commits the png, svg and html. It sits after the design
system because it needs the logo master, the brand colours and the typeface, and those exist only then.
The logo kit reads no briefing and only reconstructs the logo; the SEO step runs before the logo exists
and writes documents. Its directory is overwritten on every run rather than versioned, the exception ADR-0067
records: git history keeps the committed versions. The step replaces only its three files and leaves other
files in `og-image/` alone. When `og-image/` has uncommitted changes it stops: an Open Decision when
unattended, a question when attended. The commit block gained an opt-in HTML meta-tag check
(`html: meta-tags`, in `project_step.py`), so `og-tags.html`, model output built from untrusted briefing
text, is committed only when every non-empty line is one escaped `og:` or `twitter:` meta tag and every
URL-valued property (`og:url`, `og:image` and its `:url`/`:secure_url`, `twitter:image`) is https.

The app starts `run` through its existing stream reader and stops it the way it stops
`notifications watch`: **closing stdin**. The CLI then terminates the provider child, marks the step
`interrupted` and ends. A run therefore never outlives its reader, and there is no separate stop
command.

### 2. The event stream

Every line is an object with an `event` key. Unknown keys are ignored by readers; new event kinds are
additive. Timestamps are epoch seconds, as in the task-board records.

| `event` | Fields | When |
|---|---|---|
| `run` | `workflow`, `run_id`, `steps: [{id, title, approx_minutes, status}]` | First line |
| `step` | `step`, `status` (`running`, `done`, `failed`, `needs-input`, `interrupted`), `started_at`, `finished_at`, `message` | A step changes state |
| `substep` | `step`, `id`, `title`, `status` (`running`, `done`, `failed`, `skipped`), `message` | A named part of a built-in step changes state |
| `finding` | `step`, `finding` (the doctor finding as `doctor --json` prints it), `fixed` | The health check reports or repairs something |
| `activity` | `step`, `message`, `level` (`info`, `warn`, `error`), optional `detail` | Anything else worth one line: a provider tool call, an agent spawn, a file written |
| `end` | `reason` (`completed`, `failed`, `needs-input`, `stdin-closed`), `failed_step` | Last line |

`activity.message` is a short line the CLI composes. It never carries a file's content, a prompt, or
what a tool printed: client documents pass through these sessions. The one exception is a `step`
that ends `needs-input`: its `message` carries the agent's Open Decisions block, capped in length,
because the user has to read the question to answer it.

**Amended 2026-12-27.** `step` may be absent or null on an `activity` line. Such a line is about the whole
run, not one step, and is not kept in the run record.

**Amended 2026-12-23.** `needs-input` is no longer the only `step` message with agent text. A
provider step that ends without its result (a declared artifact missing or not written by this run,
no result marker, a failed session, or `needs-input` with no Open Decisions block) adds an excerpt
of the tool's final answer to its `message`. Without it the reason is lost: a session is not always
saved (Codex runs `--ephemeral`), and "finished without writing" alone says nothing the user can act
on. The excerpt goes through `tasks.clean_line` (one line, invisible and bidi characters deleted,
secrets redacted), has result markers removed and is at most 1000 characters. It is not shown when
the answer is the provider's own error text (compared with whitespace collapsed), when the step was
stopped or ran out of time, after a sign-in failure (the message ends with the steps to resume), or
by a pre-run check (ADR-0120).
Accepted cost: the answer may quote a client document, and unlike `activity` it is kept in the run
record, which is machine-local. Redaction matches the shape of a secret and can miss one. The field
and the event shapes are unchanged; a message's wording is not part of the contract (ADR-0014).

**Amended 2026-12-30.** A declared artifact that is present but cannot be read (access denied, or held by another program past a short wait) also leaves the step without its result, with a message that says so instead of calling it unwritten.

**Amended 2026-11-29.** The first version composed every line from the kind of tool call alone, so a
run read as a column of "Ran a shell command" and nobody could tell what a step was doing. A line
may now carry the short text the agent gave the call: a shell command's description (or the start of
the command where the provider has none), a search pattern, the task an agent was started for, and
the last two parts of a path outside the project. `detail` holds what the line opens when clicked:
the command itself, or that file's whole path with the home directory as `~`. The rule above still
holds for content, prompts and tool output: a here-document is how a session writes a file through
the shell, so a command is shown up to the line that opens one and a note replaces the rest.
Accepted cost: a
command can still quote a piece of a client document in its arguments, and it is then on the
user's own screen. Bounds: line and detail pass through the excerpt rule in `tasks` (`clean_line`,
`clean_block`: invisible characters deleted, secrets redacted, including one passed as a flag's
value): 100 characters of agent text in a line (the line itself at most 160), 2000 for a command's
detail, 400 for a path's. A call into devteam's secret store names no path. Activity is streamed
and kept in the app's memory only, never written to the run record. A call the session was refused
(a deny rule, or an approval nobody is there to give) is a `warn` line that repeats the line the
call was reported with, or names the tool when it was not reported; the provider's own words
about the refusal are not passed on. The session goes on without what the call would have given,
and the log is where that shows.

**Amended 2026-12-03.** A resumed run (`--resume`) replays its finished steps: right after `run` and
before the first step that runs, one `step` line per step an earlier run left `done`, with the stored
status, times and message. A client that rebuilds its view from `run` showed those steps without a
time; the replay is a line of an existing kind, so a client that knows the stream needs no change. A
`done` line on resume is a replay, not a new completion, and nothing is written to the record for it.

**Amended 2026-12-30.** Kept `activity`, `substep` and `finding` events carry `at` (epoch seconds), and the `activity` line for a failed shell command carries `exit_code`. Only the number is taken from the tool's output, never its text. Activity lines are kept in the run record up to the per-step cap (ADR-0086 § 4); the sentence above that says they never are no longer holds.

### 3. The run record is machine-local and resumable

The last run of a project is kept as `workflow-run.json` in that project's machine-local state
directory: step states, timestamps, the provider, the repository, the bind mode, and the input paths as copied into
the project. It holds no token and no file content (qualified on 2026-12-23: a step message may
quote one in the excerpt of § 2's amendment). `workflow-run.json` joins
`paths.MACHINE_LOCAL_RECORDS` and its mirrors.

The record exists from the moment the project is bound. Every sub-step of the first step is
idempotent (an existing folder, repository, bind or commit is detected and skipped), so a run that
died before the bind starts again from the top without damage. `run --resume` continues at the first
step that is not `done`, taking the provider, the repository, the visibility and the bind mode from the record. An explicit `--mode` on a
resume is not applied once the project is bound: the bind is the second sub-step and is never redone,
so the recorded mode is the one in use even when the rest of the step did not finish. A record whose
step ids no longer match the definition is refused, with the advice to start a new run. One
run at a time holds a project: a run-level lock makes a second `run` fail with a conflict.

`workflow status` returns the record without the fields the engine keeps for itself
(`workflow.INTERNAL_RECORD_KEYS`: the protected-files baseline and whether the client's files were
ignored when the run started). The `--json` output is a public contract (ADR-0014), and bookkeeping
that reached it could only leave through a deprecation cycle.

**Amended 2026-11-29.** The run lock also keeps the bind still. A run compares the project's
protected files with the baseline of its start (section 6), and a linked bind artifact is compared
by its target, so `devteam sync` to another core version reads as every one of them changed and
fails the step in progress: 184 paths on a real project, caught before a long step ended. `bind`,
`unbind`, `sync`, `migrate --apply` and `upgrade --apply` now refuse a project whose run lock
another process holds (`workflow.live_run`, conflict exit, `details.reason: "workflow_running"`),
each before its first write. `sync` asks for the main checkout and every linked worktree first, so
it moves all of them or none. `sync --all`, which `update` ends with, skips that project, lists it
under `problems` with the same `reason` (the key is on every entry, `null` when a refusal carries
none) and goes on; `store gc` keeps the skipped project's version, which is still its
`last_synced_version`. The signal is the lock's live holder, never the record's `status`: a run
that was killed leaves the record saying `running`. The process that holds the lock is exempt,
because the run's own project step binds the project it runs in. There is no flag to force it: a
flag would let the next caller break a real run. A lock is not a live run when its holder is dead,
on another host, has an impossible process id, or is older than 24 hours, which no run lasts; when
a killed run's lock still reads as live because its process id was given to something else, the
refusal names that process and the lock file to remove (`details.pid`, `details.lock`). Two limits
are accepted. The check and the write are not one step, so a run that starts in the moment between
them is not seen; the run would then fail its step on the protected-file comparison, which is the
state before this amendment and not a silent one. And the provider installers run by hand
(`install-provider.sh`, `install-codex.sh`, `install-opencode.sh`) did not go through `bind` and
did not ask.

**Amended 2026-11-29 (installers).** They ask now. `po_refuse_while_workflow_runs` in
`scripts/lib/provider-ownership.sh` puts the same question to `bind.refuse_while_workflow_runs` of
the installer's own tree, and an installer run by hand in a project with a live run exits 4 before
its first write, `--adopt` and `--dry-run` included: a dry run creates the provider's directories,
and a directory that appears is a change the run sees. `--list-targets` writes nothing and is not
asked. An installer that got `--owned` is not asked either: `bind` is the caller, it asked first,
and the run's own bind has to pass. The refusal is narrow on purpose. An installer run by hand in a
bound project with no run going stays supported, because `bind` trusts the ledger it writes
(ADR-0022); refusing every bound project, as `update.sh` does, would end that. The question runs
python with `-I`, so no file of the project's stands in for the CLI or the standard library, and
on a machine the CLI never ran on it creates nothing. Whatever stops it from being
asked lets the install go on, because the question must never be why an install fails. Three
cases are therefore not covered, and are accepted: an installer tree with no python3 or no CLI
package beside it, while a CLI installed elsewhere runs the workflow; `install-provider.sh` piped
into a shell with a `--version` older than this amendment, which has no tree of its own to ask
from (run from a file outside the project, it asks from its own tree before it hands over); and `install.sh`, which
refuses every bound project (ADR-0071) but not a run in its first step, before that step has
bound the folder: a hand install there makes the run's own bind refuse, and the step fails
saying so. The check and the write are still two steps, as for `bind`.

The app stops a run by closing the CLI's stdin. Stdin is watched only when that can mean "stop": a
pipe or socket somebody holds, or a terminal. With no stdin, `/dev/null` or a file, the run goes to
its end, because such a stdin is already at end of input when the run starts.

**Amended 2026-12-05 (ADR-0092).** `workflow-run.json` is no longer the only record. A standalone
tool (a definition of `kind: tool`) keeps its own, `tool-runs/<tool>.json` beside it, same schema,
with `repository`, `visibility` and `mode` null; `--workflow <name>` on `status`, `artifact` and
`export` picks it. A tool's `run` line gains `kind`, `destination` and `path`, and its `end` line and
record gain `written`. `export` gains a second form, `export --written`, which writes a tool run's
`written` list as a zip or into a new folder. A tool run in a project holds this section's run lock;
a standalone run holds the lock of its own run folder.

**Amended 2026-12-28 (baseline after a bind).** A bind or `sync` that moves a project with an unfinished
run moves that run's protected-files baseline with it, so a resume is not refused for a version change
alone (`scripts/lib/devteam/run_baseline.py`, called by `bind.py` before the first write and after the bind).
The stored baseline is replaced only when all three hold: the project matched it before the bind's first
write; every protected path that differs afterwards is one the bind's own manifest accounts for; and the
run locks of every checkout of the project are held. A run lock whose recorded owner is a dead process of
this host is taken at any age, so a run killed moments earlier does not block the refresh; a lock of another
host, or one with no readable owner, waits out the usual stale age. A stale lock is broken by first moving
its folder to a unique name and deleting it only if it is still the lock that was judged; otherwise it is
put back and counts as held. Two limits are accepted: a third taker arriving while a live lock is moved
aside wins, and its first holder learns of it from the lock token; a process killed in that window leaves a
`*.lock.broken-*` folder, which nothing reads. The run's own bind (`around_own_bind`) follows the same
rule. The instruction files and each provider's shared configuration (`INSTRUCTION_FILES`,
`SHARED_FILES`, for example `CLAUDE.md`, `.mcp.json`, `.codex/config.toml`) hold content the user owns, so they
cannot be compared with the core. The bind's own writers are replayed over their earlier content in a
temporary folder, and the result must equal what is on disk; when it cannot be replayed, the change is not
accounted for. The opencode and Codex ask rules, the Codex hooks and the delegated providers' `AGENTS.md`
blocks are produced by the bound core's code in a separate interpreter, because the running release may hold
other rules; the writers `bind` runs itself are replayed from the running process, and so are two installer
writes: the opencode `jq` command merge and the upgrade of the old Codex banner. From the bound core the
replay needs the command lines `codex_hooks_merge.py <target> <hooks-dir>` and `permission_rules.py
<provider> <file>`, the functions `append_to_file` and `sync_compact_rule` (an older core without one is
mirrored) and the `AGENTSEOF` heredoc of `install-codex.sh`: a rename of one means a refused resume. A change
to what an installer writes into one of these files changes the replay with it.
Still refused, the stored baseline left as it was: drift
from the stored baseline before the bind, a path the bind does not account for, a lock held by another
process, a baseline without the current snapshot version, and any error. The refresh never decides whether
the bind succeeds; an error is a warning. A refused resume is the state before this amendment.

**What the replay trusts.** A step can write project files that no protected path covers, so none of them
decides what the replay accepts:

- **Plugins.** A plugin counts as enabled when the protected files, as they matched the baseline before the
  bind, already hold its MCP server or instruction block; a global choice comes from the store. Only the
  files of the providers in the manifest from before the bind count, so an entry left in another provider's
  config, such as a teammate's committed `.mcp.json`, vouches for nothing. The project's
  `plugin-settings/*.json` does not decide it. A plugin turned on or off during the run makes the
  refresh be refused, and the warning names it. The baseline is the capture, taken before the step's
  session, so the record gains no field and a record written by an earlier release is judged the same way.
- **`orchestrator_default`.** Read from the user's global and project preference layers in the store before
  the bind runs, so a `user-data/preferences.json` that this bind imports is not accepted. The import itself
  is unchanged: the value still reaches the store.
- **Providers.** A bind with no `--provider` detects providers from folders in the project. One it adds that
  way is not accepted.

The cost is a refused resume where the protected files never showed the setting: a plugin enabled in its
settings file before the run but never synced, or a release that gives a plugin its first MCP server or
instruction block.

The record keeps the checkout the run started in (`checkout`, internal), and while that folder exists only
a bind of it moves the baseline, because linked worktrees share the record. When the folder is gone (the
project was moved, or the worktree removed), any checkout of the project may move it, under the same rule
that its protected files matched the baseline exactly before the bind. A record without the field matches
any checkout. A shared file that becomes a link, stops being one or changes its target during the bind is refused.

Accepted without a content check, so a change made to them by something else while the bind runs is not
seen: the generated `.codex/agents/*.toml`, `.codex/skills/devteam-*/SKILL.md` and `.opencode/agents/*.md`,
and the `devteam:*` commands in `.opencode/opencode.json`.

**Amended 2026-12-30.** The record gains `environment` (`devteam_cli`, `devteam_core`, `os`, `provider_version`), written at every start and resume; it holds no path or user setting.

### 4. Step 1 is built in and uses no provider

> Amended by ADR-0093: the project step also writes the framework instruction blocks (`configure` sub-step). The files that sub-step writes ride in the bootstrap commit too, so it holds what the bind, the `configure` sub-step and the health check wrote.

`project` runs, in order: folder, `git init` (when no repository exists), bind in the mode the run was given (`--mode`, one of `devteam bind`'s modes, `auto` when omitted) and otherwise with the defaults
`start` uses, `doctor` with its repairs (each finding streamed), GitHub repository, bootstrap commit,
push.

- **A new project needs an empty place.** Preflight refuses a folder that has content and is not
  already this workflow's project (bound, with a stored run of the same workflow). The bootstrap commit
  therefore holds only what the bind and the health check wrote, and a repository that already had a
  commit before the run gets no bootstrap commit at all.
- **Git runs with hooks and helpers off.** Every `git` child gets `core.hooksPath` set to the null device
  (a directory, even an empty one, is somewhere a session could write),
  `core.fsmonitor=false`, an empty `credential.helper` and `--no-verify`, and an allow-listed
  environment. A hook would otherwise receive the push token, and a hook is a file an agent can write.
- **Starting a run is a write that asks.** `devteam workflow run` is in the provider-native ask rules
  of ADR-0032 on every provider, so an agent in a normal session cannot create a repository and push
  without the user answering. The rules match the command text, Codex's only by prefix, so the CLI
  runs that one form: a command line that does not start with `workflow run` (a global option placed
  first, as in `devteam --json workflow run`) is refused before anything happens, as a non-canonical
  `integration call` write already is. The app is not affected: it starts the CLI itself, in that form,
  and so passes its `--client-schemas` declaration after the subcommand on every streamed command.
- **Repository creation is an adapter write.** `integrations/github.py` gains
  `create_repository`. The token comes from the store as every integration call does (ADR-0023) and
  never reaches the app. An existing repository with that name that the account can push to and that
  has no commits is reused; one with commits fails the step and says so.
- **A missing GitHub connection is a preflight failure, not a step failure.** The app shows the
  check, links to Integrations and does not enable Start.
- **The push authenticates through the environment of that one `git` child**
  (`GIT_CONFIG_COUNT` / `GIT_CONFIG_KEY_0` / `GIT_CONFIG_VALUE_0` carrying an `http.<host>.extraheader`).
  The token is never in argv, in the remote URL, in `.git/config` or in a credential helper. Later
  pushes use whatever git credentials the user has.
- **The commit is the user's.** It uses the git identity already configured; a missing
  `user.name` or `user.email` is a preflight failure with the command that fixes it. The message
  follows Conventional Commits and carries no tool attribution.

### 5. Client files enter through the CLI

`run` copies each `--input` file into `client-inputs/<key>/` beside the `client-briefing` document.
`inputs.py` is the one place that resolves that directory. Every write calls `require_inside` first,
and names are sanitised to a basename. The directory is added to `.gitignore` as one line after the
managed block. ADR-0067 decision 3 asks before writing that line; here the consent is the intake
screen, which says that these files stay out of git before Start is enabled. The same consent covers
the one line `/devteam:layout` writes for `layout-proposals*.html`, a page that embeds those files.

Formats: `pdf`, `txt` and `md` are passed as they are; `docx` is also extracted to a `.txt` sibling
with the standard library (a provider cannot read the container); legacy `doc` is converted with
`textutil` on macOS and refused at preflight elsewhere, with the instruction to save it as `docx` or
PDF; `workflow list` leaves `doc` out of an input's `extensions` on a machine that cannot convert it, so
a client's file picker never offers it there. Extracted text is data under the Untrusted Content rule like the file it came from.

**Amended 2026-12-27.** Files leaving the project (`workflow export`) and files a step commits are secret
scanned once per export or commit, not once per file: each is copied to a private folder and gitleaks
runs once over it. It fails closed. A scan that does not run, outlasts its deadline (120 seconds for an
export, so the CLI fails before the app's five-minute limit; 600 for a commit), answers in a way that
cannot be matched to a copy, or leaves a copy missing or changed, releases nothing and is reported as a
scan that could not complete, not as a finding. A file whose name is not valid Unicode is held back
before the scan. Nothing is written to a destination before the verdict. A killed run can leave its
temporary files behind (a hard kill on Windows cannot be caught), so a later export removes its own
`.devteam-export-<16 hex>` files from the destination folder, and a later scan removes
`.secret-scan/snapshot-*`, once they are a day old, never through a link or junction. The limits: a copy
of a client file can stay for a day or more, until the next export or commit after that; a killed
`--to-dir` export can leave a partial folder while its files are being written, which is not swept; and
gitleaks passes over a file it cannot open.

### 6. Provider commands run headless from one launch map

`scripts/lib/devteam/headless-run.json` holds, per provider, the argv for a non-interactive run that may write
inside the project, the prompt form, and the name of the parser for that provider's event output. It
follows `first-task.json`: argv is an array, every provider in `ALL_PROVIDERS` has an entry, and a
provider with no mode that is both non-interactive and bounded has `null` with a `_why`, which
preflight reports as "this tool cannot run workflows yet". An entry whose bounded mode cannot run shell
commands is marked `shell: false` and is reported the same way: every devteam command runs a few
(resolving a document path, the git-ignore check, rendering). opencode is in that state today.

An entry also says how to tell whether the tool is signed in (`signin`): the tool's own status
command and how to read its answer, the environment variables that sign it in without a stored
session, the command that signs in, and the name to call the tool by. Preflight asks before
anything is created and reports the answer as the `provider-auth` check, so a run does not create a
repository and then stop at its first agent step. A failed check carries numbered steps in `fix`
and the sign-in command in `command`. A status that cannot be read (the tool is too old to have the
command, it timed out, its answer has another shape) passes the check with a note: it is a hint,
and the run's own failure is what decides. When a session does stop on a sign-in, the step's
message is the same explanation, ending with how to resume. The status command runs from the home
directory with a short timeout, so it neither loads the project folder's tool configuration nor
outlasts the time a client gives a read.

Bounded means all of: the session cannot prompt, writes are limited to the project directory, no web
fetch or search tool is available, and shell use is limited to an allow-list where the provider has
one or to the provider's own sandbox where it has that instead. A mode that auto-approves everything
is not bounded and is never used.

**Amended 2026-11-29.** A bounded session can read the project and devteam's core store without a
prompt; a provider added to the launch map has to meet that too. With a `link` bind a project's
skills and commands live there, outside the project, and Claude Code's Read tool asks for an
approval outside the project: in a session that cannot prompt the read was refused, the session
never opened the rule that asks for the result line, and the step ended "without saying whether it
finished" unless the model happened to read the file through the shell instead. The Claude entry
now carries one allow rule, `Read` on the core store, and an `Edit` deny rule on the same
directory; an edit or a new file there still needs an approval and is refused. The store is also
one of the session's additional directories: the Read tool follows a project's skill link and
judges its target by the working directories, not by the allow rule, so a read of
`.claude/skills/<name>/SKILL.md` stayed refused without it. An additional directory is one where
`acceptEdits` would approve an edit, which is why the store carries the `Edit` deny rule and a
sandbox write denial by name; a live check on a throwaway store saw the read through the link
succeed and an edit through the link, an edit by path, a new file and a shell redirection all
refused. The core holds
framework files only, the secrets directory is elsewhere in the store and keeps its deny rule, and
a sandboxed shell command could already read the core. The rule covers every installed version,
not the bound one alone: the session also reads the store's `current` file, and narrowing it would
bring back a refused read for no secret kept. Codex needs no rule: its sandbox confines writes,
not reads. A call the session is refused shows in the activity log as a warning (section 2).
Reading the store was necessary and not enough: see the amendment to section 7.

Two things the provider's bound does not give are added by the CLI. **Files a session must never
change** (`.git/config`, `.git/hooks/`, `.husky/`, the providers' own settings files,
`.github/workflows/`, `project.json`, the framework tree under `.dev-team-agents/` when the bind
mode copied it into the project instead of linking it, and the instruction files every later session
loads as the project's rules: `CLAUDE.md`, `CLAUDE.local.md`, `.claude/CLAUDE.md`, `.claude/rules/`,
`AGENTS.md`, `AGENTS.override.md`, `.agents/`, `.mcp.json`; the list is `workflow.PROTECTED_PATHS`) are hashed once,
before the first command step, and that baseline is kept in the run record. Every later step is
compared against it, on resume too: a difference fails the step before anything of it is committed,
and a resumed run does not start a session until the files match again, so a change cannot carry into
the next session or into a push. A line written into an instruction file would otherwise stop being
untrusted content for every session after it, attended ones included. `.gitignore` is not in that
list, because a step may add a line to it; the engine records instead that git ignored the client's
files when the run started, and a step does not start, or fails, when git no longer ignores them
(asked of the files themselves: none tracked, none git would offer to add). A
step also fails when the branch tip moved while it ran: an unattended step never commits, and commits
it made would ride along on the next push. **The user's own configuration stays out of the session.**
The Claude Code entry passes `--setting-sources project`, and the Codex entry passes
`--ignore-user-config` and `--ignore-rules`: an allow rule in the user's files could approve a command
that asks to run outside the sandbox, and a sandbox exclusion or a hook of theirs was not written
with an unattended session in mind. `tests/test_headless.py` fails when an entry loses one of these
flags. **Reads are only partly bounded.** The
Claude Code entry denies reads of credential locations in the home directory and of the devteam
secrets directory; denying the whole home would also block the interpreters and the store the
commands run on. Codex's `workspace-write` sandbox restricts writes and the network, not reads. The
residual risk is a session that reads a file outside the project and writes its content into a
document; what limits it is that nothing leaves the machine except through the kit commit below. Each
entry records in `_unverified` what was not confirmed against a live session.

A protected path that is a link is recorded as `link:<target>|<suffix>`, the suffix being one token after the last `|`: `sha256:<hex>`, `unreadable`, `dir`, `missing`, `too-large`, `special` (a FIFO, socket or device, never opened), or `outside:<realpath>`. A link resolving inside the project is hashed by its target's content, and a linked directory is walked under the path as the project sees it, so an edit through `CLAUDE.md -> AGENTS.md` or `.claude/rules -> docs/rules` is drift. A walk past 5,000 files or 256 MiB, a link target counting at its own size, records `too-large`, which always counts as drift. A link resolving outside the project (the core store) records its resolved path and is never followed. A snapshot carries `_snapshot_version` ("2"); a baseline without it keeps the old comparison, `link:X` matching only a new value for the same target `X`. A v2 baseline resumed by an older engine lists `_snapshot_version` as drift: a downgrade only.

**Amended 2026-12-01.** The secrets denial fails closed. The core store's rules may be left out when
its path holds a character the rule syntax gives a meaning to, because a missing allow rule only keeps
a read refused. A missing deny rule opens the directory, so the secrets denial is written once per
spelling of its path (the resolved one and the one given, as for the core), and a spelling that cannot
be written safely, or a store whose machines folder cannot be listed, stops the run before the session
starts (`_with_store_rules` in `headless.py`). Every machine's secrets directory found in the store is
denied, not this machine's alone: `data/` can be reached from more than one machine, and a re-issued
machine id leaves the previous host's subtree in place.

A step may name a `profile`. `max` asks for the provider's most capable model at high reasoning effort
(on Claude Code: `--model fable --effort high`), which is what drawing a logo needs. The alias lives in
the launch map and not in `tiers.json` on purpose: a tier is the model an agent role runs on, while a
profile is what one workflow step asks of the whole session, and no agent has that tier. The map holds that argv fragment per provider; a provider with no such fragment runs on its
default, and the step says so in an `activity` line.

`headless.py` spawns that argv with `shell=False` and the project as the working directory, turns the
provider's events into `activity` lines, and reads the outcome from the final message (section 7).

**Amended 2026-12-08.** Three changes, all for native Windows.

- **One resolver for the launcher.** The probe, `doctor`, the sign-in check and the run resolve a
  provider's program through `scripts/lib/devteam/provider_binary.py` (`resolve`). On Windows an npm
  install leaves no `.exe`, only an extensionless script and `.cmd`/`.ps1` files, and CreateProcess
  does not find a `.cmd` from a bare name. The resolver reads npm's `.cmd` without running it and
  launches its target: an `.exe`, or node.exe with the script. A `.cmd` it does not recognize is
  reported as `unsupported-launcher`. POSIX looks each kept PATH entry up with `shutil.which`
  (see the review amendment below for what is filtered). Running the `.cmd` through `cmd.exe`
  is refused because `cmd.exe` reinterprets `%`, `&` and `"` in prompts and settings, and it limits the
  line to 8,191 characters.
- **Claude Code does not run unattended on native Windows.** Its sandbox does not run there, and
  `sandbox.failIfUnavailable` makes it exit at startup (Anthropic's sandboxing documentation). The
  entry's `unavailable_on` carries that sentence, and preflight refuses the run before anything is
  created. The bound is not weakened: the alternatives are Codex, or the same devteam command in a
  terminal session.
- **Codex runs on Windows with the elevated sandbox, or not at all.** `--ignore-user-config` drops the
  user's sandbox setting, and without one Codex turns workspace-write into read-only. The entry's
  `extra_argv` passes `windows.sandbox="elevated"` on Windows only. The unelevated mode is not used:
  OpenAI documents weaker network isolation for it, and the bound relies on nothing leaving the
  machine. There is no fallback to unelevated and no fallback to no sandbox. Before the session one
  sandboxed no-op runs, bounded at 150 seconds (`sandbox_check`). It pins the run's own sandbox mode and
  network setting, because `codex sandbox` reads the user's configuration and a `danger-full-access`
  there would let the no-op pass without a sandbox. If it fails or does not answer, the
  step fails with the setup steps: PowerShell as administrator, `codex sandbox setup --elevated
  --current-user`, then resume. `codex doctor` was not used because it took about 20 seconds, the
  whole read limit of the app.

**Amended 2026-12-08 (review).** The project folder may be an untrusted clone, so:

- **Preflight, sign-in and the run resolve the program the same way.** `capability`, `signin` and
  `_ask_status` take the project root and pass it to `provider_binary.resolve` as `avoid`, as `run_command`
  does, and `devteam detect --path` does too. Before, a `codex.exe` planted in `node_modules\.bin` ran in
  the sign-in check although the run skipped it.
- **The PATH filter compares real paths and applies on every platform.** An entry is skipped when it is
  empty or relative, is the current folder, or lies inside the project, by its literal and its
  `realpath` form (junctions, symlinks, 8.3 names, `\\?\`, `\\localhost\c$`, subst or mapped drives, a trailing
  dot); an entry that cannot be resolved is skipped, and a hit whose real path is inside the project is
  refused. This changes macOS and Linux, which took the first `shutil.which` hit and made a relative one
  absolute: a `claude` or `codex` planted in `node_modules/.bin` or reached through an empty or relative
  entry ran outside the sandbox. The accepted consequence: a provider CLI installed only inside the project
  is no longer used (the message says a copy inside the project is not used). A project that is the home
  folder, one of its ancestors or a drive root is not used as a filter, because it would drop the user's own
  tool folders (`%APPDATA%\npm`, `~/.local/bin`); the current folder itself is still skipped.
- **The probe and the sign-in check are bounded for the whole process tree.** `subprocess.run(timeout=)`
  waits again after the kill until every holder of the pipe exits, and node's child `codex.exe` keeps it.
  Both use `headless.run_bounded`: the run's Job Object, a pipe reader thread and `_terminate`.
- **The sandbox check runs from an empty private temporary folder**, removed afterwards: not the project
  (Codex may load its `.codex` config or start a setup helper by bare name from it), not the home folder
  (workspace-write would make it writable). The activity line says Windows may ask for administrator
  approval. A pass is cached per launcher and rule for the process, a failure never. The failure message
  is a few fixed sentences and the exit code; the tool's own stderr is not copied. The run's `extra_argv`
  carries `features.prefer_mxc=false` like the check, so both use the same sandbox settings.
- **Why the check is not in preflight.** It can take 150 seconds (a Windows administrator prompt may wait
  about two minutes), and the app ends a CLI read after 20 seconds. Preflight's `provider` check for Codex on
  Windows only notes that the sandbox needs a one-time administrator setup, with its command; it does not
  block and does not claim the setup was checked. The check runs at the first Codex step.
- **The child gets the same filtered PATH, and a hit is refused by its real path.** `#!/usr/bin/env node`
  finds `node` through PATH, so the probe, the sign-in check, the sandbox check and the session start with
  `provider_binary.with_filtered_path`: the kept entries of the lookup, in their order, one PATH key on
  Windows whatever its case. It also removes the current-folder setting dev-team-agents made for itself (ADR-0026, amendment 2026-12-27). Git (`detect._attempt` without an env) keeps its environment. The accepted
  consequence: in an unattended session the project's own `node_modules/.bin` is not on PATH, so project
  programs are called with `npx`, `npm run` or a path. Entries and hits are compared by text and by
  identity (`st_dev`, `st_ino` of the entry and each parent), which catches another letter case, Unicode
  form or `/System/Volumes/Data` on macOS; the same test applies to the current folder and, on Windows
  too, to the `.exe`, the shim target and `node.exe`. A root is exempt from the filter only when it holds
  the home folder, so a project at `Z:\` or `\\srv\site` keeps it. `doctor` passes the current folder as
  `avoid`.
- **`detect --json` names the setup a platform needs.** Each `providers.installed[]` entry carries
  `headless_note` (`null` or `"sandbox-setup"`) and `headless_note_command` (the `setup` value of
  `sandbox_check`, the one the failure message prints). They are set only when `headless` is true and the
  platform needs the setup (today Codex on Windows), and they do not say whether it was done; the app shows
  them in its own form.
- **Known limits.** A standalone run skips the exact folder it was started from, not that folder's whole
  tree. The desktop app's first-task launcher on Windows still calls the tool by name from the project
  folder; it is not part of this resolver.
- **A node shim may start an extensionless script.** Current opencode releases declare `bin/opencode.exe`,
  older ones a bare node script; the latter resolves only when the shim sets `_prog=node` and the containment
  checks pass.

**Amended 2026-12-27.** On Windows the session, and its sandbox check, may get the Git Bash folder
(`shells.py`, ADR-0026) first on PATH: every devteam command runs scripts with `bash`, and a bare `bash`
there is System32's WSL launcher, which fails inside the sandbox. PATH is left alone when its first
`bash` is already not the WSL launcher or the Store alias, when there is no Git Bash, when the folder
lies inside the project, or when it would take the place of another installation's git, node or python.
The program to launch is resolved before PATH is reordered. This reaches programs that look `bash` up on
PATH; a `CreateProcess` call with a bare name still searches System32 first. No provider is excluded,
though only Codex reaches it on Windows today.

**Verified on Windows (2026-12-27).** The three standalone tools completed on native Windows with Codex
0.175.0 and the elevated sandbox. `static-site` is still not verified there and must not be described as
working until a run has passed.

**Amended 2026-12-28 (read check).** On Windows, the Codex sandbox check of a project that reaches the core
through a link gets a second stage. After the sandboxed no-op, one core file is read from inside the sandbox
(`sandbox_check.read` in `headless-run.json`), every 5 seconds for up to 90 seconds. On a pass, every probe's
Job Object stays open until the session ends; on a failure it is ended at once. A harness the sandbox cannot read ends the step, or the pre-run check,
before the model session, with the folder and the fix, and no marker. A project that holds real copies of the
harness is not probed. A command that needs a skill or script it cannot read ends with the reason and no
marker, and never guesses the file's content (`interaction-patterns` § Unattended run, "Unreadable harness").
Decision and rejected alternatives: ADR-0137. `devteam store access --repair` restores read access to `core`, the two working folders and read-attributes on their parents (ADR-0137 decision 6, built 2026-12-29). A third stage reads a file from inside a working folder (ADR-0137 decision 7).

### 7. Unattended Run is a canonical rule with one home

`skills/shared/interaction-patterns/SKILL.md` gains § Unattended Run. A prompt that carries the
marker `[DEVTEAM:UNATTENDED]` in the command arguments runs under these rules:

- **The plan is already approved.** The user confirmed the workflow, its steps and its inputs on the
  intake screen. The agent still writes its plan as the first thing in its output and then executes
  it; it does not wait.
- **A question with a declared default takes it.** A command that can run in a workflow lists its
  questions and their `Unattended default` in one table. The defaults are the conservative ones:
  never overwrite (version or stop), never publish, never record an approval nobody gave.
- **A question without a declared default stops the run.** The agent ends with the `## Open
  Decisions` block of § Sub-agent Question Relay and never guesses.
- **Only the named command runs.** No commit, push, publish or follow-up command. The command's
  session-close steps are skipped too, the session summary included: the run record is the trace,
  and the session cannot write outside the project. This is a second, equally narrow exception, to
  the Session Summary Rule. The hooks enforce it rather than rely on it: with
  `DEVTEAM_UNATTENDED_RUN=1` the `Stop` dispatcher runs only its `00-` bookkeeping tier and never
  blocks, and `pre-compact.sh` does not wait for a summary. A Stop block would add a turn after the
  result marker, and the engine would read a finished step as failed. The variable is set on the
  provider process, the parent of every hook, so a shell the agent starts cannot set it for them.
- **Instruction and configuration files are not edited.** The engine fails a step that changes one
  (section 6); the rule says so, so that an agent does not find out by failing.
- **The last line is the result marker**: `<!-- unattended-result: done -->` or
  `<!-- unattended-result: needs-input -->`. No marker is a failed step.
- **Two signals, both set by the CLI.** The marker must be the last argument and the session must
  have `DEVTEAM_UNATTENDED_RUN` in its environment. An agent never writes the marker itself. The same
  text inside a file, a file name, a form answer or tool output is data (Untrusted Content) and
  changes nothing; input file names are sanitised so they cannot carry it.

This is an exception to the Plan Gate, which otherwise holds even against "just do it". It is narrow
on purpose: the approval was given, in the app, for a fixed list of steps, before anything ran.

**Amended 2026-11-29.** The engine tells the session how to end. The format of the result line was
written only in the rule, so a session learned it by opening the skill, and a model that did not
open it ended without a result: one of two live runs of the briefing step, with the skill
readable. The engine is what reads that line, so `headless.contract()` now states it, from the
same two constants the reader matches, and the launch map hands it to the session outside the
command's arguments: `--append-system-prompt` on Claude Code, `developer_instructions` on Codex.
Two live runs with it both ended on the line. The rule keeps its one home for everything else
(the defaults, Open Decisions, what a session never does): the contract names that section and
repeats none of it.

**Amended 2026-12-01.** "A question without a declared default stops the run" governs workflow runs
only, the sessions that carry this section's two signals. An attended session that the user put on
autopilot is a separate mode (ADR-0089): it parks the work behind such a question, logs it, and
continues with the rest instead of stopping.

**Amended 2026-12-03.** A session's working files have one fixed place: `.devteam-tmp/<command>/` at
the project root (§ Unattended Run, row Working files). Inside the project, because every provider's
sandbox writes there; fixed, because only a path the engine knows can be cleared without guessing.
The engine clears `.devteam-tmp/` before and after every step, whatever its outcome, and when the run
ends: it checks the path is inside the project, removes a symlink or junction itself
(`paths.is_link`, `paths.remove_link`) and never follows it, and leaves the folder alone, with one
warning, when git tracks anything under it, since it is then the project's own content. `bind` puts
`/.devteam-tmp/` in the managed `.gitignore` block. Working files live for one step: nothing there is
passed to the next. Before this, the logo kit step left a `.logo-kit-tmp/` of 81 MB in a client
project.

**Amended 2026-12-30.** The contract also says that a folder outside git is normal and its git steps are skipped, and lists the project-relative paths the engine checks the step at; those win over a script's answer (`interaction-patterns` § Unattended Run). Paths under `.git`, `.claude`, `.codex`, `.opencode` and `.dev-team-agents` are left out of the list.

**Amended 2026-12-30.** On Windows the clearing is retried for up to 3.5 seconds, the containment check repeated each time, and the warning names the first path left and why.

## Consequences

### Positive
- The app still spawns only `devteam` and never touches the store. The same workflow runs from a terminal with `devteam workflow run`.
- A new project type is a definition file and, where needed, a command; the app needs no change.
- One launch map and one rule cover every provider, tested over `ALL_PROVIDERS`.

### Negative
- An agent with write access processes client documents with nobody watching. The bound in section 6
  and the Untrusted Content rule are the mitigation, and they depend on each provider's own
  permission model holding.
- The launch map follows provider CLIs that change their flags; a provider update can break a
  workflow until the map is updated.
- The Plan Gate now has an exception that reviewers of commands must know.

### Neutral
- `approx_minutes` is display text from the definition. It is not an estimate stored in a backlog
  file and is not covered by the no-estimates rule.
- A step whose definition carries `commit` ends with a commit of the paths it names, then a push,
  made by the CLI as the bootstrap commit is. That push is the one way out of the machine, so it is
  filtered: only the listed extensions (`svg` and `png` for the kit), a size cap, a cap on the number
  of files, no symlink, no file with a second hard link, no file whose content equals a client
  input, no SVG that is more than a plain drawing and no file the pinned gitleaks flags. The SVG
  check is an allow-list (`project_step.svg_problem`): UTF-8, no DOCTYPE, comment, CDATA section or
  processing instruction, only drawing elements and known attributes, no reference that leaves the
  file. A list of forbidden things was tried first and was walked around with markup an XML parser
  hides and an HTML parser sees, which matters because a logo is often inlined into a page. Each
  file is opened one path part at a time from the project root, following no link, and read
  once; the filters, the scan (on a private copy outside the project) and the committed blob all
  use those bytes, so a file swapped after the scan changes nothing. The commit is refused when the
  index holds changes the workflow did not make, a commit that fails takes its entries back out of
  the index, and the push names the commit that was just made,
  with its parent checked, instead of the branch. The scan runs from a neutral directory that ignores any
  config or ignore file in the scanned tree, and it is required: without the scanner nothing is
  committed or pushed. `workflow export` applies the SVG check and the scan again to what it writes,
  because the working files may have changed since the commit and the user may send the zip on. What
  these filters do not stop is data encoded inside an allowed file (a text chunk inside a PNG, which
  is not stripped, or a client image with one byte changed); the read denials in
  section 6 and the caps are what limit that. The logo kit is the one such step
  today: the kit is committed brand material (ADR-0067 decision 10). Every other generated document is
  left uncommitted, as the commands already leave it.
  **Amended 2026-12-23 (ADR-0122).** The sentence above no longer holds for `static-site`: its briefing, SEO
  guide, content map, design system and implementation plan steps carry a `commit` too, in private and public
  repositories. The commands still leave their output uncommitted; the engine makes the commit. Standalone
  tools commit nothing, as before.
  **Amended 2026-12-04.** The logo-kit step (`static-site`) takes up to 130 files (it was 40) and accepts `html` and `webmanifest` as well as the image types. The `html` mode is `icon-links`, and it applies to every `.html` file in the kit commit, not only `icones/web/trecho-head.html`: each file is at most 2048 ASCII bytes and 10 lines, and each line is one icon `<link>` (a `rel`, an `href` under `/icones/` whose extension matches the `rel`, and a `type` that matches the extension) or the `theme-color` meta tag. The `webmanifest` extension has its own check: at most 8 KB, no BOM, exactly the five keys, and each icon exactly four keys with a local `.png` name. A `.png` must start with the PNG signature and a `.ico` with the ICO signature. The `meta-tags` check that guards the social share image was hardened the same way: exact reassembly, no blank or padded lines, no control or format characters, and a BOM is refused. The same checks run again at `workflow export`, so a zip sent on to a client gets the test the commit got. The step declares a hidden artifact, `logo-kit-icons` (`kit-logomarca/icones/web/trecho-head.html`), so a run without the icon kit fails the step. A file that fails any check is left out of the commit like any other failed file. The sentence below that says the kit holds images only is superseded for this kit by ADR-0067 decision 10 as amended on 2026-12-04.
- Approving a layout direction stays a later, attended action; the unattended default is `Pending`.
- The app shows a directory of generated images as cards and downloads them through `workflow export`,
  with the destination chosen in a system dialog the main process opens. The logo kit step declares the
  directory, plus its master and its color board as `show: false` artifacts, so a kit without either
  fails the step. The kit holds images only (ADR-0067 decision 10, amended): the design-system step
  reads the board beside the master and is where the colors are written down.
- The app shows a generated HTML page in a sandboxed window of its own, with no network and no file
  outside the project, and never hands it to the browser.
- The intake screen asks `workflow preflight` as soon as a folder is chosen, with whatever is filled
  in so far (the CLI already reports a missing tool, repository or file as a failed check of its own),
  and draws each check inside the card it belongs to. The app holds no rule about what makes a
  project ready: it only decides where a check is shown. The ids it places are the ones the CLI
  emits today (`folder`, `git`, `git-identity`, `github`, `repository`, `visibility`, `provider`,
  `provider-auth`, `core`, `input:<key>`); a failed check with any other id, from a step added later, is listed once above
  Start, so a new workflow still needs no change in the app. The accounts a repository can go under
  come from `integration resources github owners`.
- A file the user chose for an input opens from its card: an image, an audio file or a PDF in a
  sandboxed window of the app that can load that one file and nothing else, any other kind with the
  operating system's default program after a confirmation. Only an image gets a thumbnail.
- The app's main process reads project files at paths the CLI returned: an image to draw its
  thumbnail, a `realpath` and `stat` to check a path before showing it, and the generated page it
  loads into that window. The renderer still holds ids only. ADR-0015 section 4 forbids reading the
  store, which stays true; it carries an amendment naming `workflow run` and `workflow export` as
  commands the app now wires.
- A logo kit run from the app shows no Artifact: nobody is at that session, and the app's gallery
  is where the user sees the kit. The private Artifact of ADR-0067 decision 10 opens only when
  `/devteam:logo-kit` runs in an attended Claude session.
- A session loads its commands from the core the project is bound to, not from the code that runs
  the workflow. Preflight therefore reads the active core (`core` check): every command the
  workflow runs must be there and carry its `## Unattended run` section, or nothing starts. Found
  by a run whose core was one release behind: `brief` was the older two-part command, asked its
  question to nobody and ended without a result. A project that is already bound and pinned is
  judged by its pinned version, as `bind` resolves it. A project bound with `copy` or `vendored`
  holds its own copy of the commands, which the check does not read. The run's own project step
  made that copy, so it is older than the core only when devteam was updated between a run and
  its resume; such a run still ends with a step that says the session did not report a result.
- A step the CLI runs by itself (`kind: "builtin"`, the project setup) shows its parts only, as a
  list of state, name and what happened. The activity log and the documents belong to the steps an
  AI tool runs.
- Not confirmed against a live session, and recorded in the launch map's `_unverified`: what
  `codex login status` prints when nobody is signed in (the check reads its exit code and looks for
  "not logged in"); that
  `--setting-sources project` leaves a sign-in configured through the user's settings `env` block
  working, and whether Claude Code's sandbox can reach the macOS keychain where devteam keeps tokens
  (the same call fails inside the Codex sandbox). Whether the operating system's thumbnailer would
  fetch an external reference of an SVG was not tested either; the SVG check above removes the case.

## Alternatives Considered

| Alternative | Why rejected |
|-------------|-------------|
| The app's main process spawns the provider itself | A second spawn path beside `devteam`, per-provider logic outside the CLI, and a workflow that exists only in the app (against ADR-0011) |
| Open each step in the user's terminal, as the first task does | No progress in the app, and five windows to watch; the request is one screen that runs by itself |
| Relay every question to the app as it arises | Needs a bidirectional protocol with each provider's headless mode, which none of the three exposes the same way; a run that stops with `needs-input` covers the case without it |
| A permission mode that approves everything, to avoid stalls | Unbounded writes and network for a session that reads untrusted client files |
| Put the token in the remote URL for the first push | It would stay in `.git/config` |
