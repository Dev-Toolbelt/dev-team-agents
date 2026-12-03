// @vitest-environment jsdom
import './setup.js';
import '@testing-library/jest-dom/vitest';

import { readFileSync } from 'node:fs';

import { cleanup, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { asProjectMetrics } from '../../src/shared/projectMetrics.js';
import { ProjectMetrics } from '../../src/renderer/screens/ProjectMetrics.js';
import { fakeBridge, installBridge, ok } from './support.js';

const fixture = JSON.parse(readFileSync('../tests/fixtures/project-cost-metrics.json', 'utf8')) as Record<string, unknown>;
const metrics = asProjectMetrics(fixture);
if (typeof metrics === 'string') throw new Error(metrics);

afterEach(cleanup);

describe('ProjectMetrics', () => {
  it('[spec:project-cost-metrics#S5] displays fractional means and unknown totals distinctly from zero', async () => {
    installBridge(fakeBridge({ projectMetrics: () => Promise.resolve(ok({ ...metrics,
      summary: { ...metrics.summary, average_tokens_completed: 1.5, total_tokens: null },
    })) }));
    render(<ProjectMetrics projectId="project-1" active />);
    expect(await screen.findByText('1.5')).toBeInTheDocument();
    expect(screen.getByText('Total tokens').parentElement).toHaveTextContent('n/a');
  });
  it('renders partial totals, coverage, denominators and excluded completed work from the real CLI fixture', async () => {
    installBridge(fakeBridge({ projectMetrics: () => Promise.resolve(ok(metrics)) }));
    render(<ProjectMetrics projectId="project-1" active />);

    await screen.findByRole('heading', { name: 'Project metrics' });
    expect(screen.getAllByText('$6.09 (partial)')).not.toHaveLength(0);
    expect(screen.getByText(/Average denominators \(completed\): tokens 4, cost 3/)).toBeInTheDocument();
    expect(screen.getByText(/1 completed activities excluded/)).toBeInTheDocument();
    expect(screen.getByText(/Cache savings:/)).toBeInTheDocument();
  });

  it('warns when report-size exclusions leave traces out of the totals', async () => {
    installBridge(fakeBridge({ projectMetrics: () => Promise.resolve(ok({ ...metrics, trace_coverage: { included: 8, excluded: 2, size_limit: 4_194_304 } })) }));
    render(<ProjectMetrics projectId="project-1" active />);

    expect(await screen.findByText('Some traces were excluded')).toBeInTheDocument();
    expect(screen.getByText(/2 traces exceeded the report size or activity limit/)).toBeInTheDocument();
  });

  it('[spec:project-cost-metrics#S11] keeps an unavailable metrics read contained and lets the user refresh it', async () => {
    const projectMetrics = vi.fn()
      .mockResolvedValueOnce({ ok: false, kind: 'environment', message: 'Update the CLI', exitCode: 1, command: 'devteam test', durationMs: 1 })
      .mockResolvedValueOnce(ok(metrics));
    installBridge(fakeBridge({ projectMetrics }));
    const user = userEvent.setup();
    render(<ProjectMetrics projectId="project-1" active />);

    expect(await screen.findByText('Update the CLI')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Refresh' }));
    expect(await screen.findByText('Total estimated cost')).toBeInTheDocument();
    expect(projectMetrics).toHaveBeenCalledTimes(2);
  });
});
