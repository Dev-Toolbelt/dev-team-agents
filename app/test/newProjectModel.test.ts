/** The pure parts of the New project flow: intake rules, readiness, durations and event reduction. */
import { afterAll, beforeAll, describe, expect, it } from 'vitest';

import { formatBytes } from '../src/renderer/files/format.js';
import { setAppLanguageState } from '../src/renderer/i18n/languageStore.js';
import {
  EMPTY_DRAFT,
  addFiles,
  effectiveOptions,
  optionsSection,
  inputSection,
  isComplete,
  missingInputs,
  projectSection,
  repositoryNameProblem,
  repositoryNote,
  sectionsWaiting,
  splitRepository,
  toPreflightRequest,
  toolSection,
  unclaimedProblems,
  type ChecksView,
  overLimits,
  preselectProvider,
  runnableProviders,
  repositoryProblem,
  requestSignature,
  removeFile,
  toRequest,
  type IntakeDraft,
} from '../src/renderer/newProject/intakeModel.js';
import {
  extensionOf,
  fileKind,
  isPreviewUrl,
  kindLabel,
  kindOfName,
  sectionIconKind,
  filePreviewKind,
  wantsThumbnail,
} from '../src/renderer/files/fileKind.js';
import { applyEvent, currentStep, groupActivity, isHiddenActivity, endKind, pendingApproval, runSeconds, snapshotFromRecord, stepSeconds } from '../src/renderer/newProject/runModel.js';
import { RECOMMENDED_MODE } from '../src/renderer/bindModes.js';
import { WORKFLOW_INPUT_LIMITS, type WorkflowInputFile } from '../src/shared/api.js';
import { detectReport, workflowDefinition, workflowSnapshot, workflowStep } from './renderer/support.js';

const file = (id: string, size = 10): WorkflowInputFile => ({
  id,
  name: `${id}.pdf`,
  size,
});
const complete = (overrides: Partial<IntakeDraft> = {}): IntakeDraft => ({
  path: '/work/site',
  name: '',
  provider: 'claude',
  repository: 'acme/site',
  visibility: 'private',
  mode: 'link',
  inputs: { briefing: [file('f1')], logo: [] },
  options: {},
  ...overrides,
});

describe('repositoryProblem', () => {
  it.each(['acme/site', 'a/b', 'Acme-Inc/my.site_2', 'x1/-lead'])('accepts %s', (value) => {
    expect(repositoryProblem(value)).toBeNull();
  });

  it.each([
    'acme',
    'acme/',
    '/site',
    'acme/site/extra',
    '-acme/site',
    'acme-/site',
    'ac--me/site',
    'acme/a b',
    'acme/..',
    'acme/site.git',
    'ac_me/site',
  ])('rejects %s', (value) => {
    expect(repositoryProblem(value)).toBe('invalid');
  });

  it('calls blank text empty, not invalid, so the field is not red before it is touched', () => {
    expect(repositoryProblem('   ')).toBe('empty');
  });
});

describe('formatBytes', () => {
  // Sizes follow the computer's regional format, so the test names one.
  beforeAll(() => setAppLanguageState({ choice: 'auto', resolved: 'en', systemLanguage: 'en', regionalLocale: 'en-US', enabled: true }));
  afterAll(() => setAppLanguageState(null));

  it.each([
    [0, '0 B'],
    [512, '512 B'],
    [1024, '1.0 KB'],
    [4300, '4.2 KB'],
    [18 * 1024 * 1024, '18 MB'],
  ])('%s bytes is %s', (bytes, text) => {
    expect(formatBytes(bytes)).toBe(text);
  });
});

