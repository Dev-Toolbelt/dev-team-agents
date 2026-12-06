import { WORKFLOW_INPUT_LIMITS, type ToolDestination, type ToolRequest, type WorkflowCheck, type WorkflowDefinition, type WorkflowInputFile, type WorkflowPreflightRequest } from '../../shared/api.js';
import type { Provider } from '../../shared/providers.js';
import { RECOMMENDED_MODE } from '../bindModes.js';
import {
  effectiveOptions,
  judge,
  missingInputs,
  type ChecksView,
  type IntakeDraft,
  type SectionView,
} from './intakeModel.js';

/** The tool intake's draft: a tool has no repository, visibility, mode or project name. */
export type ToolDraft = Pick<IntakeDraft, 'path' | 'provider' | 'inputs' | 'options'> & {
  /** Where the results go: a run folder the CLI makes (the default), or a project the user picked (ADR-0092). */
  readonly destination: ToolDestination;
};

export const EMPTY_TOOL_DRAFT: ToolDraft = { destination: 'standalone', path: null, provider: null, inputs: {}, options: {} };

/**
 * The `path` a standalone request carries inside the shared preflight shape. A project path is never
 * empty, so the empty string says "standalone" without a second field, and it never reaches main.
 */
export const STANDALONE_PATH = '';

/** Checks the Project section shows, per destination, and the ones the AI tool section shows. */
const PROJECT_CHECKS = ['folder', 'idle'] as const;
const WORKSPACE_CHECKS = ['workspace'] as const;
const TOOL_CHECKS = ['provider', 'provider-auth', 'provider-bound', 'core'] as const;
const OPTION_CHECKS = ['options'] as const;

function overLimit(draft: ToolDraft): boolean {
  const files = Object.values(draft.inputs).flat();
  return files.length > WORKFLOW_INPUT_LIMITS.maxFiles || files.reduce((sum: number, file: WorkflowInputFile) => sum + file.size, 0) > WORKFLOW_INPUT_LIMITS.maxTotalBytes;
}

/**
 * The request the shared sections and `usePreflight` read. A tool has no repository, visibility or
 * mode, so those hold fixed values that never differ between two drafts and never leave this file.
 */
export function toolPreflightShape(definition: WorkflowDefinition, draft: ToolDraft): WorkflowPreflightRequest | null {
  if ((draft.destination === 'project' && draft.path === null) || overLimit(draft)) return null;
  return {
    workflow: definition.name,
    path: draft.destination === 'project' ? (draft.path ?? STANDALONE_PATH) : STANDALONE_PATH,
    provider: draft.provider,
    repository: '',
    visibility: 'private',
    mode: RECOMMENDED_MODE,
    inputs: Object.fromEntries(definition.inputs.map((input) => [input.key, (draft.inputs[input.key] ?? []).map((file) => file.id)])),
    options: effectiveOptions(definition, draftAsIntake(draft)),
  };
}

function draftAsIntake(draft: ToolDraft): IntakeDraft {
  return { path: draft.path, name: '', provider: draft.provider, repository: '', visibility: 'private', mode: RECOMMENDED_MODE, inputs: draft.inputs, options: draft.options };
}

/** The value each option of the definition has: what was picked, else the CLI's default. */
export function toolOptionValues(definition: WorkflowDefinition, draft: ToolDraft): Readonly<Record<string, string>> {
  return effectiveOptions(definition, draftAsIntake(draft));
}

/** What `toolPreflight` and `toolStart` are sent: the shape above without what a tool does not have, and no path for a standalone run. */
export function toToolRequest(shape: WorkflowPreflightRequest): Omit<ToolRequest, 'provider'> & { readonly provider: Provider | null } {
  const base = { workflow: shape.workflow, provider: shape.provider, inputs: shape.inputs, options: shape.options };
  return shape.path === STANDALONE_PATH ? { ...base, destination: 'standalone' } : { ...base, destination: 'project', path: shape.path };
}

/** The start request, or `null` while the draft is incomplete. */
export function toolStartRequest(definition: WorkflowDefinition, draft: ToolDraft): ToolRequest | null {
  const shape = toolPreflightShape(definition, draft);
  if (shape === null || shape.provider === null || missingInputs(definition, draftAsIntake(draft)).length > 0) return null;
  return { ...toToolRequest(shape), provider: shape.provider };
}

/** Whether the section's checks can be judged: a project needs its folder, a standalone run needs nothing. */
const standalone = (draft: ToolDraft): boolean => draft.destination === 'standalone';

export function toolProjectSection(draft: ToolDraft, view: ChecksView): SectionView {
  if (standalone(draft)) return judge(true, WORKSPACE_CHECKS, view, (request) => [request.path]);
  if (draft.path === null) return { state: 'empty', problems: [] };
  return judge(true, PROJECT_CHECKS, view, (request) => [request.path]);
}

export function toolProviderSection(draft: ToolDraft, view: ChecksView): SectionView {
  if ((!standalone(draft) && draft.path === null) || draft.provider === null) return { state: 'empty', problems: [] };
  return judge(true, TOOL_CHECKS, view, (request) => [request.path, request.provider]);
}

export function toolOptionsSection(draft: ToolDraft, view: ChecksView): SectionView {
  if (!standalone(draft) && draft.path === null) return { state: 'empty', problems: [] };
  return judge(true, OPTION_CHECKS, view, (request) => [request.path, request.options]);
}

/** Whether the input sections may judge their files by the checks: a standalone run always can, a project once its folder is chosen. */
export function toolHasFolder(draft: ToolDraft): boolean {
  return standalone(draft) || draft.path !== null;
}

/** Failed checks no section of this screen shows, listed once above Start so a disabled Start has its reason. */
export function toolUnclaimed(definition: WorkflowDefinition, checks: readonly WorkflowCheck[]): readonly WorkflowCheck[] {
  const claimed = new Set<string>([
    ...PROJECT_CHECKS,
    ...WORKSPACE_CHECKS,
    ...TOOL_CHECKS,
    ...(definition.options.length > 0 ? OPTION_CHECKS : []),
    ...definition.inputs.map((input) => `input:${input.key}`),
  ]);
  return checks.filter((check) => !check.ok && !claimed.has(check.id));
}
