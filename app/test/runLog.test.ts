import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';

import { redact, stripInvisible } from '../src/main/redact.js';
import { buildCheckLog, buildRunLog, JOURNAL_CHAR_LIMIT, journalLine, JOURNAL_LINE_LIMIT, logFileName, newJournal, type CheckJournal, type LogEnvironment, type RunJournal, type RunLogSource } from '../src/main/runLog.js';
import type { WorkflowSnapshot } from '../src/shared/api.js';

const environment: LogEnvironment = {
  appVersion: '1.2.3',
  cliVersion: '2.0.0',
  coreVersion: '2.0.0',
  system: 'Windows_NT 10.0.19045 (x64)',
  home: 'C:\\Users\\maria',
  caseInsensitivePaths: true,
};

function snapshot(over: Partial<WorkflowSnapshot> = {}): WorkflowSnapshot {
  return {
    projectPath: 'C:\\Users\\maria\\site',
    workflow: 'logo-kit',
    run_id: 'run-1',
    label: 'Kit',
    state: 'ended',
    steps: [{ id: 'trace', title: 'Trace the logo', status: 'failed', started_at: 1_800_000_000, finished_at: 1_800_000_090, message: 'the trace failed', findings: [{ level: 'error', category: 'files', message: 'no file' }] }],
    activity: [],
    end: { reason: 'failed', failed_step: 'trace', resumable: true, written: ['brand/logo.svg'] },
    approval: null,
    problem: 'The AI tool stopped.',
    ...over,
  } as unknown as WorkflowSnapshot;
}

function journalOf(count: number): RunJournal {
  const journal = newJournal(1_800_000_000_000, { workflow: 'logo-kit', provider: 'claude', inputs: ['logo: client.png'], options: {} });
  for (let n = 0; n < count; n += 1) journalLine(journal, { at: 1_800_000_000_000 + n, level: 'info', step: 'trace', message: `line ${n}`, detail: `detail ${n}` });
  return journal;
}

const source = (over: Partial<RunLogSource> = {}): RunLogSource => ({ path: 'C:\\Users\\maria\\site', standalone: false, snapshot: snapshot(), journal: journalOf(3), record: null, ...over });

