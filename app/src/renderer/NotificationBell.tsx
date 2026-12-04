import { useEffect, useState } from 'react';
import { Bell, BellOff, CircleAlert, CircleArrowUp, CircleCheck, Info, TriangleAlert } from 'lucide-react';

import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover';
import type {
  AppIntent,
  AppNotification,
  NotificationFeed,
  NotificationLevel,
  ProjectId,
} from '../shared/api.js';
import { APP_TITLE, MACHINE_CODES, notificationClick } from '../shared/notificationActions.js';
import { notificationText } from '../shared/notificationText.js';
import { formatDate, regionalLocale } from './i18n/format.js';
import type { Translate } from '../shared/i18n/index.js';
import { useT } from './i18n/LanguageProvider.js';

const EMPTY: NotificationFeed = { status: 'starting', detail: null, items: [], unread: 0, paused: false };

const LEVEL_ICON: Readonly<Record<NotificationLevel, typeof Info>> = {
  info: Info,
  warning: TriangleAlert,
  critical: CircleAlert,
};

const LEVEL_TONE: Readonly<Record<NotificationLevel, string>> = {
  info: 'text-muted-foreground',
  warning: 'text-amber-600 dark:text-amber-500',
  critical: 'text-destructive',
};

type WordKey =
  | 'bell.level.info'
  | 'bell.level.warning'
  | 'bell.level.critical'
  | 'bell.level.updateAvailable'
  | 'bell.level.updated';

const LEVEL_WORD: Readonly<Record<NotificationLevel, WordKey>> = {
  info: 'bell.level.info',
  warning: 'bell.level.warning',
  critical: 'bell.level.critical',
};

interface Presentation {
  readonly icon: typeof Info;
  readonly tone: string;
  readonly word: WordKey;
}

const INFORMATIVE_TONE = 'text-sky-600 dark:text-sky-400';

/**
 * Codes whose look is not their level's: an update, available or applied, is `info`
 * but gets its own icon and word so it reads as news about the install.
 */
const CODE_PRESENTATION: Readonly<Record<string, Presentation>> = {
  'update.available': { icon: CircleArrowUp, tone: INFORMATIVE_TONE, word: 'bell.level.updateAvailable' },
  'update.applied': { icon: CircleCheck, tone: INFORMATIVE_TONE, word: 'bell.level.updated' },
};

function presentation(item: AppNotification): Presentation {
  return (
    CODE_PRESENTATION[item.code] ?? {
      icon: LEVEL_ICON[item.level],
      tone: LEVEL_TONE[item.level],
      word: LEVEL_WORD[item.level],
    }
  );
}

/**
 * The header's bell: what the hooks raised, newest first, and the controls for how the
 * app delivers it.
 *
 * The feed is owned by the main process, which shows each notification natively the
 * moment it lands — with this window closed, too. This component only mirrors it: it
 * subscribes, renders, and tells the main process when the list has been looked at.
 */
