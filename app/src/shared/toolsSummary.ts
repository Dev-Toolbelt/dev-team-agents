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
  /** `binDir` is present only when the title carries the PATH notice: the full directory, for copying. */
  | { readonly kind: 'installed'; readonly title: string; readonly binDir?: string }
  | { readonly kind: 'problem'; readonly title: string; readonly detail: string };

function names(tools: readonly ToolRecord[]): string {
  return tools.map((tool) => tool.name).join(', ');
}

/** The bin directory the user still has to add to PATH, or `null` when it is there or unknown. */
export function offPathBinDir(report: ToolsReport): string | null {
  return report.on_path === false && report.bin_dir !== '' ? report.bin_dir : null;
}

/** The last segment of a directory, either separator, trailing ones ignored; the whole text when it has none. */
export function folderName(dir: string): string {
  const trimmed = dir.replace(/[\\/]+$/, '');
  const name = trimmed.slice(Math.max(trimmed.lastIndexOf('/'), trimmed.lastIndexOf('\\')) + 1);
  return name === '' ? dir : name;
}

/** How many tools the PATH notice speaks of: those this install put in the bin directory or found there, at least one. */
export function pathNoticeCount(report: ToolsReport): number {
  return Math.max(1, report.tools.filter((tool) => tool.status === 'installed' || tool.status === 'present').length);
}

/** The PATH notice: the folder's name only, worded for one tool or several. */
export function addToPathText(t: Translate, dir: string, count: number): string {
  return t('shell.tools.addToPath', { dir: folderName(dir), count });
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
    const onPath = dir === null ? '' : ` ${addToPathText(t, dir, installed.length)}`;
    return {
      kind: 'installed',
      title: `${t('shell.tools.installed', { names: names(installed) })}${onPath}`,
      ...(dir === null ? {} : { binDir: dir }),
    };
  }
  return { kind: 'quiet' };
}
