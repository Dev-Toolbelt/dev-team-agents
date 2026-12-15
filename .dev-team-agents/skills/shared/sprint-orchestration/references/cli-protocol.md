# Sprint-run CLI Protocol

`devteam sprint-run` is an internal machine-local adapter. Invoke every action from the root
checkout with `--path <root> --json`; consume stdout as one JSON document. Never synthesize or pass
session ids, thread ids, grant ids, worktrees or branches as authority. Hooks derive parent/child
identity from the exact native tool call and the adapter derives checkout identity from Git.

All mutating actions require a fresh matching hook-stamped parent claim. The local-merge mode only
suppresses another user chooser; it never bypasses parent identity verification. A nonzero exit or
JSON `error` means the transition did not complete.

## 1. Validate graph, manifest and root consent

Read the real graph through the shipped CLI, not an improvised script:

```sh
devteam backlog graph <scope> --path <root> --json
```

Stop on `errors`; retain `approval_revision`. Resolve `<base>` and its head, then create the exact
immutable consent summary before asking the question:

```sh
devteam sprint-run manifest --path <root> --scope <scope> --base <base> --max-parallel <n> --budget-hours <hours> --json
```

Use the validated concurrency preference for `<n>`. Use a user-specified bounded duration when the
request provides one; otherwise use `8` hours. The valid range is greater than zero through 24.
The response's `chooser_text` is immutable and expires if not used.

On Codex, ask with a synchronous structured-choice tool using exactly this supported schema:

- question `title`: the returned `chooser_text`, byte-for-byte;
- `options`: the three strings `Autopilot forks — local commits; merge locally after quality
  gates`, `Autopilot forks — local commits; ask before each merge`, and `Cancel`;
- no option `description` field.

On a legacy structured-choice tool that supports object options, the two Autopilot option labels
stay exact and each option's `description` is the returned `chooser_text`. `Cancel` grants nothing.
Never place a self-authored summary in either field.

The question tool must return the completed answer in a hook-observable result. The current
`request_user_input_async` returns before the answer and has no proven deferred receipt. If no
synchronous supported question tool is available, stop at capability pre-flight: do not invoke the
async question, accept chat text as consent, or claim the manifest was authorized.

Immediately after a captured Autopilot choice, create the bounded record:

```sh
devteam sprint-run prepare --path <root> --scope <scope> --base <base> --max-parallel <n> --integration-mode <mode> --json
```

`<mode>` is `merge-locally-after-quality-gate` for the first consent label and
`ask-before-each-merge` for the second. Use the validated `sprint_max_parallel` preference for
`<n>`. The response record's `id` is `<run>`; persist it in root task context.

## 2. Recover an existing record

On resume, never prepare a second record merely because the conversation restarted. Recover the
known run and reconcile its record first:

```sh
devteam sprint-run status --path <root> <run> --json
devteam sprint-run ready --path <root> <run> --json
```

`ready` returns `ready`, `capacity`, and `record`. Dispatch only listed sprint ids, at most
`capacity`. A scoped record never authorizes dispatch of an out-of-scope prerequisite.

## 3. Fork and admission sequence

For one ready `<sprint>`, choose a stable key such as `fork:<run>:<sprint>:1` and record it before
calling the native fork tool:

```sh
devteam sprint-run intent --path <root> <run> <sprint> --kind fork --key <fork-key> --json
```

Then call native `fork_thread(environment: {type: "worktree"})` exactly once. A queued client id or
failed `wait_threads` response is not proof and does not permit another fork. Use `read_thread` and
the hook/bootstrap procedure in the parent skill to reconcile the exact child and worktree.

After the hook has verified fork observation, lineage and parent read, attach only captured state:

```sh
devteam sprint-run attach --path <root> <run> <sprint> --key <fork-key> --json
```

Bind the generated linked worktree, verify the common-dir/project identity and hook projection,
create the exclusive sprint branch at the recorded base head, and then authorize checkout:

```sh
devteam sprint-run admit --path <root> <run> <sprint> --json
```

The admitted sprint state contains `admission`, the trusted native intent id. Before messaging the
child to start, persist a stable start intent:

```sh
devteam sprint-run intent --path <root> <run> <sprint> --kind start --key <start-key> --json
```

The child's first `devteam autopilot start` must consume that one-shot admission. After the child
returns its real Autopilot `<child-run>`, bind it to the scheduler record:

