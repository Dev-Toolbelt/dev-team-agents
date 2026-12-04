// @vitest-environment jsdom
/**
 * Click-and-drag horizontal scrolling of the kanban row: a mouse drag past a small threshold
 * scrolls it, anything else (touch, a click on a control, a short wiggle, a row with nothing
 * to scroll) leaves it alone, and the click that ends a real drag is swallowed.
 */
import './setup.js';
import '@testing-library/jest-dom/vitest';

import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { useRef } from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { useDragScroll } from '../../src/renderer/useDragScroll.js';

function Row({ enabled = true, onCardClick = () => undefined }: { enabled?: boolean; onCardClick?: () => void }) {
  const ref = useRef<HTMLDivElement>(null);
  useDragScroll(ref, enabled);
  return (
    <div ref={ref} data-testid="row">
      <div data-testid="card" onClick={onCardClick}>
        A card
      </div>
      <button type="button">Open</button>
      <a href="#x">Link</a>
    </div>
  );
}

// jsdom's PointerEvent support is partial, so build pointer events on top of MouseEvent.
function pointer(target: Element, type: string, init: { x?: number; pointerType?: string; button?: number; buttons?: number } = {}) {
  const event = new MouseEvent(type, {
    bubbles: true,
    cancelable: true,
    clientX: init.x ?? 0,
    button: init.button ?? 0,
    buttons: init.buttons ?? (type === 'pointerup' ? 0 : 1),
  });
  Object.defineProperties(event, {
    pointerType: { value: init.pointerType ?? 'mouse' },
    pointerId: { value: 1 },
  });
  fireEvent(target, event);
}

beforeEach(() => {
  vi.useFakeTimers();
  Object.assign(HTMLElement.prototype, {
    setPointerCapture: vi.fn(),
    releasePointerCapture: vi.fn(),
    hasPointerCapture: vi.fn(() => true),
  });
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

describe('useDragScroll', () => {
  it('scrolls the row sideways and marks it as dragging once the mouse has moved past the threshold', () => {
    // Arrange
    render(<Row />);
    const row = screen.getByTestId('row');
    row.scrollLeft = 100;

    // Act
    pointer(screen.getByTestId('card'), 'pointerdown', { x: 200 });
    pointer(row, 'pointermove', { x: 150 });

    // Assert
    expect(row.scrollLeft).toBe(150);
    expect(row).toHaveAttribute('data-dragging');
    expect(row.style.scrollSnapType).toBe('none');
    expect(row.style.userSelect).toBe('none');

    pointer(row, 'pointerup', { x: 150 });
    expect(row).not.toHaveAttribute('data-dragging');
    expect(row.style.userSelect).toBe('');
  });

  it('does nothing for a move under 4px', () => {
    render(<Row />);
    const row = screen.getByTestId('row');
    row.scrollLeft = 100;

    pointer(screen.getByTestId('card'), 'pointerdown', { x: 200 });
    pointer(row, 'pointermove', { x: 197 });

    expect(row.scrollLeft).toBe(100);
    expect(row).not.toHaveAttribute('data-dragging');
  });

  it.each([
    ['a button', () => screen.getByRole('button', { name: 'Open' })],
    ['a link', () => screen.getByRole('link', { name: 'Link' })],
  ])('does not start a drag from %s inside the row', (_name, target) => {
    render(<Row />);
    const row = screen.getByTestId('row');
    row.scrollLeft = 100;

    pointer(target(), 'pointerdown', { x: 200 });
    pointer(row, 'pointermove', { x: 100 });

    expect(row.scrollLeft).toBe(100);
    expect(row).not.toHaveAttribute('data-dragging');
  });

  it('ignores touch and non-primary buttons: the browser scrolls those natively', () => {
    render(<Row />);
    const row = screen.getByTestId('row');
    row.scrollLeft = 100;

    pointer(screen.getByTestId('card'), 'pointerdown', { x: 200, pointerType: 'touch' });
    pointer(row, 'pointermove', { x: 100 });
    pointer(screen.getByTestId('card'), 'pointerdown', { x: 200, button: 2 });
    pointer(row, 'pointermove', { x: 100 });

    expect(row.scrollLeft).toBe(100);
    expect(row).not.toHaveAttribute('data-dragging');
  });

  it('swallows the click that ends a real drag, but not a later normal click', () => {
    const onCardClick = vi.fn();
    render(<Row onCardClick={onCardClick} />);
    const row = screen.getByTestId('row');
    const card = screen.getByTestId('card');

    pointer(card, 'pointerdown', { x: 200 });
    pointer(row, 'pointermove', { x: 120 });
    pointer(row, 'pointerup', { x: 120 });
    fireEvent.click(card);
    expect(onCardClick).not.toHaveBeenCalled();

    // The next, ordinary click goes through.
    fireEvent.click(card);
    expect(onCardClick).toHaveBeenCalledTimes(1);
  });

  it('does not eat a later click when the release produced none', () => {
    const onCardClick = vi.fn();
    render(<Row onCardClick={onCardClick} />);
    const row = screen.getByTestId('row');

    pointer(screen.getByTestId('card'), 'pointerdown', { x: 200 });
    pointer(row, 'pointermove', { x: 120 });
    pointer(row, 'pointerup', { x: 120 });
    vi.runAllTimers();
    fireEvent.click(screen.getByTestId('card'));

    expect(onCardClick).toHaveBeenCalledTimes(1);
  });

  it('lets a plain click through when the pointer never moved', () => {
    const onCardClick = vi.fn();
    render(<Row onCardClick={onCardClick} />);
    const row = screen.getByTestId('row');

    pointer(screen.getByTestId('card'), 'pointerdown', { x: 200 });
    pointer(row, 'pointerup', { x: 200 });
    fireEvent.click(screen.getByTestId('card'));

    expect(onCardClick).toHaveBeenCalledTimes(1);
  });

  it('does nothing while disabled, which is when the row does not overflow', () => {
    render(<Row enabled={false} />);
    const row = screen.getByTestId('row');
    row.scrollLeft = 100;

    pointer(screen.getByTestId('card'), 'pointerdown', { x: 200 });
    pointer(row, 'pointermove', { x: 100 });

    expect(row.scrollLeft).toBe(100);
    expect(row).not.toHaveAttribute('data-dragging');
  });

  it('does not start a drag from a press that was released outside the row', () => {
    render(<Row />);
    const row = screen.getByTestId('row');

    pointer(screen.getByTestId('card'), 'pointerdown', { x: 200 });
    pointer(row, 'pointermove', { x: 198 });
    pointer(row, 'pointermove', { x: 100, buttons: 0 });

    expect(row).not.toHaveAttribute('data-dragging');
    pointer(row, 'pointermove', { x: 50 });
    expect(row).not.toHaveAttribute('data-dragging');
  });

  it('removes its listeners and state on unmount', () => {
    const { unmount } = render(<Row />);
    const row = screen.getByTestId('row');
    pointer(screen.getByTestId('card'), 'pointerdown', { x: 200 });
    pointer(row, 'pointermove', { x: 120 });
    expect(row).toHaveAttribute('data-dragging');

    unmount();
    expect(row).not.toHaveAttribute('data-dragging');
    expect(row.style.scrollSnapType).toBe('');

    row.scrollLeft = 10;
    pointer(row, 'pointermove', { x: 0 });
    expect(row.scrollLeft).toBe(10);
  });
});
