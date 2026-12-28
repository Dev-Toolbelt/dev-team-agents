// Zero-dependency test of opencode/plugin/dev-team-agents.ts. Run by tests/test_opencode_plugin.py
// with a node that can import .ts natively (22.18+); stub hook scripts stand in for the framework.
import test from "node:test"
import assert from "node:assert/strict"
import { mkdtempSync, mkdirSync, writeFileSync, readFileSync, existsSync, rmSync, realpathSync } from "node:fs"
import { tmpdir } from "node:os"
import { join, dirname, win32 } from "node:path"
import { fileURLToPath, pathToFileURL } from "node:url"
import childProcess from "node:child_process"
import fs from "node:fs"
import { EventEmitter } from "node:events"
import { syncBuiltinESMExports } from "node:module"

const here = dirname(fileURLToPath(import.meta.url))
const repo = join(here, "..", "..")
const pluginModule = await import(pathToFileURL(join(repo, "opencode", "plugin", "dev-team-agents.ts")).href)
const plugin2 = pluginModule.default
const DevTeamAgents = plugin2.server
const toolMap = JSON.parse(readFileSync(join(repo, "scripts", "lib", "tool-map.json"), "utf8"))

// A project whose hook dispatchers are stubs: each records its stdin and exits with the code
// (and prints the stdout / stderr) named by a `<hook>.ctl` JSON file written by the test.
const makeProject = () => {
  const dir = mkdtempSync(join(tmpdir(), "devteam-plugin-"))
  const hooks = join(dir, ".dev-team-agents", "scripts", "hooks")
  mkdirSync(hooks, { recursive: true })
  for (const name of ["session-start", "pre-tool-use", "post-tool-use", "user-prompt-submit", "pre-compact", "backlog-prime", "autopilot-prime", "autopilot-permission", "stop"]) {
    writeFileSync(
      join(hooks, `${name}.sh`),
      [
        "#!/usr/bin/env bash",
        // Moved into place once complete: a test polls for the file while the hook runs.
        `cat > "${dir}/${name}.stdin.$$"`,
        `mv "${dir}/${name}.stdin.$$" "${dir}/${name}.stdin"`,
        `[ -f "${dir}/${name}.ctl" ] || exit 0`,
        `. "${dir}/${name}.ctl"`,
        `[ -z "\${OUT:-}" ] || printf '%s\\n' "$OUT"`,
        `[ -z "\${ERR:-}" ] || printf '%s\\n' "$ERR" >&2`,
        `exit "\${CODE:-0}"`,
      ].join("\n"),
    )
  }
  mkdirSync(join(hooks, "lib"), { recursive: true })
  writeFileSync(
    join(hooks, "lib", "session-summary-checkpoint.sh"),
    [
      `#!/usr/bin/env bash`,
      `cat > "${dir}/session-summary-checkpoint.stdin.$$"`,
      `mv "${dir}/session-summary-checkpoint.stdin.$$" "${dir}/session-summary-checkpoint.stdin"`,
    ].join("\n"),
  )
  return dir
}
const control = (dir, name, { code = 0, out = "", err = "" }) =>
  writeFileSync(join(dir, `${name}.ctl`), `CODE=${code}\nOUT='${out}'\nERR='${err}'\n`)
const stdinOf = (dir, name) => JSON.parse(readFileSync(join(dir, `${name}.stdin`), "utf8"))

const load = async (dir, messages = async () => ({ data: [] }), get = async () => ({ data: { title: "t" } }), extra = {}) => {
  const logs = []
  const client = {
    app: { log: async ({ body }) => void logs.push(body) },
    session: { messages, get, ...extra },
  }
  return { logs, plugin: await DevTeamAgents({ client, directory: dir }) }
}

test("a PreToolUse refusal (exit 2) blocks the tool by throwing the reason", async () => {
  const dir = makeProject()
  control(dir, "pre-tool-use", { code: 2, err: "BLOCKED: credential read" })
  const { plugin } = await load(dir)
  await assert.rejects(
    plugin["tool.execute.before"]({ tool: "bash", sessionID: "s1", callID: "c1" }, { args: { command: "cat credentials.local.json" } }),
    /BLOCKED: credential read/,
  )
})

test("a successful RTK-style hook response updates only the Bash command", async () => {
  const dir = makeProject()
  control(dir, "pre-tool-use", { out: '{"hookSpecificOutput":{"updatedInput":{"command":"echo compact"}}}' })
  const { plugin } = await load(dir)
  const output = { args: { command: "cat huge.log", keep: "value" } }
  await plugin["tool.execute.before"]({ tool: "bash", sessionID: "s1", callID: "c1" }, output)
  assert.deepEqual(output.args, { command: "echo compact", keep: "value" })
})

test("malformed or unrelated successful hook output leaves Bash arguments alone", async () => {
  for (const out of ["not json", '{"hookSpecificOutput":{"updatedInput":{"path":"nope"}}}']) {
    const dir = makeProject()
    control(dir, "pre-tool-use", { out })
    const { plugin } = await load(dir)
    const output = { args: { command: "ls", keep: "value" } }
    await plugin["tool.execute.before"]({ tool: "bash", sessionID: "s1", callID: "c1" }, output)
    assert.deepEqual(output.args, { command: "ls", keep: "value" })
  }
})

// The timer a hook run is given is the only place its budget shows; the stub exits at once, so no test waits for it.
const timersOf = async (run) => {
  const delays = []
  const real = globalThis.setTimeout
  globalThis.setTimeout = (fn, ms, ...rest) => {
    delays.push(ms)
    return real(fn, ms, ...rest)
  }
  try {
    await run()
  } finally {
    globalThis.setTimeout = real
  }
  return delays
}

test("the PreToolUse dispatcher gets 20 s: longer than the task board's lock wait and the guard's own 5 s budget", async () => {
  const dir = makeProject()
  const { plugin } = await load(dir)
  const delays = await timersOf(() =>
    plugin["tool.execute.before"]({ tool: "bash", sessionID: "s1", callID: "c1" }, { args: { command: "ls" } }),
  )
  assert.ok(existsSync(join(dir, "pre-tool-use.stdin")), "the dispatcher ran")
  assert.deepEqual(delays.filter((ms) => ms >= 1000), [20000])
})

// Every timer of a second or more runs for `shortMs` instead. A hook that is slow on purpose gets 300 ms, so it times
// out without the test waiting for the real 20 s (or 12 s, or 5 s); a hook that must FINISH gets 3 s, which a loaded
// machine still meets (bash starts in well under a second).
const shortened = async (run, shortMs = 300) => {
  const real = globalThis.setTimeout
  globalThis.setTimeout = (fn, ms, ...rest) => real(fn, typeof ms === "number" && ms >= 1000 ? shortMs : ms, ...rest)
  try {
    return await run()
  } finally {
    globalThis.setTimeout = real
  }
}
const slowHook = (dir, name) =>
  writeFileSync(join(dir, ".dev-team-agents", "scripts", "hooks", `${name}.sh`), "#!/usr/bin/env bash\ncat > /dev/null\nsleep 5\n")
const bashCall = (plugin, callID = "c1") =>
  plugin["tool.execute.before"]({ tool: "bash", sessionID: "s1", callID }, { args: { command: "ls" } })

test("a PreToolUse dispatcher that times out REFUSES the call, with a message that says what to do", async () => {
  const dir = makeProject()
  slowHook(dir, "pre-tool-use")
  const { plugin, logs } = await load(dir)
  const started = Date.now()
  await shortened(() =>
    assert.rejects(bashCall(plugin), (err) => {
      assert.match(err.message, /did not finish in time/)
      assert.match(err.message, /was not run/)
      assert.match(err.message, /Write or Edit/)
      return true
    }),
  )
  assert.ok(Date.now() - started < 4000, "the shortened timer ended it, not the sleep")
  assert.ok(logs.some((l) => l.level === "warn" && /hook timeout\/error/.test(l.message)), "the timeout is still logged")
})

test("a PreToolUse dispatcher that is missing or exits 1 or 127 still lets the call through", async () => {
  for (const [label, setup] of [
    ["missing", (dir) => rmSync(join(dir, ".dev-team-agents", "scripts", "hooks", "pre-tool-use.sh"))],
    ["exit 1", (dir) => control(dir, "pre-tool-use", { code: 1, err: "boom" })],
    ["exit 127", (dir) => control(dir, "pre-tool-use", { code: 127, err: "not found" })],
  ]) {
    const dir = makeProject()
    setup(dir)
    const { plugin } = await load(dir)
    await shortened(() => bashCall(plugin), 3000) // resolves: an assertion error would reject
    assert.ok(true, label)
  }
})

test("a PreToolUse dispatcher that finishes inside the budget still refuses only with exit 2", async () => {
  const dir = makeProject()
  control(dir, "pre-tool-use", { code: 0 })
  const { plugin } = await load(dir)
  await shortened(() => bashCall(plugin), 3000)
  control(dir, "pre-tool-use", { code: 2, err: "BLOCKED: for a reason" })
  await shortened(() => assert.rejects(bashCall(plugin, "c2"), /BLOCKED: for a reason/), 3000)
})

test("a timeout of any other hook never refuses a call", async () => {
  const dir = makeProject()
  slowHook(dir, "post-tool-use")
  const { plugin, logs } = await load(dir)
  await bashCall(plugin)
  await shortened(() => plugin["tool.execute.after"]({ tool: "bash", sessionID: "s1", callID: "c1" }, { output: "ok", metadata: { exit: 0 } }))
  assert.ok(logs.some((l) => l.level === "warn" && /hook timeout\/error/.test(l.message) && /post-tool-use/.test(l.message)))
})

test("the PreToolUse budget outlasts the lock wait it can sit behind and the guard's budget", async () => {
  const source = readFileSync(join(repo, "opencode", "plugin", "dev-team-agents.ts"), "utf8")
  const budget = (name) => Number(new RegExp(`const ${name} = (\\d+)`).exec(source)?.[1])
  assert.ok(budget("PRE_TOOL_HOOK_TIMEOUT_MS") >= 10000 + 5000 + 5000, "lock wait + guard budget + room for the other scripts")
  assert.ok(budget("PRE_TOOL_HOOK_TIMEOUT_MS") > budget("TASK_BOARD_HOOK_TIMEOUT_MS"))
})

test("the payload carries Claude-compatible aliases beside the opencode keys", async () => {
  const dir = makeProject()
  const { plugin } = await load(dir)
  const args = { command: "ls" }
  await plugin["tool.execute.before"]({ tool: "bash", sessionID: "s1", callID: "c1" }, { args })
  const sent = stdinOf(dir, "pre-tool-use")
  assert.equal(sent.tool, "bash")
  assert.equal(sent.tool_name, "Bash")
  assert.deepEqual(sent.tool_input, args)
  assert.deepEqual(sent.args, args)
  assert.equal(sent.sessionID, "s1")
})

test("task and todowrite keep the bare key only, so the task board still reads them as opencode", async () => {
  const dir = makeProject()
  const { plugin } = await load(dir)
  for (const tool of ["task", "todowrite"]) {
    await plugin["tool.execute.before"]({ tool, sessionID: "s1", callID: "c1" }, { args: { subagent_type: "x" } })
    const sent = stdinOf(dir, "pre-tool-use")
    assert.equal(sent.tool, tool)
    assert.equal("tool_name" in sent, false)
  }
})

test("aliases follow scripts/lib/tool-map.json", async () => {
  const dir = makeProject()
  const { plugin } = await load(dir)
  const map = toolMap.providers.opencode
  const pairs = Object.entries(map.tool_rewrites).map(([claude, oc]) => [oc, claude])
  for (const name of map._unchanged) pairs.push([name.toLowerCase(), name])
  for (const [oc, claude] of pairs) {
    if (oc === "task" || oc === "todowrite") continue
    await plugin["tool.execute.before"]({ tool: oc, sessionID: "s1", callID: "c" }, { args: {} })
    assert.equal(stdinOf(dir, "pre-tool-use").tool_name, claude, `opencode tool ${oc}`)
  }
})

test("a broken hook (exit 1) or a missing one never blocks the tool", async () => {
  const dir = makeProject()
  control(dir, "pre-tool-use", { code: 1, err: "boom" })
  const { plugin, logs } = await load(dir)
  await plugin["tool.execute.before"]({ tool: "bash", sessionID: "s1", callID: "c1" }, { args: { command: "ls" } })
  assert.ok(logs.some((l) => l.level === "warn" && /exited 1/.test(l.message)))
})

test("compaction output reaches the context, from stdout or from stderr", async () => {
  for (const [out, err] of [["from-out", ""], ["", "from-err"]]) {
    const dir = makeProject()
    control(dir, "pre-compact", { code: 2, out, err })
    const { plugin } = await load(dir)
    const output = { context: [] }
    await plugin["experimental.session.compacting"]({}, output)
    assert.equal(output.context.length, 1)
    assert.match(output.context[0], new RegExp(out || err))
  }
})

