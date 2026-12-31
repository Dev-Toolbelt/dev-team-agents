/** Keeps a refusal of access apart from a missing entry, so the app never says "not found" for a path it may not open. */

function isAccessDenied(error: unknown): boolean {
  const code = (error as NodeJS.ErrnoException | null)?.code;
  return code === 'EPERM' || code === 'EACCES';
}

/** `null` for any failure; `denied` says the failure was a refusal of access. */
export async function settle<T>(job: Promise<T>): Promise<{ readonly value: T | null; readonly denied: boolean }> {
  try {
    return { value: await job, denied: false };
  } catch (error) {
    return { value: null, denied: isAccessDenied(error) };
  }
}
