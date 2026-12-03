import { useEffect, useState } from 'react';

import { Label } from '@/components/ui/label';
import { Switch } from '@/components/ui/switch';
import type { BackgroundSettings, NotificationFeed } from '../../shared/api.js';
import { SettingRow } from './SettingRow.js';
import type { Translate } from './strings.js';

const errorText = (error: unknown): string => (error instanceof Error ? error.message : String(error));

/**
 * The two settings that used to sit in the bell's popover: suspend the native notifications,
 * and start the app at login in the background. Both are the main process's own state; this
 * only mirrors it. The switch shows the person's choice, and the line under "start at login"
 * is the system's answer, which on an unsigned build can differ — said, not hidden.
 */
export function NotificationPrefs({ t }: { t: Translate }) {
  const [feed, setFeed] = useState<NotificationFeed | null>(null);
  const [background, setBackground] = useState<BackgroundSettings | null>(null);
  const [readError, setReadError] = useState<string | null>(null);
  const [changeError, setChangeError] = useState<string | null>(null);
  const [pauseError, setPauseError] = useState<string | null>(null);

  useEffect(() => {
    let live = true;
    window.devteam
      .notificationFeed()
      .then((initial) => {
        if (live) setFeed(initial);
      })
      .catch(() => undefined);
    const unsubscribe = window.devteam.onNotificationFeed((next) => setFeed(next));
    window.devteam
      .backgroundSettings()
      .then((next) => {
        if (live) setBackground(next);
      })
      .catch((error: unknown) => {
        if (live) setReadError(errorText(error));
      });
    return () => {
      live = false;
      unsubscribe();
    };
  }, []);

  return (
    <>
      <SettingRow
        id="pref-notifications"
        label={t('prefs.notifications')}
        value={<Label htmlFor="notifications-paused">{t('prefs.suspend')}</Label>}
        actions={
          <Switch
            id="notifications-paused"
            checked={feed?.paused ?? false}
            disabled={feed === null}
            // A failure keeps the previous state: the switch is controlled by the feed.
            onCheckedChange={(checked) => {
              setPauseError(null);
              window.devteam
                .setNotificationsPaused(checked)
                .then(setFeed)
                .catch((error: unknown) => setPauseError(errorText(error)));
            }}
          />
        }
        note={pauseError !== null ? <p className="text-xs text-destructive">{pauseError}</p> : null}
      />
      <SettingRow
        id="pref-startup"
        label={t('prefs.startup')}
        value={<Label htmlFor="open-at-login">{t('prefs.login')}</Label>}
        note={
          changeError !== null ? (
            <p className="text-xs text-destructive">{changeError}</p>
          ) : background?.detail != null ? (
            <p className="text-xs text-muted-foreground">{background.detail}</p>
          ) : readError !== null && background === null ? (
            <p className="text-xs text-destructive">{t('prefs.loginReadFailed', { reason: readError })}</p>
          ) : null
        }
        actions={
          background === null ? null : (
            <Switch
              id="open-at-login"
              checked={background.openAtLogin}
              disabled={background.loginItemStatus === 'unsupported'}
              onCheckedChange={(checked) => {
                setChangeError(null);
                window.devteam
                  .setOpenAtLogin(checked)
                  .then(setBackground)
                  .catch((error: unknown) => setChangeError(errorText(error)));
              }}
            />
          )
        }
      />
    </>
  );
}
