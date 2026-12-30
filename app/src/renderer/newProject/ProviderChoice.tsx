import { Button } from '@/components/ui/button';
import { Label } from '@/components/ui/label';
import { RadioGroup, RadioGroupItem } from '@/components/ui/radio-group';
import type { DetectedProvider, DetectReport } from '../../shared/api.js';
import type { Provider } from '../../shared/providers.js';
import { useScopedId } from '../navigation/tabScope.js';
import { CommandBox } from '../onboarding/CopyButton.js';
import { providerChoices } from '../onboarding/model.js';
import { ProviderIcon, providerChoiceLabel } from '../providers/ProviderIcon.js';
import { useCopy } from './copy.js';
import { canRunWorkflows, isProvider, setupNoteCommand } from './intakeModel.js';

export type DetectState =
  | { readonly phase: 'idle' }
  | { readonly phase: 'detecting' }
  | { readonly phase: 'done'; readonly report: DetectReport }
  | { readonly phase: 'failed'; readonly message: string };

type Why = ReturnType<typeof useCopy>['intake']['provider']['why'];

/** The plain-words reason a tool cannot be picked; a code this app does not know gets the generic text. */
function whyText(why: Why, entry: DetectedProvider | undefined): string | null {
  if (entry === undefined) return null;
  if (!entry.usable) {
    switch (entry.reason) {
      case undefined:
      case null: return null;
      case 'unsupported-launcher': return why.unsupportedLauncher;
      case 'timeout': return why.timeout;
      case 'failed': return why.failed;
      default: return why.notStarted;
    }
  }
  if (canRunWorkflows(entry)) return null;
  switch (entry.headless_why) {
    case 'does-not-start': return why.notStarted;
    // These two sentences name one tool and its limit, so another tool with the same code gets the generic text.
    case 'sandbox-unavailable': return entry.name === 'claude' ? why.sandboxUnavailable : why.unsupported;
    case 'no-bounded-shell': return entry.name === 'opencode' ? why.noBoundedShell : why.unsupported;
    default: return why.unsupported;
  }
}

/** The AI tools of this machine as a radio group; one that is missing, does not start or cannot run workflows here cannot be picked, and says why. */
export function ProviderChoice({
  detect,
  onRetry,
  value,
  onChange,
  disabled = false,
}: {
  detect: DetectState;
  /** Look for the tools again after a failed attempt, without choosing the folder a second time. */
  onRetry: () => void;
  value: Provider | null;
  onChange: (provider: Provider) => void;
  /** The whole group is held still, as while a tool's pre-run check runs. */
  disabled?: boolean | undefined;
}) {
  const COPY = useCopy();
  const scopedId = useScopedId();
  if (detect.phase === 'idle') return <p className="text-sm text-muted-foreground">{COPY.intake.provider.chooseFolderFirst}</p>;
  if (detect.phase === 'detecting') return <p role="status" className="text-sm text-muted-foreground">{COPY.intake.folder.detecting}</p>;
  if (detect.phase === 'failed') {
    return (
      <div role="alert" className="flex flex-wrap items-center gap-3">
        <p className="text-sm text-destructive">{detect.message}</p>
        <Button type="button" variant="outline" size="xs" onClick={onRetry}>
          {COPY.intake.provider.retry}
        </Button>
      </div>
    );
  }
  const entries = new Map(detect.report.providers.installed.map((entry) => [entry.name, entry]));
  const choices = providerChoices(detect.report)
    .filter((choice) => isProvider(choice.name))
    .map((choice) => {
      const entry = entries.get(choice.name);
      const startFailed = choice.state === 'broken' || entry?.headless_why === 'does-not-start';
      return { ...choice, selectable: entry !== undefined && canRunWorkflows(entry), startFailed, entry };
    });
  const anyUsable = choices.some((choice) => choice.selectable);
  const installed = choices.filter((choice) => choice.state !== 'missing');
  const noneUsableText =
    installed.length === 0
      ? COPY.intake.provider.none
      : installed.every((choice) => choice.startFailed)
        ? COPY.intake.provider.noneStarts
        : COPY.intake.provider.noneRunnable;
  return (
    <div className="space-y-2">
      <RadioGroup
        aria-label={COPY.intake.provider.label}
        value={value ?? ''}
        disabled={disabled}
        onValueChange={(next) => {
          if (isProvider(next)) onChange(next);
        }}
        className="flex flex-wrap gap-x-6 gap-y-2"
      >
        {choices.map((choice) => {
          const id = scopedId(`workflow-provider-${choice.name}`);
          const whyId = `${id}-why`;
          const why = whyText(COPY.intake.provider.why, choice.entry);
          const noteId = `${id}-note`;
          const setupCommand = choice.entry === undefined ? null : setupNoteCommand(choice.entry);
          const describedBy = why !== null ? whyId : setupCommand !== null ? noteId : undefined;
          const label =
            choice.state === 'missing'
              ? COPY.intake.provider.notInstalled
              : choice.startFailed
                ? COPY.intake.provider.broken
                : choice.selectable
                  ? null
                  : COPY.intake.provider.noWorkflows;
          return (
            <div key={choice.name} className="max-w-xs space-y-1">
              <div className="flex items-center gap-2">
                <RadioGroupItem id={id} value={choice.name} disabled={!choice.selectable} aria-describedby={describedBy} />
                <Label htmlFor={id} className={choice.selectable ? '' : 'text-muted-foreground'}>
                  <ProviderIcon provider={choice.name} decorative />
                  {providerChoiceLabel(choice.name)}
                  {label === null ? null : <span className="text-xs">({label})</span>}
                </Label>
              </div>
              {why === null ? null : (
                <p id={whyId} className="pl-6 text-xs text-muted-foreground">
                  {why}
                </p>
              )}
              {setupCommand === null ? null : (
                <div className="space-y-1 pl-6">
                  <p id={noteId} className="text-xs text-muted-foreground">
                    {COPY.intake.provider.setupNote}
                  </p>
                  <CommandBox text={setupCommand} label={COPY.intake.checks.copyCommand} />
                </div>
              )}
            </div>
          );
        })}
      </RadioGroup>
      {anyUsable ? null : <p role="alert" className="text-sm text-destructive">{noneUsableText}</p>}
    </div>
  );
}
