import { useEffect } from 'react';

import { ErrorBoundary } from '../ErrorBoundary.js';
import { BackNav } from '../BackNav.js';
import { Profile } from './Profile.js';
import { useAccountTranslator } from './strings.js';

/**
 * The Account screen as a page of its own: no tabs, no menu, no footer, only a way back to
 * the screen it was opened from (`BackNav`, as every drill-down) and the profile. The top
 * strip is the window's drag area, as the header's is elsewhere.
 */
export function ProfilePage({ backTo, onBack, group }: { backTo: string; onBack: () => void; group?: string | undefined }) {
  const t = useAccountTranslator();
  // Opening the page puts the focus on its heading, without scrolling past a deep-linked group.
  useEffect(() => {
    document.getElementById('account-heading')?.focus({ preventScroll: true });
  }, []);

  return (
    <div className="flex h-full flex-col">
      <div className="app-drag shrink-0 border-b bg-card/60 px-6 pt-8 pb-2">
        <div className="no-drag">
          <BackNav to={backTo} onBack={onBack} />
        </div>
      </div>
      <main className="relative min-h-0 flex-1 overflow-auto px-6 py-5">
        <ErrorBoundary label={t('account.screen')}>
          <Profile group={group} />
        </ErrorBoundary>
      </main>
    </div>
  );
}
