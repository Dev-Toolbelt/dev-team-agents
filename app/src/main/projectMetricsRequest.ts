export type ProjectMetricsRequest = {
  readonly projectId: string;
  readonly range?: { readonly from: string; readonly to: string };
};

function calendarDate(value: unknown): string | null {
  if (typeof value !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return null;
  const [yearText, monthText, dayText] = value.split('-');
  const year = Number(yearText); const month = Number(monthText); const day = Number(dayText);
  if (!Number.isSafeInteger(year) || year < 1 || year > 9999 || !Number.isSafeInteger(month) || !Number.isSafeInteger(day)) return null;
  const parsed = new Date(0);
  parsed.setUTCFullYear(year, month - 1, day);
  return parsed.getUTCFullYear() === year && parsed.getUTCMonth() === month - 1 && parsed.getUTCDate() === day ? value : null;
}

/** Validate untrusted renderer input before it can become a CLI argument. */
export function parseProjectMetricsRequest(raw: unknown): ProjectMetricsRequest | 'project' | 'range' {
  const value = typeof raw === 'string' ? { projectId: raw } : raw;
  if (typeof value !== 'object' || value === null || Array.isArray(value)) return 'project';
  const request = value as { projectId?: unknown; range?: unknown };
  if (typeof request.projectId !== 'string' || !/^[A-Za-z0-9._:-]{1,128}$/.test(request.projectId)) return 'project';
  if (request.range === undefined) return { projectId: request.projectId };
  if (typeof request.range !== 'object' || request.range === null || Array.isArray(request.range)) return 'range';
  const range = request.range as { from?: unknown; to?: unknown };
  const from = calendarDate(range.from); const to = calendarDate(range.to);
  if (from === null || to === null || from > to) return 'range';
  return { projectId: request.projectId, range: { from, to } };
}
