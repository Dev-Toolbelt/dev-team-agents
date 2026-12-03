import type { AppLanguageState } from '../../../shared/api.js';
import { legacyAreaLanguage, type UiLanguage } from '../../../shared/i18n/index.js';
import agents from './agents.json';

interface AgentEntry {
  readonly label: Readonly<Record<UiLanguage, string>>;
  readonly description: Readonly<Record<UiLanguage, string>>;
}

const ENTRIES = agents as unknown as Readonly<Record<string, AgentEntry | undefined>>;

/** The agent's name in the language the agent catalog follows (see `legacyAreaLanguage`). */
export function agentLabel(id: string, state: AppLanguageState): string {
  return ENTRIES[id]?.label[legacyAreaLanguage(state)] ?? id;
}

export function agentDescription(id: string, state: AppLanguageState): string {
  return ENTRIES[id]?.description[legacyAreaLanguage(state)] ?? '';
}
