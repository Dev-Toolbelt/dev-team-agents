/**
 * A file's path as the person knows it: relative to the project root, with forward slashes. A path outside
 * the root (or a root that is not known) falls back to its file name, so no absolute path is ever shown.
 */
export function pathUnderRoot(path: string, root: string): string {
  const clean = (value: string) => value.replace(/\\/g, '/').replace(/\/+$/, '');
  const file = clean(path);
  const base = clean(root);
  if (base !== '' && file.startsWith(`${base}/`)) return file.slice(base.length + 1);
  return file.slice(file.lastIndexOf('/') + 1);
}
