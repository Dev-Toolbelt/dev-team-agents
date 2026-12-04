import { Button } from '@/components/ui/button';
import { Label } from '@/components/ui/label';
import { RadioGroup, RadioGroupItem } from '@/components/ui/radio-group';
import type { DetectReport } from '../../shared/api.js';
import type { Provider } from '../../shared/providers.js';
import { providerChoices } from '../onboarding/model.js';
import { ProviderIcon, providerChoiceLabel } from '../providers/ProviderIcon.js';
import { useCopy } from './copy.js';
import { isProvider } from './intakeModel.js';

export type DetectState =
  | { readonly phase: 'idle' }
  | { readonly phase: 'detecting' }
  | { readonly phase: 'done'; readonly report: DetectReport }
  | { readonly phase: 'failed'; readonly message: string };

/** The AI tools of this machine as a radio group; one that is missing or does not start cannot be picked. */
export function ProviderChoice({
  detect,
  onRetry,
  value,
  onChange,
}: {
  detect: DetectState;
  /** Look for the tools again after a failed attempt, without choosing the folder a second time. */
  onRetry: () => void;
  value: Provider | null;
  onChange: (provider: Provider) => void;
}) {
  const COPY = useCopy();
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
  const choices = providerChoices(detect.report).filter((choice) => isProvider(choice.name));
  const anyUsable = choices.some((choice) => choice.state === 'installed');
  return (
    <div className="space-y-2">
      <RadioGroup
        aria-label={COPY.intake.provider.label}
        value={value ?? ''}
        onValueChange={(next) => {
          if (isProvider(next)) onChange(next);
        }}
        className="flex flex-wrap gap-x-6 gap-y-2"
      >
        {choices.map((choice) => {
          const id = `workflow-provider-${choice.name}`;
          const usable = choice.state === 'installed';
          return (
            <div key={choice.name} className="flex items-center gap-2">
              <RadioGroupItem id={id} value={choice.name} disabled={!usable} />
              <Label htmlFor={id} className={usable ? '' : 'text-muted-foreground'}>
                <ProviderIcon provider={choice.name} decorative />
                {providerChoiceLabel(choice.name)}
                {usable ? null : (
                  <span className="text-xs">({choice.state === 'broken' ? COPY.intake.provider.broken : COPY.intake.provider.notInstalled})</span>
                )}
              </Label>
            </div>
          );
        })}
      </RadioGroup>
      {anyUsable ? null : <p role="alert" className="text-sm text-destructive">{COPY.intake.provider.none}</p>}
    </div>
  );
}