describe('sections that judge themselves', () => {
  const definition = workflowDefinition();
  const briefing = definition.inputs[0]!;
  const logo = definition.inputs[1]!;
  const check = (id: string, ok: boolean) => ({ id, ok, message: `${id} ${ok ? 'passed' : 'failed'}`, fix: ok ? null : 'fix it' });
  /** The checks as the answer to exactly this draft. */
  const answered = (draft: IntakeDraft, ...checks: ReturnType<typeof check>[]): ChecksView => {
    const request = toPreflightRequest(definition, draft);
    return { checking: false, checks, asked: request, current: request };
  };
  const none = (draft: IntakeDraft, checking = false): ChecksView => ({ checking, checks: null, asked: null, current: toPreflightRequest(definition, draft) });

  it('asks for the checks as soon as there is a folder, leaving out what is not filled in', () => {
    expect(toPreflightRequest(definition, EMPTY_DRAFT)).toBeNull();
    expect(toPreflightRequest(definition, { ...EMPTY_DRAFT, path: '/work/site' })).toMatchObject({
      path: '/work/site',
      provider: null,
      repository: '',
      inputs: { briefing: [], logo: [] },
    });
    expect(toPreflightRequest(definition, complete({ repository: 'not valid' }))).toMatchObject({ repository: '' });
    expect(toPreflightRequest(definition, complete())).toEqual(toRequest(definition, complete()));
  });

  it('has nothing to say about the project before a folder, and is ready only with a usable repository', () => {
    expect(projectSection(EMPTY_DRAFT, answered(EMPTY_DRAFT, check('github', false)))).toEqual({ state: 'empty', problems: [] });
    expect(projectSection(complete(), none(complete(), true)).state).toBe('checking');
    expect(projectSection(complete(), none(complete())).state).toBe('empty');
    expect(projectSection(complete(), answered(complete(), check('folder', true), check('github', true), check('repository', true))).state).toBe('ok');
    const unnamed = complete({ repository: '' });
    expect(projectSection(unnamed, answered(unnamed, check('folder', true), check('github', true))).state).toBe('empty');
  });

  it('shows a machine or GitHub problem at once, and the repository problem only once a name is typed', () => {
    const failing = [check('git-identity', false), check('github', false), check('repository', false), check('provider', false)];
    const unnamed = complete({ repository: '' });
    expect(projectSection(unnamed, answered(unnamed, ...failing)).problems.map((entry) => entry.id)).toEqual(['git-identity', 'github']);
    const named = projectSection(complete(), answered(complete(), ...failing));
    expect(named.state).toBe('problem');
    expect(named.problems.map((entry) => entry.id)).toEqual(['git-identity', 'github', 'repository']);
  });

  it('judges the tool and each file section by their own check alone', () => {
    const failing = [check('provider', false), check('input:briefing', false), check('github', false)];
    const noTool = complete({ provider: null });
    expect(toolSection(noTool, answered(noTool, ...failing))).toEqual({ state: 'empty', problems: [] });
    expect(toolSection(complete(), answered(complete(), ...failing)).problems.map((entry) => entry.id)).toEqual(['provider']);
    expect(toolSection(complete(), answered(complete(), check('provider', true))).state).toBe('ok');
    // A tool that is installed but not signed in is the tool section's problem too.
    const signedOut = toolSection(complete(), answered(complete(), check('provider', true), check('provider-auth', false)));
    expect(signedOut.state).toBe('problem');
    expect(signedOut.problems.map((entry) => entry.id)).toEqual(['provider-auth']);
    expect(projectSection(complete(), answered(complete(), check('provider-auth', false))).problems).toEqual([]);
    expect(unclaimedProblems(definition, [check('provider-auth', false)])).toEqual([]);

    const files = complete().inputs['briefing'] ?? [];
    expect(inputSection(briefing, [], answered(complete(), ...failing), true)).toEqual({ state: 'empty', problems: [] });
    expect(inputSection(briefing, files, answered(complete(), ...failing), true).problems.map((entry) => entry.id)).toEqual(['input:briefing']);
    expect(inputSection(briefing, files, answered(complete(), check('input:briefing', true)), true).state).toBe('ok');
    // Before a folder nothing has run the checks; the picker already refused what is not accepted.
    expect(inputSection(briefing, files, none(complete()), false).state).toBe('ok');
  });

  it('keeps a section on its last answer while another field is being checked, and only that one waits', () => {
    const before = complete();
    const after = complete({ repository: 'acme/other' });
    const stale: ChecksView = {
      checking: true,
      checks: [check('provider', true), check('repository', false), check('input:briefing', true)],
      asked: toPreflightRequest(definition, before),
      current: toPreflightRequest(definition, after),
    };
    // The repository changed: the Project section's old answer is about another name.
    expect(projectSection(after, stale)).toEqual({ state: 'checking', problems: [] });
    expect(repositoryNote(after, { ...stale, checks: [{ id: 'repository', ok: true, message: 'acme/site will be created', fix: null }] })).toBeNull();
    // The tool and the files did not change: what was found about them still holds.
    expect(toolSection(after, stale).state).toBe('ok');
    expect(inputSection(briefing, after.inputs['briefing'] ?? [], stale, true).state).toBe('ok');
  });

  it('does not count an optional section with nothing in it as waiting', () => {
    expect(logo.min).toBe(0);
    const empty = inputSection(logo, [], none(complete()), true);
    expect(empty.state).toBe('optional');
    expect(sectionsWaiting([{ state: 'ok', problems: [] }, empty])).toBe(0);
    expect(sectionsWaiting([{ state: 'ok', problems: [] }, empty, { state: 'empty', problems: [] }, { state: 'problem', problems: [] }, { state: 'checking', problems: [] }])).toBe(3);
  });

  it('finds the failed checks no section shows, so a new step still says what it waits for', () => {
    const checks = [check('folder', false), check('input:briefing', false), check('dns', false), check('quota', true), check('input:unknown', false)];
    expect(unclaimedProblems(definition, checks).map((entry) => entry.id)).toEqual(['dns', 'input:unknown']);
  });

  it('says what the repository check found only when it passed for the name on screen', () => {
    const found = { id: 'repository', ok: true, message: 'acme/site will be created', fix: null };
    expect(repositoryNote(complete(), answered(complete(), found))).toBe('acme/site will be created');
    const unnamed = complete({ repository: '' });
    expect(repositoryNote(unnamed, answered(unnamed, found))).toBeNull();
    expect(repositoryNote(complete(), answered(complete(), check('repository', false)))).toBeNull();
    expect(repositoryNote(complete(), none(complete()))).toBeNull();
  });

  it('splits owner/name and judges a name on its own', () => {
    expect(splitRepository('acme/site')).toEqual({ owner: 'acme', name: 'site' });
    expect(splitRepository('site')).toEqual({ owner: '', name: 'site' });
    expect(splitRepository('')).toEqual({ owner: '', name: '' });
    expect(['site', 'my.site_2-x'].map(repositoryNameProblem)).toEqual([null, null]);
    expect(['', '  '].map(repositoryNameProblem)).toEqual(['empty', 'empty']);
    expect(['my site', 'a/b', '.', '..', 'site.git', 'x'.repeat(101)].map(repositoryNameProblem)).toEqual(Array(6).fill('invalid'));
  });
});

