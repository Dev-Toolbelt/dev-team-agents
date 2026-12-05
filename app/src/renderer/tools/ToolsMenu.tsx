import { ChevronDown } from 'lucide-react';

import { Button } from '@/components/ui/button';
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from '@/components/ui/dropdown-menu';
import { Hint } from '@/components/ui/tooltip';
import type { OperationResult, WorkflowList } from '../../shared/api.js';
import { useToolsCopy } from './copy.js';
import { TOOLS_BUTTON_ICON, toolIcon } from './toolIcons.js';

/**
 * "Tools": one item per standalone tool the CLI lists. While the list loads, failed or is empty
 * the button does nothing and says why, on hover and on keyboard focus, as "New project" does.
 */
export function ToolsMenu({ list, onPick }: { list: OperationResult<WorkflowList> | null; onPick: (workflow: string) => void }) {
  const COPY = useToolsCopy();
  const ButtonIcon = TOOLS_BUTTON_ICON;
  const reason =
    list === null ? COPY.menu.loadingTooltip : !list.ok ? COPY.menu.listFailedTooltip : list.data.workflows.length === 0 ? COPY.menu.emptyTooltip : null;
  if (list === null || !list.ok || reason !== null) {
    // `aria-disabled`, not `disabled`: a disabled button cannot take focus, so a keyboard user
    // would never reach the reason.
    return (
      <Hint content={reason}>
        <Button
          size="sm"
          variant="outline"
          aria-disabled="true"
          aria-label={`${COPY.menu.button}: ${reason ?? ''}`}
          data-tools-trigger=""
          onClick={(event) => event.preventDefault()}
          className="cursor-not-allowed opacity-50"
        >
          <ButtonIcon aria-hidden="true" />
          {COPY.menu.button}
          <ChevronDown aria-hidden="true" />
        </Button>
      </Hint>
    );
  }
  return (
    <DropdownMenu>
      <Hint content={COPY.menu.tooltip}>
        <DropdownMenuTrigger asChild>
          <Button size="sm" variant="outline" data-tools-trigger="">
            <ButtonIcon aria-hidden="true" />
            {COPY.menu.button}
            <ChevronDown aria-hidden="true" />
          </Button>
        </DropdownMenuTrigger>
      </Hint>
      <DropdownMenuContent align="end" aria-label={COPY.menu.label}>
        {list.data.workflows.map((tool) => {
          const Icon = toolIcon(tool.name);
          const hint = COPY.menu.hint(tool.name);
          return (
            <DropdownMenuItem key={tool.name} onSelect={() => onPick(tool.name)}>
              <Icon aria-hidden="true" />
              <span className="flex flex-col">
                <span>{tool.title}</span>
                {hint !== null ? <span className="text-xs text-muted-foreground">{hint}</span> : null}
              </span>
            </DropdownMenuItem>
          );
        })}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
