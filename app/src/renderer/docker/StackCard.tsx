import { CircleAlert, CircleCheck, Clock, Loader2, Pause, Play, PowerOff, ScrollText, Square } from 'lucide-react';
import type { ReactNode } from 'react';

import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import { Table, TableBody, TableCaption, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import { Hint } from '@/components/ui/tooltip';
import type { DockerService, DockerStack } from '../../shared/api.js';
import { useT } from '../i18n/LanguageProvider.js';
import { formatUptime } from './format.js';
import { PortLink } from './PortLink.js';

function StateBadge({ state }: { state: string }) {
  switch (state) {
    case 'running':
      return (
        <Badge variant="outline">
          <CircleCheck className="text-success" aria-hidden="true" />
          {state}
        </Badge>
      );
    case 'restarting':
      return (
        <Badge variant="outline" className="border-warning text-foreground">
          <Loader2 className="animate-spin" aria-hidden="true" />
          {state}
        </Badge>
      );
    case 'paused':
      return (
        <Badge variant="outline">
          <Pause aria-hidden="true" />
          {state}
        </Badge>
      );
    case 'created':
      return (
        <Badge variant="outline">
          <Clock aria-hidden="true" />
          {state}
        </Badge>
      );
    case 'dead':
      return (
        <Badge variant="destructive">
          <CircleAlert aria-hidden="true" />
          {state}
        </Badge>
      );
    default:
      return (
        <Badge variant="outline">
          <Square aria-hidden="true" />
          {state}
        </Badge>
      );
  }
}

function HealthCell({ health }: { health: DockerService['health'] }): ReactNode {
  const t = useT();
  if (health === null) return <span aria-label={t('git.docker.card.noHealth')}>—</span>;
  if (health === 'healthy') {
    return (
      <Badge variant="outline">
        <CircleCheck className="text-success" aria-hidden="true" />
        {health}
      </Badge>
    );
  }
  if (health === 'unhealthy') {
    return (
      <Badge variant="destructive">
        <CircleAlert aria-hidden="true" />
        {health}
      </Badge>
    );
  }
  return (
    <Badge variant="outline">
      <Clock aria-hidden="true" />
      {health}
    </Badge>
  );
}

/** One attributed stack (S53): its badges, its Up and Down buttons (S76) and a table of its services. */
export function StackCard({
  stack,
  disabled,
  upReason,
  downReason,
  pendingAction,
  logsEnabled,
  onUp,
  onDown,
  onLogs,
  onOpenPort,
  onMapCompose,
}: {
  stack: DockerStack;
  /** Actions are off: one is pending. */
  disabled: boolean;
  /** Why Up / Down may not be used for this stack (S78), or `null`. Shown as text and in the `aria-label`. */
  upReason: string | null;
  downReason: string | null;
  /** Which of this card's buttons is running, if any. */
  pendingAction: 'up' | 'down' | null;
  onUp: () => void;
  onDown: () => void;
  /** Logs resolve only against this checkout's own stack. */
  logsEnabled: boolean;
  onLogs: (service: string) => void;
  onOpenPort: (service: string, hostPort: number) => void;
  /** Present when the compose files can be mapped (none is mapped and the CLI supports it): offered beside the disabled reason. */
  onMapCompose?: () => void;
}) {
  const t = useT();
  return (
    <Card className="space-y-3 p-4">
      <div className="space-y-1">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
          <span className="font-mono text-sm font-medium">{stack.project}</span>
          <Badge variant="outline" title={stack.worktree ?? undefined}>
            {stack.worktree === null ? t('git.docker.card.thisCheckout') : t('git.docker.card.worktree')}
          </Badge>
          {stack.isolated ? <Badge variant="outline">{t('git.docker.card.isolated')}</Badge> : null}
          {stack.orphan ? (
            <Badge variant="outline" className="border-warning text-foreground">
              {t('git.docker.card.orphan')}
            </Badge>
          ) : null}
          {stack.shared_name ? (
            <Hint content={t('git.docker.card.sharedTip')}>
              <Badge variant="outline" className="border-warning text-foreground">
                {t('git.docker.card.sharedName')}
              </Badge>
            </Hint>
          ) : null}
        </div>
        {stack.worktree !== null ? (
          <p className="truncate text-xs text-muted-foreground" title={stack.worktree}>
            {stack.working_dir || stack.worktree}
          </p>
        ) : null}
      </div>
      <div className="space-y-1">
        <div className="flex flex-wrap items-center gap-2">
          <Hint content={upReason ?? t('git.docker.card.upTip', { project: stack.project })}>
            <span className="inline-flex">
              <Button
                variant="outline"
                size="sm"
                data-docker-action={`up:${stack.project}`}
                disabled={disabled || upReason !== null}
                aria-label={upReason !== null ? t('git.docker.card.upDisabled', { project: stack.project, reason: upReason }) : t('git.docker.card.upLabel', { project: stack.project })}
                onClick={onUp}
              >
                {pendingAction === 'up' ? <Loader2 className="animate-spin" aria-hidden="true" /> : <Play aria-hidden="true" />}
                {pendingAction === 'up' ? t('git.docker.card.starting') : t('git.docker.card.up')}
              </Button>
            </span>
          </Hint>
          <Hint content={downReason ?? t('git.docker.card.downTip', { project: stack.project })}>
            <span className="inline-flex">
              <Button
                variant="outline"
                size="sm"
                data-docker-action={`down:${stack.project}`}
                disabled={disabled || downReason !== null}
                aria-label={downReason !== null ? t('git.docker.card.downDisabled', { project: stack.project, reason: downReason }) : t('git.docker.card.downLabel', { project: stack.project })}
                onClick={onDown}
              >
                {pendingAction === 'down' ? <Loader2 className="animate-spin" aria-hidden="true" /> : <PowerOff aria-hidden="true" />}
                {pendingAction === 'down' ? t('git.docker.card.bringingDown') : t('git.docker.card.down')}
              </Button>
            </span>
          </Hint>
        </div>
        {[...new Set([upReason, downReason].filter((reason): reason is string => reason !== null))].map((reason) => (
          <p key={reason} className="text-xs text-muted-foreground">
            {reason}
          </p>
        ))}
        {onMapCompose !== undefined && stack.config_files.length === 0 ? (
          <Button variant="link" size="sm" className="h-auto px-0" onClick={onMapCompose} disabled={disabled} aria-label={t('git.docker.card.mapFor', { project: stack.project })}>
            {t('git.docker.card.map')}
          </Button>
        ) : null}
      </div>
      <div className="overflow-x-auto">
        <Table className="min-w-[44rem]">
          <TableCaption className="sr-only">{t('git.docker.card.caption', { project: stack.project })}</TableCaption>
          <TableHeader>
            <TableRow>
              <TableHead scope="col">{t('git.docker.card.col.service')}</TableHead>
              <TableHead scope="col">{t('git.docker.card.col.state')}</TableHead>
              <TableHead scope="col">{t('git.docker.card.col.health')}</TableHead>
              <TableHead scope="col">{t('git.docker.card.col.ports')}</TableHead>
              <TableHead scope="col">{t('git.docker.card.col.uptime')}</TableHead>
              <TableHead scope="col">{t('git.docker.card.col.logs')}</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {stack.services.map((service) => (
              <TableRow key={`${service.service}:${service.container}`}>
                <TableCell className="max-w-[16rem]">
                  <div className="truncate font-mono text-sm" title={service.service}>
                    {service.service}
                  </div>
                  <div className="truncate text-xs text-muted-foreground" title={service.container}>
                    {service.container}
                  </div>
                </TableCell>
                <TableCell>
                  <StateBadge state={service.state} />
                </TableCell>
                <TableCell>
                  <HealthCell health={service.health} />
                </TableCell>
                <TableCell>
                  {service.ports.length === 0 ? (
                    <span aria-label={t('git.docker.card.noPorts')}>—</span>
                  ) : (
                    <div className="flex flex-wrap gap-x-3 gap-y-1">
                      {service.ports.map((port) => (
                        <PortLink
                          key={`${port.host_port}:${port.container_port}/${port.protocol}`}
                          port={port}
                          service={service.service}
                          disabled={disabled}
                          onOpen={onOpenPort}
                        />
                      ))}
                    </div>
                  )}
                </TableCell>
                <TableCell className="tabular-nums" title={service.started_at ?? undefined}>
                  {formatUptime(service.uptime_seconds)}
                </TableCell>
                <TableCell>
                  {logsEnabled ? (
                    <Button
                      variant="ghost"
                      size="sm"
                      disabled={disabled}
                      aria-label={t('git.docker.card.showLogs', { service: service.service })}
                      onClick={() => onLogs(service.service)}
                    >
                      <ScrollText aria-hidden="true" />
                      {t('git.docker.card.logs')}
                    </Button>
                  ) : (
                    <span aria-label={t('git.docker.card.logsOwnOnly')}>—</span>
                  )}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>
    </Card>
  );
}
