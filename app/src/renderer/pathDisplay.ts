/**
 * A file's path as the person knows it: relative to the project root, with forward slashes. A path outside
 * the root (a symlinked root such as /private/var, or a root that is not known) falls back to `fallback` when the
 * caller knows the file's fixed project-relative name, else to its file name, so no absolute path is ever shown.
 */
export function pathUnderRoot(path: string, root: string, fallback?: string): string {
  const clean = (value: string) => value.replace(/\\/g, '/').replace(/\/+$/, '');
  const file = clean(path);
  const base = clean(root);
  if (base !== '' && file.startsWith(`${base}/`)) return file.slice(base.length + 1);
  return fallback ?? file.slice(file.lastIndexOf('/') + 1);
}
