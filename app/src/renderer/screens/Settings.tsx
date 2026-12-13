import { useCallback, useEffect, useRef, useState } from 'react';

import { Switch } from '@/components/ui/switch';
import type { UpdateBridge } from '../../shared/update.js';
import { useT } from '../i18n/LanguageProvider.js';
import { AppLanguageGroup } from '../preferences/AppLanguageGroup.js';
import { AutopilotReadiness } from '../settings/AutopilotReadiness.js';

/** The app-level Settings screen: reachable with no project, and what is set here is machine-wide. */
export function Settings() {
  const t = useT();
  return (
    <section aria-labelledby="app-settings-heading" className="space-y-4">
      <h2 id="app-settings-heading" className="text-base font-semibold">
        {t('shell.tab.settings')}
      </h2>
      <AppLanguageGroup />
      <AutomaticUpdatesGroup bridge={(window.devteam as typeof window.devteam & { readonly integratedUpdate: UpdateBridge }).integratedUpdate} />
      <AutopilotReadiness />
    </section>
  );
}

function AutomaticUpdatesGroup({ bridge }: { readonly bridge: UpdateBridge }) {
  const t = useT();
  const [enabled, setEnabled] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<'read' | 'write' | null>(null);
  const [loaded, setLoaded] = useState(false);

  const mounted = useRef(false);
  const revision = useRef(0);
  const readRequest = useRef(0);
  const read = useCallback(async () => {
    const request = ++readRequest.current;
    const started = revision.current;
    try {
      const next = await bridge.updateSnapshot();
      if (!mounted.current || request !== readRequest.current || started !== revision.current) return;
      setEnabled(next.automaticUpdates);
      setLoaded(true);
      setError(null);
    } catch {
      if (!mounted.current || request !== readRequest.current || started !== revision.current) return;
      setLoaded(false);
      setError('read');
    }
  }, [bridge]);

  useEffect(() => {
    mounted.current = true;
    const unsubscribe = bridge.onIntegratedUpdateChanged((next) => {
      if (!mounted.current) return;
      revision.current += 1;
      setEnabled(next.automaticUpdates);
      setLoaded(true);
      setError(null);
    });
    void read();
    return () => { mounted.current = false; readRequest.current += 1; unsubscribe(); };
  }, [bridge, read]);

  const change = async (next: boolean) => {
    const previous = enabled;
    const started = revision.current;
    setSaving(true);
    setError(null);
    setEnabled(next);
    try {
      const saved = await bridge.setAutomaticUpdates(next);
      if (mounted.current && started === revision.current) setEnabled(saved.automaticUpdates);
    } catch {
      if (mounted.current && started === revision.current) { setEnabled(previous); setError('write'); }
    }
    finally { setSaving(false); }
  };

  return (
    <section className="rounded-lg border bg-card p-4" aria-labelledby="automatic-updates-title">
      <div className="flex items-start justify-between gap-4">
        <div className="space-y-1">
          <h3 id="automatic-updates-title" className="font-medium">{t('update.settingsTitle')}</h3>
          <p id="automatic-updates-description" className="text-sm text-muted-foreground">{t('update.settingsDetail')}</p>
        </div>
        <Switch checked={enabled} disabled={saving || !loaded} onCheckedChange={(next) => void change(next)} aria-label={t('update.settingsToggle')} aria-describedby="automatic-updates-description" />
      </div>
      {error ? <div className="mt-3 flex items-center gap-3"><p role="alert" className="text-sm text-destructive">{t(error === 'read' ? 'update.settingsReadError' : 'update.settingsError')}</p>{!loaded ? <button type="button" className="text-sm underline" onClick={() => void read()}>{t('update.retry')}</button> : null}</div> : null}
    </section>
  );
}
