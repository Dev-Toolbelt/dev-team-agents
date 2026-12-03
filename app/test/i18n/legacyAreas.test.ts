/**
 * Which language the already-translated areas (Account, agent catalog) use. They keep following
 * the computer's language until the launch lock flips, and follow the setting afterwards.
 *
 * Contract for the implementation:
 *   - `legacyAreaLanguage(state)` is exported from app/src/shared/i18n/index.ts
 *   - app/src/renderer/assets/agents/agentCatalog.ts exports `agentLabel(id, state)` and
 *     `agentDescription(id, state)`, reading agents.json with `legacyAreaLanguage(state)`
 */
import { describe, expect, it } from 'vitest';

import type { AppLanguageState } from '../../src/shared/api.js';
import { legacyAreaLanguage } from '../../src/shared/i18n/index.js';
import { agentDescription, agentLabel } from '../../src/renderer/assets/agents/agentCatalog.js';

function state(over: Partial<AppLanguageState>): AppLanguageState {
  return { choice: 'auto', resolved: 'en', systemLanguage: 'en-US', regionalLocale: 'en-US', enabled: false, ...over };
}

describe('legacyAreaLanguage [spec:app-language-setting#S12]', () => {
  it.each([
    ['pt-BR', 'pt-BR'],
    ['pt-PT', 'pt-BR'],
    ['en-US', 'en'],
    ['fr-FR', 'en'],
    ['', 'en'],
  ] as const)('while locked, follows the computer language %j and ignores the choice (%s)', (system, expected) => {
    expect(legacyAreaLanguage(state({ enabled: false, systemLanguage: system, choice: 'en', resolved: 'en' }))).toBe(expected);
    expect(legacyAreaLanguage(state({ enabled: false, systemLanguage: system, choice: 'pt-BR', resolved: 'en' }))).toBe(expected);
  });
});

describe('legacyAreaLanguage once enabled [spec:app-language-setting#S10]', () => {
  it('follows the setting, not the computer language', () => {
    expect(legacyAreaLanguage(state({ enabled: true, systemLanguage: 'pt-BR', choice: 'en', resolved: 'en' }))).toBe('en');
    expect(legacyAreaLanguage(state({ enabled: true, systemLanguage: 'en-US', choice: 'pt-BR', resolved: 'pt-BR' }))).toBe('pt-BR');
  });
});

describe('the agent catalog follows the same rule [spec:app-language-setting#S10]', () => {
  it('shows the entry in the computer language while locked [S12]', () => {
    const locked = state({ enabled: false, systemLanguage: 'pt-BR', resolved: 'en' });
    expect(agentLabel('orchestrator', locked)).toBe('Orquestrador');
    expect(agentDescription('orchestrator', locked)).toBe('Sessão principal que coordena o time');
    expect(agentLabel('orchestrator', state({ enabled: false, systemLanguage: 'en-US' }))).toBe('Orchestrator');
  });

  it('shows the entry in the App language once enabled', () => {
    expect(agentLabel('orchestrator', state({ enabled: true, systemLanguage: 'pt-BR', choice: 'en', resolved: 'en' }))).toBe('Orchestrator');
    expect(agentLabel('orchestrator', state({ enabled: true, systemLanguage: 'en-US', choice: 'pt-BR', resolved: 'pt-BR' }))).toBe('Orquestrador');
  });
});
