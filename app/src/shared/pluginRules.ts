/**
 * What a plugin config value may be, per field type — shared by the renderer (to say why a
 * draft cannot be saved) and the main process (to refuse the same draft again, because the
 * renderer is not trusted to have checked).
 *
 * Nothing here names a plugin. The rules read a `PluginConfigField` the CLI described, so a
 * plugin added to the core needs no change in this file (ADR-0019 § 5).
 */

import type { PluginConfigField, PluginConfigValue } from './api.js';
import { createTranslator, type Translate } from './i18n/index.js';

/** ADR-0019 § 1: `^[a-z][a-z0-9-]{1,31}$`. */
export const PLUGIN_NAME = /^[a-z][a-z0-9-]{1,31}$/;
/** An action id; looser than a plugin name because the manifest schema does not pin it further. */
export const PLUGIN_ACTION_ID = /^[a-z][a-z0-9_-]{0,63}$/;
/** A config key. `targetPaths` is camelCase, so this is not the preference-key rule. */
export const PLUGIN_CONFIG_KEY = /^[A-Za-z][A-Za-z0-9_]{0,63}$/;

export const MAX_LIST_ITEMS = 200;
export const MAX_TEXT_LENGTH = 500;

/** The field types this app can render and write. */
export const EDITABLE_TYPES: readonly string[] = ['boolean', 'string', 'integer', 'string_list', 'enum'];

export function isEditable(field: PluginConfigField): boolean {
  return EDITABLE_TYPES.includes(field.type);
}

function hasControlCharacter(text: string): boolean {
  return [...text].some((char) => char.charCodeAt(0) < 0x20);
}

/** Why one list entry cannot be used, or `null`. Shared with the list editor's Add button. */
export function listItemProblem(item: string, t: Translate = createTranslator('en')): string | null {
  if (item.trim() === '') return t('integrations.rules.enterValue');
  if (item.trim() !== item) return t('integrations.rules.trimSpaces');
  if (hasControlCharacter(item)) return t('integrations.rules.noControl');
  if (item.length > MAX_TEXT_LENGTH) return t('integrations.rules.entryTooLong', { max: MAX_TEXT_LENGTH });
  return null;
}

/**
 * Why `value` cannot be stored in `field`, or `null` when it can.
 *
 * `string` is refused when empty or when it begins with `-`: the empty string is what
 * "no value" means (use `unset`), and a leading dash would be read by `argparse` as a flag.
 * A negative integer starts with a dash for the same reason, so it is refused with its own
 * message — the CLI's argv cannot carry it.
 */
export function pluginValueProblem(field: PluginConfigField, value: unknown, t: Translate = createTranslator('en')): string | null {
  switch (field.type) {
    case 'boolean':
      return typeof value === 'boolean' ? null : t('integrations.rules.mustBeOnOff');
    case 'integer': {
      if (typeof value !== 'number' || !Number.isSafeInteger(value)) return t('integrations.rules.wholeNumber');
      if (value < 0) return t('integrations.rules.noNegative');
      if (field.min !== null && value < field.min) return t('integrations.rules.atLeast', { min: field.min });
      if (field.max !== null && value > field.max) return t('integrations.rules.atMost', { max: field.max });
      return null;
    }
    case 'string': {
      if (typeof value !== 'string') return t('integrations.rules.mustBeText');
      if (value.trim() === '') return t('integrations.rules.notEmpty');
      if (value.trim() !== value) return t('integrations.rules.trimSpaces');
      if (value.startsWith('-')) return t('integrations.rules.noDash');
      if (hasControlCharacter(value)) return t('integrations.rules.noControl');
      if (value.length > MAX_TEXT_LENGTH) return t('integrations.rules.textTooLong', { max: MAX_TEXT_LENGTH });
      return null;
    }
    case 'enum': {
      if (typeof value !== 'string') return t('integrations.rules.pickListed');
      return field.options.some((option) => option.value === value) ? null : t('integrations.rules.pickListed');
    }
    case 'string_list': {
      if (!Array.isArray(value)) return t('integrations.rules.mustBeList');
      if (value.length > MAX_LIST_ITEMS) return t('integrations.rules.listTooLong', { max: MAX_LIST_ITEMS });
      const seen = new Set<string>();
      for (const item of value as unknown[]) {
        if (typeof item !== 'string') return t('integrations.rules.entryMustBeText');
        const problem = listItemProblem(item, t);
        if (problem !== null) return problem;
        if (seen.has(item)) return t('integrations.rules.listedTwice', { item });
        seen.add(item);
      }
      return null;
    }
    default:
      return t('integrations.rules.unsupportedType', { type: field.type });
  }
}

/**
 * The string `plugin config set` parses back into `value` (ADR-0019 § 3): a JSON array for
 * `string_list`, `true`/`false` for a boolean, base 10 for an integer, the text itself
 * otherwise. Call `pluginValueProblem` first; this does not re-validate.
 */
export function serializePluginValue(field: PluginConfigField, value: PluginConfigValue): string {
  if (field.type === 'string_list') return JSON.stringify(value);
  if (typeof value === 'boolean') return value ? 'true' : 'false';
  return String(value);
}

/** Structural equality for the value shapes a config can hold. */
export function samePluginValue(a: unknown, b: unknown): boolean {
  if (Array.isArray(a) && Array.isArray(b)) {
    return a.length === b.length && a.every((item, index) => item === b[index]);
  }
  return a === b;
}

/** True for `''`, `[]` and `null`/`undefined` — what "required but not filled in" means. */
export function isBlank(value: unknown): boolean {
  if (value === null || value === undefined) return true;
  if (typeof value === 'string') return value.trim() === '';
  if (Array.isArray(value)) return value.length === 0;
  return false;
}