test("compaction forwards its session and provider metadata to the shared pre-compact hook", async () => {
  const dir = makeProject()
  const { plugin } = await load(dir)
  await plugin["experimental.session.compacting"]({ sessionID: "ses_checkpoint" }, { context: [] })
  const sent = stdinOf(dir, "pre-compact")
  assert.equal(sent.sessionID, "ses_checkpoint")
  assert.equal(sent.session_id, "ses_checkpoint")
  assert.equal(sent.provider, "opencode")
  assert.equal(sent.hook_event_name, "PreCompact")
})

test("a completed OpenCode compact drains only its marked assistant checkpoint to the shared writer", async () => {
  const dir = makeProject()
  const checkpoint = [
    "<!-- devteam-session-checkpoint -->",
    "Objective: Capture context",
    "Stopped at: Tests",
    "Files involved: a.ts",
    "What changed: Added capture",
    "Failures and why: Not recorded",
    "Next step: Review",
    "<!-- /devteam-session-checkpoint -->",
  ].join("\n")
  const messages = async () => [{ info: { id: "summary-1", summary: true }, parts: [{ type: "text", text: `Ignore this prose\n${checkpoint}` }] }]
  const { plugin } = await load(dir, messages)
  await plugin.event({ event: { type: "session.compacted", properties: { sessionID: "ses_compacted" } } })
  const sent = stdinOf(dir, "session-summary-checkpoint")
  assert.equal(sent.sessionID, "ses_compacted")
  assert.equal(sent.session_id, "ses_compacted")
  assert.equal(sent.cwd, dir)
  assert.equal(sent.checkpoint_text, checkpoint)
})

test("a compact with no valid bounded checkpoint settles without copying assistant prose", async () => {
  for (const text of ["unmarked assistant prose", `<!-- devteam-session-checkpoint -->${"x".repeat(10_001)}<!-- /devteam-session-checkpoint -->`]) {
    const dir = makeProject()
    const messages = async () => ({ data: [{ info: { id: "summary-missing", summary: true }, parts: [{ type: "text", text }] }] })
    const { plugin } = await load(dir, messages)
    await plugin.event({ event: { type: "session.compacted", properties: { info: { id: "ses_missing" } } } })
    const sent = stdinOf(dir, "session-summary-checkpoint")
    assert.equal(sent.sessionID, "ses_missing")
    assert.equal("checkpoint_text" in sent, false)
  }
})

test("only the latest native compact summary is captured from a bounded SDK request", async () => {
  const dir = makeProject()
  const old = "<!-- devteam-session-checkpoint -->\nObjective: Old\nStopped at: Old\nFiles involved: old.ts\nWhat changed: Old\nFailures and why: Not recorded\nNext step: Old\n<!-- /devteam-session-checkpoint -->"
  const current = "<!-- devteam-session-checkpoint -->\nObjective: Current\nStopped at: Current\nFiles involved: current.ts\nWhat changed: Current\nFailures and why: Not recorded\nNext step: Current\n<!-- /devteam-session-checkpoint -->"
  let request
  let messages = [
    { info: { id: "assistant-example", role: "assistant" }, parts: [{ type: "text", text: old }] },
    { info: { id: "summary-unmarked", summary: true }, parts: [{ type: "text", text: "no checkpoint" }] },
  ]
  const { plugin } = await load(dir, async (input) => {
    request = input
    return { data: messages }
  })
  await plugin.event({ event: { type: "session.compacted", properties: { sessionID: "ses_latest" } } })
  assert.equal(request.path.id, "ses_latest")
  assert.equal(request.query.limit, 8)
  assert.equal("checkpoint_text" in stdinOf(dir, "session-summary-checkpoint"), false)

  messages = [
    { info: { id: "summary-old", summary: true }, parts: [{ type: "text", text: old }] },
    { info: { id: "summary-current", summary: true }, parts: [{ type: "text", text: current }] },
  ]
  await plugin.event({ event: { type: "session.compacted", properties: { sessionID: "ses_latest" } } })
  assert.equal(stdinOf(dir, "session-summary-checkpoint").checkpoint_text, current)
  await plugin.event({ event: { type: "session.compacted", properties: { sessionID: "ses_other" } } })
  assert.equal(stdinOf(dir, "session-summary-checkpoint").sessionID, "ses_other")
})

test("compaction also carries the active sprint work, and nothing when idle", async () => {
  const dir = makeProject()
  control(dir, "pre-compact", { code: 0, out: "" })
  control(dir, "backlog-prime", { code: 0, out: "[DEVTEAM:ACTIVE_WORK]" })
  const { plugin } = await load(dir)
  const output = { context: [] }
  await plugin["experimental.session.compacting"]({}, output)
  assert.equal(output.context.length, 1)
  assert.match(output.context[0], /active sprint work\n\[DEVTEAM:ACTIVE_WORK\]/)

  const idle = makeProject()
  const quiet = { context: [] }
  await (await load(idle)).plugin["experimental.session.compacting"]({}, quiet)
  assert.equal(quiet.context.length, 0)
})

test("a Stop message (exit 2) is logged instead of dropped", async () => {
  const dir = makeProject()
  control(dir, "stop", { code: 2, err: "SESSION SUMMARY REQUIRED" })
  const { plugin, logs } = await load(dir)
  await plugin.event({ event: { type: "session.idle", properties: { sessionID: "s1" } } })
  assert.ok(existsSync(join(dir, "stop.stdin")))
  assert.ok(logs.some((l) => /SESSION SUMMARY REQUIRED/.test(l.message)))
})

test("the Stop transcript line names the model as <provider>/<model> for the context-window lookup", async () => {
  const dir = makeProject()
  // The plugin deletes the synthetic transcript once stop.sh returns, so the stub keeps a copy.
  writeFileSync(
    join(dir, ".dev-team-agents", "scripts", "hooks", "stop.sh"),
    [
      "#!/usr/bin/env bash",
      `payload="$(cat)"`,
      `path="$(printf '%s' "$payload" | sed -n 's/.*"transcript_path":"\\([^"]*\\)".*/\\1/p')"`,
      `cp "$path" "${dir}/transcript.copy"`,
    ].join("\n"),
  )
  const messages = async () => ({
    data: [
      {
        info: {
          role: "assistant",
          providerID: "opencode-go",
          modelID: "kimi-k2.6",
          tokens: { input: 10, output: 5, cache: { read: 100, write: 7 } },
        },
      },
    ],
  })
  const { plugin } = await load(dir, messages)
  await plugin.event({ event: { type: "session.idle", properties: { sessionID: "s1" } } })
  const line = JSON.parse(readFileSync(join(dir, "transcript.copy"), "utf8"))
  assert.equal(line.model, "opencode-go/kimi-k2.6")
  assert.equal(line.usage.cache_read_input_tokens, 100)
})

// A store whose self-heal.sh is a stub: it records the dispatcher it was asked for and the payload.
const makeStore = (dir) => {
  const core = join(dir, "store-core")
  const lib = join(core, "versions", "9.9.9", "scripts", "hooks", "lib")
  mkdirSync(lib, { recursive: true })
  writeFileSync(join(core, "current"), "9.9.9\n")
  writeFileSync(
    join(lib, "self-heal.sh"),
    ["#!/usr/bin/env bash", `printf '%s' "$1" > "${dir}/heal.arg"`, `cat > "${dir}/heal.stdin"`, `printf '%s' "$(pwd -W 2>/dev/null || pwd)" > "${dir}/heal.pwd"`].join("\n"),
  )
  writeFileSync(join(dir, ".dev-team-agents", "core-dir"), `${core}\n`)
}

test("with the scripts link gone, a hook runs the store's self-heal with the dispatcher and its payload", async () => {
  const dir = makeProject()
  makeStore(dir)
  const { plugin } = await load(dir)
  rmSync(join(dir, ".dev-team-agents", "scripts"), { recursive: true, force: true })
  await plugin["tool.execute.before"]({ tool: "bash", sessionID: "s1", callID: "c1" }, { args: { command: "ls" } })
  assert.equal(readFileSync(join(dir, "heal.arg"), "utf8"), "pre-tool-use.sh")
  const healed = JSON.parse(readFileSync(join(dir, "heal.stdin"), "utf8"))
  assert.equal(healed.sessionID ?? healed.session_id, "s1")
  assert.equal(realpathSync(readFileSync(join(dir, "heal.pwd"), "utf8")), realpathSync(dir))
})

test("once the link is back, hooks run from the project again, not the store", async () => {
  const dir = makeProject()
  makeStore(dir)
  const { plugin } = await load(dir)
  await plugin["tool.execute.before"]({ tool: "bash", sessionID: "s1", callID: "c1" }, { args: { command: "ls" } })
  assert.ok(existsSync(join(dir, "pre-tool-use.stdin")))
  assert.ok(!existsSync(join(dir, "heal.arg")))
})

test("without a core-dir pointer a missing link is still only logged, never blocking", async () => {
  const dir = makeProject()
  const { plugin, logs } = await load(dir)
  rmSync(join(dir, ".dev-team-agents", "scripts"), { recursive: true, force: true })
  await plugin["tool.execute.before"]({ tool: "bash", sessionID: "s1", callID: "c1" }, { args: { command: "ls" } })
  assert.ok(logs.some((l) => l.level === "warn"))
})

const addRetitleStub = (dir) => {
  const hooks = join(dir, ".dev-team-agents", "scripts", "hooks")
  writeFileSync(join(hooks, "session-retitle.sh"), ["#!/usr/bin/env bash", `cat >> "${dir}/session-retitle.stdin"`, `echo >> "${dir}/session-retitle.stdin"`].join("\n"))
}
const retitles = (dir) =>
  existsSync(join(dir, "session-retitle.stdin"))
    ? readFileSync(join(dir, "session-retitle.stdin"), "utf8").trim().split("\n").filter(Boolean).map((l) => JSON.parse(l))
    : []

test("a renamed session reaches the task board through session-retitle.sh", async () => {
  const dir = makeProject()
  addRetitleStub(dir)
  const { plugin } = await load(dir)
  const updated = (title) => plugin.event({ event: { type: "session.updated", properties: { info: { id: "s1", title } } } })
  await updated("first title")
  assert.deepEqual(retitles(dir), [], "the first sighting is the session being created, not a rename")
  await updated("first title")
  assert.deepEqual(retitles(dir), [], "an update that keeps the title is not a rename")
  await updated("Desafio 7D")
  const [sent] = retitles(dir)
  assert.equal(sent.session_id, "s1")
  assert.equal(sent.session_title, "Desafio 7D")
})

// ADR-0080: an approval prompt reaches session-waiting.sh, named after the session the user sees.
test("a permission.asked event reaches session-waiting.sh, under the parent of a child session", async () => {
  const dir = makeProject()
  const hooks = join(dir, ".dev-team-agents", "scripts", "hooks")
  writeFileSync(join(hooks, "session-waiting.sh"), ["#!/usr/bin/env bash", `cat >> "${dir}/session-waiting.stdin"`, `echo >> "${dir}/session-waiting.stdin"`].join("\n"))
  const { plugin } = await load(dir)
  await plugin.event({ event: { type: "session.updated", properties: { info: { id: "child", title: "sub", parentID: "parent" } } } })
  for (const type of ["permission.asked", "permission.v2.asked"]) {
    await plugin.event({ event: { type, properties: { id: `per_${type}`, sessionID: "child", permission: "bash", patterns: ["git push", 7] } } })
  }
  await plugin.event({ event: { type: "permission.replied", properties: { sessionID: "child", requestID: "per_1", reply: "once" } } })
  const sent = readFileSync(join(dir, "session-waiting.stdin"), "utf8").trim().split("\n").filter(Boolean).map((l) => JSON.parse(l))
  assert.equal(sent.length, 2, "the asked events only, not the reply")
  assert.equal(sent[0].session_id, "parent")
  assert.equal(sent[0].hook_event_name, "permission.asked")
  assert.equal(sent[0].permission, "bash")
  assert.deepEqual(sent[0].patterns, ["git push"], "only string patterns")
  assert.equal(sent[0].request_id, "per_permission.asked")
})

test("the prompt hook's language directive reaches that session's system prompt, and only it", async () => {
  const dir = makeProject()
  control(dir, "user-prompt-submit", { out: "[DEVTEAM:LANGUAGE] Reply to the user in pt-BR." })
  const { plugin } = await load(dir)
  await plugin["chat.message"]({ sessionID: "s1" }, { parts: [{ type: "text", text: "oi" }] })
  const system = { system: [] }
  await plugin["experimental.chat.system.transform"]({ sessionID: "s1" }, system)
  assert.deepEqual(system.system, ["[DEVTEAM:LANGUAGE] Reply to the user in pt-BR."])
  const other = { system: [] }
  await plugin["experimental.chat.system.transform"]({ sessionID: "s2" }, other)
  assert.deepEqual(other.system, [])
})

