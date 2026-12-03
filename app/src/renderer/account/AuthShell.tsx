import type { ReactNode } from 'react';
import { Loader2 } from 'lucide-react';

import logo from '../logo/derived/horizontal-dark-transparent-720.png';
import { useAccountTranslator } from './strings.js';
import { VersionLine } from './ShellInfo.js';

// Same path three times at different heights: `viewBox` 2400 wide with a period of 600 so the
// layer, drawn at twice the panel's width and slid by half of it, loops without a seam.
const WAVE_PATHS = [
  'M0 90 q150 -70 300 0 t300 0 t300 0 t300 0 t300 0 t300 0 t300 0 t300 0 V200 H0 Z',
  'M0 100 q150 -60 300 0 t300 0 t300 0 t300 0 t300 0 t300 0 t300 0 t300 0 V200 H0 Z',
  'M0 110 q150 -50 300 0 t300 0 t300 0 t300 0 t300 0 t300 0 t300 0 t300 0 V200 H0 Z',
] as const;

/**
 * The brand side of the sign-in and blocked screens: only the lockup (it already spells the
 * name) over a still glow and three slow waves. Everything but the logo is decoration, hidden
 * from assistive tech, and the waves stop under `prefers-reduced-motion` (index.css).
 */
function BrandPanel() {
  const t = useAccountTranslator();
  return (
    <div className="relative flex min-h-44 items-center justify-center overflow-hidden bg-brand-panel p-[34px] min-[700px]:min-h-0">
      <div
        aria-hidden="true"
        className="absolute inset-0 bg-[radial-gradient(circle_at_50%_42%,color-mix(in_oklab,var(--brand-orange)_26%,transparent),transparent_62%)]"
      />
      <div aria-hidden="true" className="absolute inset-0">
        {WAVE_PATHS.map((path, index) => (
          <svg key={path} className={`account-wave account-wave-${index + 1}`} viewBox="0 0 2400 200" preserveAspectRatio="none">
            <path d={path} />
          </svg>
        ))}
      </div>
      <img src={logo} alt={t('brand.name')} draggable={false} className="relative w-[240px] max-w-full min-[700px]:w-[300px]" />
      <VersionLine className="absolute bottom-4 left-6 text-xs text-brand-warm-grey/80 max-[699px]:hidden" />
    </div>
  );
}

/**
 * Split screen filling the window, with no app header or footer around it: the brand panel,
 * then the form column (384px at most, centred). The strip at the top is the window's drag
 * area, since the header that normally is one is not drawn here.
 */
export function AuthShell({ children }: { children: ReactNode }) {
  return (
    <div className="relative grid h-full min-h-[32rem] w-full grid-cols-1 grid-rows-[auto_1fr] overflow-auto bg-card min-[700px]:grid-cols-[5fr_7fr] min-[700px]:grid-rows-1">
      <div aria-hidden="true" className="app-drag absolute inset-x-0 top-0 z-20 h-8" />
      <BrandPanel />
      <div className="flex flex-col items-center justify-center px-6 py-8 min-[700px]:px-10">
        <div className="w-full max-w-sm space-y-5">{children}</div>
        <VersionLine className="mt-8 text-xs text-muted-foreground min-[700px]:hidden" />
      </div>
    </div>
  );
}

export function AuthHeading({ title, description, icon }: { title: string; description?: string; icon?: ReactNode }) {
  return (
    <div className="space-y-1.5">
      <h2 className="flex items-center gap-2 text-[22px] font-semibold tracking-tight">
        {icon}
        {title}
      </h2>
      {description !== undefined ? <p className="text-sm text-muted-foreground">{description}</p> : null}
    </div>
  );
}

/** A working label that keeps the button's width: the spinner takes the place of the text. */
export function Spinner({ label }: { label: string }) {
  return (
    <span className="inline-flex items-center gap-2">
      <Loader2 className="account-spin size-4" aria-hidden="true" />
      {label}
    </span>
  );
}
