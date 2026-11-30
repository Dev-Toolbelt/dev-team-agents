/**
 * What a notification is titled and what a click on it does, decided from its `code`
 * (ADR-0078). Shared by the native banner (main process) and the bell (renderer), so the
 * two never disagree about where a click goes.
 *
 * The record itself carries no title or action: hooks raise it under every provider, and a
 * client switching on the stable `code` is what the queue's contract already promises.
 */

import type { AppIntent, AppNotification, ProjectId } from './api.js';

/** The app's own name, the title of a notice that is about the install rather than a project. */
export const APP_TITLE = 'Dev Team Agents';

/** Codes about this machine's install, not about the project whose hook raised them. */
export const MACHINE_CODES: ReadonlySet<string> = new Set(['update.available', 'update.applied']);

/** `<Project> | Dev Team Agents` for a project's notice, `Dev Team Agents` for the install's. */
export function notificationTitle(item: Pick<AppNotification, 'code' | 'projectName'>): string {
  return MACHINE_CODES.has(item.code) ? APP_TITLE : `${item.projectName} | ${APP_TITLE}`;
}

export type NotificationClick =
  | { readonly kind: 'intent'; readonly intent: AppIntent }
  | { readonly kind: 'project'; readonly projectId: ProjectId }
  | { readonly kind: 'app' };

/**
 * Where a click on this notification goes. Nothing here runs a command: `update` shows the
 * banner whose button does, and `health-check` opens the project, whose screen starts the
 * check the user asked for by clicking "Click here to run it".
 */
export function notificationClick(item: Pick<AppNotification, 'code' | 'projectId'>): NotificationClick {
  if (item.code === 'update.available') return { kind: 'intent', intent: { kind: 'update' } };
  if (item.code === 'health_check.never') {
    return { kind: 'intent', intent: { kind: 'health-check', projectId: item.projectId } };
  }
  if (MACHINE_CODES.has(item.code)) return { kind: 'app' };
  return { kind: 'project', projectId: item.projectId };
}
