#!/usr/bin/env node
/**
 * A fake `devteam` for the Git tab tests (docs/development/git-integration-app-tab.md): `git worktrees|
 * status|branches|log|commit|diff|prs` answer the JSON document named by an environment variable.
 *
 * Every call appends its argv, as one JSON line, to the file named by `FAKE_GIT_LOG`, with
 * `--client-schemas <file>` taken off and `--json` kept, so a test asserts the canonical form.
 */

import { appendFileSync } from 'node:fs';

const args = process.argv.slice(2);
const schemas = args.indexOf('--client-schemas');
if (schemas !== -1) args.splice(schemas, 2);
if (process.env.FAKE_GIT_LOG) appendFileSync(process.env.FAKE_GIT_LOG, `${JSON.stringify(args)}\n`);

const out = (value) => process.stdout.write(`${JSON.stringify(value)}\n`);
const env = (key, fallback) => (process.env[key] === undefined ? fallback : JSON.parse(process.env[key]));

if (args[0] !== 'git') {
  process.stderr.write('devteam: error: not a git command\n');
  process.exit(2);
}

const KEYS = {
  worktrees: 'FAKE_GIT_WORKTREES',
  status: 'FAKE_GIT_STATUS',
  branches: 'FAKE_GIT_BRANCHES',
  log: 'FAKE_GIT_LOG_PAGE',
  commit: 'FAKE_GIT_COMMIT',
  diff: 'FAKE_GIT_DIFF',
  prs: 'FAKE_GIT_PRS',
};

// `cleanup` answers its preview or, with `--apply`, its own document; `FAKE_GIT_CLEANUP_ERROR` is an error document with an exit code.
const key = args[1] === 'cleanup' ? (args.includes('--apply') ? 'FAKE_GIT_CLEANUP_APPLY' : 'FAKE_GIT_CLEANUP') : KEYS[args[1]];
if (key === undefined) {
  process.stderr.write('devteam: error: unknown git command\n');
  process.exit(2);
}
out({ ok: true, ...env(key, {}) });
