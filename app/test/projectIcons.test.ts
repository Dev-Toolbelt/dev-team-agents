/**
 * The project icon (ADR-0124): every palette color must hold white initials at WCAG AA, and the
 * fallback color and initials must be the same on every start.
 */
import { describe, expect, it } from 'vitest';

import {
  PROJECT_ICON_COLORS,
  PROJECT_ICON_COLOR_KEYS,
  derivedProjectIconColor,
  isProjectIconColor,
  projectInitials,
} from '../src/shared/projectIcons.js';

function luminance(hex: string): number {
  const [r, g, b] = [1, 3, 5].map((at) => {
    const channel = parseInt(hex.slice(at, at + 2), 16) / 255;
    return channel <= 0.04045 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4;
  }) as [number, number, number];
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

describe('palette', () => {
  it.each(PROJECT_ICON_COLOR_KEYS)('white text on %s is at least 4.5:1', (key) => {
    expect(PROJECT_ICON_COLORS[key]).toMatch(/^#[0-9a-f]{6}$/);
    expect(1.05 / (luminance(PROJECT_ICON_COLORS[key]) + 0.05)).toBeGreaterThanOrEqual(4.5);
  });

  it('knows its own keys only', () => {
    expect(isProjectIconColor('teal')).toBe(true);
    for (const value of ['white', 'toString', '#1d4ed8', null]) expect(isProjectIconColor(value)).toBe(false);
  });

  it('derives the same color for the same id, and spreads different ids', () => {
    expect(derivedProjectIconColor('proj-1')).toBe(derivedProjectIconColor('proj-1'));
    expect(isProjectIconColor(derivedProjectIconColor(''))).toBe(true);
    const used = new Set(Array.from({ length: 200 }, (_, index) => derivedProjectIconColor(`proj-${index}`)));
    expect(used.size).toBe(PROJECT_ICON_COLOR_KEYS.length);
  });
});

describe('projectInitials', () => {
  it.each([
    ['my-app', 'MA'],
    ['nuvicms', 'NU'],
    ['Dev Team Agents', 'DT'],
    ['api_2', 'A2'],
    ['x', 'X'],
    ['  .app  ', 'AP'],
    ['', '?'],
    ['--- !!', '?'],
    ['🚀', '?'],
    ['élan vital', 'ÉV'],
    ['e\u0301cole', 'ÉC'],
    ['ação', 'AÇ'],
    ['東京', '東京'],
    ['ß', 'SS'],
  ])('%j gives %s', (name, initials) => {
    expect(projectInitials(name)).toBe(initials);
  });
});
