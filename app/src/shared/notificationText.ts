/**
 * The text a notification shows (ADR-0078, S5/S6/S7): the catalog text of its code when the
 * catalog has an entry for it, otherwise the `message` exactly as received. An entry builds the
 * whole text from the record's structured fields, so the message is never parsed.
 * Shared by the system banner, the tray list and the bell.
 *
 * While the launch lock is on (`APP_LANGUAGE_ENABLED` false) every message is shown as received:
 * the hooks already write it in the user's conversation language, and until the lock flips nothing
 * changes for the user (app-language-setting S12).
 */

import { APP_LANGUAGE_ENABLED, MISSING_TEXT, type MessageKey, type Translate } from './i18n/index.js';

interface TextSource {
  readonly code?: string;
  readonly message: string;
  readonly level?: string;
  readonly projectName?: string;
}

export function notificationText(item: TextSource, t: Translate): string {
  if (!APP_LANGUAGE_ENABLED) return item.message;
  if (typeof item.code !== 'string' || item.code === '') return item.message;
  const text = t(`notification.${item.code}` as MessageKey, {
    projectName: item.projectName ?? '',
    level: item.level ?? '',
  });
  return text === MISSING_TEXT || text === '' ? item.message : text;
}
