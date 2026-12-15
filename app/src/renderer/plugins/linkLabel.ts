import { MISSING_TEXT, type MessageKey, type Translate } from '../../shared/i18n/index.js';

/** `RTK installation` becomes `rtk-installation`: the key a manifest link label is translated under. */
export function linkLabelKey(label: string): string {
  return `integrations.plugin.link.${label.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '')}`;
}

/** A manifest link label in the app language when the catalog has it, the manifest's own label otherwise. */
export function translatedLinkLabel(t: Translate, label: string): string {
  const text = t(linkLabelKey(label) as MessageKey);
  return text === MISSING_TEXT ? label : text;
}