describe('intake readiness', () => {
  const definition = workflowDefinition();

  it('needs folder, tool, repository and every minimum before there is a request', () => {
    expect(toRequest(definition, EMPTY_DRAFT)).toBeNull();
    expect(toRequest(definition, complete({ path: null }))).toBeNull();
    expect(toRequest(definition, complete({ provider: null }))).toBeNull();
    expect(toRequest(definition, complete({ repository: 'nope' }))).toBeNull();
    expect(toRequest(definition, complete({ inputs: { briefing: [], logo: [] } }))).toBeNull();
    expect(isComplete(definition, complete())).toBe(true);
  });

  it('names the inputs whose minimum is missing, and leaves optional ones alone', () => {
    expect(missingInputs(definition, complete({ inputs: {} }))).toEqual(['briefing']);
  });


  it('starts on the recommended bind mode', () => {
    expect(EMPTY_DRAFT.mode).toBe(RECOMMENDED_MODE);
    expect(RECOMMENDED_MODE).toBe('link');
  });

  it('builds the request with file ids per key and a trimmed repository', () => {
    const request = toRequest(
      definition,
      complete({
        repository: '  acme/site ',
        visibility: 'public',
        inputs: { briefing: [file('a'), file('b')] },
      }),
    );
    expect(request).toEqual({
      workflow: 'static-site',
      path: '/work/site',
      provider: 'claude',
      repository: 'acme/site',
      visibility: 'public',
      mode: 'link',
      inputs: { briefing: ['a', 'b'], logo: [] },
      options: {},
    });
  });

  it('is not ready while the files are over the caps', () => {
    const many = Array.from({ length: WORKFLOW_INPUT_LIMITS.maxFiles + 1 }, (_, index) => file(`f${index}`));
    expect(overLimits(complete({ inputs: { briefing: many } }))).toBe(true);
    expect(
      isComplete(
        definition,
        complete({
          inputs: {
            briefing: [file('big', WORKFLOW_INPUT_LIMITS.maxTotalBytes + 1)],
          },
        }),
      ),
    ).toBe(false);
  });

  it('keeps the same signature when only key order or file order differs, and a new one when a value changes', () => {
    const one = toRequest(definition, complete({ inputs: { briefing: [file('a'), file('b')], logo: [] } }));
    const two = toRequest(definition, complete({ inputs: { logo: [], briefing: [file('b'), file('a')] } }));
    expect(requestSignature(one)).toBe(requestSignature(two));
    expect(requestSignature(toRequest(definition, complete({ repository: 'acme/other' })))).not.toBe(requestSignature(one));
    expect(requestSignature(toRequest(definition, complete({ mode: 'copy' })))).not.toBe(requestSignature(one));
    expect(requestSignature(null)).toBe('');
  });

  it('adds files once by id and removes by id', () => {
    const added = addFiles([file('a')], [file('a'), file('b')]);
    expect(added.map((entry) => entry.id)).toEqual(['a', 'b']);
    expect(removeFile(added, 'a').map((entry) => entry.id)).toEqual(['b']);
  });
});

