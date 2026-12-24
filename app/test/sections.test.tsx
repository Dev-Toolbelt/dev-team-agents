/**
 * The section table and the tab-scoped DOM ids (ADR-0124).
 */
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';

import { SECTIONS, SECTION_GROUP_LABELS, sectionsFor } from '../src/renderer/navigation/sections.js';
import { TabScope, useScopedId } from '../src/renderer/navigation/tabScope.js';
import { MISSING_TEXT, createTranslator } from '../src/shared/i18n/index.js';
import { SECTION_SCOPES } from '../src/shared/navigationState.js';

describe('the section table', () => {
  it('defines every section of the contract once, with its scope', () => {
    expect(SECTIONS.map((each) => each.id).sort()).toEqual(Object.keys(SECTION_SCOPES).sort());
    for (const each of SECTIONS) expect(each.scope).toBe(SECTION_SCOPES[each.id]);
  });

  it('lists each scope’s menu in order, Runs, Settings and Account last in both', () => {
    expect(sectionsFor('project').map((each) => each.id)).toEqual([
      'metrics', 'board', 'library', 'git', 'docker',
      'preferences', 'plugins', 'integrations', 'credentials',
      'runs', 'settings', 'account',
    ]);
    expect(sectionsFor('all').map((each) => each.id)).toEqual([
      'projects', 'globalIntegrations', 'globalPlugins', 'catalog', 'skills',
      'runs', 'settings', 'account',
    ]);
  });

  it.each(['en', 'pt-BR'] as const)('has a %s label for every section and group', (language) => {
    const translate = createTranslator(language);
    const keys = [...SECTIONS.map((each) => each.labelKey), ...Object.values(SECTION_GROUP_LABELS).filter((key) => key !== null)];
    for (const key of keys) expect(translate(key)).not.toBe(MISSING_TEXT);
  });
});

function Field() {
  const scoped = useScopedId();
  return (
    <>
      <label htmlFor={scoped('period')}>Period</label>
      <input id={scoped('period')} />
    </>
  );
}

describe('tab-scoped ids', () => {
  it('differ between two tabs, and a label still points at its own field', () => {
    const markup = renderToStaticMarkup(
      <>
        <TabScope tabId="a">
          <Field />
        </TabScope>
        <TabScope tabId="b">
          <Field />
        </TabScope>
      </>,
    );
    expect([...markup.matchAll(/ id="([^"]+)"/g)].map((match) => match[1])).toEqual(['period--a', 'period--b']);
    expect([...markup.matchAll(/ for="([^"]+)"/g)].map((match) => match[1])).toEqual(['period--a', 'period--b']);
  });

  it('stay as written outside a tab', () => {
    expect(renderToStaticMarkup(<Field />)).toContain('id="period"');
  });
});
