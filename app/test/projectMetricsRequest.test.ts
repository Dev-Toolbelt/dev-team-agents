import { describe, expect, it } from 'vitest';

import { parseProjectMetricsRequest } from '../src/main/projectMetricsRequest.js';

describe('project metrics IPC request', () => {
  it('keeps the legacy string request compatible', () => {
    expect(parseProjectMetricsRequest('project-1')).toEqual({ projectId: 'project-1' });
  });

  it('accepts only a real, ordered UTC calendar range', () => {
    expect(parseProjectMetricsRequest({ projectId: 'project-1', range: { from: '2026-02-28', to: '2026-03-01' } })).toEqual({
      projectId: 'project-1', range: { from: '2026-02-28', to: '2026-03-01' },
    });
    expect(parseProjectMetricsRequest({ projectId: 'project-1', range: { from: '2026-02-30', to: '2026-03-01' } })).toBe('range');
    expect(parseProjectMetricsRequest({ projectId: 'project-1', range: { from: '2026-03-02', to: '2026-03-01' } })).toBe('range');
  });

  it('does not coerce untrusted input into CLI arguments', () => {
    expect(parseProjectMetricsRequest({ projectId: 'project-1', range: { from: 20260101, to: '2026-01-02' } })).toBe('range');
    expect(parseProjectMetricsRequest({ projectId: 'project-1', range: [] })).toBe('range');
    expect(parseProjectMetricsRequest({ projectId: 1 })).toBe('project');
  });
});
