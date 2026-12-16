import { posix, win32 } from 'node:path';

import { describe, expect, it } from 'vitest';

import { projectFolderFor } from '../src/main/projectDirectory.js';

describe('projectFolderFor', () => {
  const home = '/Users/dev';

  it.each([
    ['/Users/dev/site/.dev-team-agents', '/Users/dev/site'],
    ['/Users/dev/site/.dev-team-agents/user-data', '/Users/dev/site'],
    ['/Users/dev/site/.dev-team-agents/a/b/c', '/Users/dev/site'],
    ['/Users/dev/site/.Dev-Team-Agents', '/Users/dev/site'],
    ['/Users/dev/site/.dev-team-agents/x/.dev-team-agents', '/Users/dev/site'],
  ])('resolves %s to the folder holding it', (chosen, expected) => {
    expect(projectFolderFor(chosen, home, posix)).toBe(expected);
  });

  it.each([
    '/Users/dev/site',
    '/Users/dev/site/.dev-team-agents-old',
    '/Users/dev/site/dev-team-agents',
  ])('leaves %s as chosen', (chosen) => {
    expect(projectFolderFor(chosen, home, posix)).toBe(chosen);
  });

  it.each([
    '/Users/dev/.dev-team-agents',
    '/Users/dev/.dev-team-agents/bin',
    '/.dev-team-agents',
  ])('leaves %s as chosen, so the CLI is the one to refuse the home folder or root', (chosen) => {
    expect(projectFolderFor(chosen, home, posix)).toBe(chosen);
  });

  it.each([
    ['C:\\work\\site\\.dev-team-agents', 'C:\\work\\site'],
    ['C:\\work\\site\\.dev-team-agents\\scripts', 'C:\\work\\site'],
    ['\\\\server\\share\\site\\.dev-team-agents', '\\\\server\\share\\site'],
    ['C:\\.dev-team-agents', 'C:\\.dev-team-agents'],
    ['\\\\server\\share\\.dev-team-agents', '\\\\server\\share\\.dev-team-agents'],
    ['C:\\Users\\Dev\\.dev-team-agents', 'C:\\Users\\Dev\\.dev-team-agents'],
  ])('resolves %s to %s on Windows', (chosen, expected) => {
    expect(projectFolderFor(chosen, 'C:\\Users\\dev', win32)).toBe(expected);
  });
});
