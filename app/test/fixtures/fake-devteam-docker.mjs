#!/usr/bin/env node
/**
 * A fake `devteam` for the Docker Environment tests (ADR-0081): `docker project|status|usage|logs|
 * stop|clean` answer the JSON document named by an environment variable.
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
  default:
    process.stderr.write('devteam: error: unknown docker command\n');
    process.exit(2);
}
