// @vitest-environment jsdom
/**
 * The metrics screen shows money in US dollars with the regional separators, on an English app.
 */
import './setup.js';
import '@testing-library/jest-dom/vitest';

import { readFileSync } from 'node:fs';

import { cleanup, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { LanguageProvider } from '../../src/renderer/i18n/LanguageProvider.js';
import { ProjectMetrics } from '../../src/renderer/screens/ProjectMetrics.js';
import { asProjectMetrics } from '../../src/shared/projectMetrics.js';
import type { AppLanguageState, ProjectMetrics as ProjectMetricsView } from '../../src/shared/api.js';
import { fakeBridge, installBridge, ok } from './support.js';

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const parsed = asProjectMetrics(JSON.parse(readFileSync('../tests/fixtures/project-cost-metrics.json', 'utf8')) as Record<string, unknown>);
if (typeof parsed === 'string') throw new Error(parsed);
const metrics: ProjectMetricsView = parsed;

function mount(regionalLocale: string) {
  const state: AppLanguageState = { choice: 'en', resolved: 'en', systemLanguage: 'en-US', regionalLocale, enabled: true };
  installBridge(
    Object.assign(fakeBridge({ projectMetrics: () => Promise.resolve(ok(metrics)) }), {
      appLanguage: () => Promise.resolve(state),
      setAppLanguage: vi.fn(),
      onAppLanguageChanged: () => () => undefined,
    }) as never,
  );
  return render(
    <LanguageProvider initial={state}>
      <ProjectMetrics projectId="project-1" active />
    </LanguageProvider>,
  );
}

const text = (container: HTMLElement) => (container.textContent ?? '').replace(/[\u00a0\u202f]/g, ' ');

describe('metrics money [spec:app-regional-formats#S4]', () => {
  it('uses US$ with Brazilian separators on a Brazilian region, even in an English app', async () => {
    const { container } = mount('pt-BR');
    await waitFor(() => expect(text(container)).toMatch(/US\$ [\d.]+,\d{2}/));
    expect(text(container)).not.toMatch(/(?<!US)\$\d/);
  });

  it('uses $ with United States separators on a United States region', async () => {
    const { container } = mount('en-US');
    await waitFor(() => expect(text(container)).toMatch(/\$[\d,]+\.\d{2}/));
    expect(text(container)).not.toMatch(/US\$/);
    expect(screen.queryByText(/R\$/)).not.toBeInTheDocument();
  });
});
