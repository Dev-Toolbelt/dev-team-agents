/**
 * A project's icon (ADR-0124): a color from a fixed palette with the project's initials, or an
 * uploaded image. App-local, like the display name (ADR-0016). Shared by the main process
 * (which stores it) and the renderer (which draws it).
 */

/** Backgrounds for the initials. Each holds white text at 4.5:1 or better. */
export const PROJECT_ICON_COLORS = {
  red: '#b91c1c',
  orange: '#c2410c',
  amber: '#b45309',
  green: '#15803d',
  teal: '#0f766e',
  cyan: '#0e7490',
  blue: '#1d4ed8',
  indigo: '#4338ca',
  purple: '#7e22ce',
  pink: '#be185d',
  slate: '#475569',
} as const;

/** The largest image file accepted. */
export const PROJECT_ICON_MAX_BYTES = 1024 * 1024;

export type ProjectIconColor = keyof typeof PROJECT_ICON_COLORS;

export const PROJECT_ICON_COLOR_KEYS: readonly ProjectIconColor[] = Object.freeze(
  Object.keys(PROJECT_ICON_COLORS) as ProjectIconColor[],
);

export interface ProjectIcon {
  readonly color: ProjectIconColor;
  /** The uploaded image as a `data:` URL, or `null` to show the initials on `color`. */
  readonly image: string | null;
}

/** `project_id` → icon. */
export type ProjectIcons = Readonly<Record<string, ProjectIcon>>;

/** Why a change to an icon did not happen. `message` is a sentence for the user. */
export type ProjectIconFailure = {
  readonly ok: false;
  readonly reason: 'wrong-type' | 'too-large' | 'unreadable' | 'unknown-project' | 'write-failed';
  readonly message: string;
};

/** `icon` is the project's icon after the change. */
export type ProjectIconAnswer = { readonly ok: true; readonly icon: ProjectIcon } | ProjectIconFailure;

/** The picker's answer: the same, or the user closed it, which is not an error. */
export type ProjectIconChoice = ProjectIconAnswer | { readonly ok: false; readonly reason: 'cancelled' };

export function isProjectIconColor(value: unknown): value is ProjectIconColor {
  return typeof value === 'string' && Object.hasOwn(PROJECT_ICON_COLORS, value);
}

/** The color used when none is stored: the same for the same id, on every start (FNV-1a). */
export function derivedProjectIconColor(projectId: string): ProjectIconColor {
  let hash = 0x811c9dc5;
  for (let index = 0; index < projectId.length; index += 1) {
    hash = Math.imul(hash ^ projectId.charCodeAt(index), 0x01000193) >>> 0;
  }
  return PROJECT_ICON_COLOR_KEYS[hash % PROJECT_ICON_COLOR_KEYS.length]!;
}

/**
 * The first letters of the first two words, otherwise the first two letters of the only one.
 * Digits count as letters. A name with neither gives `?`.
 */
export function projectInitials(name: string): string {
  const [first, second] = name.normalize('NFC').match(/[\p{L}\p{N}][\p{L}\p{N}\p{M}]*/gu) ?? [];
  if (first === undefined) return '?';
  const letters = second === undefined ? Array.from(first).slice(0, 2) : [Array.from(first)[0]!, Array.from(second)[0]!];
  return Array.from(letters.join('').toUpperCase()).slice(0, 2).join('');
}