```sh
devteam sprint-run record-run --path <root> <run> <sprint> --admission <admission> --child-run <child-run> --json
```

Do not call `record-run` from a claimed success message: read the actual child run id, and let the
adapter verify its session and worktree.

## 4. Quality and integration

After the exact child head completes all required gates, record each concise evidence item using a
repeatable `--evidence` option:

```sh
devteam sprint-run review --path <root> <run> <sprint> --head <sha> --passed --evidence <evidence> --json
```

Omit `--passed` to record a failed gate. A passed review requires at least one evidence item and the
reviewed SHA must still be the child worktree `HEAD`.

For integration, first persist a stable merge key. Build the exact bounded fingerprint:

```text
integrate|<realpath-root>|<run>|<sprint>|<merge-key>|<base>|<reviewed-head>
```

In ask-before mode, a synchronous Codex structured question uses that exact fingerprint as its
`title`, with the exact string options `Integrate reviewed sprint locally` and `Skip integration`.
A legacy object-option question may instead use `Integrate reviewed sprint?` as its question and
must put the exact fingerprint in the `description` of the `Integrate reviewed sprint locally`
option. The fingerprint must match the current record's base branch and reviewed head. If only the
unproven async question tool is available, leave the sprint ready-to-integrate and report the root
blocker; do not run `integrate`.

In automatic-local mode, no new chooser is shown, but the hook still proves the root caller. After
the required choice/proof, run:

```sh
devteam sprint-run intent --path <root> <run> <sprint> --kind merge --key <merge-key> --json
devteam sprint-run integrate --path <root> <run> <sprint> --key <merge-key> --json
```

Integration is fast-forward-only and accepts only the reviewed head. Its response recomputes the
ready frontier. Dispatch newly ready work immediately, subject to capacity and conflicts.

## 5. Bounded wait, completion and cancellation

Between native events, request one bounded scheduler signal; this is not a polling loop:

```sh
devteam sprint-run wait --path <root> <run> --json
```

The response includes `ready`, `active`, `complete`, and `record`. `complete` can mean work is
blocked rather than successful, so inspect every sprint state before finishing.

Once no sprint is active or undispatched, close the record:

```sh
devteam sprint-run finish --path <root> <run> --json
```

When the user cancels, preserve existing commits/worktrees and revoke unused orchestration work:

```sh
devteam sprint-run cancel --path <root> <run> --json
```

To cancel only one sprint while preserving independent work, use the sole scoped form:

```sh
devteam sprint-run cancel --path <root> <run> --sprint <sprint> --json
```

## 6. Failure and recovery rules

| Failure | Required response |
|---|---|
| `prepare`: no trusted parent claim / manifest mismatch | Do not retry blindly. Recompute the manifest; ask the single execution choice again only when the claim expired or approved semantics changed. |
| graph errors or approval revision drift | Stop dispatch. Return to scope/backlog approval; status/timestamp-only edits do not cause this drift. |
| `attach`: no verified fork | Keep the same fork intent/key. Reconcile bounded `wait_threads`, successful `read_thread`, rollout lineage and hook receipt; never fork again. |
| hook receipt absent, checkout mismatch, or `admit` refused | Block the sprint and report one root blocker. Never ask the child for mode/strategy or start ordinary attended execution. |
| `record-run` refused | Verify the child started from the admitted session/worktree and use its actual run/admission ids. Do not invent ids. |
| failed quality | Keep the sprint blocked; apply in-scope fixes in its child and review a new exact head. |
| `base_changed` or non-fast-forward integration | Rebase using the repository rule, rerun affected tests/reviews, record the new reviewed head, then retry with the same merge key. |
| interrupted receipt after a successful action | Read `status`; replay the exact action with the same operation key. The adapter reconciles idempotently. |
| expired orchestration budget | Preserve work. Report to root and obtain a new bounded root decision; never extend it from preferences or prompt text. |

There is no `resume` action. Recovery is `status` plus exact resource reconciliation and replay with
the same idempotency keys. The hook-owned parent Stop/prime path uses the exact live grant and bounded
no-progress counters; it continues immediate dispatch or terminal reconciliation, but lets the root
stop while children are active. The agent uses the public bounded `wait` result and never invokes the
hook-only Stop/prime modes directly.
