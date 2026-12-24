import { useCallback, useEffect, useRef, useState } from 'react';
import { Check, Coffee, Copy, Info } from 'lucide-react';

import { Button } from '@/components/ui/button';
import { Switch } from '@/components/ui/switch';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import type { KeepAwakeState } from '../../shared/api.js';
import { useT } from '../i18n/LanguageProvider.js';

const PROVIDERS = [
  { id: 'codex', command: '$devteam-autopilot start' },
  { id: 'claude', command: '/devteam:autopilot start' },
  { id: 'opencode', command: '/devteam:autopilot start' },
] as const;

type Provider = (typeof PROVIDERS)[number];

/** Global setup help for long Auto Pilot runs. It never starts a provider or shell command. */
export function AutopilotReadiness() {
  const t = useT();
  const [state, setState] = useState<KeepAwakeState | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [unknown, setUnknown] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const mounted = useRef(false);
  const request = useRef(0);

  const read = useCallback(async () => {
    const current = ++request.current;
    setLoading(true);
    try {
      const next = await window.devteam.keepAwakeState();
      if (mounted.current && current === request.current) {
        setState(next);
        setUnknown(false);
        setError(null);
      }
    } catch {
      if (mounted.current && current === request.current) {
        setUnknown(true);
        setError(t('autopilot.keepAwake.readError'));
      }
    } finally {
      if (mounted.current && current === request.current) setLoading(false);
    }
  }, [t]);

  useEffect(() => {
    mounted.current = true;
    void read();
    return () => {
      mounted.current = false;
      request.current += 1;
    };
  }, [read]);

  async function change(enabled: boolean) {
    setSaving(true);
    setError(null);
    try {
      const answer = await window.devteam.setKeepAwake(enabled);
      if (!mounted.current) return;
      if (answer.state !== null) {
        setState(answer.state);
        setUnknown(false);
      } else {
        setUnknown(true);
      }
      if (!answer.ok) setError(answer.message === 'keep_awake_unsupported' ? t('autopilot.keepAwake.unsupported') : t('autopilot.keepAwake.writeError'));
    } catch {
      if (mounted.current) {
        setUnknown(true);
        setError(t('autopilot.keepAwake.writeError'));
      }
    } finally {
      if (mounted.current) setSaving(false);
    }
  }

  const powerKey = state?.platform === 'darwin' ? 'autopilot.power.macos' : state?.platform === 'win32' ? 'autopilot.power.windows' : null;

  return (
    <section className="space-y-3 rounded-lg border bg-card p-4" aria-labelledby="autopilot-readiness-title">
      <div className="space-y-1">
        <h3 id="autopilot-readiness-title" className="font-medium">{t('autopilot.settings.title')}</h3>
        <p className="text-sm text-muted-foreground">{t('autopilot.settings.detail')}</p>
      </div>

      <div className="border-y py-3">
        <div className="flex items-start justify-between gap-4">
          <div className="space-y-1">
            <h4 className="flex items-center gap-2 text-sm font-medium"><Coffee className="size-4" aria-hidden="true" />{t('autopilot.keepAwake.title')}</h4>
            <p id="autopilot-keep-awake-description" className="text-sm text-muted-foreground">{t('autopilot.keepAwake.detail')}</p>
          </div>
          <Switch
            checked={state?.active === true}
            disabled={loading || saving || unknown || state?.supported !== true}
            onCheckedChange={(enabled) => void change(enabled)}
            aria-label={t('autopilot.keepAwake.toggle')}
            aria-describedby="autopilot-keep-awake-description"
          />
        </div>
        {state !== null && !state.supported ? <p className="mt-3 text-sm text-muted-foreground">{t('autopilot.keepAwake.unsupported')}</p> : null}
        {error !== null ? (
          <div className="mt-3 flex flex-wrap items-center gap-3">
            <p role="alert" className="text-sm text-destructive">{error}</p>
            <Button type="button" variant="outline" size="sm" onClick={() => void read()}>{t('update.retry')}</Button>
          </div>
        ) : null}
      </div>

      <div className="flex gap-2 text-sm text-muted-foreground">
        <Info className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
        <div className="space-y-1">{powerKey !== null ? <p>{t(powerKey)}</p> : null}<p>{t('autopilot.power.common')}</p></div>
      </div>

      <div className="space-y-2">
        <div className="space-y-1">
          <h4 className="text-sm font-medium">{t('autopilot.providers.title')}</h4>
        </div>
        <Tabs defaultValue="codex">
          <TabsList variant="line" aria-label={t('autopilot.providers.title')}>
            {PROVIDERS.map((provider) => <TabsTrigger key={provider.id} value={provider.id}>{t(`autopilot.provider.${provider.id}.title`)}</TabsTrigger>)}
          </TabsList>
          {PROVIDERS.map((provider) => <TabsContent key={provider.id} value={provider.id} className="mt-3"><ProviderGuide provider={provider} /></TabsContent>)}
        </Tabs>
      </div>
    </section>
  );
}

function ProviderGuide({ provider }: { readonly provider: Provider }) {
  const t = useT();
  const [copy, setCopy] = useState<'idle' | 'copied' | 'failed'>('idle');
  const title = t(`autopilot.provider.${provider.id}.title`);
  const status = copy === 'copied' ? t('autopilot.command.copied') : copy === 'failed' ? t('autopilot.command.copyFailed') : '';

  async function copyCommand() {
    try {
      await navigator.clipboard.writeText(provider.command);
      setCopy('copied');
    } catch {
      setCopy('failed');
    }
  }

  return (
    <article className="space-y-3" aria-labelledby={`autopilot-provider-${provider.id}`}>
      <h5 id={`autopilot-provider-${provider.id}`} className="sr-only">{title}</h5>
      <ol className="list-decimal space-y-1 pl-5 text-sm text-muted-foreground">
        <li>{t(`autopilot.provider.${provider.id}.step1`)}</li>
        <li>{t(`autopilot.provider.${provider.id}.step2`)}</li>
      </ol>
      <div className="flex flex-wrap items-end gap-3 border-t pt-2">
        <div className="min-w-0 flex-1 space-y-1">
          <p className="text-xs font-medium text-muted-foreground">{t('autopilot.command.label')}</p>
          <code
            tabIndex={0}
            aria-label={`${title}: ${t('autopilot.command.label')}`}
            className="block overflow-x-auto rounded-md bg-muted px-2 py-2 font-mono text-xs whitespace-pre-wrap"
          >
            {provider.command}
          </code>
        </div>
        <div className="flex items-center gap-2">
          <Button type="button" variant="outline" size="sm" onClick={() => void copyCommand()}>
            {copy === 'copied' ? <Check aria-hidden="true" /> : <Copy aria-hidden="true" />}
            {t('autopilot.command.copy')}
          </Button>
          <span role="status" className={copy === 'failed' ? 'text-xs text-destructive' : 'text-xs text-muted-foreground'}>
            {status}
          </span>
        </div>
      </div>
    </article>
  );
}