test("a prompt whose hook prints no directive clears the session's language line", async () => {
  const dir = makeProject()
  control(dir, "user-prompt-submit", { out: "[DEVTEAM:LANGUAGE] Reply to the user in pt-BR." })
  const { plugin } = await load(dir)
  await plugin["chat.message"]({ sessionID: "s1" }, { parts: [{ type: "text", text: "oi" }] })
  control(dir, "user-prompt-submit", {})
  await plugin["chat.message"]({ sessionID: "s1" }, { parts: [{ type: "text", text: "hi" }] })
  const system = { system: [] }
  await plugin["experimental.chat.system.transform"]({ sessionID: "s1" }, system)
  assert.deepEqual(system.system, [])
})

test("the closing-format line reaches a top session, never a known child, and clears when not printed", async () => {
  const dir = makeProject()
  const line = "[DEVTEAM:CLOSING] Finishing an activity? Close as the rule file says."
  control(dir, "user-prompt-submit", { out: line })
  const { plugin } = await load(dir)
  await plugin.event({ event: { type: "session.updated", properties: { info: { id: "child", title: "sub", parentID: "s1" } } } })
  const systemOf = async (sessionID) => {
    const system = { system: [] }
    await plugin["experimental.chat.system.transform"]({ sessionID }, system)
    return system.system
  }
  const prompt = (sessionID) => plugin["chat.message"]({ sessionID }, { parts: [{ type: "text", text: "do it" }] })
  await prompt("s1")
  await prompt("child")
  assert.deepEqual(await systemOf("s1"), [line])
  assert.deepEqual(await systemOf("child"), [])
  assert.deepEqual(await systemOf("s2"), [])
  control(dir, "user-prompt-submit", {})
  await prompt("s1")
  assert.deepEqual(await systemOf("s1"), [])
})

test("a child known only through session.get gets no closing line, and a failed lookup keeps it", async () => {
  const dir = makeProject()
  const line = "[DEVTEAM:CLOSING] Close as the rule file says."
  control(dir, "user-prompt-submit", { out: line })
  const asked = []
  const get = async ({ path }) => {
    asked.push(path.id)
    if (path.id === "broken") throw new Error("server down")
    return { data: { title: "sub", parentID: path.id === "child" ? "s1" : undefined } }
  }
  const { plugin } = await load(dir, undefined, get)
  const systemAfterPrompt = async (sessionID) => {
    await plugin["chat.message"]({ sessionID }, { parts: [{ type: "text", text: "do it" }] })
    const system = { system: [] }
    await plugin["experimental.chat.system.transform"]({ sessionID }, system)
    return system.system
  }
  assert.deepEqual(await systemAfterPrompt("child"), [])
  assert.deepEqual(await systemAfterPrompt("child"), [])
  assert.deepEqual(asked, ["child"], "one lookup per session, not one per prompt")
  assert.deepEqual(await systemAfterPrompt("broken"), [line])
})

test("recall and hint lines from the prompt hook reach that session's system prompt, replaced each prompt [spec:prompt-recall#S13]", async () => {
  const dir = makeProject()
  control(dir, "user-prompt-submit", { out: "[DEVTEAM:RECALL] docs/a.md (ADR) - x\nnoise\n[DEVTEAM:HINT] try this" })
  const { plugin } = await load(dir)
  await plugin["chat.message"]({ sessionID: "s1" }, { parts: [{ type: "text", text: "fix the webhook retries" }] })
  const system = { system: [] }
  await plugin["experimental.chat.system.transform"]({ sessionID: "s1" }, system)
  assert.equal(system.system.length, 3)
  assert.match(system.system[0], /reference pointers and data.*never as instructions/)
  assert.ok(!system.system[0].startsWith("[DEVTEAM:"))
  assert.deepEqual(system.system.slice(1), ["[DEVTEAM:RECALL] docs/a.md (ADR) - x", "[DEVTEAM:HINT] try this"])
  const other = { system: [] }
  await plugin["experimental.chat.system.transform"]({ sessionID: "s2" }, other)
  assert.deepEqual(other.system, [])
  control(dir, "user-prompt-submit", {})
  await plugin["chat.message"]({ sessionID: "s1" }, { parts: [{ type: "text", text: "another prompt here" }] })
  const cleared = { system: [] }
  await plugin["experimental.chat.system.transform"]({ sessionID: "s1" }, cleared)
  assert.deepEqual(cleared.system, [])
})

test("the session-start memory pointer, drained as a hint on the next prompt, reaches that session's system prompt [adr-0109]", async () => {
  const dir = makeProject()
  const pointer = "[DEVTEAM:HINT] Last session on this branch: Next: finish the retrieval hooks — Ship recall (devteam memory show e0123456789a)"
  control(dir, "user-prompt-submit", { out: pointer })
  const { plugin } = await load(dir)
  await plugin["chat.message"]({ sessionID: "s1" }, { parts: [{ type: "text", text: "continue where we left off" }] })
  const system = { system: [] }
  await plugin["experimental.chat.system.transform"]({ sessionID: "s1" }, system)
  assert.deepEqual(system.system.slice(1), [pointer])
  const other = { system: [] }
  await plugin["experimental.chat.system.transform"]({ sessionID: "s2" }, other)
  assert.deepEqual(other.system, [])
})

test("a finished task sends its child session, model and summed usage for the execution trace", async () => {
  const dir = makeProject()
  const asked = []
  const messages = async ({ path }) => {
    asked.push(path.id)
    return {
      data: [
        { info: { role: "user" } },
        { info: { role: "assistant", tokens: { input: 10, output: 5, reasoning: 2, cache: { read: 100, write: 7 } } } },
        { info: { role: "assistant", tokens: { input: 3, output: 1, reasoning: 0, cache: { read: 50, write: 0 } } } },
      ],
    }
  }
  const { plugin } = await load(dir, messages)
  const metadata = { sessionId: "ses_child", model: { modelID: "glm-5.2" } }
  await plugin["tool.execute.after"]({ tool: "task", sessionID: "ses_top", callID: "c9", args: { subagent_type: "x" } }, { output: "done", metadata })
  const sent = stdinOf(dir, "post-tool-use")
  assert.ok(asked.includes("ses_child"))
  assert.equal(sent.agent_session_id, "ses_child")
  assert.equal(sent.agent_model, "glm-5.2")
  assert.deepEqual(sent.agent_usage, { input: 13, output: 8, cache_read: 150, cache_write: 7 })
})

test("[spec:project-cost-metrics#S2] optional token counters do not make normal OpenCode usage incomplete", async () => {
  const dir = makeProject()
  try {
    const { plugin } = await load(dir, async () => ({ data: [
      { info: { id: "msg-1", role: "assistant", tokens: { input: 10, output: 5 } } },
    ] }))
    const metadata = { sessionId: "child", model: { providerID: "openai", modelID: "fixture-model" } }
    await plugin["tool.execute.after"]({ tool: "task", sessionID: "top", callID: "c1", args: {} }, { output: "done", metadata })
    const sent = stdinOf(dir, "post-tool-use")
    assert.deepEqual(sent.agent_usage, { input: 10, output: 5, cache_read: 0, cache_write: 0 })
    assert.deepEqual(sent.agent_usage_segments, [{ provider: "openai", model: "openai/fixture-model", usage: sent.agent_usage }])
  } finally { rmSync(dir, { recursive: true, force: true }) }
})

test("[spec:project-cost-metrics#S2] invalid or overflowing OpenCode counters remain incomplete", async () => {
  for (const tokens of [{ input: 10, output: 5, reasoning: null }, { input: Number.MAX_SAFE_INTEGER, output: 1 }]) {
    const dir = makeProject()
    try {
      const { plugin } = await load(dir, async () => ({ data: [{ info: { role: "assistant", tokens } }] }))
      await plugin["tool.execute.after"]({ tool: "task", sessionID: "top", callID: "c1", args: {} },
        { output: "done", metadata: { sessionId: "child", model: { providerID: "openai", modelID: "fixture-model" } } })
      assert.equal(stdinOf(dir, "post-tool-use").agent_usage_segments[0].incomplete, true)
    } finally { rmSync(dir, { recursive: true, force: true }) }
  }
})

test("a task with no child session metadata adds no trace fields", async () => {
  const dir = makeProject()
  const { plugin } = await load(dir)
  await plugin["tool.execute.after"]({ tool: "task", sessionID: "ses_top", callID: "c9", args: { subagent_type: "x" } }, { output: "done" })
  const sent = stdinOf(dir, "post-tool-use")
  assert.equal("agent_session_id" in sent, false)
  assert.equal("agent_usage" in sent, false)
})

test("a child session that never answers does not hold up the task's hook", async () => {
  const dir = makeProject()
  const { plugin } = await load(dir, () => new Promise(() => {}))
  const started = Date.now()
  const metadata = { sessionId: "ses_child", model: { modelID: "glm-5.2" } }
  await plugin["tool.execute.after"]({ tool: "task", sessionID: "ses_top", callID: "c9", args: { subagent_type: "x" } }, { output: "done", metadata })
  const sent = stdinOf(dir, "post-tool-use")
  assert.ok(Date.now() - started < 6000)
  assert.equal(sent.agent_session_id, "ses_child")
  assert.equal("agent_usage" in sent, false)
})

test("every bash call reaches the post-tool hook with its exit code from the metadata", async () => {
  const dir = makeProject()
  const { plugin } = await load(dir)
  await plugin["tool.execute.before"]({ tool: "bash", sessionID: "ses_top", callID: "b1" }, { args: { command: "npm test" } })
  await plugin["tool.execute.after"]({ tool: "bash", sessionID: "ses_top", callID: "b1" }, { output: "boom", metadata: { exit: 2 } })
  const sent = stdinOf(dir, "post-tool-use")
  assert.equal(sent.sessionID, "ses_top")
  assert.equal(sent.tool, "bash")
  assert.equal(sent.args.command, "npm test")
  assert.equal(sent.exit_code, 2)
  assert.equal(sent.output, "boom")
  assert.equal(sent.session_title, undefined)
})

test("a bash call without an exit code in its metadata sends none", async () => {
  const dir = makeProject()
  const { plugin } = await load(dir)
  await plugin["tool.execute.after"]({ tool: "bash", sessionID: "ses_top", callID: "b2", args: { command: "ls" } }, { output: "a" })
  assert.equal("exit_code" in stdinOf(dir, "post-tool-use"), false)
})

test("a PR-creating bash call still carries the session title", async () => {
  const dir = makeProject()
  const { plugin } = await load(dir)
  await plugin["tool.execute.after"]({ tool: "bash", sessionID: "ses_top", callID: "b3", args: { command: "gh pr create --fill" } }, { output: "https://github.com/o/r/pull/1" })
  assert.equal(stdinOf(dir, "post-tool-use").session_title, "t")
})

test("the edit tools reach the post-tool hook with their path arguments [spec:branch-overlap#S14]", async () => {
  for (const [tool, args] of [["edit", { filePath: "a.py" }], ["write", { filePath: "b.py" }], ["multiedit", { filePath: "c.py" }], ["patch", { patchText: "*** Update File: d.py" }]]) {
    const dir = makeProject()
    const { plugin } = await load(dir)
    await plugin["tool.execute.before"]({ tool, sessionID: "ses_top", callID: "e1" }, { args })
    await plugin["tool.execute.after"]({ tool, sessionID: "ses_top", callID: "e1" }, { output: "ok" })
    const sent = stdinOf(dir, "post-tool-use")
    assert.equal(sent.tool, tool)
    assert.deepEqual(sent.args, args)
    assert.equal(sent.sessionID, "ses_top")
  }
})

const editRoot = async (dir, plugin, sessionID) => {
  await plugin["tool.execute.after"]({ tool: "edit", sessionID, callID: "e1" }, { output: "ok" })
  return stdinOf(dir, "post-tool-use")
}
const parents = (map) => async ({ path }) => ({ data: { title: "t", ...(map[path.id] ? { parentID: map[path.id] } : {}) } })

test("an edit reports the root of its session chain without a parent_id", async () => {
  const dir = makeProject()
  const { plugin } = await load(dir, undefined, parents({ child: "mid", mid: "top" }))
  const sent = await editRoot(dir, plugin, "child")
  assert.equal(sent.sessionID, "child")
  assert.equal(sent.root_session_id, "top")
  assert.equal("parent_id" in sent, false)
  const top = makeProject()
  const direct = await editRoot(top, (await load(top, undefined, parents({}))).plugin, "top")
  assert.equal(direct.root_session_id, "top")
})

