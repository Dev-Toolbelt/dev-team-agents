// @vitest-environment jsdom
/**
 * The per-model usage table of the canvas details panel and the task details dialog
 * (spec canvas-view S26): one row per entry, highest list-rate first, unknown last, and an
 * unknown or partial price never reads as $0.
 */
import './setup.js';
import '@testing-library/jest-dom/vitest';

import { cleanup, render, screen, within } from '@testing-library/react';
import { afterEach, describe, expect, it } from 'vitest';

import { ModelCostTable } from '../../src/renderer/screens/ModelCostTable.js';
import type { ModelCost } from '../../src/shared/api.js';

afterEach(cleanup);

function entry(model: string, overrides: Partial<ModelCost> = {}): ModelCost {
  return {
    provider: 'anthropic',
    model,
    known_usd: '1',
    state: 'known',
    priced_tokens: 1000,
    total_tokens: 1000,
    basis: 'snapshot',
    source: 'fixture',
    as_of: '2026-12-02',
    ...overrides,
  };
}

/** Each body row as its four cells' text. */
function bodyRows(): string[][] {
  const table = screen.getByRole('table');
  return within(table)
    .getAllByRole('row')
    .slice(1)
    .map((row) => within(row).getAllByRole('cell').map((cell) => cell.textContent ?? ''));
}

describe('ModelCostTable [spec:canvas-view#S26]', () => {
  it('names its four columns', () => {
    render(<ModelCostTable entries={[entry('opus-5')]} />);

    expect(screen.getAllByRole('columnheader').map((cell) => cell.textContent)).toEqual(['Model', 'Calls', 'Tokens', 'List-rate']);
  });

  it('renders for a single entry', () => {
    render(<ModelCostTable entries={[entry('opus-5', { calls: 2, total_tokens: 4000, known_usd: '0.5' })]} />);

    expect(bodyRows()).toEqual([['anthropic/opus-5', '2', '4k', '$0.50']]);
  });

  it('draws one row per entry', () => {
    render(<ModelCostTable entries={[entry('a'), entry('b'), entry('c')]} />);

    expect(bodyRows()).toHaveLength(3);
  });

  it('sorts by list-rate, highest first', () => {
    render(<ModelCostTable entries={[entry('cheap', { known_usd: '0.1' }), entry('dear', { known_usd: '9' }), entry('mid', { known_usd: '2' })]} />);

    expect(bodyRows().map((cells) => cells[0])).toEqual(['anthropic/dear', 'anthropic/mid', 'anthropic/cheap']);
  });

  it('puts unknown prices last, keeping their given order', () => {
    render(
      <ModelCostTable
        entries={[
          entry('unknown-1', { state: 'unknown', known_usd: null, basis: 'unavailable' }),
          entry('priced', { known_usd: '0.01' }),
          entry('unknown-2', { state: 'unknown', known_usd: null, basis: 'unavailable' }),
        ]}
      />,
    );

    expect(bodyRows().map((cells) => cells[0])).toEqual(['anthropic/priced', 'anthropic/unknown-1', 'anthropic/unknown-2']);
  });

  it('shows an empty value, never an invented count, when the CLI predates grouping', () => {
    render(<ModelCostTable entries={[entry('old')]} />);

    const cell = within(screen.getByRole('table')).getAllByRole('cell')[1]!;
    expect(within(cell).getByText('-')).toHaveAttribute('aria-hidden', 'true');
    expect(within(cell).getByText('None')).toHaveClass('sr-only');
    expect(cell.textContent).not.toContain('1');
  });

  it('never renders an unknown price as $0', () => {
    render(<ModelCostTable entries={[entry('x', { state: 'unknown', known_usd: null, basis: 'unavailable' })]} />);

    const price = bodyRows()[0]![3]!;
    expect(price).not.toContain('$0');
    expect(price).toBe('cost n/a');
  });

  it('marks a partial price as partial, never as a bare amount', () => {
    render(<ModelCostTable entries={[entry('x', { state: 'partial', known_usd: '0.25' })]} />);

    expect(bodyRows()[0]![3]).toMatch(/^\$0\.25 \(.+\)$/);
  });

  it('shows no total row', () => {
    render(<ModelCostTable entries={[entry('a'), entry('b')]} />);

    expect(screen.queryByText(/total/i)).not.toBeInTheDocument();
  });
});