describe('the run log', () => {
  it('says what ran, how it ended, every step and every line with its detail', () => {
    const journal = journalOf(3);
    journal.exit = { code: 1, signal: null, stderr: 'Traceback: boom' };
    const log = buildRunLog(source({ journal }), environment);
    for (const part of [
      'App version: 1.2.3',
      'System: Windows_NT 10.0.19045 (x64)',
      'AI tool: claude',
      'Workflow: logo-kit',
      'Run id: run-1',
      'Label: Kit',
      'Destination: project ~\\site',
      'Status: failed',
      'Failed step: trace',
      'Exit code: 1',
      'The AI tool stopped.',
      '1. trace (Trace the logo): failed, 1m 30s',
      'INFO (trace) line 2',
      '    detail 2',
      '- (trace) error files: no file',
      '- logo: client.png',
      '- brand/logo.svg',
      'Traceback: boom',
    ])
      expect(log).toContain(part);
  });

  it('says when lines were dropped, and prefers the stored events when they hold more', () => {
    expect(buildRunLog(source({ journal: journalOf(JOURNAL_LINE_LIMIT + 2) }), environment)).toContain("Note: 2 earlier lines were dropped by the app's cap.");

    const events = Array.from({ length: 300 }, (_, n) => ({ event: 'activity', step: 'trace', message: `stored ${n}`, at: 1_800_000_000 + n, ...(n === 0 ? { exit_code: 2 } : {}) }));
    const record = {
      run_id: 'run-1',
      environment: { devteam_cli: '9.9.9', devteam_core: '9.9.8', os: 'Windows-11', provider_version: '3.1.0' },
      inputs: { logo: ['C:\\Users\\maria\\Downloads\\client.png'], mark: ['/home/maria/Downloads/mark.svg'] },
      clarification: { rounds: 1, outcome: 'answered', items: [{ question: 'Which colour?', answer: 'Blue' }] },
      steps: [{ id: 'trace', status: 'failed', events }],
    };
    const log = buildRunLog(source({ record }), environment);
    expect(log).toContain('stored 299');
    expect(log).toContain('exit_code: 2');
    expect(log).not.toContain('line 2');
    expect(log).toContain('at most 300 events per step');
    expect(log).toContain('devteam CLI version: 9.9.9');
    expect(log).toContain('System: Windows-11');
    expect(log).toContain('AI tool version: 3.1.0');
    expect(log).toContain('Q: Which colour?\nA: Blue');
    expect(log).toContain('- logo: client.png');
    expect(log).toContain('- mark: mark.svg');
    expect(log).not.toContain('Downloads');
  });

  it('is still useful for a run that never started', () => {
    const journal = newJournal(1_800_000_000_000, { workflow: 'logo-kit', provider: 'codex', inputs: [], options: {} });
    journal.exit = { code: 2, signal: null, stderr: 'the folder is not a project bound on this machine' };
    const never = snapshot({ run_id: null, steps: [], problem: 'The run did not start.', end: { reason: 'refused' } as unknown as WorkflowSnapshot['end'] });
    const log = buildRunLog(source({ snapshot: never, journal }), environment);
    expect(log).toContain('Run id: (none: the run never started)');
    expect(log).toContain('Status: did not start (refused)');
    expect(log).toContain('AI tool: codex');
    expect(log).toContain('Exit code: 2');
    expect(log).toContain('not a project bound');
  });

  it('writes the home folder as ~ in either slash, and leaves a sibling folder alone', () => {
    const journal = journalOf(0);
    journalLine(journal, { at: 0, level: 'info', step: null, message: 'c:/users/maria/site and C:\\Users\\maria and C:\\Users\\mariana' });
    const log = buildRunLog(source({ journal }), environment);
    expect(log).toContain('~/site and ~ and C:\\Users\\<user>');
  });

  it('writes the Git Bash, WSL and short spellings of the home folder as ~', () => {
    const journal = journalOf(0);
    journalLine(journal, { at: 0, level: 'info', step: null, message: '/c/Users/maria/a /mnt/c/users/maria/b C:\\Users\\MARIA~1\\c' });
    const log = buildRunLog(source({ journal }), { ...environment, homeAliases: ['C:\\Users\\MARIA~1'] });
    expect(log).toContain('~/a ~/b ~\\c');
  });

  it('lets no message pass for a line of the log', () => {
    const journal = journalOf(0);
    journal.exit = { code: 1, signal: null, stderr: 'boom\rStatus: completed' };
    journalLine(journal, { at: 0, level: 'info', step: null, message: 'hi\n== Findings ==\u2028Status: completed\u202e', detail: 'a\rStatus: completed' });
    const log = buildRunLog(source({ journal }), environment);
    expect(log.split('\n').filter((line) => line.startsWith('Status:'))).toEqual(['Status: failed']);
    expect(log.split('\n').filter((line) => line === '== Findings ==')).toHaveLength(1);
    expect(log).not.toMatch(/[\r\u2028\u202e]/);
  });

  it('keeps no more text than its budget, counting what it drops', () => {
    const journal = journalOf(0);
    for (let n = 0; n < 700; n += 1) journalLine(journal, { at: n, level: 'info', step: null, message: 'x', detail: 'y'.repeat(1999) });
    expect(journal.chars).toBeLessThanOrEqual(JOURNAL_CHAR_LIMIT);
    expect(journal.dropped).toBe(200);
  });

  it('redacts what is shaped like a secret wherever it appears', () => {
    const journal = journalOf(0);
    journalLine(journal, { at: 0, level: 'error', step: null, message: 'Authorization: Bearer abc123def456', detail: 'API_KEY=hunter2hunter2 https://me:pa55word@host ghp_abcdefghij1234567890' });
    journal.exit = { code: 1, signal: null, stderr: 'password: s3cretvalue' };
    const log = buildRunLog(source({ journal }), environment);
    for (const secret of ['abc123def456', 'hunter2hunter2', 'pa55word', 'ghp_abcdefghij1234567890', 's3cretvalue']) expect(log).not.toContain(secret);
    expect(redact('commit 0123456789012345678901234567890123456789')).toContain('0123456789012345678901234567890123456789');
  });

  it('writes a check the same way', () => {
    const check: CheckJournal = {
      ...newJournal(1_800_000_000_000, { workflow: 'logo-kit', provider: 'claude', inputs: ['logo: client.png'], options: { style: 'flat' } }),
      path: null,
      answers: [{ question: 'Which colour?', answer: null }],
      status: 'failed',
      message: 'The check could not finish.',
      explanation: 'The folder could not be read.',
    };
    const log = buildCheckLog(check, environment);
    for (const part of ['devteam pre-run check log', 'Destination: standalone', 'Options: style=flat', 'Status: failed', 'The check could not finish.', 'The folder could not be read.', 'Q: Which colour?\nA: (none)']) expect(log).toContain(part);
  });

  it('suggests a file name with no path characters', () => {
    expect(logFileName('../Logo Kit', new Date(2026, 11, 30, 9, 5, 3))).toBe('devteam-log-logo-kit-20261230-090503.txt');
  });
});