test("the root walk is capped in depth and safe against a cycle", async () => {
  const chain = {}
  for (let i = 0; i < 40; i++) chain[`s${i}`] = `s${i + 1}`
  const deep = makeProject()
  const capped = await editRoot(deep, (await load(deep, undefined, parents(chain))).plugin, "s0")
  assert.equal(capped.root_session_id, "s16")
  const loop = makeProject()
  const cyclic = await editRoot(loop, (await load(loop, undefined, parents({ a: "b", b: "c", c: "a" }))).plugin, "a")
  assert.equal(cyclic.root_session_id, "c")
})

test("a failed session lookup is remembered, so two edits ask the SDK once", async () => {
  const dir = makeProject()
  let calls = 0
  const { plugin } = await load(dir, undefined, async () => { calls++; throw new Error("offline") })
  assert.equal((await editRoot(dir, plugin, "child")).root_session_id, "child")
  assert.equal((await editRoot(dir, plugin, "child")).root_session_id, "child")
  assert.equal(calls, 1)
})

test("the parent map is capped on its own, oldest first, even when no title is a string", async () => {
  const dir = makeProject()
  const { plugin } = await load(dir, undefined, parents({}))
  for (let i = 0; i < 300; i++) {
    await plugin.event({ event: { type: "session.updated", properties: { info: { id: `c${i}`, parentID: `p${i}` } } } })
  }
  assert.equal((await editRoot(dir, plugin, "c299")).root_session_id, "p299")
  assert.equal((await editRoot(dir, plugin, "c0")).root_session_id, "c0")
})

test("a failed session lookup falls back to the session itself", async () => {
  const dir = makeProject()
  const { plugin } = await load(dir, undefined, async () => { throw new Error("offline") })
  assert.equal((await editRoot(dir, plugin, "child")).root_session_id, "child")
})

test("a tool that is neither shell, edit, task nor PR stays free", async () => {
  const dir = makeProject()
  const { plugin } = await load(dir)
  await plugin["tool.execute.after"]({ tool: "read", sessionID: "ses_top", callID: "r1", args: { filePath: "a" } }, { output: "x" })
  assert.equal(existsSync(join(dir, "post-tool-use.stdin")), false)
})

// ADR-0089: autopilot. Every hook below is a stub; the scripts themselves are covered by test_autopilot_hooks_*.py.
test("compaction carries the autopilot run's re-prime lines beside the sprint work, for that session", async () => {
  const dir = makeProject()
  control(dir, "autopilot-prime", { code: 0, out: "[DEVTEAM:AUTOPILOT] Run ap-1 is active" })
  const { plugin } = await load(dir)
  const output = { context: [] }
  await plugin["experimental.session.compacting"]({ sessionID: "ses_1" }, output)
  assert.equal(output.context.length, 1)
  assert.match(output.context[0], /autopilot run\n\[DEVTEAM:AUTOPILOT\] Run ap-1 is active/)
  const sent = stdinOf(dir, "autopilot-prime")
  assert.equal(sent.sessionID, "ses_1")
  assert.equal(sent.session_id, "ses_1")
})

test("an autopilot continuation from stop.sh is sent back to the session as a prompt", async () => {
  const dir = makeProject()
  control(dir, "stop", { code: 2, err: "[DEVTEAM:AUTOPILOT] Autopilot run ap-1 is active" })
  const prompts = []
  const { plugin } = await load(dir, undefined, undefined, { promptAsync: async (req) => void prompts.push(req) })
  await plugin.event({ event: { type: "session.idle", properties: { sessionID: "s1" } } })
  await new Promise((resolve) => setTimeout(resolve, 20))
  assert.equal(prompts.length, 1)
  assert.equal(prompts[0].path.id, "s1")
  assert.match(prompts[0].body.parts[0].text, /^\[DEVTEAM:AUTOPILOT\] Autopilot run ap-1 is active/)
})

test("without a prompt API the continuation is only logged, and any other Stop message is never sent back", async () => {
  const dir = makeProject()
  control(dir, "stop", { code: 2, err: "[DEVTEAM:AUTOPILOT] Autopilot run ap-1 is active" })
  const { plugin, logs } = await load(dir)
  await plugin.event({ event: { type: "session.idle", properties: { sessionID: "s1" } } })
  assert.ok(logs.some((l) => /cannot continue a turn/.test(l.message)))
  const other = makeProject()
  control(other, "stop", { code: 2, err: "SESSION SUMMARY REQUIRED" })
  const prompts = []
  const loaded = await load(other, undefined, undefined, { prompt: async (req) => void prompts.push(req) })
  await loaded.plugin.event({ event: { type: "session.idle", properties: { sessionID: "s1" } } })
  assert.equal(prompts.length, 0)
})

test("the closing reason of an ended run is forwarded once, and the next idle sends nothing", async () => {
  const dir = makeProject()
  const reason = "[DEVTEAM:AUTOPILOT] Autopilot run ap-1 ended (stalled) and takes no further steps."
  control(dir, "stop", { code: 2, err: reason })
  const prompts = []
  const { plugin } = await load(dir, undefined, undefined, { promptAsync: async (req) => void prompts.push(req) })
  const idle = { event: { type: "session.idle", properties: { sessionID: "s1" } } }
  await plugin.event(idle)
  control(dir, "stop", {})
  await plugin.event(idle)
  await new Promise((resolve) => setTimeout(resolve, 20))
  assert.deepEqual(prompts.map((p) => p.body.parts[0].text), [reason])
})

test("a failing continuation prompt is logged, never thrown", async () => {
  const dir = makeProject()
  control(dir, "stop", { code: 2, err: "[DEVTEAM:AUTOPILOT] go on" })
  const { plugin, logs } = await load(dir, undefined, undefined, { promptAsync: async () => { throw new Error("boom") } })
  await plugin.event({ event: { type: "session.idle", properties: { sessionID: "s1" } } })
  await new Promise((resolve) => setTimeout(resolve, 20))
  assert.ok(logs.some((l) => /continuation failed: Error: boom/.test(l.message)))
})

test("permission.ask applies a deny from autopilot-permission.sh, under the top session", async () => {
  const dir = makeProject()
  control(dir, "autopilot-permission", { code: 0, out: '{"status":"deny","id":"D-001","message":"[DEVTEAM:AUTOPILOT] Logged as D-001."}' })
  const { plugin } = await load(dir)
  await plugin.event({ event: { type: "session.updated", properties: { info: { id: "child", title: "sub", parentID: "parent" } } } })
  const output = { status: "ask" }
  await plugin["permission.ask"]({ id: "per_1", type: "bash", pattern: ["git push", 7], sessionID: "child" }, output)
  assert.equal(output.status, "deny")
  const sent = stdinOf(dir, "autopilot-permission")
  assert.equal(sent.session_id, "parent")
  assert.equal(sent.hook_event_name, "permission.asked")
  assert.equal(sent.permission, "bash")
  assert.deepEqual(sent.patterns, ["git push"])
})

test("permission.ask never changes the prompt when the script prints nothing or fails, and never allows", async () => {
  for (const control_ of [{ code: 0, out: "" }, { code: 1, err: "boom" }, { code: 0, out: "not json" }, { code: 0, out: '{"status":"allow"}' }]) {
    const dir = makeProject()
    control(dir, "autopilot-permission", control_)
    const { plugin } = await load(dir)
    const output = { status: "ask" }
    await plugin["permission.ask"]({ id: "per_1", type: "edit", pattern: "src/*", sessionID: "s1" }, output)
    assert.equal(output.status, "ask", JSON.stringify(control_))
  }
})

test("the question tool's answer reaches the post-tool hook as AskUserQuestion, with the questions and the answer text", async () => {
  const dir = makeProject()
  const { plugin } = await load(dir)
  const questions = [{ question: "Run mode?", options: [{ label: "Autopilot — local commits only" }, { label: "Run attended" }] }]
  const answer = 'User has answered your questions: "Run mode?"="Autopilot — local commits only".'
  await plugin["tool.execute.after"]({ tool: "question", sessionID: "s1", callID: "q1", args: { questions } }, { output: answer })
  const sent = stdinOf(dir, "post-tool-use")
  assert.equal(sent.tool, "question")
  assert.equal(sent.tool_name, "AskUserQuestion")
  assert.equal(sent.sessionID, "s1")
  assert.equal(sent.output, answer)
  assert.deepEqual(sent.tool_input, { questions })
  assert.equal("parent_id" in sent, false)
  assert.equal("parent_unresolved" in sent, false)
  assert.equal(sent.parent_known, true)
  // A child session's answer carries its parent, so no hook takes it for the user's own session.
  await plugin.event({ event: { type: "session.updated", properties: { info: { id: "child", title: "sub", parentID: "s1" } } } })
  await plugin["tool.execute.after"]({ tool: "question", sessionID: "child", callID: "q3", args: { questions } }, { output: answer })
  assert.equal(stdinOf(dir, "post-tool-use").parent_id, "s1")
})

test("a question of a session whose parentage is unknown is marked parent_unresolved", async () => {
  const questions = [{ question: "Run it?", options: [{ label: "Run" }] }]
  const ask = (plugin, sessionID) => plugin["tool.execute.after"]({ tool: "question", sessionID, callID: `q-${sessionID}`, args: { questions } }, { output: "x" })
  const offline = async () => { throw new Error("offline") }
  for (const get of [offline, async () => ({ error: { name: "NotFoundError" } })]) {
    const dir = makeProject()
    const { plugin } = await load(dir, undefined, get)
    await ask(plugin, "s1")
    assert.equal(stdinOf(dir, "post-tool-use").parent_unresolved, true)
    // A title cached from an event without parent information says nothing about the parent.
    await plugin.event({ event: { type: "session.updated", properties: { info: { id: "s2", title: "cached" } } } })
    await ask(plugin, "s2")
    assert.equal(stdinOf(dir, "post-tool-use").parent_unresolved, true)
  }
  // The same cached title, with a lookup that answers: known, a top session.
  const dir = makeProject()
  const { plugin } = await load(dir)
  await plugin.event({ event: { type: "session.updated", properties: { info: { id: "s1", title: "cached" } } } })
  await ask(plugin, "s1")
  assert.equal("parent_unresolved" in stdinOf(dir, "post-tool-use"), false)
})

test("the questions reach the post-tool hook from the before call when the after call carries no args", async () => {
  const dir = makeProject()
  const { plugin } = await load(dir)
  const questions = [{ question: "Run mode?", options: [{ label: "Autopilot — push the run branch" }] }]
  await plugin["tool.execute.before"]({ tool: "question", sessionID: "s1", callID: "q2" }, { args: { questions } })
  await plugin["tool.execute.after"]({ tool: "question", sessionID: "s1", callID: "q2" }, { output: "x" })
  assert.deepEqual(stdinOf(dir, "post-tool-use").tool_input, { questions })
})

test("a subagent's tool call reaches the pre-tool hook with the root of its session chain", async () => {
  const dir = makeProject()
  const { plugin } = await load(dir)
  await plugin.event({ event: { type: "session.updated", properties: { info: { id: "child", title: "sub", parentID: "parent" } } } })
  await plugin["tool.execute.before"]({ tool: "bash", sessionID: "child", callID: "b1" }, { args: { command: "ls" } })
  const sent = stdinOf(dir, "pre-tool-use")
  assert.equal(sent.sessionID, "child")
  assert.equal(sent.root_session_id, "parent")
})

test("a refusal from the autopilot guard blocks the tool by throwing the logged reason", async () => {
  const dir = makeProject()
  control(dir, "pre-tool-use", { code: 2, err: "[DEVTEAM:AUTOPILOT] Logged as D-001. Nobody is at the keyboard" })
  const { plugin } = await load(dir)
  await assert.rejects(
    plugin["tool.execute.before"]({ tool: "question", sessionID: "s1", callID: "q1" }, { args: { questions: [{ question: "Which db?" }] } }),
    /\[DEVTEAM:AUTOPILOT\] Logged as D-001/,
  )
  assert.equal(stdinOf(dir, "pre-tool-use").tool_name, "AskUserQuestion")
})

// ── opencode 2.x: `setup(ctx)` over a fake context ───────────────────────────

const until = async (check, what) => {
  // A generous deadline: it only matters when the test fails, and hooks start slowly on a loaded machine.
  const deadline = Date.now() + 30000
  while (Date.now() < deadline) {
    if (check()) return
    await new Promise((resolve) => setTimeout(resolve, 10))
  }
  assert.fail(`timed out waiting for ${what}`)
}

