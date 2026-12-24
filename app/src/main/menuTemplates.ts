/**
 * The application menu and the tray menu as plain templates built from the translator. Free of
 * Electron imports apart from types, so the texts and the click wiring can be tested; `index.ts`
 * turns them into menus and rebuilds them when the app language changes.
 *
 * Items the operating system supplies (the roles) carry no label here: the OS names them.
 */

import type { MenuItemConstructorOptions } from 'electron';

import type { NotificationFeed, ProjectId } from '../shared/api.js';
import type { Translate } from '../shared/i18n/index.js';
import { notificationText } from '../shared/notificationText.js';

export interface ApplicationMenuOptions {
  readonly platform: NodeJS.Platform;
  readonly appName: string;
  readonly onAbout: () => void;
}

/**
 * macOS keeps Electron's default app menu, with About added under the app's name. Elsewhere the
 * default roles are kept and a Help menu holding About is appended, since the default has none.
 *
 * Ctrl+W closes a workspace tab, so the Window menu spells out its items off macOS: the default
 * Close item would take the key and close the window. It shows the system's Alt+F4 and registers
 * nothing. On macOS no item here binds ⌘W (Close is in the File menu, which this one omits).
 */
export function applicationMenuTemplate(t: Translate, options: ApplicationMenuOptions): MenuItemConstructorOptions[] {
  const about: MenuItemConstructorOptions = { label: t('menu.about', { app: options.appName }), click: options.onAbout };
  if (options.platform === 'darwin') {
    return [
      {
        label: options.appName,
        submenu: [
          about,
          { type: 'separator' },
          { role: 'services' },
          { type: 'separator' },
          { role: 'hide' },
          { role: 'hideOthers' },
          { role: 'unhide' },
          { type: 'separator' },
          { role: 'quit' },
        ],
      },
      { role: 'editMenu' },
      { role: 'viewMenu' },
      { role: 'windowMenu' },
    ];
  }
  return [
    { role: 'fileMenu' },
    { role: 'editMenu' },
    { role: 'viewMenu' },
    {
      role: 'windowMenu',
      submenu: [{ role: 'minimize' }, { role: 'zoom' }, { role: 'close', accelerator: 'Alt+F4', registerAccelerator: false }],
    },
    { label: t('menu.help'), submenu: [about] },
  ];
}

export interface TrayMenuHandlers {
  readonly appName: string;
  readonly onOpen: () => void;
  readonly onOpenProject: (projectId: ProjectId) => void;
  readonly onPause: (paused: boolean) => void;
  readonly onQuit: () => void;
}

const RECENT_LIMIT = 5;
const LABEL_LIMIT = 80;

/** The tray menu: open, the recent notifications (translated when their code has a catalog entry), pause, quit. */
export function trayMenuTemplate(
  t: Translate,
  feed: Pick<NotificationFeed, 'items' | 'paused'>,
  handlers: TrayMenuHandlers,
): MenuItemConstructorOptions[] {
  const recent = feed.items.slice(0, RECENT_LIMIT);
  return [
    { label: t('tray.open', { app: handlers.appName }), click: () => handlers.onOpen() },
    { type: 'separator' },
    {
      label: t('tray.recent'),
      enabled: recent.length > 0,
      submenu:
        recent.length > 0
          ? recent.map((item) => ({
              label: `${item.projectName}: ${notificationText(item, t)}`.slice(0, LABEL_LIMIT),
              click: () => handlers.onOpenProject(item.projectId),
            }))
          : [{ label: t('tray.none'), enabled: false }],
    },
    {
      label: t('tray.pause'),
      type: 'checkbox',
      checked: feed.paused,
      click: (menuItem) => handlers.onPause(menuItem.checked),
    },
    { type: 'separator' },
    { label: t('tray.quit', { app: handlers.appName }), click: () => handlers.onQuit() },
  ];
}