describe('a tool that cannot run workflows', () => {
  const windows = detectReport({
    providers: {
      installed: [
        { name: 'claude', binary: 'claude', version: '2', usable: true, headless: false, headless_why: 'sandbox-unavailable' },
        { name: 'codex', binary: 'codex', version: '1', usable: true, headless: true },
      ],
      in_project: [],
      suggested: 'claude',
    },
  });

  it('is skipped for the suggestion, so the first runnable tool is preselected', () => {
    expect(runnableProviders(windows)).toEqual(['codex']);
    expect(preselectProvider(windows)).toBe('codex');
  });

  it('leaves nothing to preselect when none can run workflows', () => {
    const none = detectReport({
      providers: {
        installed: [
          { name: 'claude', binary: 'claude', version: '2', usable: true, headless: false },
          { name: 'codex', binary: 'codex', version: '1', usable: false },
        ],
        in_project: [],
        suggested: 'claude',
      },
    });
    expect(runnableProviders(none)).toEqual([]);
    expect(preselectProvider(none)).toBeNull();
  });

  it('behaves as before for a CLI that sends no `headless`', () => {
    const older = detectReport({
      providers: {
        installed: [
          { name: 'codex', binary: 'codex', version: '1', usable: true },
          { name: 'claude', binary: 'claude', version: '2', usable: true },
        ],
        in_project: [],
        suggested: 'claude',
      },
    });
    expect(runnableProviders(older)).toEqual(['codex', 'claude']);
    expect(preselectProvider(older)).toBe('claude');
  });
});

describe('preselectProvider', () => {
  const installed = (names: Record<string, boolean>) =>
    Object.entries(names).map(([name, usable]) => ({
      name,
      binary: `/bin/${name}`,
      version: '1',
      usable,
    }));

  it('takes the CLI suggestion when it starts', () => {
    const detect = detectReport({
      providers: {
        installed: installed({ codex: true, claude: true }),
        in_project: [],
        suggested: 'claude',
      },
    });
    expect(preselectProvider(detect)).toBe('claude');
  });

  it('falls back to the first tool that starts, and to none', () => {
    expect(
      preselectProvider(
        detectReport({
          providers: {
            installed: installed({ claude: false, codex: true }),
            in_project: [],
            suggested: 'claude',
          },
        }),
      ),
    ).toBe('codex');
    expect(
      preselectProvider(
        detectReport({
          providers: {
            installed: installed({ claude: false }),
            in_project: [],
            suggested: null,
          },
        }),
      ),
    ).toBeNull();
  });
});

describe('applyEvent', () => {
  it('leaves the snapshot it was given alone', () => {
    const before = workflowSnapshot();
    const frozen = JSON.stringify(before);
    applyEvent(before, {
      event: 'step',
      step: 'brief',
      status: 'done',
      started_at: 160,
      finished_at: 200,
      message: null,
    });
    expect(JSON.stringify(before)).toBe(frozen);
  });

  it('moves a step and keeps its times', () => {
    const next = applyEvent(workflowSnapshot(), {
      event: 'step',
      step: 'brief',
      status: 'done',
      started_at: 160,
      finished_at: 200,
      message: 'ok',
    });
    expect(next.steps[1]).toMatchObject({
      status: 'done',
      started_at: 160,
      finished_at: 200,
      message: 'ok',
    });
  });

  it('replaces a sub-step by id instead of adding it twice', () => {
    let snapshot = applyEvent(workflowSnapshot(), {
      event: 'substep',
      step: 'project',
      id: 'git',
      title: 'git init',
      status: 'running',
      message: null,
    });
    snapshot = applyEvent(snapshot, {
      event: 'substep',
      step: 'project',
      id: 'git',
      title: 'git init',
      status: 'done',
      message: 'created',
    });
    expect(snapshot.steps[0]?.substeps).toEqual([{ id: 'git', title: 'git init', status: 'done', message: 'created' }]);
  });

  it('keeps findings, with whether they were fixed', () => {
    const finding = {
      level: 'warn',
      category: 'hooks',
      message: 'missing',
      hint: null,
      fixed: true,
    };
    const next = applyEvent(workflowSnapshot(), {
      event: 'finding',
      step: 'project',
      finding,
    });
    expect(next.steps[0]?.findings).toEqual([finding]);
  });

  it('skips an activity line whose seq it already holds, and any older one', () => {
    const base = workflowSnapshot({
      activity: [{ seq: 4, step: 'brief', message: 'old', level: 'info' }],
    });
    const line = {
      event: 'activity',
      step: 'brief',
      message: 'again',
      level: 'info',
    } as const;
    expect(applyEvent(base, { ...line, seq: 4 })).toBe(base);
    expect(applyEvent(base, { ...line, seq: 3 })).toBe(base);
    const next = applyEvent(base, { ...line, seq: 5 });
    expect(next.activity.map((entry) => entry.seq)).toEqual([4, 5]);
  });

  it('numbers an activity line that has no seq after the last one', () => {
    const next = applyEvent(
      workflowSnapshot({
        activity: [{ seq: 7, step: 'brief', message: 'x', level: 'info' }],
      }),
      {
        event: 'activity',
        step: 'brief',
        message: 'y',
        level: 'warn',
      },
    );
    expect(next.activity.at(-1)?.seq).toBe(8);
  });

  it('starts over on a run line and ends on an end line with its problem', () => {
    const started = applyEvent(workflowSnapshot({ state: 'starting', steps: [] }), {
      event: 'run',
      workflow: 'static-site',
      run_id: 'r2',
      steps: [
        {
          id: 'project',
          title: 'Project setup',
          approx_minutes: 2,
          status: 'pending',
        },
      ],
    });
    expect(started).toMatchObject({ state: 'running', run_id: 'r2' });
    expect(started.steps[0]).toMatchObject({
      id: 'project',
      substeps: [],
      started_at: null,
    });
    const ended = applyEvent(started, {
      event: 'end',
      reason: 'failed',
      failed_step: 'project',
      problem: 'the child died',
    });
    expect(ended).toMatchObject({
      state: 'ended',
      end: { reason: 'failed', failed_step: 'project' },
      problem: 'the child died',
    });
  });
});

