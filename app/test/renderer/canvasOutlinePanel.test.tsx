// @vitest-environment jsdom
/**
 * The outline panel's width (spec canvas-view): drag, keyboard and double click, between the
 * minimum and the widest open row. jsdom lays nothing out and has no pointer capture, so row
 * sizes and `setPointerCapture` are stubbed.
 */
import './setup.js';
import '@testing-library/jest-dom/vitest';

import { useState } from 'react';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterAll, afterEach, beforeAll, describe, expect, it, vi } from 'vitest';

import type { OutlineItem } from '../../src/renderer/canvasModel.js';
import { CanvasOutlinePanel } from '../../src/renderer/screens/CanvasOutlinePanel.js';
import type { OutlinePatch, OutlineView } from '../../src/shared/navigationState.js';

/** The widest row's text; with the 16 px margin the fitting width is this plus 16. */
let textWidth = 400;
const stubbed: [object, string, PropertyDescriptor | undefined][] = [];
function stub(key: string, descriptor: PropertyDescriptor) {
  stubbed.push([HTMLElement.prototype, key, Object.getOwnPropertyDescriptor(HTMLElement.prototype, key)]);
  Object.defineProperty(HTMLElement.prototype, key, { configurable: true, ...descriptor });
}

beforeAll(() => {
  stub('scrollWidth', {
    get(this: HTMLElement) {
      return this.hasAttribute('data-outline-label') ? textWidth : 0;
    },
  });
  stub('setPointerCapture', { value: () => undefined });
});
afterAll(() => {
  for (const [target, key, descriptor] of stubbed) {
    if (descriptor !== undefined) Object.defineProperty(target, key, descriptor);
    else delete (target as Record<string, unknown>)[key];
  }
});
afterEach(() => {
  cleanup();
  textWidth = 400;
});

const item: OutlineItem = {
  id: 'session:s1',
  kind: 'session',
  label: 'A session with a long title',
  searchText: 'A session with a long title',
  provider: null,
  status: null,
  role: null,
  promptOrigin: null,
  children: [],
};

function mount(initial: OutlineView = {}) {
  const write = vi.fn<(patch: OutlinePatch) => void>();
  function Host() {
    const [view, setView] = useState(initial);
    return (
      <CanvasOutlinePanel
        items={[item]}
        selectedId={null}
        onSelect={() => undefined}
        view={view}
        onViewChange={(patch) => {
          write(patch);
          setView((was) => ({ ...was, ...patch }) as OutlineView);
        }}
        detailsOpen={false}
      />
    );
  }
  render(<Host />);
  const separator = screen.getByRole('separator', { name: 'Resize outline' });
  const width = () => Number(separator.getAttribute('aria-valuenow'));
  return { write, separator, width };
}

// jsdom has no PointerEvent, so a mouse event carries the pointer's type and id.
function pointer(target: Element, type: string, clientX: number) {
  const event = new MouseEvent(type, { bubbles: true, cancelable: true, clientX, button: 0 });
  Object.defineProperty(event, 'pointerId', { value: 1 });
  fireEvent(target, event);
}

function drag(separator: Element, from: number, to: number) {
  pointer(separator, 'pointerdown', from);
  pointer(separator, 'pointermove', to);
  pointer(separator, 'pointerup', to);
}

describe('the outline panel width', () => {
  it('names its limits and what it controls', () => {
    const { separator } = mount();
    expect(separator).toHaveAttribute('aria-orientation', 'vertical');
    expect(separator).toHaveAttribute('aria-valuemin', '288');
    expect(separator).toHaveAttribute('aria-valuenow', '288');
    expect(document.getElementById(separator.getAttribute('aria-controls')!)).toHaveAttribute('data-panel', 'outline');
  });

  it('widens when dragged left, writing once at the end', () => {
    const { write, separator, width } = mount();
    pointer(separator, 'pointerdown', 1000);
    pointer(separator, 'pointermove', 980);
    pointer(separator, 'pointermove', 950);
    expect(width()).toBe(338);
    expect(write).not.toHaveBeenCalled();
    pointer(separator, 'pointerup', 950);
    pointer(separator, 'lostpointercapture', 950);
    expect(write).toHaveBeenCalledExactlyOnceWith({ width: 338 });
  });

  it('holds both limits, and repeated drags do not raise the maximum', () => {
    const { separator, width } = mount();
    for (let each = 0; each < 3; each += 1) {
      drag(separator, 1000, 0);
      expect(width()).toBe(416);
    }
    drag(separator, 0, 1000);
    expect(width()).toBe(288);
  });

  it('keeps the width of a drag that is cancelled, and ignores moves after it', () => {
    const { write, separator, width } = mount();
    pointer(separator, 'pointerdown', 1000);
    pointer(separator, 'pointermove', 960);
    pointer(separator, 'pointercancel', 960);
    pointer(separator, 'pointermove', 900);
    expect(width()).toBe(328);
    expect(write).toHaveBeenCalledExactlyOnceWith({ width: 328 });
  });

  it('does not pull a wide panel in when rows were folded since it was resized', () => {
    textWidth = 100;
    const { separator, width } = mount({ width: 500 });
    drag(separator, 1000, 1001);
    expect(width()).toBe(499);
  });

  it('is driven from the keyboard with the arrows, Home and End', async () => {
    const user = userEvent.setup();
    const { separator, width } = mount();
    separator.focus();
    await user.keyboard('{ArrowLeft}');
    expect(width()).toBe(304);
    await user.keyboard('{ArrowRight}{ArrowRight}');
    expect(width()).toBe(288);
    await user.keyboard('{End}');
    expect(width()).toBe(416);
    expect(separator).toHaveAttribute('aria-valuemax', '416');
    await user.keyboard('{ArrowLeft}');
    expect(width()).toBe(416);
    await user.keyboard('{Home}');
    expect(width()).toBe(288);
  });

  it('fits the text on a double click, and returns to the minimum at the maximum', () => {
    const { separator, width } = mount();
    fireEvent.doubleClick(separator);
    expect(width()).toBe(416);
    fireEvent.doubleClick(separator);
    expect(width()).toBe(288);
  });
});
