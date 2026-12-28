/**
 * The one Testing Library async limit (`findBy*`, `waitFor`) for every test that renders. The
 * default second is too short on a loaded runner. It stays well under vitest's `testTimeout`, so a
 * wait that fails still names what was missing. The guard keeps node suites from loading the DOM
 * library.
 */
if (typeof window !== 'undefined') {
  const { configure } = await import('@testing-library/react');
  configure({ asyncUtilTimeout: 5_000 });
}

export {};