describe('run state', () => {
  it('reads how a run ended', () => {
    const ended = (reason: 'completed' | 'failed' | 'needs-input' | 'stdin-closed') =>
      workflowSnapshot({ state: 'ended', end: { reason, failed_step: null } });
    expect(endKind(workflowSnapshot())).toBeNull();
    expect(endKind(ended('completed'))).toBe('completed');
    expect(endKind(ended('failed'))).toBe('failed');
    expect(endKind(ended('needs-input'))).toBe('needs-input');
    expect(endKind(ended('stdin-closed'))).toBe('stopped');
  });

  it('finds the running step, else the first not done, else the last', () => {
    expect(currentStep(workflowSnapshot())?.step.id).toBe('brief');
    const idle = workflowSnapshot({
      steps: [workflowStep({ id: 'a', status: 'done' }), workflowStep({ id: 'b', status: 'failed' })],
    });
    expect(currentStep(idle)?.step.id).toBe('b');
    const all = workflowSnapshot({
      steps: [workflowStep({ id: 'a', status: 'done' })],
    });
    expect(currentStep(all)?.step.id).toBe('a');
    expect(currentStep(workflowSnapshot({ steps: [] }))).toBeNull();
  });

  it('counts a running step live and a finished one by its own times', () => {
    expect(stepSeconds(workflowStep({ status: 'running', started_at: 100 }), 130)).toBe(30);
    expect(stepSeconds(workflowStep({ status: 'done', started_at: 100, finished_at: 160 }), 999)).toBe(60);
    expect(stepSeconds(workflowStep({ status: 'pending' }), 999)).toBeNull();
    expect(stepSeconds(workflowStep({ status: 'interrupted', started_at: 100 }), 999)).toBeNull();
  });

  it('totals the steps that have both times, leaving out the ones it is told to skip', () => {
    expect(runSeconds([])).toBeNull();
    expect(runSeconds([workflowStep({ status: 'pending' }), workflowStep({ status: 'running', started_at: 5 })])).toBeNull();
    expect(runSeconds([workflowStep({ status: 'done', started_at: 5, finished_at: null })])).toBeNull();
    const steps = [
      workflowStep({ id: 'a', status: 'done', started_at: 100, finished_at: 160 }),
      workflowStep({ id: 'approval', status: 'done', started_at: 160, finished_at: 2000 }),
      workflowStep({ id: 'b', status: 'failed', started_at: 2000, finished_at: 2040 }),
      workflowStep({ id: 'c', status: 'running', started_at: 2100 }),
    ];
    expect(runSeconds(steps)).toBe(60 + 1840 + 40);
    expect(runSeconds(steps, (id) => id === 'approval')).toBe(100);
  });

  it('replays what each step reported, so a reopened run shows its activity, parts and findings', () => {
    const snapshot = snapshotFromRecord(
      '/work/site',
      {
        workflow: 'static-site',
        run_id: 'r',
        provider: 'claude',
        repository: 'a/b',
        visibility: 'private',
        mode: 'link',
        options: {},
        answers: {},
        resumable: true,
        steps: [
          {
            id: 'project',
            status: 'done',
            started_at: 1,
            finished_at: 5,
            message: null,
            events: [
              { event: 'substep', step: 'project', id: 'folder', title: 'Folder', status: 'done', message: null },
              { event: 'activity', step: 'project', level: 'info', message: 'Copied briefing.pdf' },
            ],
          },
          {
            id: 'brief',
            status: 'failed',
            started_at: 5,
            finished_at: 9,
            message: 'boom',
            events: [{ event: 'activity', step: 'brief', level: 'warn', message: 'Reading the briefing' }],
          },
        ],
      },
      workflowDefinition(),
    );
    expect(snapshot.activity.map((entry) => [entry.step, entry.message, entry.seq])).toEqual([
      ['project', 'Copied briefing.pdf', 1],
      ['brief', 'Reading the briefing', 2],
    ]);
    expect(snapshot.steps.find((step) => step.id === 'project')?.substeps).toEqual([expect.objectContaining({ id: 'folder', status: 'done' })]);
    expect(snapshot.end).toEqual({ reason: 'failed', failed_step: 'brief' });
  });

  it('turns a stored record into an ended snapshot, with a dead running step read as interrupted', () => {
    const snapshot = snapshotFromRecord(
      '/work/site',
      {
        workflow: 'static-site',
        run_id: 'r',
        provider: 'claude',
        repository: 'a/b',
        visibility: 'private',
        mode: 'link',
        options: {},
        answers: {},
        steps: [
          {
            id: 'project',
            status: 'done',
            started_at: 1,
            finished_at: 5,
            message: null,
            events: [],
          },
          {
            id: 'brief',
            status: 'running',
            started_at: 5,
            finished_at: null,
            message: null,
            events: [],
          },
        ],
        resumable: true,
      },
      workflowDefinition(),
    );
    expect(snapshot.steps.map((step) => [step.id, step.title, step.status])).toEqual([
      ['project', 'Project setup', 'done'],
      ['brief', 'Client briefing', 'interrupted'],
      ['logo', 'Logo kit', 'pending'],
    ]);
    expect(snapshot).toMatchObject({
      state: 'ended',
      end: { reason: 'stdin-closed' },
    });
  });

  it('calls a stored run with a failed step failed, and one with every step done completed', () => {
    const record = (statuses: readonly ('done' | 'failed')[]) => ({
      workflow: 'w',
      run_id: 'r',
      provider: null,
      repository: null,
      visibility: null,
      mode: null,
      options: {},
      answers: {},
      steps: statuses.map((status, index) => ({
        id: `s${index}`,
        status,
        started_at: null,
        finished_at: null,
        message: null,
        events: [],
      })),
      resumable: false,
    });
    expect(snapshotFromRecord('/p', record(['done', 'failed']), undefined).end).toEqual({ reason: 'failed', failed_step: 's1' });
    expect(snapshotFromRecord('/p', record(['done', 'done']), undefined).end).toEqual({ reason: 'completed', failed_step: null });
  });
});

