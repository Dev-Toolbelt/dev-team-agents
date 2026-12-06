/** Every user-visible string of the Tools menu and its screens, read from the translation catalog. */

import { useMemo } from 'react';

import type { Translate } from '../../shared/i18n/index.js';
import { useT } from '../i18n/LanguageProvider.js';

const KNOWN_HINTS: readonly string[] = ['logo-kit', 'seo-guide', 'design-system'];

type Vars = Readonly<Record<string, string | number>>;

export function buildToolsCopy(t: Translate) {
  const k = (path: string, vars?: Vars) => t(('onboarding.tools.' + path) as never, vars);
  return {
    menu: {
      button: k('menu.button'),
      label: k('menu.label'),
      tooltip: k('menu.tooltip'),
      loadingTooltip: k('menu.loadingTooltip'),
      listFailedTooltip: k('menu.listFailedTooltip'),
      emptyTooltip: k('menu.emptyTooltip'),
      /** What the user gets from a tool: the app's line for a tool it knows, else the definition's own description, else `null`. */
      hint: (name: string, description: string | null = null): string | null =>
        KNOWN_HINTS.includes(name) ? k('hint.' + name) : description !== null && description.trim() !== '' ? description : null,
      draft: k('menu.draft'),
    },
    intake: {
      title: (tool: string) => k('intake.title', { tool }),
      intro: k('intake.intro'),
      unknownTool: k('intake.unknownTool'),
      startRefused: k('intake.startRefused'),
      sections: { project: k('intake.sections.project'), tool: k('intake.sections.tool') },
      project: {
        label: k('intake.project.label'),
        choose: k('intake.project.choose'),
        none: k('intake.project.none'),
        offerFailed: k('intake.project.offerFailed'),
      },
      destination: {
        label: k('intake.destination.label'),
        standalone: k('intake.destination.standalone'),
        project: k('intake.destination.project'),
      },
      moreSettings: k('intake.moreSettings'),
      openSettingsHint: k('intake.openSettingsHint'),
      summary: {
        noProject: k('intake.summary.noProject'),
        inProject: k('intake.summary.inProject'),
        noTool: k('intake.summary.noTool'),
      },
    },
    run: {
      stopTitle: k('run.stopTitle'),
      stopBody: k('run.stopBody'),
      stopConfirm: k('run.stopConfirm'),
      stopping: k('run.stopping'),
      stopRefused: k('run.stopRefused'),
      completedTitle: k('run.completedTitle'),
      completedBody: k('run.completedBody'),
      stoppedTitle: k('run.stoppedTitle'),
      stoppedBody: k('run.stoppedBody'),
      needsInputBody: k('run.needsInputBody'),
      failedBody: k('run.failedBody'),
      runAgain: k('run.runAgain'),
      results: {
        title: k('run.results.title'),
        label: k('run.results.label'),
        download: k('run.results.download'),
        reveal: k('run.results.reveal'),
        saved: k('run.results.saved'),
        saveFailed: k('run.results.saveFailed'),
        revealFailed: k('run.results.revealFailed'),
      },
      written: { title: k('run.written.title'), body: k('run.written.body'), label: k('run.written.label') },
    },
  };
}

export type ToolsCopy = ReturnType<typeof buildToolsCopy>;

export function useToolsCopy(): ToolsCopy {
  const t = useT();
  return useMemo(() => buildToolsCopy(t), [t]);
}
