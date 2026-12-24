// @vitest-environment jsdom
import './setup.js';
import '@testing-library/jest-dom/vitest';
import { cleanup, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { createRef } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { PageLayout } from '../../src/renderer/PageLayout.js';

afterEach(cleanup);

describe('PageLayout', () => {
  it('names the region after its one level 2 heading and adds no level 1 heading', () => {
    render(<PageLayout trail={[{ label: 'Catalog' }]}>body</PageLayout>);
    expect(screen.getByRole('region', { name: 'Catalog' })).toHaveTextContent('body');
    expect(screen.getByRole('heading', { level: 2, name: 'Catalog' })).not.toHaveAttribute('tabindex');
    expect(screen.queryByRole('heading', { level: 1 })).not.toBeInTheDocument();
  });

  it('lets a screen move focus to the heading through the ref', () => {
    const headingRef = createRef<HTMLHeadingElement>();
    render(<PageLayout trail={[{ label: 'Resume' }]} headingRef={headingRef}>body</PageLayout>);
    const heading = screen.getByRole('heading', { name: 'Resume' });
    expect(heading).toHaveAttribute('tabindex', '-1');
    headingRef.current?.focus();
    expect(heading).toHaveFocus();
  });

  it('keeps the title aside and the icon out of the heading name', () => {
    render(
      <PageLayout trail={[{ label: 'Logo Kit', icon: <svg aria-hidden="true" data-testid="mark" /> }]} titleAside={<span>Running</span>}>
        body
      </PageLayout>,
    );
    const heading = screen.getByRole('heading', { name: 'Logo Kit' });
    expect(within(heading).getByTestId('mark')).toBeInTheDocument();
    expect(within(heading).queryByText('Running')).not.toBeInTheDocument();
    expect(screen.getByText('Running')).toBeInTheDocument();
  });

  it('puts the way back, the actions, the description and the extra content in the header', async () => {
    const onBack = vi.fn();
    render(
      <PageLayout
        back={{ to: 'Runs', onBack }}
        trail={[{ label: 'Run' }]}
        description={<p>About this run</p>}
        actions={<button type="button">Stop</button>}
        headerExtra={<span>Step 1 of 3</span>}
      >
        body
      </PageLayout>,
    );
    const header = within(screen.getByRole('heading', { name: 'Run' }).closest('header')!);
    expect(header.getByText('About this run')).toBeInTheDocument();
    expect(header.getByRole('button', { name: 'Stop' })).toBeInTheDocument();
    expect(header.getByText('Step 1 of 3')).toBeInTheDocument();
    await userEvent.setup().click(header.getByRole('button', { name: 'Back to Runs' }));
    expect(onBack).toHaveBeenCalledTimes(1);
  });
});