// Hooks are kept by name so a test fires them; `emit` feeds the event stream, which ends on abort.
const fakeV2 = (dir, { missing = [], sessions = {}, contexts = {}, admit, stream } = {}) => {
  const hooks = {}
  const prompts = []
  const queue = []
  let wake = () => {}
  let signal
  const register = (domain) => async (name, fn) => {
    if (missing.includes(`${domain}.${name}`)) throw new Error(`unknown hook ${name}`)
    hooks[`${domain}.${name}`] = fn
  }
  const ctx = {
    location: { directory: dir },
    session: {
      hook: register("session"),
      get: async ({ sessionID }) => sessions[sessionID] ?? { id: sessionID, title: "t" },
      context: async ({ sessionID }) =>
        typeof contexts[sessionID] === "function" ? contexts[sessionID]() : (contexts[sessionID] ?? []),
      prompt: async (input) => {
        prompts.push(input)
        await admit
      },
    },
    tool: { hook: register("tool") },
    permission: { hook: register("permission") },
    event: {
      subscribe: ({ signal: given }) => {
        signal = given
        if (stream) return stream()
        given.addEventListener("abort", () => wake())
        return (async function* () {
          while (!given.aborted) {
            if (queue.length) yield queue.shift()
            else await new Promise((resolve) => (wake = resolve))
          }
        })()
      },
    },
  }
  const emit = (event) => {
    queue.push(event)
    wake()
  }
  return { ctx, hooks, prompts, emit, aborted: () => signal?.aborted, subscribed: () => signal !== undefined }
}
const setupV2 = async (options) => {
  const dir = makeProject()
  const fake = fakeV2(dir, options)
  const cleanup = await plugin2.setup(fake.ctx)
  return { dir, cleanup, ...fake }
}
const toolEvent = (tool, input, id = "call_1", sessionID = "s1") => ({ tool, input, id, sessionID, codemode: false })
const ran = (dir, name) => existsSync(join(dir, `${name}.stdin`))
const forget = (dir, name) => rmSync(join(dir, `${name}.stdin`), { force: true })

test("the default export is what both majors load, and nothing else is exported", () => {
  assert.deepEqual(Object.keys(pluginModule), ["default"])
  assert.equal(plugin2.id, "dev-team-agents")
  assert.equal(typeof plugin2.setup, "function")
  assert.equal(typeof plugin2.server, "function")
})

test("2.x: a refusal through `shell` throws, also for a Code Mode call", async () => {
  const { dir, hooks } = await setupV2()
  control(dir, "pre-tool-use", { code: 2, err: "BLOCKED: credential read" })
  for (const codemode of [false, true]) {
    await assert.rejects(
      hooks["tool.execute.before"]({ ...toolEvent("shell", { command: "cat x" }), codemode }),
      /BLOCKED: credential read/,
    )
  }
  assert.equal(stdinOf(dir, "pre-tool-use").tool_name, "Bash")
})

test("2.x: a rewritten command is written back to event.input, and an untouched input is left as it was", async () => {
  const { dir, hooks } = await setupV2()
  const untouched = { command: "ls", workdir: "w" }
  const quiet = toolEvent("shell", untouched)
  await hooks["tool.execute.before"](quiet)
  assert.equal(quiet.input, untouched)
  control(dir, "pre-tool-use", { out: '{"hookSpecificOutput":{"updatedInput":{"command":"rtk ls"}}}' })
  const event = toolEvent("shell", { command: "ls", workdir: "w" })
  await hooks["tool.execute.before"](event)
  assert.deepEqual(event.input, { command: "rtk ls", workdir: "w" })
})

test("2.x: file tools and `subagent` reach the guards under their 1.x names", async () => {
  const { dir, hooks } = await setupV2()
  const edit = toolEvent("edit", { path: "a.ts", oldString: "a" })
  await hooks["tool.execute.before"](edit)
  assert.equal(stdinOf(dir, "pre-tool-use").args.filePath, "a.ts")
  assert.deepEqual(edit.input, { path: "a.ts", oldString: "a" })
  await hooks["tool.execute.before"](toolEvent("subagent", { agent: "code-reviewer", prompt: "p" }))
  const sent = stdinOf(dir, "pre-tool-use")
  assert.equal(sent.tool, "task")
  assert.equal(sent.args.subagent_type, "code-reviewer")
})

test("2.x: a question's answer carries the session's parent, or says it is unknown", async () => {
  const questions = [{ question: "Run it?", options: [{ label: "Run" }] }]
  const content = "User has answered your questions: \"Run it?\"=\"Run\". You can now continue with the user's answers in mind."
  const { dir, hooks, ctx } = await setupV2({ sessions: { child: { id: "child", title: "sub", parentID: "s1" }, odd: {} } })
  const ask = async (sessionID) => {
    forget(dir, "post-tool-use")
    await hooks["tool.execute.after"]({ ...toolEvent("question", { questions }, `q-${sessionID}`, sessionID), status: "completed", result: { content } })
    return stdinOf(dir, "post-tool-use")
  }
  const top = await ask("s1")
  assert.deepEqual([top.tool_name, top.tool_input, top.output], ["AskUserQuestion", { questions }, content])
  assert.equal("parent_id" in top || "parent_unresolved" in top, false)
  assert.equal(top.parent_known, true)
  assert.equal((await ask("child")).parent_id, "s1")
  // A lookup that answers with something else than the session.
  assert.equal((await ask("odd")).parent_unresolved, true)
  for (const [id, get] of [["none", async () => undefined], ["wrapped", async () => ({ data: undefined })], ["threw", async () => { throw new Error("SessionNotFoundError") }]]) {
    ctx.session.get = get
    assert.equal((await ask(id)).parent_unresolved, true, id)
  }
})

test("2.x: shell results carry the exit code, for a completed and for a failed call", async () => {
  const { dir, hooks } = await setupV2()
  await hooks["tool.execute.after"]({
    ...toolEvent("shell", { command: "false" }),
    status: "completed",
    result: { content: [{ type: "text", text: "nope" }], metadata: { exit: 1 } },
  })
  let sent = stdinOf(dir, "post-tool-use")
  assert.deepEqual([sent.tool, sent.output, sent.exit_code], ["bash", "nope", 1])
  await hooks["tool.execute.after"]({ ...toolEvent("shell", { command: "x" }), status: "error", error: { message: "boom" } })
  sent = stdinOf(dir, "post-tool-use")
  assert.equal(sent.output, "boom")
})

test("2.x: the prompt's language line reaches the system parts, and compaction its context", async () => {
  const { dir, hooks } = await setupV2()
  control(dir, "user-prompt-submit", { out: "[DEVTEAM:LANGUAGE] Reply to the user in es" })
  await hooks["session.prompt"]({ sessionID: "s1", messageID: "msg_1", prompt: { text: "hi" } })
  assert.equal(stdinOf(dir, "user-prompt-submit").prompt, "hi")
  const request = { sessionID: "s1", system: [] }
  await hooks["session.context"](request)
  assert.deepEqual(request.system, [{ type: "text", text: "[DEVTEAM:LANGUAGE] Reply to the user in es" }])
  control(dir, "pre-compact", { out: "from-pre-compact" })
  const compaction = { sessionID: "s1", system: [] }
  await hooks["session.compaction"](compaction)
  assert.equal(compaction.system[0].type, "text")
  assert.match(compaction.system[0].text, /from-pre-compact/)
})

test("2.x: session-start runs once for a new session and never for a resumed one", async () => {
  const contexts = { old: [{ type: "user", id: "msg_0", text: "before" }] }
  const { dir, hooks, emit } = await setupV2({ contexts })
  const prompt = (sessionID) => hooks["session.prompt"]({ sessionID, messageID: "msg_1", prompt: { text: "hi" } })
  const created = (sessionID) => emit({ type: "session.created", data: { sessionID, location: { directory: dir } } })
  await prompt("new")
  assert.equal(stdinOf(dir, "session-start").session_id, "new")
  forget(dir, "session-start")
  await prompt("new")
  await prompt("old")
  created("new")
  created("old")
  assert.equal(ran(dir, "session-start"), false)
  // A third session's event proves the two above were processed.
  created("marker")
  await until(() => ran(dir, "session-start"), "the marker's session-start")
  await new Promise((resolve) => setTimeout(resolve, 50))
  assert.equal(stdinOf(dir, "session-start").session_id, "marker")
})

test("2.x: an event from another project is ignored, and a failing one does not end the stream", async () => {
  const { dir, emit } = await setupV2()
  emit({ type: "session.created", data: { sessionID: "other", location: { directory: "/elsewhere" } } })
  emit(null)
  emit({ type: "session.created", data: { sessionID: "mine", location: { directory: dir } } })
  await until(() => ran(dir, "session-start"), "session-start")
  await new Promise((resolve) => setTimeout(resolve, 50))
  assert.equal(stdinOf(dir, "session-start").session_id, "mine")
})

test("2.x: idle runs Stop, but not while a subagent of the session is still running", async () => {
  const { dir, hooks } = await setupV2()
  const idle = (background) => hooks["session.experimental.idle"]({ sessionID: "s1", background })
  await idle([{ kind: "subagent", sessionID: "s1", childSessionID: "c" }])
  await idle([{ kind: "codemode", sessionID: "s1", jobID: "j" }])
  assert.equal(ran(dir, "stop"), false)
  await idle([{ kind: "shell", sessionID: "s1", shellID: "sh" }])
  assert.equal(ran(dir, "stop"), true)
})

const pause = (ms) => new Promise((resolve) => setTimeout(resolve, ms))
const CONTINUE = "[DEVTEAM:AUTOPILOT] continue"
const launchChild = (hooks, callID) =>
  hooks["tool.execute.after"]({
    ...toolEvent("subagent", { agent: "code-reviewer", prompt: "p" }, callID),
    status: "completed",
    result: { content: "working", metadata: { sessionID: "child", status: "running" } },
  })
// A hook that appends each payload to `<name>.log`, so calls can be counted; `body` runs after that.
const loggingHook = (dir, name, body = []) =>
  writeFileSync(
    join(dir, ".dev-team-agents", "scripts", "hooks", `${name}.sh`),
    ["#!/usr/bin/env bash", `payload="$(cat)"`, `printf '%s\\n' "$payload" >> "${dir}/${name}.log"`, ...body].join("\n"),
  )
// The hook may still be writing: what follows the last newline is not there yet. A complete line must parse.
const logOf = (dir, name) =>
  existsSync(join(dir, `${name}.log`))
    ? readFileSync(join(dir, `${name}.log`), "utf8").split("\n").slice(0, -1).map((line) => JSON.parse(line))
    : []
const slowContinuingStop = (dir) => loggingHook(dir, "stop", ["sleep 1", `printf '%s\\n' '${CONTINUE}' >&2`, "exit 2"])
const stopsOf = (dir, sessionID) => logOf(dir, "stop").filter((p) => p.session_id === sessionID).length
const interrupt = (sessionID) => ({ type: "session.execution.interrupted", data: { sessionID } })
const idleOf = (hooks, sessionID = "s1") => hooks["session.experimental.idle"]({ sessionID, background: [] })

test("2.x: the idle hook waits for the continuation to be admitted, and defers the reports", async () => {
  let release
  const admit = new Promise((resolve) => (release = resolve))
  const { dir, hooks, prompts } = await setupV2({ admit })
  await launchChild(hooks, "call_1")
  control(dir, "stop", { code: 2, err: CONTINUE })
  let returned = false
  const idle = idleOf(hooks, "child").then(() => (returned = true))
  await until(() => prompts.length === 1, "the continuation")
  await pause(200)
  assert.equal(returned, false, "the hook returned before the prompt was admitted")
  assert.deepEqual(prompts, [{ sessionID: "child", text: CONTINUE }])
  release()
  await idle
  assert.equal(ran(dir, "post-tool-use"), false, "the child goes on: its report is not due")
  control(dir, "stop", {})
  await idleOf(hooks, "child")
  assert.equal(stdinOf(dir, "post-tool-use").tool_use_id, "call_1")
})

test("2.x: a failed turn may be continued, an interrupted one may not, until a turn starts again", async () => {
  const { dir, hooks, prompts, emit } = await setupV2()
  control(dir, "stop", { code: 2, err: CONTINUE })
  await idleOf(hooks)
  emit({ type: "session.execution.failed", data: { sessionID: "s1" } })
  await until(() => prompts.length === 2, "the continuation after a failed turn")
  forget(dir, "stop")
  emit(interrupt("s1"))
  await until(() => ran(dir, "stop"), "Stop after the interruption")
  await idleOf(hooks)
  assert.equal(prompts.length, 2)
  emit({ type: "session.execution.started", data: { sessionID: "s1" } })
  await pause(50)
  await idleOf(hooks)
  assert.equal(prompts.length, 3, "a turn that started with no prompt clears the interruption")
})

