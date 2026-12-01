#!/usr/bin/env node
/**
 * A fake `devteam` for the Docker tab tests (ADR-0081): `docker project|status|usage|logs|
 * stop|clean|up|down` answer the JSON document named by an environment variable.
 *
 * Every call appends its argv, as one JSON line, to the file named by `FAKE_DOCKER_LOG`, with
 * `--client-schemas <file>` taken off and `--json` kept, so a test asserts the canonical form.
 */

import { appendFileSync } from 'node:fs';

const args = process.argv.slice(2);
const schemas = args.indexOf('--client-schemas');
if (schemas !== -1) args.splice(schemas, 2);
if (process.env.FAKE_DOCKER_LOG) appendFileSync(process.env.FAKE_DOCKER_LOG, `${JSON.stringify(args)}\n`);

const out = (value) => process.stdout.write(`${JSON.stringify(value)}\n`);
const env = (key, fallback) => (process.env[key] === undefined ? fallback : JSON.parse(process.env[key]));
const words = args.filter((word) => !word.startsWith('--'));

if (args[0] !== 'docker') {
  process.stderr.write('devteam: error: not a docker command\n');
  process.exit(2);
}

switch (args[1]) {
  case 'project':
    out({ ok: true, ...env('FAKE_DOCKER_PROJECT', { has_compose: true }) });
    break;
  case 'status':
    out({ ok: true, ...env('FAKE_DOCKER_STATUS', {}) });
    break;
  case 'usage':
    out({ ok: true, ...env('FAKE_DOCKER_USAGE', {}) });
    break;
  case 'logs':
    out({ ok: true, ...env('FAKE_DOCKER_LOGS', {}), service: words[2] });
    break;
  case 'stop':
    out({ ok: true, ...env('FAKE_DOCKER_STOP', {}) });
    break;
  case 'clean':
    out({ ok: true, ...env(args.includes('--apply') ? 'FAKE_DOCKER_APPLY' : 'FAKE_DOCKER_CLEAN', {}) });
    break;
  case 'up':
    // `FAKE_DOCKER_UP_ERROR` / `FAKE_DOCKER_UP_APPLY_ERROR`: an error document with its exit code, e.g. a refusal's `details`.
    // A preview with leftover volumes is an ordinary body whose `risks` carry `{ service: null, flag: 'reuses_volumes', detail }`.
    if (env(args.includes('--apply') ? 'FAKE_DOCKER_UP_APPLY_ERROR' : 'FAKE_DOCKER_UP_ERROR', null) !== null) {
      const failure = env(args.includes('--apply') ? 'FAKE_DOCKER_UP_APPLY_ERROR' : 'FAKE_DOCKER_UP_ERROR', null);
      out({ ok: false, error: failure.error, exit_code: failure.exit_code, ...(failure.details ? { details: failure.details } : {}) });
      process.exit(failure.exit_code);
    }
    out({ ok: true, ...env(args.includes('--apply') ? 'FAKE_DOCKER_UP_APPLY' : 'FAKE_DOCKER_UP', {}) });
    break;
  case 'map':
    // `FAKE_DOCKER_MAP_ERROR`: an error document with its exit code and `details.reason`, as the CLI's refusals answer.
    if (env('FAKE_DOCKER_MAP_ERROR', null) !== null) {
      const failure = env('FAKE_DOCKER_MAP_ERROR', null);
      out({ ok: false, error: failure.error, exit_code: failure.exit_code, ...(failure.details ? { details: failure.details } : {}) });
      process.exit(failure.exit_code);
    }
    out({ ok: true, ...env('FAKE_DOCKER_MAP', {}) });
    break;
  case 'down':
    out({ ok: true, ...env('FAKE_DOCKER_DOWN', {}) });
    break;
  default:
    process.stderr.write('devteam: error: unknown docker command\n');
    process.exit(2);
}
