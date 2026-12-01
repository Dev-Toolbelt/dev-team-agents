import { CircleAlert, CircleCheck, Clock, Loader2, Pause, ScrollText, Square } from 'lucide-react';
import type { ReactNode } from 'react';

import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import { Table, TableBody, TableCaption, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import { Hint } from '@/components/ui/tooltip';
import type { DockerService, DockerStack } from '../../shared/api.js';
import { formatUptime } from './format.js';
import { PortLink } from './PortLink.js';

function StateBadge({ state }: { state: string }) {
  switch (state) {
    case 'running':
      return (
        <Badge variant="outline">
          <CircleCheck className="text-success" aria-hidden="true" />
          running
        </Badge>
      );
    case 'restarting':
      return (
        <Badge variant="outline" className="border-warning text-foreground">
          <Loader2 className="animate-spin" aria-hidden="true" />
          restarting
        </Badge>
      );
    case 'paused':
      return (
        <Badge variant="outline">
          <Pause aria-hidden="true" />
          paused
        </Badge>
      );
    case 'created':
      return (
        <Badge variant="outline">
          <Clock aria-hidden="true" />
          created
        </Badge>
      );
    case 'dead':
      return (
        <Badge variant="destructive">
          <CircleAlert aria-hidden="true" />
          dead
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
  if (health === null) return <span aria-label="No health check">—</span>;
  if (health === 'healthy') {
    return (
      <Badge variant="outline">
        <CircleCheck className="text-success" aria-hidden="true" />
        healthy
      </Badge>
    );
  }
  if (health === 'unhealthy') {
    return (
      <Badge variant="destructive">
        <CircleAlert aria-hidden="true" />
        unhealthy
      </Badge>
    );
  }
  return (
    <Badge variant="outline">
      <Clock aria-hidden="true" />
      starting
    </Badge>
  );
}

/** One attributed stack (S53): its badges and a table of its services. */
export function StackCard({
  stack,
  disabled,
  logsEnabled,
  onLogs,
  onOpenPort,
}: {
  stack: DockerStack;
  /** Actions are off: one is pending. */
  disabled: boolean;
  /** Logs resolve only against this checkout's own stack. */
  logsEnabled: boolean;
  onLogs: (service: string) => void;
  onOpenPort: (service: string, hostPort: number) => void;
}) {
  return (
    <Card className="space-y-3 p-4">
      <div className="space-y-1">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
          <span className="font-mono text-sm font-medium">{stack.project}</span>
          <Badge variant="outline" title={stack.worktree ?? undefined}>
            {stack.worktree === null ? 'This checkout' : 'Worktree'}
          </Badge>
          {stack.isolated ? <Badge variant="outline">Isolated</Badge> : null}
          {stack.orphan ? (
            <Badge variant="outline" className="border-warning text-foreground">
              Orphan
            </Badge>
          ) : null}
          {stack.shared_name ? (
            <Hint content="Another checkout uses this compose project name. devteam will not stop or clean it.">
              <Badge variant="outline" className="border-warning text-foreground">
                Shared name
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
      <div className="overflow-x-auto">
        <Table className="min-w-[44rem]">
          <TableCaption className="sr-only">Services of {stack.project}</TableCaption>
          <TableHeader>
            <TableRow>
              <TableHead scope="col">Service</TableHead>
              <TableHead scope="col">State</TableHead>
              <TableHead scope="col">Health</TableHead>
              <TableHead scope="col">Ports</TableHead>
              <TableHead scope="col">Uptime</TableHead>
              <TableHead scope="col">Logs</TableHead>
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
                    <span aria-label="No ports">—</span>
                  ) : (
                    <div className="flex flex-wrap gap-x-3 gap-y-1">
                      {service.ports.map((port) => (
                        <PortLink
                          key={`${port.host_ip ?? ''}:${port.host_port}/${port.protocol}`}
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
                      aria-label={`Show logs for ${service.service}`}
                      onClick={() => onLogs(service.service)}
                    >
                      <ScrollText aria-hidden="true" />
                      Logs
                    </Button>
                  ) : (
                    <span aria-label="Logs are available for this checkout's stack only">—</span>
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