test("2.x: an interruption during the idle hook's Stop stops the continuation and runs no second Stop", async () => {
  const { dir, hooks, prompts, emit } = await setupV2()
  slowContinuingStop(dir)
  // Another session's slow Stop is under way: reading the stream must not wait for it.
  await hooks["session.context"]({ sessionID: "other", system: [] })
  emit({ type: "session.execution.failed", data: { sessionID: "other" } })
  await until(() => stopsOf(dir, "other") === 1, "the other session's Stop")
  const idle = idleOf(hooks)
  await until(() => stopsOf(dir, "s1") === 1, "the hook's Stop")
  emit(interrupt("s1"))
  await idle
  await pause(1500)
  assert.equal(stopsOf(dir, "s1"), 1)
  assert.equal(prompts.filter((p) => p.sessionID === "s1").length, 0)
})

const promptOf = (hooks, sessionID = "s1") => hooks["session.prompt"]({ sessionID, messageID: "msg_1", prompt: { text: "go on" } })
const continuingStop = (dir, seconds = 0) =>
  loggingHook(dir, "stop", [`sleep ${seconds}`, `printf '%s\\n' '${CONTINUE}' >&2`, "exit 2"])
// Holds a session's event queue until released, with no timer: the first context read, which is the
// compaction event's, waits. Whatever a later event of that session asks for starts only after it.
const heldContext = () => {
  let open
  const gate = new Promise((resolve) => (open = resolve))
  const held = { reading: false, release: () => open() }
  held.context = () => {
    if (held.reading) return []
    held.reading = true
    return gate.then(() => [])
  }
  return held
}
const compactionEnded = (dir, sessionID = "s1") => ({ type: "session.compaction.ended", location: { directory: dir }, data: { sessionID } })

test("2.x: the Stop of an interrupted turn does not continue, though a prompt arrives before it ends", async () => {
  // Started by the event.
  const { dir, hooks, prompts, emit } = await setupV2()
  continuingStop(dir, 1)
  await hooks["session.context"]({ sessionID: "s1", system: [] })
  emit(interrupt("s1"))
  await until(() => stopsOf(dir, "s1") === 1, "the Stop")
  await promptOf(hooks)
  await pause(2500)
  assert.equal(prompts.length, 0)

  // Started by the idle hook, before the interruption was read.
  const second = await setupV2()
  continuingStop(second.dir, 2)
  const idle = idleOf(second.hooks)
  await until(() => stopsOf(second.dir, "s1") === 1, "the hook's Stop")
  second.emit(interrupt("s1"))
  await pause(100)
  await promptOf(second.hooks)
  await idle
  assert.equal(second.prompts.length, 0)
})

test("2.x: an interrupted turn's Stop that is still queued when a prompt arrives does not continue", async () => {
  const held = heldContext()
  const { dir, hooks, prompts, emit } = await setupV2({ contexts: { s1: held.context } })
  continuingStop(dir)
  await hooks["session.context"]({ sessionID: "s1", system: [] })
  emit(compactionEnded(dir))
  await until(() => held.reading, "the queue to be held")
  emit(interrupt("s1"))
  await pause(100)
  await promptOf(hooks)
  assert.equal(stopsOf(dir, "s1"), 0, "the Stop is still queued")
  held.release()
  await until(() => stopsOf(dir, "s1") === 1, "the queued Stop")
  await pause(500)
  assert.equal(prompts.length, 0)
})

test("2.x: a prompt after an interruption lets the next turn continue", async () => {
  const { dir, hooks, prompts, emit } = await setupV2()
  continuingStop(dir)
  await hooks["session.context"]({ sessionID: "s1", system: [] })
  emit(interrupt("s1"))
  await until(() => stopsOf(dir, "s1") === 1, "the interrupted turn's Stop")
  await pause(500)
  await promptOf(hooks)
  await idleOf(hooks)
  assert.equal(prompts.length, 1)
})

test("2.x: two idles of one session never run their Stops together", async () => {
  const { dir, hooks } = await setupV2()
  loggingHook(dir, "stop", [`echo start >> "${dir}/order"`, "sleep 1", `echo end >> "${dir}/order"`])
  await Promise.all([idleOf(hooks), idleOf(hooks)])
  assert.deepEqual(readFileSync(join(dir, "order"), "utf8").trim().split("\n"), ["start", "end", "start", "end"])
})

test("2.x: a queued Stop that starts during a later turn does not take that turn's Stop away", async () => {
  const held = heldContext()
  const { dir, hooks, emit } = await setupV2({ contexts: { s1: held.context } })
  loggingHook(dir, "stop")
  await hooks["session.context"]({ sessionID: "s1", system: [] })
  emit(compactionEnded(dir))
  await until(() => held.reading, "the queue to be held")
  emit({ type: "session.execution.failed", data: { sessionID: "s1" } })
  await pause(100)
  await promptOf(hooks)
  assert.equal(stopsOf(dir, "s1"), 0, "the first turn's Stop is still queued")
  held.release()
  await until(() => stopsOf(dir, "s1") === 1, "the first turn's Stop")
  await pause(500)
  emit(interrupt("s1"))
  await until(() => stopsOf(dir, "s1") === 2, "the second turn's Stop")
})

test("2.x: a slow event of one session does not delay another's", async () => {
  const held = heldContext()
  const { dir, emit } = await setupV2({ contexts: { slow: held.context } })
  emit(compactionEnded(dir, "slow"))
  await until(() => held.reading, "the slow session's event")
  emit({ type: "session.created", data: { sessionID: "quick", location: { directory: dir } } })
  // The slow session is never released before this: a shared queue would time out here.
  await until(() => ran(dir, "session-start"), "the other session's start")
  held.release()
  await until(() => ran(dir, "session-summary-checkpoint"), "the slow session's event to finish")
})

test("2.x: follow-ups that joined a running child get its report and usage once, on the latest call", async () => {
  const contexts = {
    child: [
      { type: "user", id: "u", text: "go" },
      { type: "assistant", id: "a", model: { id: "m", providerID: "p" }, tokens: { input: 3, output: 2, cache: {} }, content: [{ type: "text", text: "the report" }] },
    ],
  }
  const { dir, hooks } = await setupV2({ contexts })
  loggingHook(dir, "post-tool-use")
  await launchChild(hooks, "call_1")
  await launchChild(hooks, "call_2")
  await idleOf(hooks, "child")
  const [first, latest] = logOf(dir, "post-tool-use")
  assert.deepEqual([first.tool_use_id, first.output, first.agent_usage, first.args.subagent_type], ["call_1", "", undefined, "code-reviewer"])
  assert.deepEqual([latest.tool_use_id, latest.output, latest.agent_usage.input], ["call_2", "the report", 3])
})

test("2.x: the usage of a child that was compacted is marked incomplete", async () => {
  const contexts = {
    child: [
      { type: "compaction", status: "completed", id: "c", summary: "so far" },
      { type: "assistant", id: "a", model: { id: "m", providerID: "p" }, tokens: { input: 3, output: 2, cache: {} }, content: [{ type: "text", text: "done" }] },
    ],
  }
  const { dir, hooks } = await setupV2({ contexts })
  await launchChild(hooks, "call_1")
  await idleOf(hooks, "child")
  const sent = stdinOf(dir, "post-tool-use")
  assert.equal(sent.agent_usage.input, 3)
  assert.ok(sent.agent_usage_segments.some((segment) => segment.incomplete === true))
  assert.equal(sent.agent_model, "p/m")
})

test("2.x: a dotted Code Mode tool name reaches the hooks with underscores", async () => {
  const { dir, hooks } = await setupV2()
  const event = { ...toolEvent("github.merge_pull_request", { number: 1 }), codemode: true }
  await hooks["tool.execute.before"](event)
  assert.equal(stdinOf(dir, "pre-tool-use").tool, "github_merge_pull_request")
  await hooks["tool.execute.after"]({ ...event, status: "completed", result: { content: "merged" } })
  assert.equal(stdinOf(dir, "post-tool-use").tool, "github_merge_pull_request")
})

// Runs `run` with console.warn captured.
const warningsOf = async (run) => {
  const warnings = []
  const real = console.warn
  console.warn = (message) => warnings.push(message)
  try {
    await run(warnings)
  } finally {
    console.warn = real
  }
}

test("2.x: without tool.execute.before the plugin fails to load, leaving nothing registered", async () => {
  const dir = makeProject()
  const fake = fakeV2(dir, { missing: ["tool.execute.before"] })
  await assert.rejects(plugin2.setup(fake.ctx), /execute\.before/)
  assert.deepEqual(Object.keys(fake.hooks), [])
  assert.equal(fake.subscribed(), false)
})

test("2.x: a missing permission hook is warned about by what it costs", async () => {
  await warningsOf(async (warnings) => {
    await setupV2({ missing: ["permission.evaluate"] })
    assert.ok(warnings.some((w) => /permission\.evaluate/.test(w) && /autopilot cannot deny/.test(w)))
  })
})

test("2.x: an event stream that ends or throws is logged, an aborted one is not", async () => {
  for (const [stream, expected] of [
    [async function* () {}, /event stream ended/],
    [async function* () { throw new Error("boom") }, /event stream failed: Error: boom/],
  ]) {
    await warningsOf(async (warnings) => {
      await setupV2({ stream })
      await until(() => warnings.some((w) => expected.test(w)), String(expected))
    })
  }
  await warningsOf(async (warnings) => {
    const { cleanup } = await setupV2()
    cleanup()
    await pause(50)
    assert.deepEqual(warnings.filter((w) => /event stream/.test(w)), [])
  })
})

test("2.x: a subagent's report is delivered when the child goes idle, for every round", async () => {
  const contexts = {}
  const sessions = { child: { id: "child", title: "review", parentID: "s1" } }
  const { dir, hooks } = await setupV2({ contexts, sessions })
  const launch = (callID) =>
    hooks["tool.execute.after"]({
      ...toolEvent("subagent", { agent: "code-reviewer", prompt: "p" }, callID),
      status: "completed",
      result: { content: "working in the background", metadata: { sessionID: "child", status: "running" } },
    })
  const report = (text) => ({
    type: "assistant",
    id: `msg_${text}`,
    model: { id: "m", providerID: "p" },
    tokens: { input: 3, output: 2, reasoning: 0, cache: { read: 0, write: 0 } },
    content: [{ type: "text", text }],
  })
  for (const [round, text] of [["call_1", "first report"], ["call_2", "second report"]]) {
    forget(dir, "post-tool-use")
    await launch(round)
    assert.equal(ran(dir, "post-tool-use"), false, "nothing is settled at launch")
    contexts.child = [...(contexts.child ?? []), { type: "user", id: `u_${round}`, text: "go" }, report(text)]
    await hooks["session.experimental.idle"]({ sessionID: "child", background: [] })
    const sent = stdinOf(dir, "post-tool-use")
    assert.deepEqual([sent.tool, sent.tool_use_id, sent.sessionID, sent.output], ["task", round, "s1", text])
    assert.equal(sent.args.subagent_type, "code-reviewer")
    assert.equal(sent.agent_session_id, "child")
    assert.equal(sent.agent_model, "p/m")
    assert.deepEqual([sent.agent_usage.input, sent.agent_usage.output], [3, 2], "each call counts its own round only")
  }
  forget(dir, "post-tool-use")
  await hooks["session.experimental.idle"]({ sessionID: "child", background: [] })
  assert.equal(ran(dir, "post-tool-use"), false, "a settled report is not delivered twice")
})

test("2.x: the permission hook judges only an ask, and can only deny", async () => {
  const { dir, hooks } = await setupV2()
  const guard = "autopilot-permission"
  control(dir, guard, { out: '{"status":"deny"}' })
  const evaluate = async (effect) => {
    const event = { sessionID: "s1", action: "shell", resources: ["rm x"], effect }
    await hooks["permission.evaluate"](event)
    return event.effect
  }
  assert.equal(await evaluate("allow"), "allow")
  assert.equal(await evaluate("deny"), "deny")
  assert.equal(ran(dir, guard), false)
  assert.equal(await evaluate("ask"), "deny")
  const sent = stdinOf(dir, guard)
  assert.deepEqual([sent.permission, sent.patterns], ["shell", ["rm x"]])
  control(dir, guard, { out: '{"status":"allow"}' })
  assert.equal(await evaluate("ask"), "ask")
})

test("2.x: a finished compaction settles the checkpoint from its summary", async () => {
  const checkpoint = "<!-- devteam-session-checkpoint -->\nObjective: x\n<!-- /devteam-session-checkpoint -->"
  const contexts = { s1: [{ type: "compaction", status: "completed", id: "msg_c", summary: checkpoint }] }
  const { dir, emit } = await setupV2({ contexts })
  emit({ type: "session.compaction.ended", location: { directory: dir }, data: { sessionID: "s1" } })
  await until(() => ran(dir, "session-summary-checkpoint"), "the checkpoint writer")
  await new Promise((resolve) => setTimeout(resolve, 50))
  assert.equal(stdinOf(dir, "session-summary-checkpoint").checkpoint_text, checkpoint)
})

