/**
 * The named operations: their validation, and — since this build's write actions
 * landed — the argv each one builds and the payload each one reads back.
 */

import { readFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

import { describe, expect, it } from 'vitest';

import { ACCOUNT_COMMANDS } from '../src/cli/accountCommands.js';
import { DOCKER_STORE_NEUTRAL_COMMANDS } from '../src/cli/dockerCommands.js';
import { GIT_STORE_NEUTRAL_COMMANDS } from '../src/cli/gitCommands.js';
import { WORKFLOW_STORE_NEUTRAL_COMMANDS } from '../src/cli/workflowCommands.js';
import {
  asUpdateCheck,
  asUpdateReport,
  asPluginInstall,
  isNewerVersion,
  ALLOWED_COMMANDS,
  credentialsOpsProblem,
  secretValuesOf,
  asIntegrationList,
  asIntegrationTestReport,
  asIntegrationPrepareReport,
  integrationConfigSet,
  integrationConfigUnset,
  integrationPrepare,
  integrationConnect,
  integrationDisconnect,
  integrationList,
  integrationResources,
  integrationShow,
  integrationTest,
  INTEGRATION_NAME,
  COMMAND_SHAPES,
  GATED_COMMANDS,
  asStoreGcReport,
  collectOldVersions,
  READ_ONLY_COMMANDS,
  argvProblem,
  validateEntryName,
  applyUpgrade,
  asBindReport,
  asPinReport,
  asSyncAllReport,
  asSkillDetail,
  asSkillInstallReport,
  asSkillList,
  asSkillRemoveReport,
  installSkill,
  listSkills,
  removeSkill,
  showSkill,
  asUnbindReport,
  asUpgradePlan,
  asUpgradeReport,
  bindProject,
  installTools,
  listTools,
  asToolsReport,
  catalogEntry,
  catalogListing,
  listProjects,
  planUpgrade,
  planMigration,
  applyMigration,
  asMigrationPlan,
  asMigrationReport,
  run,
  setPin,
  prefsList,
  prefsSet,
  prefsUnset,
  asProjectPreferences,
  asPreferenceWrite,
  syncAllProjects,
  syncProject,
  unbindProject,
} from '../src/cli/operations.js';
import { scanTopLevelJson, parseSingleDocument } from '../src/cli/parse.js';
import type { CliContext } from '../src/cli/operations.js';
import type { PreferenceValue } from '../src/shared/api.js';
import { readLauncherManifest, resolveFixtureBinary } from './fixtures/launcher-manifest.js';

/** A copy of `body` with `key` dropped, for the "missing required key" validator tests. */
function omit(body: Record<string, unknown>, key: string): Record<string, unknown> {
  const copy = { ...body };
  delete copy[key];
  return copy;
}

const FAKE = fileURLToPath(new URL('./fixtures/fake-devteam.mjs', import.meta.url));
const REPO_ROOT = fileURLToPath(new URL('../..', import.meta.url));

/** A context whose binary does not exist, so a spawn is unmistakable in the result. */
function unspawnable(): CliContext {
  return { binary: join(REPO_ROOT, 'no-such-devteam-binary'), cwd: REPO_ROOT };
}

/**
 * `fakeContext()` hands `CliContext.binary` straight to `invokeDevteam`, which spawns it
 * with `shell: false` — the same policy `invoke.ts` documents for the real CLI. `FAKE` is
 * a `.mjs` script; POSIX runs it via its shebang, but Windows has no shebang support and
 * no association for `.mjs`, so the spawn cannot start it at all. Unlike
 * `invoke.test.ts`'s `run()`, this file cannot route around that by handing `node` the
 * script path as an argument: `operations.ts` itself decides the argv (`bind`, `list`, …)
 * from `context.binary` onward, so there is no seam here to insert an interpreter ahead
 * of the subcommand without changing production code for a test's sake. `FAKE_BINARY` is
 * the compiled launcher `launcher-global-setup.ts` built instead, on Windows, when one
 * built successfully; `launcherAvailable` says whether it did, and gates every
 * `it.skipIf` below.
 */
const { binary: FAKE_BINARY, available: launcherAvailable } = resolveFixtureBinary(
  FAKE,
  readLauncherManifest()?.fakeDevteam,
);

function fakeContext(scenario = 'ok'): CliContext {
  return { binary: FAKE_BINARY, cwd: REPO_ROOT, env: { FAKE_DEVTEAM_SCENARIO: scenario } };
}

const skipOnWindows = process.platform === 'win32';
const skipOnWindowsWithoutLauncher = skipOnWindows && !launcherAvailable;

/**
 * `source.indexOf(marker)`, except a missing marker throws instead of returning -1.
 *
 * This is the strongest cross-language guard in the repository — it fails a JS test
 * when a Python table is renamed — so it must not have a silent-failure mode. An
 * unchecked `-1` from a renamed marker turns `slice(x, -1)` into "the rest of the
 * file", and every subsequent `.toContain(tuple)` check on that slice can then pass by
 * accident for a tuple that merely appears somewhere later on, not because it is in
 * the table being asserted about.
 */
function markerIndex(source: string, marker: string, file: string): number {
  const index = source.indexOf(marker);
  if (index === -1) {
    throw new Error(`expected to find the marker ${JSON.stringify(marker)} in ${file}, but it is not there`);
  }
  return index;
}

/**
 * The classification tables, read out of `compat.py` rather than restated here. A command
 * moved between them in the framework has to fail this test — which is the whole reason to
 * parse the source file instead of keeping a copy of the answer.
 */
function classificationTables() {
  const file = join(REPO_ROOT, 'scripts', 'lib', 'devteam', 'compat.py');
  const source = readFileSync(file, 'utf8');
  const mutatingStart = markerIndex(source, 'MUTATING = {', file);
  const readOnlyStart = markerIndex(source, 'READ_ONLY = {', file);
  const storeNeutralStart = markerIndex(source, 'STORE_NEUTRAL = {', file);
  const needsMachineLayoutStart = markerIndex(source, 'NEEDS_MACHINE_LAYOUT = {', file);
  return {
    mutating: source.slice(mutatingStart, readOnlyStart),
    readOnly: source.slice(readOnlyStart, storeNeutralStart),
    storeNeutral: source.slice(storeNeutralStart, needsMachineLayoutStart),
  };
}

function tupleLiteral(command: readonly string[]): string {
  const key = command.map((part) => `"${part}"`).join(', ');
  return command.length === 1 ? `(${key},)` : `(${key})`;
}

describe('what this slice is allowed to run', () => {
  it('keeps every READ_ONLY_COMMANDS entry in compat.READ_ONLY (account leaves and `workflow export` in STORE_NEUTRAL) and out of compat.MUTATING', () => {
    const { mutating, readOnly, storeNeutral } = classificationTables();
    const account = new Set([...ACCOUNT_COMMANDS, ...WORKFLOW_STORE_NEUTRAL_COMMANDS, ...DOCKER_STORE_NEUTRAL_COMMANDS, ...GIT_STORE_NEUTRAL_COMMANDS].map((command) => command.join(' ')));
    for (const command of READ_ONLY_COMMANDS) {
      const tuple = tupleLiteral(command);
      if (account.has(command.join(' '))) {
        expect(storeNeutral, `${command.join(' ')} should be in compat.STORE_NEUTRAL`).toContain(tuple);
      } else {
        expect(readOnly, `${command.join(' ')} should be in compat.READ_ONLY`).toContain(tuple);
      }
      expect(mutating, `${command.join(' ')} must not be in compat.MUTATING`).not.toContain(tuple);
    }
  });

  it('gates exactly the project lifecycle plus `doctor`, and every one is `compat.MUTATING`', () => {
    // The tension the brief left open for `doctor` alone: the slice was specified
    // read-only and the diagnosis screen is `devteam doctor`, which `compat.MUTATING`
    // lists because it repairs what it finds. The same tension now applies to the five
    // project-lifecycle commands the write actions added — each one must be admitted
    // here rather than reclassified as read-only to dodge the gate.
    const { mutating, readOnly } = classificationTables();
    expect(GATED_COMMANDS.map((command) => command.join(' '))).toEqual([
      'doctor',
      'bind',
      'unbind',
      'sync',
      'pin',
      'upgrade',
      // A v2 install converted from the bind dialog (ADR-0015 amendment). `--untrack` is the
      // one path by which this app causes a git operation — pinned below.
      'migrate',
      'prefs set',
      'prefs unset',
      'plugin install',
      'plugin enable',
      'plugin disable',
      'plugin config set',
      'plugin config unset',
      'plugin run',
      'plugin global install',
      'plugin global enable',
      'plugin global disable',
      'plugin global config set',
      'plugin global config unset',
      // ADR-0023: connect writes the account config and the token (over stdin), test writes the
      // machine-local status record.
      'integration connect',
      'integration disconnect',
      'integration config set',
      'integration config unset',
      'integration prepare',
      'integration test',
      // ADR-0024: the local credentials file's two writes; `cred local show` is read-only.
      'cred local init',
      'cred local patch',
      // ADR-0053 § 5: lists plaintext secrets, or with --apply moves them into the secret store.
      'cred local secure',
      // Acknowledging a notification writes that project's seen marks — admitted as a
      // write rather than dressed up as a read.
      'notifications ack',
      'skills install',
      'skills remove',
      // ADR-0060: downloads helper tools onto the machine; the only gated command with its own deadline.
      'tools install',
      // ADR-0076: removes the core versions no project uses, in the background. The keep-set is the CLI's.
      'store gc',
      // Grants Codex's Windows sandbox read access to devteam's folders: the Repair access button, after a confirmation.
      'store access',
      // ADR-0078: the update banner's button, run only from an explicit click. `--check` reads only.
      'update',
      // ADR-0030: `start` sets the chosen folder up for the framework. `detect` only reads and
      // is in READ_ONLY_COMMANDS.
      'start',
      // ADR-0073: runs a workflow (repository, bind, provider commands). Its four siblings only read.
      'workflow run',
      // ADR-0086: records the user's decision at an approval step.
      'workflow answer',
      // ADR-0120 § 11: the pre-run check binds a throwaway workspace and writes, then removes, declared store shapes.
      'workflow clarify',
      // ADR-0085: writes the committed `docker.compose_files` key of project.json.
      'docker map',
    ]);
    for (const command of GATED_COMMANDS) {
      const tuple = tupleLiteral(command);
      expect(mutating, `${command.join(' ')} should be in compat.MUTATING`).toContain(tuple);
      expect(readOnly, `${command.join(' ')} must not be in compat.READ_ONLY`).not.toContain(tuple);
    }
  });

  it('runs nothing the framework has not classified at all', () => {
    const { mutating, readOnly, storeNeutral } = classificationTables();
    for (const command of ALLOWED_COMMANDS) {
      const tuple = tupleLiteral(command);
      expect(
        readOnly.includes(tuple) || mutating.includes(tuple) || storeNeutral.includes(tuple),
        `${command.join(' ')} is in neither compat table — is_mutating() fails closed on it`,
      ).toBe(true);
    }
  });

  it('never passes --reassign-identity, the one doctor flag that rewrites identity', () => {
    const source = readFileSync(
      fileURLToPath(new URL('../src/cli/operations.ts', import.meta.url)),
      'utf8',
    );
    // Only the comment explaining the rule may mention it; no argument vector may.
    expect(source).not.toContain("'--reassign-identity'");
  });

  it('never runs `cred get` — a value must not enter this app', () => {
    // ADR-0010: `cred get` refuses `--json` by design, and a secret must not reach the
    // app's memory, its logs or its renderer. The app shows references only.
    const flat = ALLOWED_COMMANDS.map((command) => command.join(' '));
    expect(flat).not.toContain('cred get');
    // ADR-0024 § 5 and ADR-0046: the allowlist widens to exactly the local-file leaves, nothing else.
    expect(flat.filter((command) => command.startsWith('cred')).sort()).toEqual([
      'cred local copy-value',
      'cred local init',
      'cred local patch',
      'cred local secure',
      'cred local show',
    ]);
    // ADR-0053: a value is resolved only inside a child process, never in this app.
    expect(flat).not.toContain('cred local exec');
  });

  it('classifies `cred local show` read-only and init/patch gated, patch needing a hash and no value flags', () => {
    expect(READ_ONLY_COMMANDS.map((c) => c.join(' '))).toContain('cred local show');
    expect(GATED_COMMANDS.map((c) => c.join(' '))).toEqual(expect.arrayContaining(['cred local init', 'cred local patch']));
    expect(argvProblem(['cred', 'local', 'patch', '--path', '/p', '--expect-hash', 'a'.repeat(64)])).toBeNull();
    expect(argvProblem(['cred', 'local', 'patch', '--path', '/p', '--ops', '[]'])).not.toBeNull();
    expect(argvProblem(['cred', 'local', 'show', 'extra'])).not.toBeNull();
    expect(argvProblem(['cred', 'local'])).not.toBeNull();
  });

  it('keeps COMMAND_SHAPES and ALLOWED_COMMANDS the same set, so neither can drift', () => {
    // The classification tests above read ALLOWED_COMMANDS; `run()` enforces COMMAND_SHAPES.
    // If the two ever diverged, one of those would be checking a list nothing consults —
    // which is the defect this whole section exists to close.
    expect(Object.keys(COMMAND_SHAPES).sort()).toEqual(ALLOWED_COMMANDS.map((c) => c.join(' ')).sort());
  });

  it('allows no command to be passed --json, which invoke.ts appends', () => {
    // A caller that supplies `--json` is a caller building an argv this layer did not mean
    // to build. Refusing it is what makes the boundary catch a call site that stopped
    // validating an operand.
    for (const [name, shape] of Object.entries(COMMAND_SHAPES)) {
      expect(Object.keys(shape.flags), name).not.toContain('--json');
      expect(Object.keys(shape.flags), name).not.toContain('--client-schemas');
      expect(Object.keys(shape.flags), name).not.toContain('--reassign-identity');
    }
  });
});

/**
 * The boundary, not the list.
 *
 * Every assertion in this block is about `run()` — the one door to `invokeDevteam`. The
 * tests above read tables; a table is only a guarantee if something consults it, and
 * before `argvProblem` nothing did: a `credGet()` calling `run(ctx, ['cred','get',key])`
 * typechecked, linted and left all 73 tests green.
 */
describe('the argv boundary refuses before it spawns', () => {
  it('refuses `cred get` from run() itself, without spawning anything', async () => {
    // Shaped exactly like the `credGet()` a future edit would add. The binary does not
    // exist, so a spawn would come back `unavailable`; `refused` with durationMs 0 is
    // proof no process was created.
    const result = await run(unspawnable(), ['cred', 'get', 'OPENAI_API_KEY'], (body) => body);
    expect(result.ok).toBe(false);
    if (result.ok) throw new Error('unreachable');
    expect(result.kind).toBe('refused');
    expect(result.durationMs).toBe(0);
    expect(result.message).toContain('not a command this app is allowed to run');
  });

  it('refuses every mutating command outside the gated list', async () => {
    // `bind`/`unbind`/`sync`/`pin`/`upgrade`/`migrate` are in the gated list, `prefs
    // set`/`prefs unset` came with the project settings screen; these remain refused
    // because nothing in this build spawns them.
    for (const args of [['export'], ['store', 'use'], ['cred', 'list'], ['uninstall']]) {
      const result = await run(unspawnable(), args, (body) => body);
      expect(result.ok, args.join(' ')).toBe(false);
      if (result.ok) throw new Error('unreachable');
      expect(result.kind, args.join(' ')).toBe('refused');
    }
  });

  it('builds migrate with the reviewed options, and applies it with --untrack and nothing else', async () => {
    const options = { providers: ['claude', 'codex'] as const, mode: 'link' as const };
    // The binary does not exist, so nothing runs; the result still names the argv built.
    const plan = await planMigration(unspawnable(), '/chosen/dir', options);
    const apply = await applyMigration(unspawnable(), '/chosen/dir', options);
    expect(plan.command).toContain('migrate /chosen/dir --provider claude --provider codex --mode link');
    expect(plan.command).not.toContain('--apply');
    expect(apply.command).toContain('migrate /chosen/dir --provider claude --provider codex --mode link --apply --untrack');
    // A flag migrate never takes is refused by the allow-list before any spawn.
    for (const args of [
      ['migrate', '/chosen/dir', '--pin', '3.0.0'],
      ['migrate', '/chosen/dir', '--apply', '--untrack', '--force'],
    ]) {
      const result = await run(unspawnable(), args, (body) => body);
      if (result.ok) throw new Error(`expected a refusal for ${args.join(' ')}`);
      expect(result.kind, args.join(' ')).toBe('refused');
    }
    expect(argvProblem(['migrate', '/chosen/dir', '--provider', 'claude', '--mode', 'link', '--apply', '--untrack'])).toBeNull();
  });

  it('parses the migrate plan and report the CLI emits, and names what a malformed one lacks', () => {
    const plan = {
      path: '/p', layout: 'pre-root', install_dir: '.claude/dev-team-agents', providers: ['claude'], mode: 'link',
      actions: ['a'], adopts_identity: true, memory_moves: [{ from: '.claude/user-data', to: '.dev-team-agents/user-data' }],
      context_paths_added: ['.claude/docs'], git_tracked: ['x'], git_tracked_artifacts: ['y'], preserved: ['user-data'],
    };
    expect(asMigrationPlan(plan)).toEqual(plan);
    expect(asMigrationPlan({ ...plan, memory_moves: [{ from: 1 }] })).toMatch(/memory_moves/);
    expect(asMigrationPlan({ ...plan, adopts_identity: 'yes' })).toMatch(/adopts_identity/);
    const report = {
      path: '/p', layout: 'root', project_id: 'id', version: '3.0.0', mode: 'link', providers: ['claude'],
      adopted_identity: false, memory_moved: [], context_paths_added: [], quarantined: [{ from: 'a', to: 'b' }],
      quarantine_dir: null, retired_links: [], git_tracked: [], git_tracked_artifacts: [], untracked: ['a'],
      untrack_problem: null, unrecognised: [],
    };
    expect(asMigrationReport(report)).toEqual(report);
    expect(asMigrationReport({ ...report, untrack_problem: 3 })).toMatch(/untrack_problem/);
    expect(asMigrationReport({ ...report, quarantine_dir: 1 })).toMatch(/quarantine_dir/);
  });

  it('refuses a `--project-id`-shaped or `--provider`-shaped flag on a command that does not take it', async () => {
    for (const args of [
      ['list', '--project-id', 'x'],
      ['catalog', '--provider', 'claude'],
      ['doctor', '--all'],
    ]) {
      const result = await run(unspawnable(), args, (body) => body);
      if (result.ok) throw new Error(`expected a refusal for ${args.join(' ')}`);
      expect(result.kind, args.join(' ')).toBe('refused');
      expect(result.message, args.join(' ')).toContain('may not be passed');
    }
  });

  it('refuses a flag no command declares, including --json and --reassign-identity', async () => {
    for (const args of [
      ['doctor', '--reassign-identity'],
      ['catalog', '--json'],
      ['list', '--all'],
      ['catalog', 'show', 'x', '--hint'],
    ]) {
      const result = await run(unspawnable(), args, (body) => body);
      if (result.ok) throw new Error(`expected a refusal for ${args.join(' ')}`);
      expect(result.kind, args.join(' ')).toBe('refused');
      expect(result.message, args.join(' ')).toContain('may not be passed');
    }
  });

  it('refuses an operand a command does not take', () => {
    expect(argvProblem(['list', 'extra'])).toContain('takes 0 operands');
    expect(argvProblem(['catalog', 'bogus'])).toContain('takes 0 operands');
    expect(argvProblem(['catalog', 'show', 'a', 'b'])).toContain('takes 1 operand');
  });

  it('refuses a --path with no value, or one that would read as a flag', () => {
    expect(argvProblem(['catalog', '--path'])).toContain('no value');
    expect(argvProblem(['catalog', '--path', '--json'])).toContain('another flag');
  });

  it('allows exactly the argv the operations build', () => {
    expect(argvProblem(['version'])).toBeNull();
    expect(argvProblem(['compat'])).toBeNull();
    expect(argvProblem(['list'])).toBeNull();
    expect(argvProblem(['catalog', '--path', '/tmp/x'])).toBeNull();
    expect(argvProblem(['catalog', 'agents', '--path', '/tmp/x'])).toBeNull();
    expect(argvProblem(['catalog', 'show', 'backend-developer', '--path', '/tmp/x'])).toBeNull();
    expect(argvProblem(['plugin', 'install', 'codegraph', '--requirement', 'codegraph', '--path', '/tmp/x'])).toBeNull();
    expect(argvProblem(['doctor', '--machine'])).toBeNull();
    // The store-only report had no screen left to show it, so its flag left the allow-list too.
    expect(argvProblem(['doctor', '--no-project'])).not.toBeNull();
  });

  it('refuses an empty argv rather than spawning a bare `devteam --json`', () => {
    expect(argvProblem([])).not.toBeNull();
  });
});

/**
 * The write actions' argv, against `unspawnable()` — the binary does not exist, so
 * `result.command` is the only thing worth reading: it is the exact argv `invokeDevteam`
 * would have spawned, and every assertion below is about what got into it.
 */
describe('the write actions build the argv the CLI documents', () => {
  it('bindProject repeats --provider once per provider, in a single positional path', async () => {
    const result = await bindProject(unspawnable(), '/tmp/project', {
      providers: ['claude', 'codex'],
      mode: 'link',
      pin: '3.0.0',
    });
    expect(result.command).toContain(
      'bind /tmp/project --no-tools --provider claude --provider codex --mode link --pin 3.0.0 --json',
    );
  });

  it('bindProject omits every flag it was not given', async () => {
    const result = await bindProject(unspawnable(), '/tmp/project');
    expect(result.command).toContain('bind /tmp/project --no-tools --json');
    expect(result.command).not.toContain('--provider');
    expect(result.command).not.toContain('--mode');
    expect(result.command).not.toContain('--pin');
  });

  it('bindProject always passes --no-tools, after the path and before any other flag', async () => {
    const result = await bindProject(unspawnable(), '/tmp/project', { providers: ['claude'] });
    expect(result.command).toContain('bind /tmp/project --no-tools --provider claude --json');
  });

  it('collectOldVersions runs `store gc --apply` and nothing wider (ADR-0076)', async () => {
    expect((await collectOldVersions(unspawnable())).command).toContain('store gc --apply --json');
    expect(argvProblem(['store', 'gc', '--apply'])).toBeNull();
    expect(argvProblem(['store', 'gc', '3.0.0'])).not.toBeNull();
    expect(argvProblem(['store', 'gc', '--force'])).not.toBeNull();
    expect(argvProblem(['store', 'use', '3.0.0'])).not.toBeNull();
    expect(argvProblem(['store', 'install'])).not.toBeNull();
    expect(asStoreGcReport({ removed: ['3.0.0', 7], kept: ['3.2.0'] })).toEqual({ removed: ['3.0.0'], kept: ['3.2.0'] });
    expect(asStoreGcReport({ removed: [] })).toBe('no `kept` array');
  });

  it('installTools and listTools take no operand and no flag', async () => {
    expect((await installTools(unspawnable())).command).toContain('tools install --json');
    expect((await listTools(unspawnable())).command).toContain('tools list --json');
    expect(argvProblem(['tools', 'install', 'semgrep'])).not.toBeNull();
    expect(argvProblem(['tools', 'install', '--force'])).not.toBeNull();
    expect(argvProblem(['tools', 'list', '--path', '/p'])).not.toBeNull();
    expect(argvProblem(['tools', 'install'])).toBeNull();
    expect(argvProblem(['tools', 'list'])).toBeNull();
    expect(argvProblem(['tools', 'remove'])).not.toBeNull();
  });

  it('bind accepts --no-tools as a bare flag only', () => {
    expect(argvProblem(['bind', '/p', '--no-tools'])).toBeNull();
    expect(argvProblem(['bind', '/p', '--no-tools', 'x'])).not.toBeNull();
  });

  it('unbindProject names its target by --project-id, never a path', async () => {
    const result = await unbindProject(unspawnable(), 'proj-1');
    expect(result.command).toContain('unbind --project-id proj-1 --json');
  });

  it('syncProject names its target by --project-id; syncAllProjects passes --all with no id', async () => {
    const one = await syncProject(unspawnable(), 'proj-1');
    expect(one.command).toContain('sync --project-id proj-1 --json');
    const all = await syncAllProjects(unspawnable());
    expect(all.command).toContain('sync --all --json');
    expect(all.command).not.toContain('--project-id');
  });

  it('setPin(id, version) passes the version and --path; setPin(id, null) is --release, never an empty string', async () => {
    const versioned = await setPin(unspawnable(), '/tmp/project', '3.1.0');
    expect(versioned.command).toContain('pin 3.1.0 --path /tmp/project --json');
    const released = await setPin(unspawnable(), '/tmp/project', null);
    expect(released.command).toContain('pin --path /tmp/project --release --json');
    // The one assertion this test exists for: `setPin(id, null)` must never reach the
    // CLI as `pin ''` or `pin ""`, either of which `cmd_pin` would refuse as "pass a
    // version to pin, or --release to clear the pin" rather than releasing anything.
    expect(released.command).not.toContain("pin ''");
    expect(released.command).not.toContain('pin ""');
  });

  it('prefsSet and prefsUnset always write --scope project, with values spelled the way _coerce reads them', async () => {
    const cases: readonly [PreferenceValue, string][] = [
      [true, 'true'],
      [false, 'false'],
      [null, 'null'],
      [24, '24'],
      [1.8, '1.8'],
      ['pt-BR', 'pt-BR'],
    ];
    for (const [value, spelled] of cases) {
      const result = await prefsSet(unspawnable(), '/tmp/project', 'some_key', value);
      expect(result.command).toContain(`prefs set some_key ${spelled} --scope project --path /tmp/project --json`);
      expect(result.command).not.toContain('--scope global');
    }
    const unset = await prefsUnset(unspawnable(), '/tmp/project', 'some_key');
    expect(unset.command).toContain('prefs unset some_key --scope project --path /tmp/project --json');
    const list = await prefsList(unspawnable(), '/tmp/project');
    expect(list.command).toContain('prefs list --path /tmp/project --json');
  });

  it('prefsSet refuses, without spawning, a value _coerce would misread or argparse would take as a flag', async () => {
    for (const [key, value] of [
      ['language', ''],
      ['language', ' en'],
      ['language', 'true'],
      ['language', 'None'],
      ['language', '--scope'],
      ['language', 'a\nb'],
      ['model_max_tokens', -1],
      ['model_max_tokens', Number.NaN],
      ['--scope', 'global'],
      ['Language', 'en'],
    ] as const) {
      const result = await prefsSet(unspawnable(), '/tmp/project', key, value);
      if (result.ok) throw new Error(`expected a refusal for ${key}=${String(value)}`);
      expect(result.kind, `${key}=${String(value)}`).toBe('refused');
      expect(result.durationMs).toBe(0);
    }
  });

  it('planUpgrade and applyUpgrade pass a path, never a project id, with --apply only on apply', async () => {
    const plan = await planUpgrade(unspawnable(), '/tmp/project');
    expect(plan.command).toContain('upgrade /tmp/project --json');
    expect(plan.command).not.toContain('--apply');
    const apply = await applyUpgrade(unspawnable(), '/tmp/project');
    expect(apply.command).toContain('upgrade /tmp/project --apply --json');
  });
});

/**
 * The write-action payload validators, against the real shapes captured from the CLI at
 * store version 2.48.0 (see `shared/api.ts`'s `BindReport` doc comment). Each one is
 * checked three ways: the real shape is accepted, an added key is tolerated (ADR-0014
 * § 2), and a missing required key is reported rather than silently dropped.
 */
describe('the global skills operations build the argv the CLI documents', () => {
  it('list passes the provider filter; show and remove always pass --root', async () => {
    expect((await listSkills(unspawnable(), 'codex')).command).toContain('skills list --provider codex --json');
    expect((await showSkill(unspawnable(), 'alpha', 'claude')).command).toContain('skills show alpha --root claude --json');
    expect((await removeSkill(unspawnable(), ' alpha ', 'claude')).command).toContain('skills remove alpha --root claude --json');
  });

  it('install repeats --provider and passes --replace and --link only when asked', async () => {
    const full = await installSkill(unspawnable(), '/picked/dir', { providers: ['claude', 'codex'], replace: true, link: true });
    expect(full.command).toContain('skills install --source /picked/dir --provider claude --provider codex --replace --link --json');
    const bare = await installSkill(unspawnable(), '/picked/dir', { providers: ['opencode'], replace: false, link: false });
    expect(bare.command).toContain('skills install --source /picked/dir --provider opencode --json');
    expect(bare.command).not.toContain('--replace');
    expect(bare.command).not.toContain('--link');
  });

  it('refuses, without spawning, a flag-shaped name or a root that is not an id', async () => {
    for (const result of [
      await showSkill(unspawnable(), '--json', 'claude'),
      await removeSkill(unspawnable(), 'alpha', '../etc'),
      await removeSkill(unspawnable(), 'alpha', '--root'),
      // Path-shaped names: the CLI refuses them too, but these must not rely on it.
      ...(await Promise.all(
        ['..', '.', '.hidden', 'a/b', 'a\\b', '/etc', 'C:evil', 'a\0b'].flatMap((name) => [
          showSkill(unspawnable(), name, 'claude'),
          removeSkill(unspawnable(), name, 'claude'),
        ]),
      )),
    ]) {
      expect(result.ok).toBe(false);
      if (!result.ok) expect(result.kind).toBe('refused');
    }
  });

  it('refuses flags the skills commands do not declare, including --root on install', () => {
    expect(argvProblem(['skills', 'install', '--source', '/x', '--root', 'claude'])).toContain('--root');
    expect(argvProblem(['skills', 'list', '--path', '/x'])).toContain('--path');
    expect(argvProblem(['skills', 'remove', 'a', 'b'])).toContain('takes 1 operand');
    expect(argvProblem(['skills'])).toContain('not a command');
  });
});

describe('global skills payload validation', () => {
  const record = {
    name: 'alpha',
    description: null,
    root: 'claude',
    root_path: '/h/.claude/skills',
    path: '/h/.claude/skills/alpha',
    providers: ['claude'],
    is_symlink: true,
    link_target: '/elsewhere/alpha',
    managed: false,
    status: 'ok',
    error: null,
  };

  it('reads a list, tolerating an added key, and treats an absent `exists` as present', () => {
    const parsed = asSkillList({
      provider: 'all',
      roots: [{ id: 'claude', path: '/h/.claude/skills', providers: ['claude'], install_target_for: [], surprise: 1 }],
      skills: [{ ...record, surprise: 1 }],
      count: 1,
    });
    expect(parsed).toMatchObject({ roots: [{ id: 'claude', exists: true }], skills: [{ name: 'alpha', is_symlink: true }] });
  });

  it('reports a missing required key rather than rendering nothing', () => {
    expect(asSkillList({ roots: [], count: 0 })).toBe('no `skills` array');
    expect(asSkillList({ roots: [], skills: [omit(record, 'managed')] })).toBe('a skill has no boolean `managed`');
    expect(asSkillList({ roots: [], skills: [{ ...record, status: 'odd' }] })).toContain('status');
  });

  it('reads show, install and remove answers', () => {
    expect(asSkillDetail({ ...record, body: '# hi', files: ['SKILL.md'], files_truncated: true })).toMatchObject({
      body: '# hi',
      files_truncated: true,
    });
    expect(
      asSkillInstallReport({
        name: 'alpha',
        source: '/s',
        linked: false,
        installed: [{ root: 'claude', path: '/p', providers: ['claude'], replaced: true, quarantined_to: '/q' }],
      }),
    ).toMatchObject({ name: 'alpha', installed: [{ replaced: true, quarantined_to: '/q' }] });
    expect(asSkillInstallReport({ name: 'alpha' })).toBe('no `installed` array');
    expect(
      asSkillRemoveReport({ name: 'a', root: 'claude', path: '/p', providers: [], action: 'unlinked', quarantined_to: null }),
    ).toMatchObject({ action: 'unlinked', quarantined_to: null });
    expect(asSkillRemoveReport({ name: 'a', root: 'claude', path: '/p', action: 'deleted' })).toContain('action');
  });
});

describe('bind reports carry preferences_import when the CLI sends it', () => {
  const base = {
    path: '/p',
    project_id: 'p',
    version: '2.48.0',
    mode: 'link',
    providers: ['claude'],
    artifacts: 1,
    identity_created: false,
    gitignore: 'unchanged',
    git_exclude: 'unchanged',
    retired: [],
    merged_project_files: [],
  };

  it('is absent from an older CLI, and null when there was no file', () => {
    const older = asBindReport(base);
    if (typeof older === 'string') throw new Error(older);
    expect('preferences_import' in older).toBe(false);
    const none = asBindReport({ ...base, preferences_import: null });
    if (typeof none === 'string') throw new Error(none);
    expect(none.preferences_import).toBeNull();
  });

  it('reads a real import report, and rejects a malformed one', () => {
    const report = asBindReport({
      ...base,
      preferences_import: {
        source: '.dev-team-agents/user-data/preferences.json',
        imported: ['language'],
        unchanged: [],
        conflicts: [],
        ignored: [{ key: 'x', reason: 'unknown' }, 'junk'],
        quarantined: '/q/preferences.json',
        problem: null,
      },
    });
    if (typeof report === 'string') throw new Error(report);
    expect(report.preferences_import?.imported).toEqual(['language']);
    expect(report.preferences_import?.ignored).toEqual([{ key: 'x', reason: 'unknown' }]);
    expect(asBindReport({ ...base, preferences_import: { source: 'x' } })).toContain('preferences_import');
  });
});

describe('preference payload validation', () => {
  it('reads prefs list and keeps only string origins', () => {
    const parsed = asProjectPreferences({
      project_id: 'p',
      version: '2.48.0',
      values: { language: 'en' },
      origin: { language: 'project', odd: 3 },
      unknown: ['x', 4],
    });
    if (typeof parsed === 'string') throw new Error(parsed);
    expect(parsed.origin).toEqual({ language: 'project' });
    expect(parsed.unknown).toEqual(['x']);
  });

  it('rejects a prefs list without values, origin or version', () => {
    expect(asProjectPreferences({ origin: {}, version: '1' })).toContain('values');
    expect(asProjectPreferences({ values: {}, version: '1' })).toContain('origin');
    expect(asProjectPreferences({ values: {}, origin: {} })).toContain('version');
  });

  it('reads prefs set and unset answers', () => {
    expect(asPreferenceWrite({ key: 'a', scope: 'project', value: 1, file: '/x' })).toEqual({ key: 'a', scope: 'project' });
    expect(asPreferenceWrite({ key: 'a', scope: 'project', removed: false })).toEqual({ key: 'a', scope: 'project', removed: false });
    expect(asPreferenceWrite({ scope: 'project' })).toContain('key');
  });
});

describe('write-action payload validation, against the real shapes', () => {
  const bindBody: Record<string, unknown> = {
    path: '/repo/project',
    project_id: 'abc-123',
    version: '2.48.0',
    mode: 'link',
    providers: ['claude'],
    artifacts: 42,
    identity_created: true,
    gitignore: '.gitignore',
    git_exclude: '.git/info/exclude',
    pin: null,
    fallback_reason: null,
    retired: [],
    merged_project_files: [],
    pruned: { unlinked: [], quarantined: [] },
  };

  it('accepts the real `bind`/single-`sync` shape, worktrees included', () => {
    const result = asBindReport({ ...bindBody, worktrees: [{ path: '/repo/wt' }] });
    if (typeof result === 'string') throw new Error(result);
    expect(result.project_id).toBe('abc-123');
    expect(result.pruned).toEqual({ unlinked: [], quarantined: [] });
    expect(result.worktrees).toEqual([{ path: '/repo/wt' }]);
  });

  it('tolerates a key the CLI added that this app does not know yet', () => {
    const result = asBindReport({ ...bindBody, a_future_field: 'value' });
    expect(typeof result).not.toBe('string');
  });

  it('reports a missing required key on `bind` rather than rendering nothing', () => {
    expect(asBindReport(omit(bindBody, 'artifacts'))).toBe('no numeric `artifacts`');
  });

  it('accepts the real `sync --all` shape', () => {
    const result = asSyncAllReport({ synced: [bindBody], problems: [] });
    if (typeof result === 'string') throw new Error(result);
    expect(result.synced).toHaveLength(1);
    expect(result.synced[0]?.project_id).toBe('abc-123');
  });

  it('reports a missing required key on `sync --all`', () => {
    expect(asSyncAllReport({ synced: [bindBody] })).toBe('no `problems` array');
  });

  it('accepts the real `unbind` shape', () => {
    const result = asUnbindReport({
      path: '/repo/project',
      project_id: 'abc-123',
      unlinked: ['.claude/settings.json'],
      quarantined: [{ to: '/store/quarantine/abc-123' }],
      kept: ['project.json'],
      problems: [],
    });
    if (typeof result === 'string') throw new Error(result);
    expect(result.quarantined).toEqual([{ to: '/store/quarantine/abc-123' }]);
  });

  it('tolerates an added key on `unbind`', () => {
    const result = asUnbindReport({
      path: '/repo/project',
      project_id: 'abc-123',
      unlinked: [],
      quarantined: [],
      kept: [],
      problems: [],
      a_future_field: 'value',
    });
    expect(typeof result).not.toBe('string');
  });

  it('reports a missing required key on `unbind`', () => {
    expect(
      asUnbindReport({ project_id: 'abc-123', unlinked: [], quarantined: [], kept: [], problems: [] }),
    ).toBe('no string `path`');
  });

  it('accepts the real `pin` shape, a set and a release alike', () => {
    const versioned = asPinReport({ project_id: 'abc-123', path: '/repo/project', pin: '3.1.0' });
    if (typeof versioned === 'string') throw new Error(versioned);
    expect(versioned.pin).toBe('3.1.0');
    const released = asPinReport({ project_id: 'abc-123', path: '/repo/project', pin: null });
    if (typeof released === 'string') throw new Error(released);
    expect(released.pin).toBeNull();
  });

  it('reports a missing required key on `pin`', () => {
    expect(asPinReport({ path: '/repo/project', pin: null })).toBe('no string `project_id`');
  });

  const upgradePlanBody: Record<string, unknown> = {
    path: '/repo/project',
    project_id: 'abc-123',
    from_layout: 1,
    to_layout: 2,
    files: 12,
    source: '.dev-team-agents/user-data',
    destination: '/store/data/projects/abc-123',
    state_destination: '/store/data/machines/m1/projects/abc-123',
    machine_local: ['state.json'],
    retained: ['docs/project.md'],
    collisions: [],
    git_tracked: ['.dev-team-agents/user-data/session-summary.md'],
    actions: ['copy 12 file(s)'],
  };

  it('accepts the real `upgrade` plan shape', () => {
    const result = asUpgradePlan(upgradePlanBody);
    if (typeof result === 'string') throw new Error(result);
    expect(result.files).toBe(12);
    expect(result.git_tracked).toEqual(['.dev-team-agents/user-data/session-summary.md']);
  });

  it('tolerates an added key on the `upgrade` plan', () => {
    expect(typeof asUpgradePlan({ ...upgradePlanBody, a_future_field: 'value' })).not.toBe('string');
  });

  it('reports a missing required key on the `upgrade` plan', () => {
    expect(asUpgradePlan(omit(upgradePlanBody, 'files'))).toBe('no numeric `files`');
  });

  it('accepts the real `upgrade --apply` shape', () => {
    const result = asUpgradeReport({
      path: '/repo/project',
      project_id: 'abc-123',
      from_layout: 1,
      to_layout: 2,
      copied: 12,
      retained: ['docs/project.md'],
      destination: '/store/data/projects/abc-123',
      state_destination: '/store/data/machines/m1/projects/abc-123',
      quarantined: null,
      state_pointer: '.dev-team-agents/memory-dir',
      memory_pointer: '.dev-team-agents/memory-dir',
      git_tracked: [],
    });
    if (typeof result === 'string') throw new Error(result);
    expect(result.quarantined).toBeNull();
    expect(result.copied).toBe(12);
  });

  it('reports a missing required key on `upgrade --apply`', () => {
    expect(
      asUpgradeReport({
        path: '/repo/project',
        project_id: 'abc-123',
        from_layout: 1,
        to_layout: 2,
        copied: 12,
        retained: [],
        destination: '/x',
        quarantined: null,
        state_pointer: '/x',
        memory_pointer: '/x',
        git_tracked: [],
      }),
    ).toBe('no string `state_destination`');
  });
});

/**
 * `catalogEntry`'s **call site**, not `validateEntryName`.
 *
 * Replacing `validateEntryName(name)` with `null` inside `catalogEntry` left the whole
 * suite green, because the validator was only ever called directly. These assertions go
 * through `catalogEntry` and pin the validator's own message, so the call site is what is
 * being tested — the argv boundary refuses `--json` too, but with different words.
 */
describe('catalogEntry validates the name it was given', () => {
  it('refuses an empty name without spawning, which only the validator catches', async () => {
    const result = await catalogEntry(unspawnable(), '   ');
    expect(result.ok).toBe(false);
    if (result.ok) throw new Error('unreachable');
    expect(result.kind).toBe('refused');
    expect(result.durationMs).toBe(0);
    expect(result.message).toContain('cannot be empty');
  });

  it('refuses an absurdly long name, which only the validator catches', async () => {
    const result = await catalogEntry(unspawnable(), 'x'.repeat(201));
    if (result.ok) throw new Error('unreachable');
    expect(result.message).toContain('200 characters');
  });

  it('refuses a flag-shaped name with the validator’s own words', async () => {
    const result = await catalogEntry(unspawnable(), '--json');
    if (result.ok) throw new Error('unreachable');
    expect(result.message).toContain('cannot begin with');
  });

  it('spawns the trimmed name, the same string the validator judged', async () => {
    // `validateEntryName` judged `name.trim()` while the argv carried the raw string, so a
    // name with trailing whitespace was validated in one form and sent in another.
    const result = await catalogEntry(fakeContext('ok'), '  backend-developer  ');
    // `command` is the argv as spawned, and both result branches carry it.
    expect(result.command).toContain('catalog show backend-developer');
    expect(result.command).not.toContain('  backend-developer  ');
  });
});

describe('catalog entry names', () => {
  it('accepts an ordinary name', () => {
    expect(validateEntryName('backend-developer')).toBeNull();
  });

  it('refuses a name that would be read as a flag', () => {
    // No shell is involved, so this is not injection — but argparse would read it as a
    // flag, and the renderer must not be able to choose one.
    expect(validateEntryName('--json')).toContain('flag');
    expect(validateEntryName('-h')).toContain('flag');
  });

  it('refuses an empty name, a non-string and an absurd one', () => {
    expect(validateEntryName('')).not.toBeNull();
    expect(validateEntryName('   ')).not.toBeNull();
    expect(validateEntryName(42)).not.toBeNull();
    expect(validateEntryName('x'.repeat(201))).not.toBeNull();
  });
});

describe('payload validation', () => {
  it.skipIf(skipOnWindowsWithoutLauncher)('reports a missing required key as a contract breach rather than rendering nothing', async () => {
    // `ok` emits `{ok, argv, current}` — no `projects`.
    const result = await listProjects(fakeContext('ok'));
    expect(result.ok).toBe(false);
    if (result.ok) throw new Error('unreachable');
    expect(result.kind).toBe('contract-breach');
    expect(result.message).toContain('projects');
  });

  it('refuses an unknown catalog kind without spawning anything', async () => {
    const result = await catalogListing(unspawnable(), 'agent' as never);
    expect(result.ok).toBe(false);
    if (result.ok) throw new Error('unreachable');
    expect(result.kind).toBe('refused');
    expect(result.durationMs).toBe(0);
  });

  it.skipIf(skipOnWindowsWithoutLauncher)('carries a malformed catalog entry’s flag and error into the row', async () => {
    const result = await catalogListing(fakeContext('catalog-malformed'), 'skills');
    if (!result.ok) throw new Error(`expected a payload: ${result.message}`);
    const broken = result.data.entries.find((entry) => entry.name === 'broken');
    expect(broken?.malformed).toBe(true);
    expect(broken?.error).toContain('frontmatter');
    // A well-formed entry must not be tagged.
    expect(result.data.entries.find((entry) => entry.name === 'project-context')?.malformed).toBeUndefined();
  });
});

/**
 * `path_exists`, in all four states the client can be handed.
 *
 * Hardcoding `path_exists: false` in the mapper kept every test green, because the only
 * `list` in the suite ran against an **empty** store — so the whole project-row mapping was
 * validated against zero rows. This block validates it against rows; `real-cli.test.ts`
 * does the same against a real, non-empty listing.
 */
describe.skipIf(skipOnWindowsWithoutLauncher)('the project row mapping', () => {
  it('distinguishes true, false and unknown, and maps the rest of the row', async () => {
    const result = await listProjects(fakeContext('list-projects'));
    if (!result.ok) throw new Error(`expected a payload: ${result.message}`);
    const byId = new Map(result.data.projects.map((project) => [project.project_id, project]));

    expect(result.data.current).toBe('3.0.0');
    expect(byId.get('p-true')?.path_exists).toBe(true);
    expect(byId.get('p-false')?.path_exists).toBe(false);
    // The two that must not become an affirmative `false`.
    expect(byId.get('p-absent')?.path_exists).toBeNull();
    expect(byId.get('p-junk')?.path_exists).toBeNull();

    // `layout` / `upgrade_available`: an affirmative value only when the CLI sent one of
    // the right type — Upgrade is disabled on `false` alone, so silence must stay `null`.
    expect(byId.get('p-true')?.upgrade_available).toBe(false);
    expect(byId.get('p-true')?.layout).toBe(2);
    expect(byId.get('p-false')?.upgrade_available).toBe(true);
    expect(byId.get('p-absent')?.upgrade_available).toBeNull();
    expect(byId.get('p-junk')?.upgrade_available).toBeNull();
    expect(byId.get('p-junk')?.layout).toBeNull();

    // `preferences`: kept when the CLI sent it, with anything of the wrong type reduced to
    // `null` (silence), and left out entirely when the CLI predates the field.
    expect(byId.get('p-true')?.preferences).toEqual({
      auto_update: true,
      worktree_active: false,
      suppress_notifications: ['session-end'],
    });
    expect(byId.get('p-false')?.preferences).toEqual({
      auto_update: null,
      worktree_active: null,
      suppress_notifications: true,
    });
    expect(byId.get('p-absent')?.preferences).toBeUndefined();

    expect(byId.get('p-true')?.providers).toEqual(['claude']);
    expect(byId.get('p-true')?.mode).toBe('link');
    expect(byId.get('p-false')?.pin).toBe('2.9.0');
    expect(byId.get('p-false')?.resolves_to).toBe('2.9.0');
    expect(byId.get('p-absent')?.mode).toBeNull();
    expect(byId.get('p-absent')?.pin).toBeNull();
    expect(byId.get('p-absent')?.resolves_to).toBeNull();
  });
});

/**
 * `toOperationResult`'s `kind`, per exit code. It had no unit test for any branch, and the
 * ternary fell through to `'environment'` — so an exit-1 error document was titled "The
 * environment is not ready".
 */
describe.skipIf(skipOnWindowsWithoutLauncher)('an error document gets the label its exit code means', () => {
  const cases: readonly [string, string, number][] = [
    ['findings-error-document', 'findings', 1],
    ['usage', 'usage', 2],
    ['environment', 'environment', 3],
    ['conflict', 'conflict', 4],
  ];

  for (const [scenario, kind, exitCode] of cases) {
    it(`maps exit ${exitCode} to \`${kind}\``, async () => {
      const result = await listProjects(fakeContext(scenario));
      expect(result.ok).toBe(false);
      if (result.ok) throw new Error('unreachable');
      expect(result.kind).toBe(kind);
      expect(result.exitCode).toBe(exitCode);
    });
  }

  it('reports an error document carried by exit 0 rather than labelling it', async () => {
    const result = await listProjects(fakeContext('error-document-exit-zero'));
    if (result.ok) throw new Error('unreachable');
    expect(result.kind).toBe('contract-breach');
    expect(result.message).toContain('exited 0 but emitted an error document');
  });

  it('keeps the CLI’s own hint rather than paraphrasing it', async () => {
    const result = await listProjects(fakeContext('environment'));
    if (result.ok) throw new Error('unreachable');
    expect(result.hint).toBe('Run `devteam update`.');
  });

  it('forwards only bounded safe paths from an integration prepare refusal', async () => {
    const result = await integrationPrepare(fakeContext('integration-prepare-conflict'), '/repo/project-1', 'github', 'repository', 'acme/app');
    if (result.ok) throw new Error('unreachable');
    expect(result.reason).toBe('path_collision');
    expect(result.details).toEqual({ paths: ['README.md', 'local/settings.json', 'extra-0.txt', 'extra-1.txt', 'extra-2.txt'] });
  });

  it('reports a payload arriving with exit 2, 3 or 4 as a breach rather than data', async () => {
    // Nothing in the CLI does this; the point is that the app says so instead of rendering it.
    const result = await listProjects(fakeContext('undocumented-exit'));
    if (result.ok) throw new Error('unreachable');
    expect(result.kind).toBe('contract-breach');
  });
});

describe('the top-level JSON scanner', () => {
  it('counts one object', () => {
    expect(scanTopLevelJson('{"ok": true}').values).toHaveLength(1);
  });

  it('counts two concatenated objects', () => {
    expect(scanTopLevelJson('{"ok":true}\n{"ok":true}\n').values).toHaveLength(2);
  });

  it('is not fooled by braces inside strings', () => {
    const text = '{"ok": true, "hint": "run {devteam} } } bind"}';
    expect(scanTopLevelJson(text).values).toEqual([text]);
  });

  it('is not fooled by escaped quotes', () => {
    const text = '{"ok": true, "error": "she said \\"no\\" }"}';
    expect(scanTopLevelJson(text).values).toEqual([text]);
    expect(parseSingleDocument(text).ok).toBe(true);
  });

  it('does not count a quoted run in a traceback as a document', () => {
    // `File "x", line 1` contains a valid JSON string. Counting it as a document reported
    // a python traceback as `multiple-documents` instead of `not-json`.
    const traceback = 'Traceback (most recent call last):\n  File "x", line 1\n';
    expect(scanTopLevelJson(traceback).values).toHaveLength(0);
    const verdict = parseSingleDocument(traceback);
    expect(verdict.ok).toBe(false);
    if (verdict.ok) throw new Error('unreachable');
    expect(verdict.reason).toBe('not-json');
  });

  it('reports a bare JSON scalar as the wrong shape, not as unparseable', () => {
    const verdict = parseSingleDocument('3\n');
    expect(verdict.ok).toBe(false);
    if (verdict.ok) throw new Error('unreachable');
    expect(verdict.reason).toBe('not-an-object');
  });

  it('separates a document from trailing non-JSON text', () => {
    const scan = scanTopLevelJson('{"ok":true}\ndevteam: a stray print\n');
    expect(scan.values).toHaveLength(1);
    expect(scan.garbage.length).toBeGreaterThan(0);
  });

  it('reports an unterminated value rather than silently dropping it', () => {
    expect(scanTopLevelJson('{"ok": true, "a": [').unterminated).not.toBeNull();
  });
});

// ── integrations (ADR-0023) ────────────────────────────────────────────────────────────

const FAKE_WRITE = fileURLToPath(new URL('./fixtures/fake-devteam-write.mjs', import.meta.url));
const NO_SPAWN_CONTEXT = { binary: '/nonexistent/devteam', cwd: '/tmp' } as const;
const skipWithoutShebang = process.platform === 'win32';

function integrationRaw(overrides: Record<string, unknown> = {}): Record<string, unknown> {
  return {
    name: 'github',
    title: 'GitHub',
    description: 'd',
    homepage: null,
    auth: { kind: 'token', label: 'Token', help: null, has_token: true, stale: false, backend: 'keychain' },
    fields: [
      { key: 'api_url', scope: 'account', type: 'string', label: 'API URL', required: true, default: 'https://api.github.com', options: null, resource: null, visible_when: null },
      { key: 'deployment', scope: 'account', type: 'enum', label: 'D', options: [{ value: 'cloud', label: 'Cloud' }], visible_when: { key: 'x', equals: 'y' } },
    ],
    account: { api_url: 'https://api.github.com' },
    project: null,
    detected: {},
    connected: true,
    project_configured: false,
    status: { state: 'unknown', checked_at: null, summary: '', facts: [] },
    ...overrides,
  };
}

describe('the integration commands are admitted with the right shapes', () => {
  it('lists the reads as read-only and the writes as gated, each with its own argv shape', () => {
    const flat = (list: readonly (readonly string[])[]) => list.map((c) => c.join(' '));
    expect(flat(READ_ONLY_COMMANDS)).toEqual(expect.arrayContaining(['integration list', 'integration show', 'integration resources']));
    expect(flat(GATED_COMMANDS)).toEqual(
      expect.arrayContaining(['integration connect', 'integration disconnect', 'integration config set', 'integration config unset', 'integration prepare', 'integration test']),
    );
    expect(argvProblem(['integration', 'connect', 'github', '--field', 'a=b', '--field', 'c=d', '--path', '/p'])).toBeNull();
    expect(argvProblem(['integration', 'disconnect', 'github', '--keep-token'])).toBeNull();
    // A token is never an argument: there is no flag that could carry one, and disconnect takes no path.
    expect(argvProblem(['integration', 'connect', 'github', '--token', 'x'])).not.toBeNull();
    expect(argvProblem(['integration', 'disconnect', 'github', '--path', '/p'])).not.toBeNull();
    expect(argvProblem(['integration', 'prepare', 'github', 'repository', 'acme/app', '--path', '/p'])).toBeNull();
    expect(argvProblem(['integration', 'prepare', 'github', 'repository', 'acme/app'])).not.toBeNull();
  });
});

describe('the integration operations refuse before spawning', () => {
  it('rejects names, keys, kinds, values, fields and tokens that do not match', async () => {
    const results = await Promise.all([
      integrationShow(NO_SPAWN_CONTEXT, null, '--all'),
      integrationShow(NO_SPAWN_CONTEXT, null, 'Has Caps'),
      integrationShow(NO_SPAWN_CONTEXT, null, `a${'b'.repeat(32)}`),
      integrationTest(NO_SPAWN_CONTEXT, null, '../x'),
      integrationDisconnect(NO_SPAWN_CONTEXT, '1github', false),
      integrationConfigSet(NO_SPAWN_CONTEXT, '/p', 'github', 'bad-key', 'x'),
      integrationConfigSet(NO_SPAWN_CONTEXT, '/p', 'github', '1key', 'x'),
      integrationConfigSet(NO_SPAWN_CONTEXT, '/p', 'github', 'key', '--flag'),
      integrationConfigSet(NO_SPAWN_CONTEXT, '/p', 'github', 'key', ''),
      integrationConfigSet(NO_SPAWN_CONTEXT, '/p', 'github', 'key', 'a\nb'),
      integrationConfigUnset(NO_SPAWN_CONTEXT, '/p', 'github', '--all'),
      integrationPrepare(NO_SPAWN_CONTEXT, '/p', 'github', 'bad-key', 'o/r'),
      integrationPrepare(NO_SPAWN_CONTEXT, '/p', 'github', 'repository', '--flag'),
      integrationResources(NO_SPAWN_CONTEXT, '/p', 'github', 'Repos'),
      integrationResources(NO_SPAWN_CONTEXT, '/p', 'github', '--x'),
      integrationConnect(NO_SPAWN_CONTEXT, null, 'github', { 'bad key': 'v' }, null),
      integrationConnect(NO_SPAWN_CONTEXT, null, 'github', { key: 'a\nb' }, null),
      integrationConnect(NO_SPAWN_CONTEXT, null, 'github', {}, 'tok\nen'),
      integrationConnect(NO_SPAWN_CONTEXT, null, 'github', {}, 'x'.repeat(5000)),
      integrationConnect(NO_SPAWN_CONTEXT, null, 'github', [] as unknown as Record<string, string>, null),
    ]);
    for (const [index, result] of results.entries()) {
      expect(result.ok, `case ${index}`).toBe(false);
      if (result.ok) continue;
      expect(result.kind).toBe('refused');
      expect(result.durationMs).toBe(0);
    }
    expect(INTEGRATION_NAME.test('github')).toBe(true);
  });
});

describe('integration prepare reports', () => {
  it('requires the integration and the complete preparation receipt', () => {
    const parsed = asIntegrationPrepareReport({
      integration: integrationRaw({ fields: [{ key: 'repository', scope: 'project', type: 'string', label: 'Repository', help: null, required: false, default: null, placeholder: null, options: [], resource: null, visible_when: null, binds_token: false, prepare: true }] }),
      preparation: { repository: 'acme/app', default_branch: 'main', active_branch: 'main', phases: [{ id: 'fetch', status: 'done', message: 'Fetched' }] },
    });
    expect(typeof parsed).not.toBe('string');
    expect(asIntegrationPrepareReport({ integration: integrationRaw(), preparation: { repository: 'acme/app', phases: [] } })).toContain('default_branch');
  });
});

describe('what an integration payload must contain', () => {
  it('reads a view and keeps scope, visibility and status', () => {
    const list = asIntegrationList({ project_id: null, integrations: [integrationRaw()] });
    if (typeof list === 'string') throw new Error(list);
    const view = list.integrations[0];
    expect(view?.fields.map((f) => [f.key, f.scope, f.visible_when?.equals ?? null])).toEqual([
      ['api_url', 'account', null],
      ['deployment', 'account', 'y'],
    ]);
    expect(view?.project).toBeNull();
    expect(view?.status.state).toBe('unknown');
  });

  it('reads auth.stale, treating an absent key (an older CLI) as false', () => {
    const read = (auth: Record<string, unknown>) => {
      const list = asIntegrationList({ integrations: [integrationRaw({ auth })] });
      if (typeof list === 'string') throw new Error(list);
      return list.integrations[0]?.auth.stale;
    };
    expect(read({ has_token: true, stale: true })).toBe(true);
    expect(read({ has_token: true, stale: false })).toBe(false);
    expect(read({ has_token: true })).toBe(false);
    expect(read({ has_token: true, stale: 'yes' })).toBe(false);
  });

  it('normalises an empty help to null so nothing renders an empty paragraph', () => {
    const list = asIntegrationList({
      integrations: [
        integrationRaw({
          auth: { kind: 'token', label: 'T', help: '', has_token: true, backend: null },
          fields: [{ key: 'api_url', scope: 'account', type: 'string', label: 'U', help: '' }],
        }),
      ],
    });
    if (typeof list === 'string') throw new Error(list);
    expect(list.integrations[0]?.fields[0]?.help).toBeNull();
    expect(list.integrations[0]?.auth.help).toBeNull();
  });

  it('reads binds_token, project_problem and a connect warning, defaulting them for an older CLI', () => {
    const fields = [
      { key: 'api_url', scope: 'account', type: 'string', label: 'U', binds_token: true },
      { key: 'email', scope: 'account', type: 'string', label: 'E' },
    ];
    const report = asIntegrationTestReport({
      integration: integrationRaw({ fields, project_problem: 'bad JSON' }),
      test: { ok: true, state: 'connected' },
      warning: 'mode-600 file',
    });
    if (typeof report === 'string') throw new Error(report);
    expect(report.integration.fields.map((f) => f.binds_token)).toEqual([true, false]);
    expect(report.integration.project_problem).toBe('bad JSON');
    expect(report.warning).toBe('mode-600 file');

    const older = asIntegrationTestReport({ integration: integrationRaw(), test: { ok: true, state: 'connected' } });
    if (typeof older === 'string') throw new Error(older);
    expect(older.integration.project_problem).toBeNull();
    expect(older.warning).toBeNull();
  });

  it('refuses documents the UI cannot render', () => {
    expect(asIntegrationList({})).toContain('integrations');
    expect(asIntegrationList({ integrations: [integrationRaw({ name: 'Bad Name' })] })).toContain('name');
    expect(asIntegrationList({ integrations: [integrationRaw({ connected: 'yes' })] })).toContain('connected');
    expect(asIntegrationList({ integrations: [integrationRaw({ auth: {} })] })).toContain('auth');
    expect(asIntegrationList({ integrations: [integrationRaw({ fields: [{ key: 'k', scope: 'team', type: 'string' }] })] })).toContain('scope');
    expect(asIntegrationTestReport({ integration: integrationRaw() })).toContain('test');
    expect(asIntegrationTestReport({ integration: integrationRaw(), test: { ok: 'true', state: 'connected' } })).toContain('ok');
  });
});

describe.skipIf(skipWithoutShebang)('the integration operations against the fixture CLI', () => {
  const cwd = tmpdir();
  const context = { binary: FAKE_WRITE, cwd };

  it('builds the argv with repeated --field pairs and the resolved path', async () => {
    const result = await integrationConnect(context, '/repo/project-1', 'demo', { api_url: 'https://x.test', mode: 'a' }, null);
    if (!result.ok) throw new Error(result.message);
    expect(result.command).toContain('integration connect demo --field api_url=https://x.test --field mode=a --path /repo/project-1 --json');
    expect(result.data.test.ok).toBe(true);
  });

  it('sends the token over stdin only, and sends nothing when there is no token', async () => {
    const withToken = await integrationConnect(context, null, 'demo', {}, 'ghp_secret_token_value');
    if (!withToken.ok) throw new Error(withToken.message);
    expect(withToken.command).not.toContain('ghp_secret_token_value');
    expect(JSON.stringify(withToken)).not.toContain('ghp_secret_token_value');
    expect(withToken.data.integration.status.summary).toBe('stdin_bytes=22');

    for (const token of [null, '']) {
      const kept = await integrationConnect(context, null, 'demo', {}, token);
      if (!kept.ok) throw new Error(kept.message);
      expect(kept.data.integration.status.summary).toBe('stdin_bytes=0');
    }
  });

  it('falls back to the context directory when there is no project, and passes --keep-token', async () => {
    const list = await integrationList(context, null);
    expect(list.command).toContain(`integration list --path ${cwd} --json`);
    if (!list.ok) throw new Error(list.message);
    expect(list.data.project_id).toBeNull();

    const kept = await integrationDisconnect(context, 'demo', true);
    expect(kept.command).toContain('integration disconnect demo --keep-token --json');
    const gone = await integrationDisconnect(context, 'demo', false);
    expect(gone.command).not.toContain('--keep-token');

    const set = await integrationConfigSet(context, '/p', 'demo', 'repository', 'o/r');
    expect(set.command).toContain('integration config set demo repository o/r --path /p --json');
    const unset = await integrationConfigUnset(context, '/p', 'demo', 'repository');
    if (!unset.ok) throw new Error(unset.message);
    expect(unset.data.removed).toBe(true);

    const resources = await integrationResources(context, '/p', 'demo', 'repos');
    if (!resources.ok) throw new Error(resources.message);
    expect(resources.data).toEqual({ items: [{ value: 'o/r', label: 'o/r' }], truncated: false });
  });
});

describe('secretValuesOf — what a credentials patch redacts', () => {
  it('collects a value set at a secret-named pointer', () => {
    expect(secretValuesOf([{ op: 'set', pointer: '/app/staging/password', value: 'p4ssword' }])).toEqual(['p4ssword']);
  });

  it('collects every string inside an appended database row, whatever its key', () => {
    const found = secretValuesOf([
      { op: 'set', pointer: '/devops/staging/database/-', value: { type: 'pg', host: 'db.test', password: 'row-secret' } },
    ]);
    expect(found.sort()).toEqual(['db.test', 'pg', 'row-secret']);
  });

  it('collects strings at any depth and in arrays, including keys no list names as secret', () => {
    const found = secretValuesOf([
      { op: 'set', pointer: '/app/staging', value: { dbPassphrase: 'created-secret', nested: [{ registryAuth: 'k-12345' }], port: 5432 } },
    ]);
    expect(found.sort()).toEqual(['created-secret', 'k-12345']);
  });

  it('ignores unset ops and empty strings', () => {
    expect(secretValuesOf([{ op: 'unset', pointer: '/a/password' }, { op: 'set', pointer: '/a/host', value: '' }])).toEqual([]);
  });
});

describe('credentialsOpsProblem — what `cred local patch` may be sent', () => {
  it('accepts set, unset and move, each with only the keys it defines', () => {
    expect(
      credentialsOpsProblem([
        { op: 'set', pointer: '/a', value: 'x' },
        { op: 'unset', pointer: '/b' },
        { op: 'move', from: '/c', pointer: '/d' },
      ]),
    ).toBeNull();
  });

  it('refuses a move without a from pointer, or one that carries a value', () => {
    expect(credentialsOpsProblem([{ op: 'move', pointer: '/d' }])).toMatch(/JSON pointer/);
    expect(credentialsOpsProblem([{ op: 'move', from: 'c', pointer: '/d' }])).toMatch(/JSON pointer/);
    expect(credentialsOpsProblem([{ op: 'move', from: '/c', pointer: '/d', value: 1 }])).toMatch(/takes no value/);
  });

  it('refuses an unknown op', () => {
    expect(credentialsOpsProblem([{ op: 'nuke', pointer: '/d' }])).toMatch(/`copy` or `reorder`/);
  });

  it('accepts copy and reorder, and refuses them malformed', () => {
    expect(credentialsOpsProblem([{ op: 'copy', from: '/c', pointer: '/d' }])).toBeNull();
    expect(credentialsOpsProblem([{ op: 'reorder', pointer: '/c', before: '/d' }])).toBeNull();
    expect(credentialsOpsProblem([{ op: 'reorder', pointer: '/c', before: null }])).toBeNull();
    expect(credentialsOpsProblem([{ op: 'copy', from: 'c', pointer: '/d' }])).toMatch(/JSON pointer/);
    expect(credentialsOpsProblem([{ op: 'reorder', pointer: '/c' }])).toMatch(/needs `before`/);
    expect(credentialsOpsProblem([{ op: 'reorder', pointer: '/c', before: 'd' }])).toMatch(/JSON pointer/);
  });

  it('accepts set-secret with a non-empty text value, and nothing else', () => {
    expect(credentialsOpsProblem([{ op: 'set-secret', pointer: '/a', value: 'x' }])).toBeNull();
    expect(credentialsOpsProblem([{ op: 'set-secret', pointer: '/a', value: '' }])).toMatch(/non-empty/);
    expect(credentialsOpsProblem([{ op: 'set-secret', pointer: '/a', value: 1 }])).toMatch(/non-empty/);
    expect(credentialsOpsProblem([{ op: 'set-secret', pointer: '/a' }])).toMatch(/non-empty/);
  });

  it('redacts a set-secret value from captured output', () => {
    expect(secretValuesOf([{ op: 'set-secret', pointer: '/a/pw', value: 'hunter2' }])).toEqual(['hunter2']);
  });
});

describe('asToolsReport (ADR-0060)', () => {
  const tool = { name: 'jq', version: '1.7', purpose: 'json', status: 'installed', method: 'download', path: '/b/jq', reason: null };

  it('reads the install document, a failed tool included', () => {
    const report = asToolsReport({
      bin_dir: '/b',
      platform: 'darwin-arm64',
      skipped_all: null,
      on_path: false,
      tools: [tool, { ...tool, name: 'semgrep', status: 'failed', reason: 'offline', path: null }],
    });
    expect(report).toMatchObject({ bin_dir: '/b', on_path: false, skipped_all: null });
    expect(typeof report === 'string' ? [] : report.tools.map((t) => t.status)).toEqual(['installed', 'failed']);
  });

  it('reads the all-skipped document with null fields', () => {
    expect(asToolsReport({ bin_dir: null, platform: null, skipped_all: '--no-tools', on_path: null, tools: [] })).toMatchObject({
      skipped_all: '--no-tools',
      on_path: null,
      tools: [],
    });
  });

  it('refuses a payload without tools, a nameless tool, or an unknown status', () => {
    expect(asToolsReport({})).toMatch(/tools/);
    expect(asToolsReport({ tools: [{ status: 'present' }] })).toMatch(/name/);
    expect(asToolsReport({ tools: [{ ...tool, status: 'weird' }] })).toMatch(/status/);
  });
});

describe('asPluginInstall: the provider configuration blocks', () => {
  const body = {
    plugin: { name: 'codegraph', enabled: true, ready: true, configured: true, config_fields: [], actions: [] },
    installation: { bin_dir: '/b', platform: 'darwin-arm64', skipped_all: null, on_path: true, tools: [] },
  };

  it('reads the problems of both blocks beside the installation', () => {
    const report = asPluginInstall({
      ...body,
      mcp: { changes: [], problems: [{ file: '.mcp.json', error: 'held lock', provider: 'claude' }] },
      instructions: { changes: [], retired: [], problems: [{ file: 'AGENTS.md', error: 'is not UTF-8', providers: ['codex', 'opencode'] }] },
    });
    expect(report).toMatchObject({
      installation: { bin_dir: '/b' },
      mcp: { problems: [{ file: '.mcp.json', error: 'held lock' }] },
      instructions: { problems: [{ file: 'AGENTS.md', error: 'is not UTF-8' }] },
    });
  });

  it('accepts a core that answers without the blocks', () => {
    const report = asPluginInstall(body);
    expect(report).toMatchObject({ installation: { bin_dir: '/b' } });
    expect(report).not.toHaveProperty('mcp');
    expect(report).not.toHaveProperty('instructions');
  });

  it('refuses a block that does not have the problems it promises', () => {
    expect(asPluginInstall({ ...body, mcp: {} })).toMatch(/mcp.*problems/);
    expect(asPluginInstall({ ...body, instructions: { problems: [{ file: 'CLAUDE.md' }] } })).toMatch(/instructions.*error/);
  });
});

describe('update and the project health check (ADR-0078)', () => {
  it('lets doctor take one project path, and update only --check', () => {
    expect(argvProblem(['doctor', '/resolved/project'])).toBeNull();
    expect(argvProblem(['doctor', '/a', '/b'])).toContain('takes 1 operand');
    expect(argvProblem(['doctor', '/p', '--reassign-identity'])).not.toBeNull();
    expect(argvProblem(['update'])).toBeNull();
    expect(argvProblem(['update', '--check'])).toBeNull();
    expect(argvProblem(['update', '--ref', 'v2.40.0'])).not.toBeNull();
    expect(argvProblem(['update', '--force'])).not.toBeNull();
    expect(argvProblem(['update', 'v2.40.0'])).toContain('takes 0 operands');
  });

  it('orders versions so a release beats its own pre-releases and nothing unreadable is newer', () => {
    expect(isNewerVersion('2.51.0', '2.50.3')).toBe(true);
    expect(isNewerVersion('v2.51.0', '2.51.0-dev.2')).toBe(true);
    expect(isNewerVersion('2.50.3', '2.51.0-dev.2')).toBe(false);
    expect(isNewerVersion('2.51.0', '2.51.0')).toBe(false);
    expect(isNewerVersion('2.51.0-dev.3', '2.51.0-dev.2')).toBe(true);
    expect(isNewerVersion('2.51.0', null)).toBe(true);
    expect(isNewerVersion('latest', '2.50.0')).toBe(false);
    expect(isNewerVersion('2.51.0', 'unknown')).toBe(false);
  });

  it('reads the check and the report the CLI answers with', () => {
    expect(asUpdateCheck({ latest_version: '2.51.0', current: '2.50.3' })).toEqual({
      latest_version: '2.51.0',
      current: '2.50.3',
      available: true,
    });
    expect(asUpdateCheck({ latest_version: '2.51.0', current: null })).toMatchObject({ current: null, available: true });
    expect(asUpdateCheck({})).toMatch(/latest_version/);
    expect(
      asUpdateReport({ version: '2.51.0', synced: 2, problems: [{ project_id: 'p', error: 'boom' }], integrity: { verified: false } }),
    ).toEqual({
      version: '2.51.0',
      integrityVerified: false,
      synced: 2,
      problems: [{ project_id: 'p', error: 'boom' }],
    });
    expect(asUpdateReport({ version: '2.51.0' })).toMatchObject({ integrityVerified: null });
    expect(asUpdateReport({})).toMatch(/version/);
  });
});
