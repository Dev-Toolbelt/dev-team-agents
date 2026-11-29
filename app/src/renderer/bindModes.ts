import type { BindMode } from '../shared/api.js';

// `link` first: it is what the app recommends, and putting the recommendation first
// reads as a recommendation rather than as something buried in a list sorted some other
// way. The other three keep no particular order among themselves.
export const MODES: readonly BindMode[] = ['link', 'auto', 'copy', 'vendored'];

export const MODE_LABELS: Record<BindMode, string> = {
  link: 'Link',
  auto: 'Auto',
  copy: 'Copy',
  vendored: 'Vendored',
};

// `link` is what the app recommends — it is the only mode where a store update reaches a
// bound project with no further step. `auto` stays the CLI's own default (it probes for
// symlink or junction support and resolves to `link` or `copy` accordingly); this constant only decides
// what the dialog pre-selects and labels, never the CLI contract.
export const RECOMMENDED_MODE: BindMode = 'link';
/** What follows the recommended mode's label, wherever the modes are listed. */
export const RECOMMENDED_SUFFIX = ' (recommended)';

// One line per mode, phrased as the consequence a user cares about — not the mechanism.
// One line each (reuse guideline `app_support_copy`): the consequence that decides the
// choice, not how the mode works — `CLAUDE-md/cli.md` § bind modes has that.
export const MODE_DESCRIPTIONS: Record<BindMode, string> = {
  auto: 'Link if links work here, else Copy.',
  link: 'Updates reach the project automatically.',
  copy: 'No links; run sync after each update.',
  vendored: 'Copies the framework into your repo.',
};

/** The label for a mode string from the registry; an unknown mode is shown as written. */
export function bindModeLabel(mode: string): string {
  return (MODE_LABELS as Record<string, string | undefined>)[mode] ?? mode;
}

/** The one-line description for a mode string; empty for a mode this app does not know. */
export function bindModeDescription(mode: string): string {
  return (MODE_DESCRIPTIONS as Record<string, string | undefined>)[mode] ?? '';
}
