import { describe, expect, it } from 'vitest';

import { pathUnderRoot } from '../src/renderer/pathDisplay.js';

describe('pathUnderRoot', () => {
  it('shows the credentials file as .dev-team-agents/credentials.local.json under its project root', () => {
    expect(pathUnderRoot('/work/proj/.dev-team-agents/credentials.local.json', '/work/proj')).toBe('.dev-team-agents/credentials.local.json');
  });

  it('tolerates a trailing slash on the root and backslashes in either path', () => {
    expect(pathUnderRoot('/work/proj/.dev-team-agents/credentials.local.json', '/work/proj/')).toBe('.dev-team-agents/credentials.local.json');
    expect(pathUnderRoot('C:\\work\\proj\\.dev-team-agents\\credentials.local.json', 'C:\\work\\proj')).toBe('.dev-team-agents/credentials.local.json');
  });

  it('falls back to the file name for a path outside the root, never an absolute path', () => {
    expect(pathUnderRoot('/elsewhere/dir/credentials.local.json', '/work/proj')).toBe('credentials.local.json');
    expect(pathUnderRoot('/private/var/proj/.dev-team-agents/credentials.local.json', '/var/proj', '.dev-team-agents/credentials.local.json')).toBe('.dev-team-agents/credentials.local.json');
    expect(pathUnderRoot('/work/project-2/credentials.local.json', '/work/project')).toBe('credentials.local.json');
  });

  it('falls back to the file name when the root is not known', () => {
    expect(pathUnderRoot('/work/proj/.dev-team-agents/credentials.local.json', '')).toBe('credentials.local.json');
  });
});