export function NotificationBell({
  onOpenProject,
  onIntent,
  onOpenSettings,
}: {
  onOpenProject: (projectId: ProjectId) => void;
  /** A row whose click carries an action (ADR-0078): the update banner, or a project's health check. */
  onIntent: (intent: AppIntent) => void;
  /** The notification settings live in the Account screen now; the popover only points there. */
  onOpenSettings: () => void;
}) {
  const [feed, setFeed] = useState<NotificationFeed>(EMPTY);
  const [open, setOpen] = useState(false);

  useEffect(() => {
    let live = true;
    // A refused or failed read leaves the empty feed; the subscription below still fills it.
    window.devteam
      .notificationFeed()
      .then((initial) => {
        if (live) setFeed(initial);
      })
      .catch(() => undefined);
    const unsubscribe = window.devteam.onNotificationFeed((next) => setFeed(next));
    return () => {
      live = false;
      unsubscribe();
    };
  }, []);

  useEffect(() => {
    if (!open) return;
    // Opening the list is reading it.
    // Marking read is best effort: on a failure the list stays as it was.
    window.devteam.markNotificationsRead().then(setFeed).catch(() => undefined);
  }, [open]);

  const t = useT();
  const label =
    feed.unread > 0
      ? t('bell.label.unread', { count: feed.unread })
      : feed.paused
        ? t('bell.label.paused')
        : t('bell.label');
  const BellIcon = feed.paused ? BellOff : Bell;

  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <Button variant="ghost" size="sm" aria-label={label} title={label} className="relative">
          <BellIcon className="size-4" aria-hidden="true" />
          {feed.unread > 0 ? (
            <span
              aria-hidden="true"
              className="absolute -top-0.5 -right-0.5 min-w-4 rounded-full bg-primary px-1 text-center text-[10px] leading-4 font-semibold text-primary-foreground"
            >
              {feed.unread > 99 ? '99+' : feed.unread}
            </span>
          ) : null}
        </Button>
      </PopoverTrigger>
      <PopoverContent aria-label={t('bell.label')}>
        <div className="flex items-center justify-between border-b px-4 py-3">
          <h2 className="text-sm font-semibold">{t('bell.label')}</h2>
          <StreamStatus feed={feed} />
        </div>

        {feed.items.length === 0 ? (
          <p className="px-4 py-6 text-center text-sm text-muted-foreground">
            {t('bell.empty')}
          </p>
        ) : (
          <ul className="max-h-80 divide-y overflow-auto">
            {feed.items.map((item) => (
              <NotificationRow
                key={item.id}
                item={item}
                onOpen={() => {
                  setOpen(false);
                  // The same mapping the native banner uses, so a click goes to the same place.
                  const click = notificationClick(item);
                  if (click.kind === 'intent') onIntent(click.intent);
                  else if (click.kind === 'project') onOpenProject(click.projectId);
                }}
              />
            ))}
          </ul>
        )}

        <div className="border-t px-4 py-3">
          <Button
            variant="link"
            size="sm"
            className="h-auto p-0 text-sm text-tab-active"
            onClick={() => {
              setOpen(false);
              onOpenSettings();
            }}
          >
            {t('bell.settings')}
          </Button>
        </div>
      </PopoverContent>
    </Popover>
  );
}

function NotificationRow({ item, onOpen }: { item: AppNotification; onOpen: () => void }) {
  const t = useT();
  const { icon: Icon, tone, word } = presentation(item);
  return (
    <li>
      <button
        type="button"
        onClick={onOpen}
        className="flex w-full items-start gap-3 px-4 py-3 text-left hover:bg-accent focus-visible:bg-accent focus-visible:outline-hidden"
      >
        {/* The icon is not the only signal: its word is in the accessible name. */}
        <Icon className={`mt-0.5 size-4 shrink-0 ${tone}`} aria-hidden="true" />
        <span className="min-w-0 flex-1">
          <span className="flex items-baseline justify-between gap-2">
            {/* Inside the app the suffix of the banner title would only repeat its name. */}
            <span className="truncate text-sm font-medium">{MACHINE_CODES.has(item.code) ? APP_TITLE : item.projectName}</span>
            <time className="shrink-0 text-xs text-muted-foreground" dateTime={new Date(item.ts * 1000).toISOString()}>
              {relativeTime(item.ts, t)}
            </time>
          </span>
          <span className="sr-only">{t(word)}: </span>
          <span className="block text-sm whitespace-pre-line text-muted-foreground">{notificationText(item, t)}</span>
        </span>
      </button>
    </li>
  );
}

function StreamStatus({ feed }: { feed: NotificationFeed }) {
  const t = useT();
  if (feed.status === 'live') {
    return (
      <Badge variant="outline" className="text-xs">
        {t('bell.status.live')}
      </Badge>
    );
  }
  const word =
    feed.status === 'unavailable'
      ? t('bell.status.off')
      : feed.status === 'retrying'
        ? t('bell.status.reconnecting')
        : t('bell.status.starting');
  return (
    <Badge variant={feed.status === 'unavailable' ? 'destructive' : 'secondary'} className="text-xs" title={feed.detail ?? undefined}>
      {word}
    </Badge>
  );
}

function relativeTime(epochSeconds: number, t: Translate): string {
  const seconds = Math.max(0, Math.round(Date.now() / 1000 - epochSeconds));
  if (seconds < 60) return t('bell.time.now');
  const minutes = Math.round(seconds / 60);
  if (minutes < 60) return t('bell.time.minutes', { count: minutes });
  const hours = Math.round(minutes / 60);
  if (hours < 24) return t('bell.time.hours', { count: hours });
  return formatDate(epochSeconds * 1000, regionalLocale());
}
