import { useState } from 'react';

import { Button } from '@/components/ui/button';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import { useOperation, type Load } from '../useOperation.js';
import { Listing } from './CatalogListing.js';
import { Slot } from '../git/Slot.js';
import { useT } from '../i18n/LanguageProvider.js';
import type { CatalogKind, CatalogSummary } from '../../shared/api.js';
import type { Translate } from '../../shared/i18n/index.js';

const KINDS: readonly CatalogKind[] = ['agents', 'skills', 'commands'];

/**
 * `devteam catalog` and its three listings, plus `catalog show` for one entry.
 *
 * The kind is chosen from a fixed set of three; the renderer never composes a command.
 * Filtering, sorting and grouping are client-side (see `CatalogListing.tsx`) — re-invoking
 * the CLI per keystroke would be a process spawn per character.
 */
export function Catalog() {
  const t = useT();
  const [kind, setKind] = useState<CatalogKind>('agents');

  const summary = useOperation(() => window.devteam.catalogSummary());

  return (
    <section aria-labelledby="catalog-heading" className="space-y-4">
      <header className="flex items-baseline justify-between gap-4">
        <div>
          <h2 id="catalog-heading" className="text-base font-semibold">
            {t('catalog.title')}
          </h2>
          <CatalogSummaryLine state={summary.state} />
        </div>
        <Button variant="outline" size="sm" onClick={summary.reload}>
          {t('catalog.refresh')}
        </Button>
      </header>

      <Tabs
        value={kind}
        onValueChange={(next) => {
          // Narrowed rather than cast: Radix hands back a string, and the bridge accepts
          // only these three. A value from outside the set is ignored.
          if (KINDS.includes(next as CatalogKind)) {
            setKind(next as CatalogKind);
          }
        }}
      >
        <TabsList>
          {KINDS.map((each) => (
            <TabsTrigger key={each} value={each}>
              {t(`catalog.kind.${each}`)}
            </TabsTrigger>
          ))}
        </TabsList>
        {KINDS.map((each) => (
          <TabsContent key={each} value={each} className="pt-4">
            {each === kind ? <Listing kind={each} /> : null}
          </TabsContent>
        ))}
      </Tabs>
    </section>
  );
}

/** Leaves a placeholder in a translated text so `Slot` can put an element there. */
const slotOf = (name: string): string => `{${name}}`;

const SUMMARY_KINDS: readonly CatalogKind[] = KINDS;

/** A count and its noun, in the singular for exactly one. */
function countText(t: Translate, kind: CatalogKind, count: number): string {
  return t(count === 1 ? `catalog.count.${kind}One` : `catalog.count.${kind}Many`, { count });
}

/**
 * What `devteam catalog` actually returned.
 *
 * It used to return `null` on success: the command was spawned, `operations.ts` validated
 * `version`, `project_id`, `counts` and `malformed`, and none of it reached a screen. The
 * **malformed** counts are the one thing `CLAUDE-md/cli.md` says this surface exists to
 * expose, so a user with a broken skill saw a normal-looking catalog. `project_id` is also
 * the app's answer to "which project did you resolve?", which is why it is named here
 * rather than left implicit.
 */
function CatalogSummaryLine({ state }: { state: Load<CatalogSummary> }) {
  const t = useT();
  if (state.phase === 'loading') return <p className="text-sm text-muted-foreground">{t('catalog.summary.loading')}</p>;
  if (!state.result.ok) {
    return <p className="text-sm text-destructive">{state.result.message}</p>;
  }
  const { version, project_id, counts, malformed } = state.result.data;
  const broken = SUMMARY_KINDS.filter((kind) => malformed[kind] > 0);

  return (
    <div className="space-y-1">
      <p className="text-sm text-muted-foreground">
        <Slot
          text={t('catalog.summary.version', {
            counts: SUMMARY_KINDS.map((kind) => countText(t, kind, counts[kind])).join(' · '),
            version: slotOf('version'),
          })}
          slots={{ version: <span className="font-mono">{version ?? t('catalog.summary.unknown')}</span> }}
        />
      </p>
      {/* A project is named, never shown by its UUID — the id means nothing on screen. */}
      {project_id !== null ? <p className="text-xs text-muted-foreground">{t('catalog.summary.bound')}</p> : null}
      {broken.length > 0 ? (
        <p className="text-sm text-destructive">
          <Slot
            text={t('catalog.summary.malformed', {
              broken: broken.map((kind) => countText(t, kind, malformed[kind])).join(' · '),
              label: slotOf('label'),
            })}
            slots={{ label: <span className="font-semibold">{t('catalog.badge.malformed')}</span> }}
          />
        </p>
      ) : null}
    </div>
  );
}
