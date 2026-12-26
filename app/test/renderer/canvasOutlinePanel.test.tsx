// @vitest-environment jsdom
/**
 * The outline panel's width (spec canvas-view): drag, keyboard and double click, between the
 * minimum and the widest open row. jsdom lays nothing out and has no pointer capture, so row
 * sizes and `setPointerCapture` are stubbed.
 */
import './setup.js';
import '@testing-library/jest-dom/vitest';

import { useState } from 'react';
import { createPortal } from 'react-dom';
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterAll, afterEach, beforeAll, describe, expect, it, vi } from 'vitest';

import type { OutlineItem } from '../../src/renderer/canvasModel.js';
import { CanvasOutlinePanel } from '../../src/renderer/screens/CanvasOutlinePanel.js';
import type { OutlinePatch, OutlineView } from '../../src/shared/navigationState.js';
import { usePointerFocus } from '../../src/renderer/usePointerFocus.js';

/** The widest row's text; with the 16 px margin the fitting width is this plus 16. */
let textWidth = 400;
/** The panel's rendered width and its container's; 0 is jsdom's own, unlaid out. */
let panelWidth = 0;
let containerWidth = 0;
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
  stub('offsetWidth', {
    get(this: HTMLElement) {
      return this.dataset['panel'] === 'outline' ? panelWidth : 0;
    },
  });
  stub('clientWidth', {
    get(this: HTMLElement) {
      // The tree fills the panel, so the panel adds no width of its own to a row.
      if (this.getAttribute('role') === 'tree') return panelWidth;
      return this.querySelector(':scope > [data-panel="outline"]') !== null ? containerWidth : 0;
    },
  });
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
  panelWidth = 0;
  containerWidth = 0;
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

function mount(initial: OutlineView = {}, detailsOpen = false) {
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
        detailsOpen={detailsOpen}
        canClear={false}
        onClear={() => undefined}
      />
    );
  }
  render(<Host />);
  const separator = screen.getByRole('separator', { name: 'Resize outline' });
  const width = () => Number(separator.getAttribute('aria-valuenow'));
  return { write, separator, width };
}

// jsdom has no PointerEvent, so a mouse event carries the pointer's type and id.
function pointer(target: Element, type: string, clientX: number, pointerId = 1) {
  const event = new MouseEvent(type, { bubbles: true, cancelable: true, clientX, button: 0 });
  Object.defineProperty(event, 'pointerId', { value: pointerId });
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

  it('fits a panel wider than its open rows on a double click', () => {
    const { separator, width } = mount({ width: 500 });
    fireEvent.doubleClick(separator);
    expect(width()).toBe(416);
  });

  it('writes nothing for a key that changes nothing on screen while the window caps the panel', async () => {
    const user = userEvent.setup();
    panelWidth = 350;
    containerWidth = 618;
    const { write, separator, width } = mount({ width: 500 });
    expect(width()).toBe(350);
    expect(separator).toHaveAttribute('aria-valuemax', '350');

    separator.focus();
    await user.keyboard('{ArrowLeft}{End}');
    expect(write).not.toHaveBeenCalled();
    expect(Number(separator.getAttribute('aria-valuemax'))).toBeGreaterThanOrEqual(width());

    await user.keyboard('{ArrowRight}');
    expect(write).toHaveBeenCalledExactlyOnceWith({ width: 334 });
  });

  it('follows the rendered width when the window is resized, writing nothing', () => {
    // Only an observed element reports, as in a browser.
    const observed = new Map<Element, () => void>();
    vi.stubGlobal(
      'ResizeObserver',
      class {
        constructor(private readonly callback: () => void) {}
        observe(element: Element) {
          observed.set(element, this.callback);
        }
        disconnect() {
          observed.clear();
        }
      },
    );
    try {
      // Arrange
      panelWidth = 350;
      const { write, separator, width } = mount({ width: 500 });
      expect(width()).toBe(350);

      // Act
      panelWidth = 320;
      act(() => observed.get(document.getElementById(separator.getAttribute('aria-controls')!)!)?.());

      // Assert
      expect(width()).toBe(320);
      expect(write).not.toHaveBeenCalled();
    } finally {
      vi.unstubAllGlobals();
    }
  });

  it.each([
    ['without details', false, 650, 382],
    ['with details', true, 1000, 400],
  ])('leaves the canvas its room in a narrow window, %s', async (_case, detailsOpen, inner, widest) => {
    const user = userEvent.setup();
    containerWidth = inner;
    const { separator, width } = mount({}, detailsOpen);
    separator.focus();
    await user.keyboard('{End}');
    expect(width()).toBe(widest);
  });

  it('ends a drag when only the pointer capture is lost, and only for the pointer that started it', () => {
    const { write, separator, width } = mount();
    pointer(separator, 'pointerdown', 1000);
    pointer(separator, 'pointermove', 960);
    pointer(separator, 'pointerup', 960, 2);
    pointer(separator, 'lostpointercapture', 960, 2);
    expect(write).not.toHaveBeenCalled();

    pointer(separator, 'lostpointercapture', 960);
    pointer(separator, 'pointermove', 900);
    expect(width()).toBe(328);
    expect(write).toHaveBeenCalledExactlyOnceWith({ width: 328 });
  });

  it('drops a drag when the panel collapses under it', () => {
    const { write, separator } = mount();
    pointer(separator, 'pointerdown', 1000);
    pointer(separator, 'pointermove', 960);
    fireEvent.click(screen.getByRole('button', { name: 'Collapse outline' }));
    fireEvent.click(screen.getByRole('button', { name: 'Expand outline' }));

    const reopened = screen.getByRole('separator', { name: 'Resize outline' });
    expect(reopened).toHaveAttribute('aria-valuenow', '288');
    pointer(reopened, 'pointermove', 900);
    pointer(reopened, 'pointerup', 900);
    expect(reopened).toHaveAttribute('aria-valuenow', '288');
    expect(write.mock.calls).toEqual([[{ collapsed: true }], [{ collapsed: false }]]);
  });
});

describe('the pointer focus mark', () => {
  function Host() {
    const { containerProps } = usePointerFocus();
    return (
      <>
        <div data-testid="container" {...containerProps}>
          <button type="button">inside</button>
          {createPortal(<button type="button">in the menu</button>, document.body)}
        </div>
        <button type="button">outside</button>
      </>
    );
  }
  function clicked() {
    render(<Host />);
    const button = (name: string) => screen.getByRole('button', { name });
    fireEvent.pointerDown(button('inside'));
    act(() => button('inside').focus());
    return { button, container: screen.getByTestId('container') };
  }

  it('survives the window losing focus', () => {
    const { button, container } = clicked();
    fireEvent.focusOut(button('inside'));
    expect(container).toHaveAttribute('data-pointer-focus');
  });

  it('holds while focus is in the portalled menu, and goes once focus leaves from there', () => {
    const { button, container } = clicked();
    act(() => button('in the menu').focus());
    expect(container).toHaveAttribute('data-pointer-focus');
    act(() => button('inside').focus());
    expect(container).toHaveAttribute('data-pointer-focus');
    act(() => button('in the menu').focus());
    act(() => button('outside').focus());
    expect(container).not.toHaveAttribute('data-pointer-focus');
  });
});