describe('groupActivity', () => {
  const line = (seq: number, step: string) => ({
    seq,
    step,
    message: `m${seq}`,
    level: 'info' as const,
  });

  it('groups lines by step in order', () => {
    const grouped = groupActivity([line(1, 'a'), line(2, 'b'), line(3, 'a')], new Map());
    expect(grouped.get('a')?.map((entry) => entry.seq)).toEqual([1, 3]);
    expect(grouped.get('b')?.map((entry) => entry.seq)).toEqual([2]);
  });

  it('hands back the same array for a step that got no new line, and a new one for a step that did', () => {
    const first = groupActivity([line(1, 'a'), line(2, 'b')], new Map());
    const next = groupActivity([line(1, 'a'), line(2, 'b'), line(3, 'b')], first);
    expect(next.get('a')).toBe(first.get('a'));
    expect(next.get('b')).not.toBe(first.get('b'));
  });

  it('leaves out a refused shell call and keeps other refusals and normal lines', () => {
    const warn = (seq: number, message: string) => ({ seq, step: 'a', message, level: 'warn' as const });
    const grouped = groupActivity(
      [warn(1, 'Refused: Shell: npm install'), warn(2, 'Refused: Wrote a.md'), warn(3, 'Refused: Bash was not allowed in this unattended session'), line(4, 'a'), { ...line(5, 'a'), message: 'Refused: Shell: x' }],
      new Map(),
    );
    expect(grouped.get('a')?.map((entry) => entry.seq)).toEqual([2, 3, 4, 5]);
    expect(isHiddenActivity({ level: 'warn', message: 'refused: Shell: x' })).toBe(false);
  });

  it('treats a capped log that dropped its oldest line as changed', () => {
    const first = groupActivity([line(1, 'a'), line(2, 'a')], new Map());
    const next = groupActivity([line(2, 'a'), line(3, 'a')], first);
    expect(next.get('a')).not.toBe(first.get('a'));
  });
});

