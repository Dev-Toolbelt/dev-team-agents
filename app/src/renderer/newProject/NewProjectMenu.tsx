import { useEffect, useRef, useState } from 'react';
import { ChevronDown, FolderOpen, Plus } from 'lucide-react';

import { Button } from '@/components/ui/button';
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuSeparator, DropdownMenuTrigger } from '@/components/ui/dropdown-menu';
import { Hint } from '@/components/ui/tooltip';
import type { OperationResult, WorkflowList } from '../../shared/api.js';
import { useCopy } from './copy.js';

/**
 * "New project": one item per workflow the CLI lists, then "Resume a workflow…". While the list
 * loads, failed or is empty the button does nothing and says why, on hover and on keyboard focus;
 * the bind button beside it is separate.
 */
export function NewProjectMenu({
  list,
  onPick,
  onResume,
  openRequest = 0,
}: {
  /** `null` while the list is loading. */
  list: OperationResult<WorkflowList> | null;
  onPick: (workflow: string) => void;
  onResume: () => void;
  /** Above zero, and new: opens the menu, or focuses the button that says why it cannot open. */
  openRequest?: number | undefined;
}) {
  const COPY = useCopy();
  const reason =
    list === null ? COPY.menu.loadingTooltip : !list.ok ? COPY.menu.listFailedTooltip : list.data.workflows.length === 0 ? COPY.menu.emptyTooltip : null;
  const usable = reason === null;
  const [open, setOpen] = useState(false);
  const taken = useRef(0);
  const trigger = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (openRequest <= taken.current || list === null) return;
    // After the picker that asked has closed and given its focus back.
    const timer = setTimeout(() => {
      taken.current = openRequest;
      if (usable) setOpen(true);
      else trigger.current?.focus();
    }, 0);
    return () => clearTimeout(timer);
  }, [openRequest, list === null, usable]);
  if (list === null || !list.ok || reason !== null) {
    // `aria-disabled`, not `disabled`: a disabled button cannot take focus, so a keyboard user
    // would never reach the reason. This one can be focused, says why, and does nothing.
    return (
      <Hint content={reason}>
        <Button
          ref={trigger}
          size="sm"
          variant="outline"
          aria-disabled="true"
          aria-label={`${COPY.menu.button}: ${reason ?? ''}`}
          data-new-project-trigger=""
          onClick={(event) => event.preventDefault()}
          className="cursor-not-allowed opacity-50"
        >
          <Plus aria-hidden="true" />
          {COPY.menu.button}
          <ChevronDown aria-hidden="true" />
        </Button>
      </Hint>
    );
  }
  return (
    <DropdownMenu open={open} onOpenChange={setOpen}>
      <Hint content={COPY.menu.tooltip}>
        <DropdownMenuTrigger asChild>
          <Button size="sm" variant="outline" data-new-project-trigger="">
            <Plus aria-hidden="true" />
            {COPY.menu.button}
            <ChevronDown aria-hidden="true" />
          </Button>
        </DropdownMenuTrigger>
      </Hint>
      <DropdownMenuContent align="end" aria-label={COPY.menu.label}>
        {list.data.workflows.map((workflow) => (
          <DropdownMenuItem key={workflow.name} onSelect={() => onPick(workflow.name)}>
            {workflow.title}
          </DropdownMenuItem>
        ))}
        <DropdownMenuSeparator />
        <DropdownMenuItem onSelect={onResume}>
          <FolderOpen aria-hidden="true" />
          {COPY.menu.resume}
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
