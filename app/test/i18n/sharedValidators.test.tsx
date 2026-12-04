// @vitest-environment jsdom
/**
 * The shared project and folder validators answer in the language of the app (TASK-023, D-019):
 * `projectNameProblem` and `folderNameProblem` take an optional translator that defaults to English,
 * the main process passes its own, and each renderer caller passes the one of the app language.
 * The tests name no catalog key: Portuguese text is recognized as "not the English sentence".
 */
import '../renderer/setup.js';
import '@testing-library/jest-dom/vitest';

import { act, cleanup, render as renderScreen, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { createRef, type ReactElement } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { LanguageProvider } from '../../src/renderer/i18n/LanguageProvider.js';
import { EditableProjectTitle } from '../../src/renderer/screens/EditableProjectTitle.js';
import { IntakeScreen } from '../../src/renderer/newProject/IntakeScreen.js';
import { Projects } from '../../src/renderer/screens/Projects.js';
import { PROJECT_NAME_MAX_LENGTH, projectNameProblem } from '../../src/shared/api.js';
import { createTranslator } from '../../src/shared/i18n/index.js';
import { ptBR as ptOnboarding } from '../../src/shared/i18n/onboarding.js';
import { ptBR as ptProjects } from '../../src/shared/i18n/projects.js';
import { FOLDER_NAME_MAX_LENGTH, folderNameProblem, type ProjectFolder } from '../../src/shared/projectFolders.js';
import { environment, fakeBridge, installBridge, ok, project, workflowDefinition } from '../renderer/support.js';
import { githubMissing, intakeBridge } from '../renderer/newProjectSupport.js';

const pt = createTranslator('pt-BR');
const en = createTranslator('en');

const ENGLISH = {
  empty: 'A project needs a name.',
  long: `A name is at most ${PROJECT_NAME_MAX_LENGTH} characters.`,
  control: 'A name cannot contain control characters.',
  folderEmpty: 'A folder needs a name.',
  folderLong: `A folder name is at most ${FOLDER_NAME_MAX_LENGTH} characters.`,
  folderClash: 'A folder named “Docs” already exists here.',
};

const FOLDERS: readonly ProjectFolder[] = [{ id: 'docs', name: 'Docs', parentId: null, collapsed: false }];
const tooLong = 'x'.repeat(PROJECT_NAME_MAX_LENGTH + 1);
const folderTooLong = 'x'.repeat(FOLDER_NAME_MAX_LENGTH + 1);

/** Text the catalog translated: not the English sentence, not a raw key, no unfilled variable. */
function expectPortuguese(text: string | null, english: string) {
  expect(text).not.toBeNull();
  expect(text).not.toBe(english);
  expect(text).not.toMatch(/^[a-z]+(\.[A-Za-z]+)+$/);
  expect(text).not.toMatch(/\{\w+\}/);
}

describe('projectNameProblem takes an optional translator [spec:app-translation-completeness#S2]', () => {
  it('answers in Portuguese for each refusal, with the limit as a variable', () => {
    expectPortuguese(projectNameProblem('   ', pt), ENGLISH.empty);
    expectPortuguese(projectNameProblem(tooLong, pt), ENGLISH.long);
    expect(projectNameProblem(tooLong, pt)).toContain(String(PROJECT_NAME_MAX_LENGTH));
    expectPortuguese(projectNameProblem('a\u0001b', pt), ENGLISH.control);
  });

  it('returns today\'s English with no translator and with the English one [spec:app-translation-completeness#S5]', () => {
    expect(projectNameProblem('   ')).toBe(ENGLISH.empty);
    expect(projectNameProblem(tooLong)).toBe(ENGLISH.long);
    expect(projectNameProblem('a\u0001b')).toBe(ENGLISH.control);
    expect(projectNameProblem('   ', en)).toBe(ENGLISH.empty);
    expect(projectNameProblem('Fine name', pt)).toBeNull();
    expect(projectNameProblem('Fine name')).toBeNull();
  });
});

describe('folderNameProblem takes an optional translator [spec:app-translation-completeness#S2]', () => {
  it('answers in Portuguese for each refusal, keeping the clashing folder name as it is', () => {
    expectPortuguese(folderNameProblem(FOLDERS, '  ', null, null, pt), ENGLISH.folderEmpty);
    expectPortuguese(folderNameProblem(FOLDERS, folderTooLong, null, null, pt), ENGLISH.folderLong);
    expect(folderNameProblem(FOLDERS, folderTooLong, null, null, pt)).toContain(String(FOLDER_NAME_MAX_LENGTH));
    const clash = folderNameProblem(FOLDERS, 'docs', null, null, pt);
    expectPortuguese(clash, ENGLISH.folderClash);
    expect(clash).toContain('Docs');
  });

  it('returns today\'s English with no translator and with the English one [spec:app-translation-completeness#S5]', () => {
    expect(folderNameProblem(FOLDERS, '  ', null)).toBe(ENGLISH.folderEmpty);
    expect(folderNameProblem(FOLDERS, folderTooLong, null)).toBe(ENGLISH.folderLong);
    expect(folderNameProblem(FOLDERS, 'docs', null)).toBe(ENGLISH.folderClash);
    expect(folderNameProblem(FOLDERS, 'docs', null, null, en)).toBe(ENGLISH.folderClash);
    expect(folderNameProblem(FOLDERS, 'docs', null, 'docs', pt)).toBeNull();
  });
});

describe('each renderer caller passes the translator [spec:app-interface-translation#S2]', () => {
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  function inPortuguese(ui: ReactElement) {
    const state = { choice: 'pt-BR', resolved: 'pt-BR', systemLanguage: 'pt-BR', regionalLocale: 'en-US', enabled: true } as const;
    return renderScreen(
      <LanguageProvider initial={state} subscribe={() => () => undefined}>
        {ui}
      </LanguageProvider>,
    );
  }

  it('IntakeScreen shows the Portuguese name problem', async () => {
    const user = userEvent.setup();
    installBridge(intakeBridge(githubMissing));
    inPortuguese(<IntakeScreen definition={workflowDefinition()} onBack={vi.fn()} onStarted={vi.fn()} onOpenIntegrations={vi.fn()} />);
    const field = screen.getByLabelText(ptOnboarding['onboarding.newProject.intake.name.label']);
    await user.type(field, 'a');
    await user.clear(field);
    await user.type(field, 'a\u0001b');
    const shown = field.getAttribute('aria-describedby')!;
    await waitFor(() => expect(field).toHaveAttribute('aria-invalid', 'true'));
    expectPortuguese(document.getElementById(shown)!.textContent, ENGLISH.control);
  });

  it('EditableProjectTitle shows the Portuguese name problem', async () => {
    const user = userEvent.setup();
    installBridge(fakeBridge());
    inPortuguese(
      <EditableProjectTitle
        projectId="p1"
        folderName="acme-site"
        storedName="Loja"
        onRenamed={vi.fn()}
        headingId="h"
        headingRef={createRef<HTMLHeadingElement>()}
        suffix={null}
      />,
    );
    await user.click(within(screen.getByRole('heading', { level: 2 })).getByRole('button'));
    const field = screen.getByRole('textbox');
    await user.clear(field);
    await user.paste('a\u0001b');
    const message = await screen.findByText((text) => text !== '' && text.length > 10 && /[\u0000-\u001f]|nome/i.test(text) && !text.includes(ENGLISH.control));
    expect(message).toBeInTheDocument();
    expect(screen.queryByText(ENGLISH.control)).not.toBeInTheDocument();
  });

  it('the Projects folder dialog shows the Portuguese folder problem', async () => {
    const user = userEvent.setup();
    installBridge(
      fakeBridge({
        listProjects: vi.fn(() => Promise.resolve(ok({ current: '2.48.0', projects: [project({ project_id: 'p1', path: '/repo/a' })] }))),
        projectFolders: vi.fn(() => Promise.resolve({ folders: [...FOLDERS], membership: {} })),
      }),
    );
    await act(async () => {
      inPortuguese(<Projects environment={environment()} />);
    });
    const open = await screen.findByRole('button', { name: ptProjects['projects.list.newFolder'] });
    await waitFor(() => expect(open).toBeEnabled());
    await user.click(open);
    await user.type(await screen.findByLabelText(ptProjects['projects.folders.name']), 'docs');
    const dialog = await screen.findByRole('dialog');
    await waitFor(() => expect(dialog.textContent).toContain('Docs'));
    expect(within(dialog).queryByText(ENGLISH.folderClash)).not.toBeInTheDocument();
    expect(dialog.textContent).not.toMatch(/already exists/);
  });
});
