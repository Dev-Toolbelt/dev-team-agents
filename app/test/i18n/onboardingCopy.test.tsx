// @vitest-environment jsdom
/**
 * The Onboarding area's copy builders and the confirm step's render stability.
 *
 * `buildCopy` reaches the translator through an untyped key, so a misspelled key would only show
 * as "[missing text]" at run time. These tests fail the build instead.
 */
import '../renderer/setup.js';
import '@testing-library/jest-dom/vitest';

import { cleanup, render } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { LanguageProvider } from '../../src/renderer/i18n/LanguageProvider.js';
import { ConfirmStep, type Project } from '../../src/renderer/onboarding/ProjectSteps.js';
import { defaultChoices } from '../../src/renderer/onboarding/model.js';
import { buildCopy as buildOnboardingCopy } from '../../src/renderer/onboarding/copy.js';
import { buildCopy as buildNewProjectCopy } from '../../src/renderer/newProject/copy.js';
import type { AppLanguageState } from '../../src/shared/api.js';
import { createTranslator, type UiLanguage } from '../../src/shared/i18n/index.js';
import { detectReport } from '../renderer/support.js';

afterEach(cleanup);

/** Every string a copy object holds, calling each function with sample arguments. */
function textsOf(value: unknown): string[] {
  if (typeof value === 'string') return [value];
  if (typeof value === 'function') {
    const call = value as (...args: unknown[]) => unknown;
    return [0, 1, 2].map((count) => String(call('sample', count === 0 ? 'sample' : count)));
  }
  if (value !== null && typeof value === 'object') return Object.values(value).flatMap(textsOf);
  return [];
}

describe('every key the copy builders use exists in the catalog [spec:app-interface-translation#S1]', () => {
  const languages: readonly UiLanguage[] = ['en', 'pt-BR'];
  const builders = [
    ['onboarding wizard', buildOnboardingCopy],
    ['new project', buildNewProjectCopy],
  ] as const;

  for (const language of languages) {
    for (const [name, build] of builders) {
      it('resolves every ' + name + ' text in ' + language, () => {
        const texts = textsOf(build(createTranslator(language)));
        expect(texts.length).toBeGreaterThan(50);
        expect(texts.filter((text) => text.includes('[missing text]'))).toEqual([]);
        expect(texts.filter((text) => text.trim() === '')).toEqual([]);
      });
    }
  }
});

describe('the confirm step keeps its hooks stable when the provider list changes [spec:app-interface-translation#S1]', () => {
  const state: AppLanguageState = { choice: 'pt-BR', resolved: 'pt-BR', systemLanguage: 'pt-BR', regionalLocale: 'en-US', enabled: true };

  function projectWith(extraProviders: readonly string[]): Project {
    const base = detectReport();
    const detect = detectReport({
      providers: {
        ...base.providers,
        installed: [
          ...base.providers.installed,
          ...extraProviders.map((name) => ({ name, binary: '/usr/local/bin/' + name, version: '1.0.0', usable: true })),
        ],
      },
    });
    return { path: '/work/my-app', detect, choices: defaultChoices(detect) };
  }

  it('re-renders with a different number of providers without throwing', () => {
    const noop = vi.fn();
    const view = (project: Project) => (
      <LanguageProvider initial={state} subscribe={() => () => undefined}>
        <ConfirmStep project={project} onChange={noop} onConfirm={noop} onBack={noop} />
      </LanguageProvider>
    );
    const { rerender, container } = render(view(projectWith([])));
    const before = container.querySelectorAll('option').length;

    expect(() => rerender(view(projectWith(['extra-one', 'extra-two'])))).not.toThrow();
    expect(container.querySelectorAll('option').length).toBe(before + 2);
    expect(() => rerender(view(projectWith([])))).not.toThrow();
    expect(container.querySelectorAll('option').length).toBe(before);
  });
});
