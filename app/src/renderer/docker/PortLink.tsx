import { ExternalLink, TriangleAlert } from 'lucide-react';

import { Badge } from '@/components/ui/badge';
import { Hint } from '@/components/ui/tooltip';
import type { DockerPort } from '../../shared/api.js';
import { useT } from '../i18n/LanguageProvider.js';

const LINK =
  'inline-flex items-center gap-1 rounded-sm text-sm text-primary underline-offset-4 hover:underline focus-visible:ring-[3px] focus-visible:ring-ring/50 disabled:pointer-events-none disabled:opacity-50';

/**
 * One published port (S54). A TCP port with a loopback `url` is a button, not an anchor: the
 * window hardening denies in-page navigation, so the click asks the main process, which checks
 * the port against its own last status. The text is built from `host_port`, never from `url`.
 */
export function PortLink({
  port,
  service,
  disabled,
  onOpen,
}: {
  port: DockerPort;
  service: string;
  disabled: boolean;
  onOpen: (service: string, hostPort: number) => void;
}) {
  const t = useT();
  // S2, S54: every port bound on all interfaces is flagged, linked or not.
  const flagged = port.all_interfaces ? (
    <Hint content={t('git.docker.port.allInterfacesTip')}>
      <Badge variant="outline" className="border-warning text-foreground">
        <TriangleAlert aria-hidden="true" />
        {t('git.docker.port.allInterfaces')}
      </Badge>
    </Hint>
  ) : null;
  if (port.url === null || port.protocol.toLowerCase() !== 'tcp') {
    return (
      <span className="inline-flex flex-wrap items-center gap-x-2 gap-y-1">
        <span className="text-sm text-muted-foreground" title={t('git.docker.port.notWeb')}>
          {port.host_port}/{port.protocol}
        </span>
        {flagged}
      </span>
    );
  }
  const label = `localhost:${port.host_port}`;
  return (
    <span className="inline-flex flex-wrap items-center gap-x-2 gap-y-1" title={port.host_ips.length > 1 ? t('git.docker.port.boundOn', { ips: port.host_ips.join(', ') }) : undefined}>
      <Hint content={t('git.docker.port.opens', { url: port.url })}>
        <button
          type="button"
          className={LINK}
          disabled={disabled}
          aria-label={t('git.docker.port.open', { label, service, port: port.container_port })}
          onClick={() => onOpen(service, port.host_port)}
        >
          {label}
          <span className="text-muted-foreground">
            → {port.container_port}/{port.protocol}
          </span>
          <ExternalLink className="size-3" aria-hidden="true" />
        </button>
      </Hint>
      {flagged}
    </span>
  );
}