describe('file kinds', () => {
  it.each([
    ['report.pdf', 'pdf', 'PDF'],
    ['notes.docx', 'word', 'Word'],
    ['old.DOC', 'word', 'Word'],
    ['plain.txt', 'text', 'Text'],
    ['README.md', 'markdown', 'Markdown'],
    ['logo.PNG', 'image', 'Image'],
    ['data.csv', 'file', 'CSV'],
    ['noextension', 'file', 'File'],
    ['.hidden', 'file', 'File'],
    ['trailing.', 'file', 'File'],
  ])('%s is %s, labelled %s', (name, kind, label) => {
    expect(kindOfName(name)).toBe(kind);
    expect(kindLabel(kindOfName(name), extensionOf(name))).toBe(label);
  });

  it('does not read Object.prototype names as kinds', () => {
    expect(fileKind('constructor')).toBe('file');
    expect(fileKind('__proto__')).toBe('file');
  });

  it('gives a thumbnail to images only; every document shows the icon of its kind', () => {
    expect(['a.png', 'a.svg', 'a.jpg', 'a.webp'].map(wantsThumbnail)).toEqual([true, true, true, true]);
    expect(['a.pdf', 'a.docx', 'a.txt', 'a.md', 'a.mp3', 'a'].map(wantsThumbnail)).toEqual([false, false, false, false, false, false]);
  });

  it('previews images, audio and PDF in the app, and nothing else', () => {
    expect(['a.png', 'a.SVG', 'song.mp3', 'voice.m4a', 'brief.pdf'].map(filePreviewKind)).toEqual(['image', 'image', 'audio', 'audio', 'pdf']);
    expect(['a.docx', 'a.doc', 'a.txt', 'a.md', 'a.html', 'a.exe', 'pdf', '.pdf'].map(filePreviewKind)).toEqual([null, null, null, null, null, null, null, null]);
  });

  it('picks a section icon from what it accepts', () => {
    expect(sectionIconKind(['pdf', 'docx', 'txt'])).toBe('document');
    expect(sectionIconKind(['png', 'svg'])).toBe('image');
    expect(sectionIconKind([])).toBe('document');
  });

  it('accepts only a PNG data URL as a preview', () => {
    expect(isPreviewUrl('data:image/png;base64,iVBORw0KGgo=')).toBe(true);
    expect(isPreviewUrl('data:image/svg+xml;base64,PHN2Zz4=')).toBe(false);
    expect(isPreviewUrl('data:image/png;base64,AA" onerror="x')).toBe(false);
    expect(isPreviewUrl('https://example.com/a.png')).toBe(false);
    expect(isPreviewUrl('javascript:alert(1)')).toBe(false);
    expect(isPreviewUrl(42)).toBe(false);
  });
});

const CMS = {
  key: 'cms',
  label: 'CMS',
  default: 'none',
  choices: [
    { value: 'none', label: 'No CMS' },
    { value: 'nuvicms', label: 'NuviCMS' },
  ],
} as const;
const PREVIEW = { step: 'layouts', key: 'layouts-page' } as const;
const CHOICES = [
  { id: 'a', label: 'Quiet', thesis: 'Whitespace first.' },
  { id: 'b', label: 'Bold', thesis: 'Type first.' },
] as const;

