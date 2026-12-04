/**
 * Every user-visible string of the New project flow, read from the translation catalog.
 * Components call `useCopy()`; code outside the area that has not moved to the catalog yet reads
 * the English `COPY`.
 */

import { useMemo } from 'react';

import { createTranslator, type Translate } from '../../shared/i18n/index.js';
import { useT } from '../i18n/LanguageProvider.js';

type Vars = Readonly<Record<string, string | number>>;

export function buildCopy(t: Translate) {
  const k = (path: string, vars?: Vars) => t(('onboarding.newProject.' + path) as never, vars);
  return {
    menu: {
      button: k('menu.button'),
      listFailedTooltip: k('menu.listFailedTooltip'),
      loadingTooltip: k('menu.loadingTooltip'),
      emptyTooltip: k('menu.emptyTooltip'),
      resume: k('menu.resume'),
      label: k('menu.label'),
      tooltip: k('menu.tooltip'),
    },
    banner: {
      running: (title: string, step: string) => k('banner.running', { title, step }),
      view: k('banner.view'),
      viewLabel: (title: string) => k('banner.viewLabel', { title }),
      fallbackTitle: k('banner.fallbackTitle'),
      fallbackStep: k('banner.fallbackStep'),
      region: k('banner.region'),
    },
    intake: {
      back: k('intake.back'),
      title: (workflow: string) => k('intake.title', { workflow }),
      intro: k('intake.intro'),
      unknownType: k('intake.unknownType'),
      name: {
        label: k('intake.name.label'),
        note: k('intake.name.note'),
        notSaved: k('intake.name.notSaved'),
        notListed: k('intake.name.notListed'),
      },
      status: {
        ok: k('intake.status.ok'),
        problem: k('intake.status.problem'),
        checking: k('intake.status.checking'),
        empty: k('intake.status.empty'),
        optional: k('intake.status.optional'),
      },
      checks: {
        recheck: k('intake.checks.recheck'),
        copyCommand: k('intake.checks.copyCommand'),
        checking: k('intake.checks.checking'),
        openIntegrations: k('intake.checks.openIntegrations'),
        problems: k('intake.checks.problems'),
        summary: (waiting: number) =>
          waiting === 0 ? k('intake.checks.summaryReady') : waiting === 1 ? k('intake.checks.summaryOne') : k('intake.checks.summaryMany', { count: waiting }),
      },
      folder: {
        label: k('intake.folder.label'),
        choose: k('intake.folder.choose'),
        change: k('intake.folder.change'),
        none: k('intake.folder.none'),
        detecting: k('intake.folder.detecting'),
      },
      provider: {
        label: k('intake.provider.label'),
        chooseFolderFirst: k('intake.provider.chooseFolderFirst'),
        none: k('intake.provider.none'),
        retry: k('intake.provider.retry'),
        notInstalled: k('intake.provider.notInstalled'),
        broken: k('intake.provider.broken'),
      },
      repository: {
        label: k('intake.repository.label'),
        placeholder: k('intake.repository.placeholder'),
        invalid: k('intake.repository.invalid'),
        owner: k('intake.repository.owner'),
        name: k('intake.repository.name'),
        namePlaceholder: k('intake.repository.namePlaceholder'),
        invalidName: k('intake.repository.invalidName'),
        personalGroup: k('intake.repository.personalGroup'),
        organizationsGroup: k('intake.repository.organizationsGroup'),
        loadingOwners: k('intake.repository.loadingOwners'),
        ownersFailed: k('intake.repository.ownersFailed'),
        visibility: k('intake.repository.visibility'),
        private: k('intake.repository.private'),
        public: k('intake.repository.public'),
        hint: k('intake.repository.hint'),
      },
      sections: {
        project: k('intake.sections.project'),
        tool: k('intake.sections.tool'),
        options: k('intake.sections.options'),
      },
      options: {
        hint: k('intake.options.hint'),
      },
      mode: {
        label: k('intake.mode.label'),
      },
      inputs: {
        choose: k('intake.inputs.choose'),
        atLeast: (n: number) => (n === 1 ? k('intake.inputs.atLeastOne') : k('intake.inputs.atLeastMany', { count: n })),
        optional: k('intake.inputs.optional'),
        accepts: (list: string) => k('intake.inputs.accepts', { list }),
        none: k('intake.inputs.none'),
        removed: (name: string) => k('intake.inputs.removed', { name }),
        refusedTitle: k('intake.inputs.refusedTitle'),
        limit: (maxFiles: number, maxMb: number) => k('intake.inputs.limit', { maxFiles, maxMb }),
        overLimit: (maxFiles: number, maxMb: number) => k('intake.inputs.overLimit', { maxFiles, maxMb }),
      },
      privacy: k('intake.privacy'),
      start: k('intake.start'),
      starting: k('intake.starting'),
      startRefused: k('intake.startRefused'),
    },
    run: {
      back: k('run.back'),
      project: k('run.project'),
      locked: k('run.locked'),
      progress: (current: number, total: number) => k('run.progress', { current, total }),
      stop: k('run.stop'),
      stopTitle: k('run.stopTitle'),
      stopBody: k('run.stopBody'),
      stopConfirm: k('run.stopConfirm'),
      keepRunning: k('run.keepRunning'),
      resume: k('run.resume'),
      resuming: k('run.resuming'),
      resumeRefused: k('run.resumeRefused'),
      approval: {
        title: k('run.approval.title'),
        intro: k('run.approval.intro'),
        openPage: k('run.approval.openPage'),
        pageOpened: k('run.approval.pageOpened'),
        pageRefused: k('run.approval.pageRefused'),
        choices: k('run.approval.choices'),
        notes: k('run.approval.notes'),
        notesHint: k('run.approval.notesHint'),
        notesCount: (used: number, max: number) => k('run.approval.notesCount', { used, max }),
        approve: k('run.approval.approve'),
        approving: k('run.approval.approving'),
        resumingAfter: k('run.approval.resumingAfter'),
        pick: k('run.approval.pick'),
        answerRefused: k('run.approval.answerRefused'),
        savedNotResumed: k('run.approval.savedNotResumed'),
        notesLimit: k('run.approval.notesLimit'),
        waiting: k('run.approval.waiting'),
        chosen: (label: string) => k('run.approval.chosen', { label }),
      },
      stopRefused: k('run.stopRefused'),
      stopping: k('run.stopping'),
      status: {
        pending: k('run.status.pending'),
        running: k('run.status.running'),
        done: k('run.status.done'),
        failed: k('run.status.failed'),
        'needs-input': k('run.status.needs-input'),
        interrupted: k('run.status.interrupted'),
      },
      minutes: (n: number) => k('run.minutes', { n }),
      substeps: k('run.substeps'),
      findings: k('run.findings'),
      fixed: k('run.fixed'),
      activity: k('run.activity'),
      noActivity: k('run.noActivity'),
      substepStatus: {
        running: k('run.substepStatus.running'),
        done: k('run.substepStatus.done'),
        failed: k('run.substepStatus.failed'),
        skipped: k('run.substepStatus.skipped'),
      },
      level: { info: k('run.level.info'), warn: k('run.level.warn'), error: k('run.level.error') },
      documents: k('run.documents'),
      stepDone: (title: string) => k('run.stepDone', { title }),
      show: k('run.show'),
      copy: k('run.copy'),
      preview: k('run.preview'),
      copied: k('run.copied'),
      shown: k('run.shown'),
      opened: k('run.opened'),
      actionRefused: k('run.actionRefused'),
      loadingDocs: k('run.loadingDocs'),
      docsFailed: k('run.docsFailed'),
      tryAgain: k('run.tryAgain'),
      currentStatus: (title: string, status: string) => k('run.currentStatus', { title, status }),
      noDocs: k('run.noDocs'),
      gallery: {
        images: (n: number) => (n === 1 ? k('run.gallery.imagesOne') : k('run.gallery.imagesMany', { count: n })),
        downloadAll: k('run.gallery.downloadAll'),
        saving: k('run.gallery.saving'),
        savingFile: (name: string) => k('run.gallery.savingFile', { name }),
        savingZip: k('run.gallery.savingZip'),
        download: (name: string) => k('run.gallery.download', { name }),
        otherFiles: (n: number) => (n === 1 ? k('run.gallery.otherFilesOne') : k('run.gallery.otherFilesMany', { count: n })),
        truncated: k('run.gallery.truncated'),
        savedFile: (name: string) => k('run.gallery.savedFile', { name }),
        savedZip: k('run.gallery.savedZip'),
        saveRefused: k('run.gallery.saveRefused'),
        saveFailed: k('run.gallery.saveFailed'),
        list: k('run.gallery.list'),
      },
      end: {
        completedTitle: k('run.end.completedTitle'),
        completedBody: k('run.end.completedBody'),
        /** Shown before the run's total: the figure alone says nothing. */
        totalTime: k('run.end.totalTime'),
        failedTitle: k('run.end.failedTitle'),
        failedAt: (title: string) => k('run.end.failedAt', { title }),
        needsInputTitle: k('run.end.needsInputTitle'),
        needsInputBody: k('run.end.needsInputBody'),
        stoppedTitle: k('run.end.stoppedTitle'),
        stoppedBody: k('run.end.stoppedBody'),
        noRun: k('run.end.noRun'),
        problem: k('run.end.problem'),
      },
    },
    resume: {
      none: (path: string) => k('resume.none', { path }),
      title: k('resume.title'),
      intro: k('resume.intro'),
      empty: k('resume.empty'),
      loading: k('resume.loading'),
      progress: (done: number, total: number) => k('resume.progress', { done, total }),
      upgrade: k('resume.upgrade'),
      openFailed: k('resume.openFailed'),
    },
    markdown: { label: k('markdown.label') },
  } as const;
}

export type Copy = ReturnType<typeof buildCopy>;

/** The flow's text in the language the app shows. */
export function useCopy(): Copy {
  const t = useT();
  return useMemo(() => buildCopy(t), [t]);
}

/** English only, for code outside the area that has not moved to the catalog yet. */
export const COPY: Copy = buildCopy(createTranslator('en'));