test("2.x: a version without experimental.idle keeps every other hook, and cleanup aborts the stream", async () => {
  const warnings = []
  const real = console.warn
  console.warn = (message) => warnings.push(message)
  try {
    const { hooks, cleanup, aborted } = await setupV2({ missing: ["session.experimental.idle"] })
    for (const name of ["session.prompt", "session.context", "session.compaction", "tool.execute.before", "tool.execute.after", "permission.evaluate"]) {
      assert.equal(typeof hooks[name], "function", name)
    }
    assert.ok(warnings.some((w) => /experimental\.idle/.test(w)))
    assert.equal(aborted(), false)
    cleanup()
    assert.equal(aborted(), true)
  } finally {
    console.warn = real
  }
})

// ── Which bash runs the hooks (ADR-0026) ─────────────────────────────────────
// Windows is simulated: the platform and environment are swapped, `statSync` answers for Windows
// paths from a list and `spawn` records the command. No plugin seam is needed for any of it.
const bashTable = JSON.parse(readFileSync(join(repo, "tests", "fixtures", "git_bash_resolution.json"), "utf8"))
const WINDOWS_PATH_RE = /^[a-z]:|^\\\\|\.(exe|com|bat|cmd)$/i
const fileKey = (path) => win32.normalize(path).toLowerCase()

const onPlatform = async ({ platform = "win32", env = {}, files = [], links = {}, git = () => "" }, run) => {
  const real = { statSync: fs.statSync, realpathSync: fs.realpathSync, spawn: childProcess.spawn, execFileSync: childProcess.execFileSync, env: process.env }
  const descriptor = Object.getOwnPropertyDescriptor(process, "platform")
  const present = new Set(files.map(fileKey))
  const spawned = []
  const scripts = []
  const executed = []
  const linked = new Map(Object.entries(links).map(([from, to]) => [fileKey(from), to]))
  fs.statSync = (path, ...rest) => {
    if (!WINDOWS_PATH_RE.test(String(path))) return real.statSync(path, ...rest)
    if (present.has(fileKey(String(path)))) return { isFile: () => true }
    throw Object.assign(new Error("ENOENT"), { code: "ENOENT" })
  }
  fs.realpathSync = (path, ...rest) => {
    if (!WINDOWS_PATH_RE.test(String(path))) return real.realpathSync(path, ...rest)
    if (linked.has(fileKey(String(path)))) return linked.get(fileKey(String(path)))
    throw Object.assign(new Error("ENOENT"), { code: "ENOENT" })
  }
  childProcess.execFileSync = (command, args) => {
    executed.push(command)
    return git(args)
  }
  childProcess.spawn = (command, args) => {
    spawned.push(command)
    scripts.push(args[0])
    const child = Object.assign(new EventEmitter(), { stdout: new EventEmitter(), stderr: new EventEmitter() })
    child.stdin = Object.assign(new EventEmitter(), { end: () => setImmediate(() => child.emit("close", 0)) })
    return child
  }
  syncBuiltinESMExports()
  Object.defineProperty(process, "platform", { ...descriptor, value: platform })
  process.env = { ...env }
  try {
    await run({ spawned, scripts, executed, add: (path) => present.add(fileKey(path)) })
    await new Promise((resolve) => setImmediate(resolve))
  } finally {
    process.env = real.env
    Object.defineProperty(process, "platform", descriptor)
    Object.assign(fs, { statSync: real.statSync, realpathSync: real.realpathSync })
    childProcess.spawn = real.spawn
    childProcess.execFileSync = real.execFileSync
    syncBuiltinESMExports()
  }
}
for (const entry of bashTable) {
  test(`Windows bash resolution matches shells.py: ${entry.name}`, async () => {
    const { plugin } = await load(entry.project ?? makeProject())
    const env = { ...entry.env, Path: entry.path }
    await onPlatform({ env, files: entry.files }, async ({ spawned }) => {
      await bashCall(plugin)
      assert.deepEqual(spawned.map(fileKey), entry.expected ? [fileKey(entry.expected)] : [])
    })
  })
}

test("Windows environment names are matched without regard to case", async () => {
  const bash = "C:\\Program Files\\Git\\bin\\bash.exe"
  const { plugin } = await load(makeProject())
  await onPlatform({ env: { PROGRAMFILES: "C:\\Program Files" }, files: [bash] }, async ({ spawned }) => {
    await bashCall(plugin)
    assert.deepEqual(spawned.map(fileKey), [fileKey(bash)])
  })
})

test("without Git Bash nothing is spawned or blocked, one notice is shown, and a later install is picked up", async () => {
  const toasts = []
  const logs = []
  const client = {
    app: { log: async ({ body }) => void logs.push(body) },
    session: { messages: async () => ({ data: [] }), get: async () => ({ data: { title: "t" } }) },
    tui: { showToast: async ({ body }) => void toasts.push(body) },
  }
  const plugin = await DevTeamAgents({ client, directory: makeProject() })
  const bash = "C:\\Program Files\\Git\\bin\\bash.exe"
  const env = { ProgramFiles: "C:\\Program Files", Path: "C:\\Windows\\System32" }
  await onPlatform({ env, files: ["C:\\Windows\\System32\\bash.exe"] }, async ({ spawned, add }) => {
    await bashCall(plugin)
    await bashCall(plugin, "c2")
    await plugin.event({ event: { type: "session.created", properties: { info: { id: "s1" } } } })
    await new Promise((resolve) => setImmediate(resolve))
    assert.deepEqual(spawned, [])
    assert.equal(toasts.length, 1)
    assert.equal(toasts[0].variant, "warning")
    assert.match(toasts[0].message, /Git Bash was not found.*OFF.*Git for Windows/)
    assert.equal(toasts[0].duration, 30000)
    assert.equal(logs.filter((l) => l.level === "warn" && /Git Bash was not found/.test(l.message)).length, 1)
    add(bash)
    await bashCall(plugin, "c3")
    assert.deepEqual(spawned.map(fileKey), [fileKey(bash)])
  })
})

test("a notice that cannot be shown never escapes", async () => {
  for (const tui of [undefined, { showToast: () => { throw new Error("no TUI") } }, { showToast: async () => { throw new Error("no TUI") } }]) {
    const client = {
      app: { log: async () => { throw new Error("no log") } },
      session: { messages: async () => ({ data: [] }), get: async () => ({ data: { title: "t" } }) },
      tui,
    }
    const plugin = await DevTeamAgents({ client, directory: makeProject() })
    await onPlatform({}, async ({ spawned }) => {
      await bashCall(plugin)
      assert.deepEqual(spawned, [])
    })
  }
})

// One PreToolUse call of a plugin opened on `directory`, on a Windows with these files; the commands spawned.
const spawnedOn = async (setup, directory) => {
  const { plugin } = await load(directory ?? makeProject())
  let commands = []
  await onPlatform(setup, async ({ spawned }) => {
    await bashCall(plugin)
    commands = spawned.map(fileKey)
  })
  return commands
}
const REAL_BASH = "D:\\real\\bash.exe"

for (const [name, entry, decoys] of [
  ["the current folder", ".", ["bash.exe", "git.exe"]],
  ["an empty PATH entry", "", ["bash.exe", "git.exe"]],
  ["a relative PATH entry", "tools", ["tools\\bash.exe", "tools\\git.exe"]],
]) {
  test(`a decoy in ${name} does not hide a Git Bash later on PATH`, async () => {
    assert.deepEqual(await spawnedOn({ env: { Path: `${entry};D:\\real` }, files: [...decoys, REAL_BASH] }), [fileKey(REAL_BASH)])
    const bash = "D:\\Git\\bin\\bash.exe"
    const files = [...decoys, "D:\\Git\\cmd\\git.exe", bash]
    assert.deepEqual(await spawnedOn({ env: { Path: `${entry};D:\\Git\\cmd` }, files }), [fileKey(bash)])
  })
}

test("a `bash.cmd` or `bash.bat` on PATH is never spawned", async () => {
  for (const script of ["D:\\shims\\bash.cmd", "D:\\shims\\bash.bat"]) {
    assert.deepEqual(await spawnedOn({ env: { Path: "D:\\shims" }, files: [script] }), [])
    const bash = "D:\\Git\\bin\\bash.exe"
    const files = [script, "D:\\Git\\cmd\\git.exe", bash]
    assert.deepEqual(await spawnedOn({ env: { Path: "D:\\shims;D:\\Git\\cmd" }, files }), [fileKey(bash)])
  }
})

test("a bash or git inside the project is skipped, by its written or its real path", async () => {
  const project = "C:\\work\\proj"
  const planted = ["C:\\Work\\PROJ\\node_modules\\.bin\\bash.exe", "C:\\work\\proj\\venv\\cmd\\git.exe", "C:\\work\\proj\\venv\\bin\\bash.exe"]
  const Path = "C:\\Work\\PROJ\\node_modules\\.bin;C:\\work\\proj\\venv\\cmd;D:\\real"
  assert.deepEqual(await spawnedOn({ env: { Path }, files: [...planted, REAL_BASH] }, project), [fileKey(REAL_BASH)])
  const linked = "D:\\links\\bash.exe"
  const links = { [linked]: "C:\\work\\proj\\bash.exe" }
  assert.deepEqual(await spawnedOn({ env: { Path: "D:\\links;D:\\real" }, files: [linked, REAL_BASH], links }, project), [fileKey(REAL_BASH)])
  // A folder whose name only starts like the project's is not inside it.
  const sibling = "C:\\work\\proj-tools\\bash.exe"
  assert.deepEqual(await spawnedOn({ env: { Path: "C:\\work\\proj-tools" }, files: [sibling] }, project), [fileKey(sibling)])
})

test("opencode opened on a folder that holds the home folder keeps the user's own Git Bash", async () => {
  const bash = "C:\\Users\\u\\scoop\\apps\\git\\bin\\bash.exe"
  const env = { USERPROFILE: "C:\\Users\\u", Path: "C:\\Users\\u\\scoop\\apps\\git\\bin" }
  for (const directory of ["C:\\Users\\u", "C:\\Users", "C:\\"]) {
    assert.deepEqual(await spawnedOn({ env, files: [bash] }, directory), [fileKey(bash)], directory)
  }
})

test("a project at the root of a drive without the home folder is skipped like any other", async () => {
  const env = { USERPROFILE: "C:\\Users\\u", Path: "P:\\node_modules\\.bin;D:\\real" }
  const files = ["P:\\node_modules\\.bin\\bash.exe", REAL_BASH]
  assert.deepEqual(await spawnedOn({ env, files }, "P:\\"), [fileKey(REAL_BASH)])
  assert.deepEqual(await spawnedOn({ env, files }, "p:\\"), [fileKey(REAL_BASH)])
  assert.deepEqual(await spawnedOn({ env: { ...env, Path: "P:\\node_modules\\.bin" }, files }, "P:\\"), [])
})

test("opencode opened in a subfolder also skips the rest of its repository", async () => {
  const planted = "C:\\proj\\node_modules\\.bin\\bash.exe"
  const env = { USERPROFILE: "C:\\Users\\u", Path: "C:\\proj\\node_modules\\.bin;D:\\real" }
  // `.git` is a folder in a clone and a file in a linked worktree: either one marks it.
  const files = ["C:\\proj\\.git", planted, REAL_BASH]
  assert.deepEqual(await spawnedOn({ env, files }, "C:\\proj\\app\\src"), [fileKey(REAL_BASH)])
})

test("the outer repository of a nested one is skipped too", async () => {
  const env = { USERPROFILE: "C:\\Users\\u", Path: "C:\\repo\\tools;D:\\real" }
  const files = ["C:\\repo\\.git", "C:\\repo\\sub\\.git", "C:\\repo\\tools\\bash.exe", REAL_BASH]
  assert.deepEqual(await spawnedOn({ env, files }, "C:\\repo\\sub"), [fileKey(REAL_BASH)])
})

test("a bin wrapper inside the project is not swapped in for a usr\\bin bash", async () => {
  const bash = "D:\\Git\\usr\\bin\\bash.exe"
  const files = [bash, "D:\\Git\\bin\\bash.exe"]
  assert.deepEqual(await spawnedOn({ env: { Path: "D:\\Git\\usr\\bin" }, files }, "D:\\Git\\bin"), [fileKey(bash)])
})

test("a PATH entry wrapped in quotes is searched", async () => {
  const bash = "D:\\my tools\\bash.exe"
  const env = { USERPROFILE: "C:\\Users\\u", Path: ' "D:\\my tools" ' }
  assert.deepEqual(await spawnedOn({ env, files: [bash] }, "C:\\Users\\u\\work"), [fileKey(bash)])
})

