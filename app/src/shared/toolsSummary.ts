/**
 * How a `tools install` answer is reported (ADR-0060). Pure, so the wording is tested without a
 * renderer. The CLI exits 0 when a tool fails, so "the command succeeded" and "every tool is in
 * place" are different questions and this is where they are told apart.
 *
 * Used by the renderer's toasts only, so it takes a translator; without one it words the answer in English.
 */

import type { ToolRecord, ToolsReport } from './api.js';
import { createTranslator, type Translate } from './i18n/index.js';

export type ToolsOutcome =
  /** Nothing was missing, or the install was switched off: nothing worth a toast. */
  | { readonly kind: 'quiet' }
  | { readonly kind: 'installed'; readonly title: string }
  | { readonly kind: 'problem'; readonly title: string; readonly detail: string };

function names(tools: readonly ToolRecord[]): string {
  return tools.map((tool) => tool.name).join(', ');
}

/** The bin directory the user still has to add to PATH, or `null` when it is there or unknown. */
export function offPathBinDir(report: ToolsReport): string | null {
  return report.on_path === false ? report.bin_dir : null;
}

export function summarizeTools(report: ToolsReport, t: Translate = createTranslator('en')): ToolsOutcome {
  const installed = report.tools.filter((tool) => tool.status === 'installed');
  const failed = report.tools.filter((tool) => tool.status === 'failed');
  const skipped = report.tools.filter((tool) => tool.status === 'skipped');

  if (failed.length > 0 || skipped.length > 0) {
    // The tool name, its status word and its reason come from the CLI as received.
    const lines = [...failed, ...skipped].map(
      (tool) => `${tool.name} (${tool.status}): ${tool.reason ?? t('shell.tools.noReason')}`,
    );
    const title =
      failed.length > 0
        ? t(failed.length === 1 ? 'shell.tools.failedOne' : 'shell.tools.failedMany', { count: failed.length })
        : t(skipped.length === 1 ? 'shell.tools.skippedOne' : 'shell.tools.skippedMany', { count: skipped.length });
    return { kind: 'problem', title, detail: lines.join('\n') };
  }
  if (installed.length > 0) {
    const dir = offPathBinDir(report);
    const onPath = dir === null ? '' : ` ${t('shell.tools.addToPath', { dir })}`;
    return { kind: 'installed', title: `${t('shell.tools.installed', { names: names(installed) })}${onPath}` };
  }
  return { kind: 'quiet' };
}