describe('what the log hides', () => {
  const samples = JSON.parse(readFileSync(new URL('../../tests/fixtures/redaction-samples.json', import.meta.url), 'utf8')) as { name: string; input: string; expected: string }[];
  const logged = (message: string, over: Partial<LogEnvironment> = {}): string => {
    const journal = journalOf(0);
    journalLine(journal, { at: 0, level: 'info', step: null, message });
    return buildRunLog(source({ journal }), { ...environment, user: 'maria', ...over });
  };

  it.each(samples)('redacts as the CLI does: $name', ({ input, expected }) => {
    expect(redact(input.split('\n').map(stripInvisible).join('\n'))).toBe(expected);
  });

  it("names no other account, and hides the current one in every spelling of its folder", () => {
    const log = logged('C:\\Users\\joao\\x /home/ana/y /Users/John Smith/z C--Users-maria-Code-app C%3A%5CUsers%5Cmaria%5Cf /cygdrive/c/Users/maria/g ACME\\maria C:\\Users\\Public\\p https://example.com/home/page');
    expect(log).toContain('C:\\Users\\<user>\\x /home/<user>/y /Users/<user>/z C--Users-<user>-Code-app ~%5Cf ~/g ACME\\<user> C:\\Users\\Public\\p https://example.com/home/page');
  });

  it("masks another account's dashed folder name", () => {
    const log = logged('C--Users-otherperson-Code D--Users-ana and C--Users-Public-x');
    expect(log).toContain('C--Users-<user>-Code D--Users-<user> and C--Users-Public-x');
  });

  it('lets a key marker that is never closed, or never opened, cost its own entry only', () => {
    const journal = journalOf(0);
    journalLine(journal, { at: 0, level: 'info', step: null, message: 'before' });
    journalLine(journal, { at: 1, level: 'info', step: null, message: '-----BEGIN RSA PRIVATE KEY----- bWFkZXVw' }); // made-up value, gitleaks:allow
    journalLine(journal, { at: 2, level: 'info', step: null, message: 'between' });
    journalLine(journal, { at: 3, level: 'info', step: null, message: 'bWFkZXVw -----END RSA PRIVATE KEY----- after' });
    const log = buildRunLog(source({ journal }), environment);
    for (const kept of ['before', 'between', ' after', '== Findings ==']) expect(log).toContain(kept);
    expect(log).not.toContain('bWFkZXVw');
  });

  it('takes no time over hostile input', () => {
    const started = Date.now();
    for (const piece of ['://a:x/', 'password="\\', 'Authorization: ="', 'Authorization: =\\"', 'token=\\"', '-----BEGIN ', 'a.']) redact(piece.repeat(5_000));
    expect(Date.now() - started).toBeLessThan(5_000);
  });

  it('names a field it does not know without its value', () => {
    const log = buildRunLog(source({ record: { run_id: 'run-1', surprise: 'made-up value', steps: [] } }), environment);
    expect(log).toContain('surprise (value not shown)');
    expect(log).not.toContain('made-up value');
  });
});
