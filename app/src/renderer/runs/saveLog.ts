/** **Download log**: main composes the file and asks where; here only the outcome is said. */

import type { WorkflowSaveAnswer } from '../../shared/api.js';
import type { Translate } from '../../shared/i18n/index.js';
import { toastInfo, toastRefusal } from '../toasts.js';

async function said(t: Translate, save: () => Promise<WorkflowSaveAnswer>): Promise<void> {
  try {
    const answer = await save();
    if (answer.saved) toastInfo(t('runs.log.saved'), 'run-log');
    else if (!answer.cancelled) toastRefusal(t('runs.log.failed'), answer.message ?? '', 'run-log');
  } catch (error) {
    toastRefusal(t('runs.log.failed'), String(error), 'run-log');
  }
}

export const saveRunLog = (t: Translate, path: string, workflow?: string, runId?: string): Promise<void> => said(t, () => window.devteam.saveRunLog(path, workflow, runId));

export const saveCheckLog = (t: Translate, checkId: string): Promise<void> => said(t, () => window.devteam.saveCheckLog(checkId));
