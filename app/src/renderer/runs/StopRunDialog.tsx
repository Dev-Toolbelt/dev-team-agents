import { Button } from '@/components/ui/button';
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { useCopy } from '../newProject/copy.js';
import { useToolsCopy } from '../tools/copy.js';

/** The stop confirmation a run screen and a card share: a tool run and a project run each say their own words. */
export function StopRunDialog({
  open,
  onOpenChange,
  tool,
  onConfirm,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  tool: boolean;
  onConfirm: () => void;
}) {
  const COPY = useCopy();
  const TOOLS = useToolsCopy();
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{tool ? TOOLS.run.stopTitle : COPY.run.stopTitle}</DialogTitle>
          <DialogDescription>{tool ? TOOLS.run.stopBody : COPY.run.stopBody}</DialogDescription>
        </DialogHeader>
        <DialogFooter>
          <Button type="button" variant="outline" onClick={() => onOpenChange(false)}>
            {COPY.run.keepRunning}
          </Button>
          <Button type="button" variant="destructive" onClick={onConfirm}>
            {tool ? TOOLS.run.stopConfirm : COPY.run.stopConfirm}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