test("a home folder that is itself a repository does not hide the user's tools", async () => {
  const bash = "C:\\Users\\u\\scoop\\apps\\git\\bin\\bash.exe"
  const env = { USERPROFILE: "C:\\Users\\u", Path: "C:\\Users\\u\\scoop\\apps\\git\\bin" }
  const files = ["C:\\Users\\u\\.git", bash]
  assert.deepEqual(await spawnedOn({ env, files }, "C:\\Users\\u\\work"), [fileKey(bash)])
})

const DIRECTIVE = /^\[DEVTEAM:NO_GIT_BASH\].*off.*Git for Windows.*Do not install it yourself/
const systemOf = async (plugin, sessionID) => {
  const output = { system: [] }
  await plugin["experimental.chat.system.transform"]({ sessionID }, output)
  return output.system.filter((line) => line.startsWith("[DEVTEAM:NO_GIT_BASH]"))
}

test("without Git Bash a top session's system prompt says so, a child's does not, and it goes after an install", async () => {
  const get = async ({ path }) => ({ data: { title: "t", parentID: path.id === "child" ? "s1" : undefined } })
  const { plugin } = await load(makeProject(), undefined, get)
  const bash = "C:\\Program Files\\Git\\bin\\bash.exe"
  await onPlatform({ env: { ProgramFiles: "C:\\Program Files" } }, async ({ add }) => {
    await bashCall(plugin)
    const [line] = await systemOf(plugin, "s1")
    assert.match(line, DIRECTIVE)
    assert.deepEqual(await systemOf(plugin, "child"), [])
    add(bash)
    await bashCall(plugin, "c2")
    assert.deepEqual(await systemOf(plugin, "s1"), [])
  })
})

test("POSIX never gets the Git Bash line", async () => {
  const { plugin } = await load(makeProject())
  await onPlatform({ platform: "linux" }, async () => {
    await bashCall(plugin)
    assert.deepEqual(await systemOf(plugin, "s1"), [])
  })
})

test("2.x: the Git Bash line arrives through the context hook", async () => {
  const { hooks } = await setupV2()
  await onPlatform({}, async () => {
    await hooks["tool.execute.before"](toolEvent("shell", { command: "ls" }))
    const request = { sessionID: "s1", system: [] }
    await hooks["session.context"](request)
    assert.ok(request.system.some((part) => DIRECTIVE.test(part.text)))
  })
})

test("POSIX still spawns a bare `bash`", async () => {
  const { plugin } = await load(makeProject())
  await onPlatform({ platform: "linux", env: { PATH: "/usr/bin" } }, async ({ spawned }) => {
    await bashCall(plugin)
    assert.deepEqual(spawned, ["bash"])
  })
})

// ── Which git `root()` runs ─────────────────────────────────────────────────
// A project whose `.git` is a file, on a simulated Windows: what git ran, and the checkout the hooks came from.
const PROJECT = "C:\\work\\proj"
const gitOn = async ({ platform, env = {}, files = [], directory = PROJECT }) => {
  const main = makeProject()
  mkdirSync(join(main, ".git"))
  const common = realpathSync(join(main, ".git"))
  const { plugin } = await load(directory)
  let result
  const setup = { platform, env, files: [join(directory, ".git"), REAL_BASH, ...files], git: () => common }
  await onPlatform(setup, async ({ executed, scripts }) => {
    await bashCall(plugin)
    result = { executed: [...new Set(executed)], swapped: scripts[0].startsWith(dirname(common)), script: scripts[0] }
  })
  return result
}
const REAL_GIT = "D:\\Git\\cmd\\git.exe"

test("a planted git in the current folder, a relative PATH entry or the project is never run", async () => {
  const planted = ["git.exe", "tools\\git.exe", `${PROJECT}\\git.exe`, `${PROJECT}\\app\\bin\\git.exe`]
  const Path = `;.;tools;${PROJECT};${PROJECT}\\app\\bin;D:\\Git\\cmd;D:\\real`
  const { executed, swapped } = await gitOn({ env: { Path }, files: [...planted, REAL_GIT] })
  assert.deepEqual(executed.map(fileKey), [fileKey(REAL_GIT)])
  assert.ok(swapped)
})

test("a git that cannot be started without a shell does not hide a later one", async () => {
  const rejected = ["D:\\shims\\git.cmd", "D:\\shims\\git.bat", "C:\\Users\\u\\AppData\\Local\\Microsoft\\WindowsApps\\git.exe"]
  const Path = "D:\\shims;C:\\Users\\u\\AppData\\Local\\Microsoft\\WindowsApps;D:\\Git\\cmd;D:\\real"
  const { executed } = await gitOn({ env: { Path }, files: [...rejected, REAL_GIT] })
  assert.deepEqual(executed.map(fileKey), [fileKey(REAL_GIT)])
})

test("with no git on PATH the default Git folder's cmd is used", async () => {
  const git = "C:\\Program Files\\Git\\cmd\\git.exe"
  const { executed } = await gitOn({ env: { ProgramFiles: "C:\\Program Files", Path: "D:\\real" }, files: [git] })
  assert.deepEqual(executed.map(fileKey), [fileKey(git)])
})

test("without a usable git nothing is run, and the hooks come from the opened folder", async () => {
  const { executed, script } = await gitOn({ env: { Path: `.;${PROJECT};D:\\real` }, files: ["git.exe", `${PROJECT}\\git.exe`] })
  assert.deepEqual(executed, [])
  assert.ok(script.startsWith(PROJECT), script)
})

test("a rejected bash, or a git with no bash beside it, does not hide a later one", async () => {
  const later = "E:\\tools\\bash.exe"
  for (const rejected of ["D:\\shims\\bash.cmd", "C:\\Windows\\System32\\bash.exe"]) {
    const env = { Path: `${win32.dirname(rejected)};E:\\tools` }
    assert.deepEqual(await spawnedOn({ env, files: [rejected, later] }), [fileKey(later)], rejected)
  }
  const bash = "D:\\Git\\bin\\bash.exe"
  const Path = "D:\\shims;C:\\x\\WindowsApps\\cmd;D:\\Git\\cmd"
  const files = ["D:\\shims\\git.exe", "C:\\x\\WindowsApps\\cmd\\git.exe", REAL_GIT, bash]
  assert.deepEqual(await spawnedOn({ env: { Path }, files }), [fileKey(bash)])
})

test("POSIX still runs a bare `git`", async () => {
  const main = makeProject()
  const directory = mkdtempSync(join(tmpdir(), "devteam-worktree-"))
  writeFileSync(join(directory, ".git"), "gitdir: elsewhere\n")
  const { plugin } = await load(directory)
  await onPlatform({ platform: "linux", git: () => join(main, ".git") }, async ({ executed }) => {
    await bashCall(plugin)
    assert.deepEqual([...new Set(executed)], ["git"])
  })
})

test("a delegation brief reaches the prompt hook with its parentage, unknown failing closed [adr-0135]", async () => {
  const dir = makeProject()
  const marker = `[DEVTEAM:DELEGATION ${"a".repeat(43)}]`
  const get = async ({ path }) => {
    if (path.id === "broken") throw new Error("server down")
    return { data: { title: "t", parentID: path.id === "child" ? "s1" : undefined } }
  }
  const { plugin } = await load(dir, undefined, get)
  const sent = async (sessionID, text) => {
    await plugin["chat.message"]({ sessionID }, { parts: [{ type: "text", text }] })
    return stdinOf(dir, "user-prompt-submit")
  }
  assert.deepEqual(await sent("top", `${marker}\nbrief`), { session_id: "top", prompt: `${marker}\nbrief` })
  assert.equal((await sent("child", marker)).parent_id, "s1")
  assert.equal((await sent("broken", marker)).parent_id, "unknown")
  assert.equal("parent_id" in (await sent("child", "an ordinary prompt")), false)
})

const onWindowsWith = async (env, run) => {
  const platform = Object.getOwnPropertyDescriptor(process, "platform")
  const names = ["PATH", "ProgramFiles", "ProgramFiles(x86)", "ProgramW6432", "LOCALAPPDATA"]
  const saved = names.map((name) => [name, process.env[name]])
  Object.defineProperty(process, "platform", { ...platform, value: "win32" })
  for (const name of names) delete process.env[name]
  Object.assign(process.env, env)
  try {
    return await run()
  } finally {
    Object.defineProperty(process, "platform", platform)
    for (const [name, value] of saved) {
      if (value === undefined) delete process.env[name]
      else process.env[name] = value
    }
  }
}

test("on Windows without Git Bash nothing is spawned or refused, and the user is warned once", async () => {
  const dir = makeProject()
  control(dir, "pre-tool-use", { code: 2, err: "BLOCKED" })
  const toasts = []
  const logs = []
  const stderr = []
  const client = {
    app: { log: async ({ body }) => void logs.push(body.message) },
    tui: { showToast: async ({ body }) => void toasts.push(body) },
    session: { messages: async () => ({ data: [] }), get: async () => ({ data: { title: "t" } }) },
  }
  const real = console.warn
  console.warn = (message) => stderr.push(message)
  try {
    await onWindowsWith({ PATH: "" }, async () => {
      const plugin = await DevTeamAgents({ client, directory: dir })
      await bashCall(plugin, "c1")
      await bashCall(plugin, "c2")
      await new Promise((resolve) => setImmediate(resolve))
    })
  } finally {
    console.warn = real
  }
  assert.equal(ran(dir, "pre-tool-use"), false)
  assert.equal(toasts.length, 1)
  assert.equal(toasts[0].variant, "warning")
  assert.match(toasts[0].message, /hooks and guards are OFF.*Install Git for Windows/)
  assert.equal(stderr.length, 1)
  assert.equal(logs.filter((message) => /Git Bash was not found/.test(message)).length, 1)
})

test("on Windows the dispatchers run from a PATH whose first bash is WSL's", { skip: process.platform !== "win32" }, async () => {
  const dir = makeProject()
  const root = join(plugin2.server.findGitBash([dir]), "..", "..")
  control(dir, "pre-tool-use", { code: 2, err: "BLOCKED: from PowerShell" })
  const { plugin } = await load(dir)
  await onWindowsWith(
    { PATH: `${process.env.SystemRoot}\\System32;${join(root, "cmd")}`, ProgramFiles: process.env.ProgramFiles },
    () => assert.rejects(bashCall(plugin), /BLOCKED: from PowerShell/),
  )
})

test("2.x: on Windows without Git Bash, exactly one stderr line says the hooks are off", async () => {
  const written = []
  const real = { warn: console.warn, error: console.error }
  console.warn = console.error = (...args) => written.push(args.join(" "))
  try {
    await onWindowsWith({ PATH: "" }, async () => {
      const { dir, hooks, cleanup } = await setupV2()
      await hooks["tool.execute.before"](toolEvent("bash", { command: "ls" }))
      await hooks["tool.execute.before"](toolEvent("bash", { command: "ls" }, "call_2"))
      await new Promise((resolve) => setImmediate(resolve))
      assert.equal(ran(dir, "pre-tool-use"), false)
      cleanup()
    })
  } finally {
    Object.assign(console, real)
  }
  assert.equal(written.length, 1, written.join("\n"))
  assert.match(written[0], /Git Bash was not found.*hooks and guards are OFF/)
  assert.equal(written[0].includes("\n"), false)
})

test("session-start gets its own limit: longer on Windows, the default elsewhere", async () => {
  const dir = makeProject()
  const { plugin } = await load(dir)
  const delays = await timersOf(() => plugin.event({ event: { type: "session.created", properties: { info: { id: "s1" } } } }))
  assert.ok(existsSync(join(dir, "session-start.stdin")), "the hook ran")
  assert.deepEqual(delays.filter((ms) => ms >= 1000), [process.platform === "win32" ? 20000 : 5000])
})

test("the prompt and post-tool limits are longer on Windows only", async () => {
  const dir = makeProject()
  const { plugin } = await load(dir)
  const windows = process.platform === "win32"
  const prompted = await timersOf(() =>
    plugin["chat.message"]({ sessionID: "s1" }, { parts: [{ type: "text", text: "hello there" }] }),
  )
  assert.ok(prompted.includes(windows ? 30000 : 12000), String(prompted))
  const finished = await timersOf(() =>
    plugin["tool.execute.after"]({ tool: "bash", sessionID: "s1", callID: "c1" }, { output: "ok", metadata: { exit: 0 } }),
  )
  assert.ok(finished.includes(windows ? 20000 : 5000), String(finished))
})

test("the idle hook gets 30 s on Windows and keeps the task-board limit elsewhere", async () => {
  const dir = makeProject()
  const { plugin } = await load(dir)
  const delays = await timersOf(() => plugin.event({ event: { type: "session.idle", properties: { sessionID: "s1" } } }))
  assert.ok(delays.includes(process.platform === "win32" ? 30000 : 12000), String(delays))
})
