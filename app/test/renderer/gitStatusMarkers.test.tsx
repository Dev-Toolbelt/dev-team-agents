// @vitest-environment jsdom
/** The status marker of a changed file and the branch badge of the repo bar. */
import './setup.js';
import '@testing-library/jest-dom/vitest';

import { cleanup, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it } from 'vitest';

import { ChangeMarker } from '../../src/renderer/git/FileRow.js';
import { RepoBar } from '../../src/renderer/git/RepoBar.js';
import type { GitStatus, GitWorktree } from '../../src/shared/api.js';

afterEach(cleanup);

const WORDS: Readonly<Record<string, string>> = {
  M: 'Modified',
  A: 'Added',
  D: 'Deleted',
  R: 'Renamed',
  C: 'Copied',
  T: 'Type changed',
  U: 'Conflicted',
  '?': 'Untracked',
};

const markerOf = (letter: string) => {
  const { container } = render(<ChangeMarker letter={letter} />);
  return container.firstElementChild as HTMLElement;
};

const VARIANTS: Readonly<Record<string, string>> = { M: 'tinted', A: 'tinted', D: 'tinted', R: 'tinted', C: 'tinted', T: 'tinted', U: 'solid', '?': 'dashed' };

describe('ChangeMarker', () => {
  it.each(Object.entries(WORDS))('shows a decorative icon and the word for %s', (letter, word) => {
    const marker = markerOf(letter);

    expect(marker).toHaveAttribute('data-status', letter === '?' ? 'untracked' : letter);
    expect(marker).toHaveAttribute('title', word);
    expect(screen.getByText(word, { selector: '.sr-only' })).toBeInTheDocument();
    expect(marker.textContent).toBe(word);
    expect(marker.querySelector('svg')).toHaveAttribute('aria-hidden', 'true');
  });

  it('draws conflicted solid, untracked dashed and every other status tinted', () => {
    for (const [letter, variant] of Object.entries(VARIANTS)) {
      expect(markerOf(letter)).toHaveAttribute('data-variant', variant);
      cleanup();
    }
  });

  it('uses a different icon for each status and for the fallback', () => {
    const shapes = [...Object.keys(WORDS), 'X'].map((letter) => {
      const marker = markerOf(letter);
      const shape = marker.querySelector('svg')?.innerHTML;
      cleanup();
      return shape;
    });

    expect(shapes.every((shape) => shape !== undefined && shape !== '')).toBe(true);
    expect(new Set(shapes).size).toBe(shapes.length);
  });

  it('falls back to a tinted marker with the generic word for an unknown letter', () => {
    const marker = markerOf('X');

    expect(marker).toHaveAttribute('data-status', 'X');
    expect(marker).toHaveAttribute('data-variant', 'tinted');
    expect(marker).toHaveAttribute('title', 'Changed');
  });
});

const ROOT = {
  path: '/repo',
  display_path: '.',
  main: true,
  branch: 'main',
  head: 'a'.repeat(40),
  detached: false,
  locked: false,
  locked_reason: null,
  prunable: false,
  prunable_reason: null,
  devteam_task: false,
  dirty_count: 0,
  ahead: 0,
  behind: 0,
  upstream: null,
} as GitWorktree;

const statusWith = (head: GitStatus['head']) =>
  ({ available: true, reason: null, worktree: '/repo', head, upstream: null, operation: null, staged: [], unstaged: [], untracked: [], conflicted: [], truncated: false }) as GitStatus;

const renderBar = (head: GitStatus['head']) =>
  render(<RepoBar worktrees={[ROOT]} viewedPath="/repo" projectName="repo" status={statusWith(head)} onView={() => undefined} controls={null} />);

describe('RepoBar branch badge', () => {
  it('shows the branch with a decorative icon and the full name as a title for a truncated one', () => {
    const name = 'feat/a-very-long-branch-name';
    renderBar({ branch: name, sha: 'a'.repeat(40), detached: false });

    const badge = screen.getByTitle(name);
    expect(badge).toHaveTextContent(name);
    expect(badge.querySelector('svg')).toHaveAttribute('aria-hidden', 'true');
  });

  it('gives the detached-HEAD text the same badge and title', () => {
    renderBar({ branch: null, sha: 'c0ffee1' + '0'.repeat(33), detached: true });

    const badge = screen.getByTitle('detached at c0ffee1');
    expect(badge).toHaveTextContent('detached at c0ffee1');
    expect(badge.querySelector('svg')).toHaveAttribute('aria-hidden', 'true');
  });
});
