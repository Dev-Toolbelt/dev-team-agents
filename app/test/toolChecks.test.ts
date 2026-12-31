/** A tool destination's failed checks in the app's language, recognised by `id` and `reason` (ADR-0014 § 2). */
import { describe, expect, it } from 'vitest';

import { parseWorkflowPreflight } from '../src/cli/workflowOperations.js';
import type { WorkflowCheck } from '../src/shared/api.js';
import { createTranslator } from '../src/shared/i18n/index.js';
import { localizeToolCheck } from '../src/shared/toolChecks.js';

const t = createTranslator('pt-BR');
const where = { folder: '/p/site', provider: 'codex' };
const failed = (id: string, reason?: string): WorkflowCheck => ({ id, ok: false, message: 'as the CLI wrote it', fix: 'its fix', ...(reason !== undefined ? { reason } : {}) });

describe('localizeToolCheck', () => {
  it('tells a pt-BR user to bind the folder, with the command', () => {
    const answer = localizeToolCheck(failed('folder', 'unbound'), [failed('folder', 'unbound')], where, t);
    expect(answer.message).toBe('/p/site não está configurada com o devteam neste computador.');
    expect(answer.fix).toContain('Vincule a pasta primeiro');
    expect(answer.command).toBe('devteam bind "/p/site"');
  });

  it('says git init first when the folder is not a repository either', () => {
    const answer = localizeToolCheck(failed('folder', 'unbound'), [failed('folder', 'unbound'), failed('git', 'no-git')], where, t);
    expect(answer.fix).toMatch(/git init.*Depois vincule/);
  });

  it('names the AI tool that was asked about', () => {
    const check = failed('provider-bound', 'provider-unbound');
    expect(localizeToolCheck(check, [check], where, t).message).toContain('codex');
  });

  it.each([failed('folder'), failed('folder', 'something-new'), failed('git', 'unbound'), failed('core', 'no-git')])(
    'shows the CLI its own text without a reason it knows (%j)',
    (check) => {
      expect(localizeToolCheck(check, [check], where, t)).toBe(check);
    },
  );

  it('reads the reason from the preflight answer', () => {
    expect(parseWorkflowPreflight({ ready: false, checks: [failed('folder', 'unbound')] })).toMatchObject({ checks: [{ reason: 'unbound' }] });
  });
});