describe('workflow options (ADR-0086)', () => {
  const withCms = workflowDefinition({ options: [CMS] });
  const complete = (overrides: Partial<IntakeDraft> = {}): IntakeDraft => ({
    ...EMPTY_DRAFT,
    path: '/work/site',
    provider: 'claude',
    repository: 'acme/site',
    inputs: { briefing: [file('f1')], logo: [] },
    ...overrides,
  });

  it('takes the CLI default until a choice is picked, and ignores a value the definition does not list', () => {
    expect(effectiveOptions(withCms, complete())).toEqual({ cms: 'none' });
    expect(effectiveOptions(withCms, complete({ options: { cms: 'nuvicms' } }))).toEqual({ cms: 'nuvicms' });
    expect(effectiveOptions(withCms, complete({ options: { cms: 'wordpress', other: 'x' } }))).toEqual({ cms: 'none' });
    expect(effectiveOptions(workflowDefinition(), complete({ options: { cms: 'nuvicms' } }))).toEqual({});
  });

  it('sends every option in the start and the preflight request, and tells requests apart by it', () => {
    const draft = complete({ options: { cms: 'nuvicms' } });
    expect(toRequest(withCms, draft)?.options).toEqual({ cms: 'nuvicms' });
    expect(toPreflightRequest(withCms, draft)?.options).toEqual({ cms: 'nuvicms' });
    const none = toPreflightRequest(withCms, complete());
    const picked = toPreflightRequest(withCms, draft);
    expect(requestSignature(none)).not.toBe(requestSignature(picked));
  });

  it('judges the options section from the `options` check only, and claims that check', () => {
    const asked = toPreflightRequest(withCms, complete());
    const view = (checks: ChecksView['checks']): ChecksView => ({ checking: false, checks, asked, current: asked });
    expect(optionsSection(complete(), view([{ id: 'options', ok: true, message: 'ok', fix: null }])).state).toBe('ok');
    const failed = optionsSection(complete(), view([{ id: 'options', ok: false, message: 'bad', fix: 'fix it' }]));
    expect(failed.state).toBe('problem');
    expect(failed.problems).toHaveLength(1);
    expect(optionsSection(EMPTY_DRAFT, view(null)).state).toBe('empty');
    const check = { id: 'options', ok: false, message: 'bad', fix: null };
    expect(unclaimedProblems(withCms, [check])).toEqual([]);
    expect(unclaimedProblems(workflowDefinition(), [check])).toEqual([check]);
  });
});

describe('the approval in a run (ADR-0086)', () => {
  const waiting = () =>
    applyEvent(
      applyEvent(
        workflowSnapshot({
          steps: [workflowStep({ id: 'layouts', status: 'done' }), workflowStep({ id: 'approval', title: 'Approval', status: 'running', approx_minutes: null })],
        }),
        { event: 'approval', step: 'approval', choices: CHOICES, preview: PREVIEW },
      ),
      { event: 'step', step: 'approval', status: 'needs-input', started_at: 1, finished_at: 2, message: null },
    );

  it('keeps the choices of an approval event and waits for them only once the run ended needing input', () => {
    const live = waiting();
    expect(live.approval).toEqual({ step: 'approval', choices: CHOICES, preview: PREVIEW });
    // Still running: nothing to ask yet.
    expect(pendingApproval(live)).toBeNull();
    const ended = applyEvent(live, { event: 'end', reason: 'needs-input', failed_step: 'approval' });
    expect(endKind(ended)).toBe('needs-input');
    expect(pendingApproval(ended)).toEqual({ step: 'approval', choices: CHOICES, preview: PREVIEW });
  });

  it('is not pending after a failure, a stop, or when the step moved on', () => {
    const failed = applyEvent(waiting(), { event: 'end', reason: 'failed', failed_step: 'approval' });
    expect(pendingApproval(failed)).toBeNull();
    const done = applyEvent(applyEvent(waiting(), { event: 'step', step: 'approval', status: 'done', started_at: 1, finished_at: 3, message: null }), {
      event: 'end',
      reason: 'needs-input',
      failed_step: null,
    });
    expect(pendingApproval(done)).toBeNull();
  });

  it('forgets the choices when the run starts again', () => {
    const again = applyEvent(waiting(), { event: 'run', workflow: 'static-site', run_id: 'r2', steps: [] });
    expect(again.approval).toBeNull();
  });

  it('rebuilds the waiting decision from a stored record', () => {
    const record = {
      workflow: 'static-site',
      run_id: 'r',
      provider: 'claude',
      repository: 'a/b',
      visibility: 'private' as const,
      mode: 'link' as const,
      options: {},
      answers: {},
      steps: [
        { id: 'layouts', status: 'done' as const, started_at: 1, finished_at: 2, message: null, events: [] },
        { id: 'approval', status: 'needs-input' as const, started_at: 2, finished_at: null, message: null, choices: CHOICES, preview: PREVIEW, events: [] },
      ],
      resumable: true,
    };
    const snapshot = snapshotFromRecord('/work/site', record, undefined);
    expect(snapshot.end).toEqual({ reason: 'needs-input', failed_step: 'approval' });
    expect(pendingApproval(snapshot)).toEqual({ step: 'approval', choices: CHOICES, preview: PREVIEW });
    const bare = snapshotFromRecord('/work/site', { ...record, steps: record.steps.map((step) => ({ id: step.id, status: step.status, started_at: step.started_at, finished_at: step.finished_at, message: step.message, events: [] })) }, undefined);
    expect(pendingApproval(bare)).toBeNull();
  });
});
