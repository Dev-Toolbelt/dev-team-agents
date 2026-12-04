/**
 * Every word the first-run screens show, read from the translation catalog (ADR-0030 section 3).
 *
 * The first run never mentions how the framework keeps its records: no talk of binding a
 * folder, of a layout, of a store, or of preference layers. `test/onboarding.test.ts` walks the
 * English copy and fails when one of those words appears. Text that comes from the CLI (a
 * finding's message, a command's description) is shown as the CLI wrote it and is not covered here.
 *
 * Components call `useCopy()`; code outside the area that has not moved to the catalog yet reads
 * the English `COPY`.
 */

import { useMemo } from 'react';

import { createTranslator, type Translate } from '../../shared/i18n/index.js';
import { useT } from '../i18n/LanguageProvider.js';

const P = 'onboarding.wizard.';

export function buildCopy(t: Translate) {
  const k = (name: string) => t((P + name) as never);
  return {
    title: k('title'),
    lead: k('lead'),
    progressLabel: k('progressLabel'),
    stepWord: (index: number, total: number) => t('onboarding.wizard.stepWord', { index, total }),
    steps: {
      cli: k('steps.cli'),
      signin: k('steps.signin'),
      machine: k('steps.machine'),
      folder: k('steps.folder'),
      confirm: k('steps.confirm'),
      start: k('steps.start'),
    },

    cli: {
      heading: k('cli.heading'),
      body: k('cli.body'),
      install: k('cli.install'),
      installing: k('cli.installing'),
      lookAgain: k('cli.lookAgain'),
      foundAfter: k('cli.foundAfter'),
      copy: k('cli.copy'),
      copied: k('cli.copied'),
      copyFailed: k('cli.copyFailed'),
    },

    machine: {
      heading: k('machine.heading'),
      checking: k('machine.checking'),
      allGood: k('machine.allGood'),
      problems: k('machine.problems'),
      fix: k('machine.fix'),
      fixing: k('machine.fixing'),
      fixLabel: (message: string) => t('onboarding.wizard.machine.fixLabel', { message }),
      fixed: k('machine.fixed'),
      installCommand: k('machine.installCommand'),
      copy: k('machine.copy'),
      recheck: k('machine.recheck'),
      continueAnyway: k('machine.continueAnyway'),
      continue: k('machine.continue'),
      failed: k('machine.failed'),
      notAutomatic: k('machine.notAutomatic'),
    },

    folder: {
      heading: k('folder.heading'),
      body: k('folder.body'),
      choose: k('folder.choose'),
      looking: k('folder.looking'),
      changeFolder: k('folder.changeFolder'),
    },

    confirm: {
      heading: k('confirm.heading'),
      body: k('confirm.body'),
      folder: k('confirm.folder'),
      provider: k('confirm.provider'),
      providerInstalled: (name: string) => t('onboarding.wizard.confirm.providerInstalled', { name }),
      providerMissing: (name: string) => t('onboarding.wizard.confirm.providerMissing', { name }),
      providerBroken: (name: string) => t('onboarding.wizard.confirm.providerBroken', { name }),
      noProvider: k('confirm.noProvider'),
      brokenProvider: (name: string) => t('onboarding.wizard.confirm.brokenProvider', { name }),
      allBroken: k('confirm.allBroken'),
      stack: k('confirm.stack'),
      stackUnknown: k('confirm.stackUnknown'),
      projectType: k('confirm.projectType'),
      lowConfidence: k('confirm.lowConfidence'),
      reasonsLabel: k('confirm.reasonsLabel'),
      looksRight: k('confirm.looksRight'),
      back: k('confirm.back'),
    },

    types: {
      new: k('types.new'),
      unfinished: k('types.unfinished'),
      maintenance: k('types.maintenance'),
    },

    start: {
      heading: k('start.heading'),
      body: k('start.body'),
      noTask: k('start.noTask'),
      startButton: k('start.startButton'),
      starting: k('start.starting'),
      back: k('start.back'),
    },

    done: {
      heading: k('done.heading'),
      opened: k('done.opened'),
      notOpened: k('done.notOpened'),
      noTerminalTask: k('done.noTerminalTask'),
      copyHeading: k('done.copyHeading'),
      copy: k('done.copy'),
      openAgain: k('done.openAgain'),
      commandsHeading: k('done.commandsHeading'),
      commandsHint: k('done.commandsHint'),
      finish: k('done.finish'),
      advanced: k('done.advanced'),
    },

    copyDone: k('copyDone'),
    copyFailed: k('copyFailed'),
    commandLabel: k('commandLabel'),
  } as const;
}

export type Copy = ReturnType<typeof buildCopy>;

/** The area's text in the language the app shows. */
export function useCopy(): Copy {
  const t = useT();
  return useMemo(() => buildCopy(t), [t]);
}

/** English only, for code outside the area that has not moved to the catalog yet. */
export const COPY: Copy = buildCopy(createTranslator('en'));

/** Every string under `COPY`, functions called with a sample argument, for the wording test. */
export function allCopy(value: unknown = COPY): string[] {
  if (typeof value === 'string') return [value];
  if (typeof value === 'function') return [String((value as (...args: unknown[]) => unknown)('sample', 2))];
  if (value !== null && typeof value === 'object') return Object.values(value).flatMap((entry) => allCopy(entry));
  return [];
}
