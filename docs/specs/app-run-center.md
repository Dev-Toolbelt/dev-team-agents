---
status: approved
touches: [backend, frontend]
depends_on: [app-tools]
ai: false
---

## Spec — Run center: runs in the background, run history, run queue and the project Library (desktop app)

### User Story
As an agency user of the desktop app, I want to minimize a running tool or Static site run, keep working anywhere in the app, tell several runs of the same tool apart, have a run on a busy project start on its own when the project is free, find every past run and what it produced, and see in each project what the tools wrote for it, so that I can run several client jobs at once without babysitting a screen or losing track of results.

### Context
The approved plan `docs/development/plan-app-run-center.md` (decisions D2–D5) scopes this feature; ADR-0094 records the run history kept by the CLI and the queue kept by the app. Visual reference: the approved boards **A — Barra de status + painel**, **Execuções — histórico** and **Detalhe de uma execução** on the design canvas listed in the plan's Visual reference; where a board is simpler than the plan, the plan wins. UI copy is quoted in Portuguese as the boards show it, with the English label in parentheses on first use. The polish scenarios (S50–S54) are the plan's baseline; the `ui-ux-designer` audit in `docs/design/app-run-center.md` may confirm, cut or extend them, and each change lands in the Amendment Log below.

Run states used below: **running**, **waiting** (paused on an approval), **queued**, **not started** (a queued run whose checks failed when its turn came), and **ended** (Concluída, Falhou, Cancelada, Interrompida, or Aguardando você for a run that stopped waiting for the user and is no longer live in the app). A run is **unseen** when it ended and the user has not opened its detail since.

### Links
- **PRD rules**: none — no PRD (development layout)
- **Contract**: `docs/specs/app-run-center-contract.md` (the spec-gate Gate Rule fires: `touches` has two layers and the CLI gains history reads)
- **Flow**: `docs/design/app-run-center.md`

### Acceptance Criteria

#### Run surface: status bar segment and panel

**Scenario S1: The Execuções segment in the status bar**
- Given at least one run is running, waiting, queued, not started or unseen
- When the user is on any screen, in any tab of the workspace strip
- Then the status bar shows an **Execuções** (en **Runs**) segment on its right side with the count of running runs ("2 em andamento"), of waiting runs ("1 aguardando você", highlighted), of queued runs ("1 na fila"), and a mark for ended runs not yet opened; a part whose count is zero is not shown

**Scenario S2: The segment is hidden when there is nothing to show**
- Given no run is running, waiting, queued, not started or unseen
- When the user looks at the status bar
- Then no **Execuções** segment is shown

**Scenario S3: Opening and closing the run panel**
- Given the **Execuções** segment is shown
- When the user clicks it or presses `Cmd+J` (macOS) / `Ctrl+J` (Windows, Linux)
- Then a panel opens anchored at the bottom right, above the status bar, titled **Execuções** with the total ("· 5 no total"), holding one card per run; the same click or shortcut, `Esc`, a click outside the panel or its collapse chevron closes it, and its footer link **Ver todas as execuções** opens the Execuções screen

**Scenario S4: Card content**
- Given the run panel is open
- When the user reads a card
- Then it shows the tool icon, the run's label (S12), the destination ("Projeto: <name>" or **Sem projeto**, en **No project**), a state chip (Aguardando você, Em andamento, Na fila, Não iniciou, Concluída, Falhou, Cancelada), a state line (the current step, the queue line of S18, or how long ago it ended), and for a running run the step count ("Etapa 3 de 5"), a progress bar and the elapsed time; the run folder's path is not on the card

**Scenario S5: Card order**
- Given runs in several states
- When the panel lists them
- Then waiting runs come first, then running, then queued, then not started, then unseen ended runs; within a state, the most recent first

**Scenario S6: Card actions per state**
- Given a card in the run panel
- When the user looks at its actions
- Then a running card offers **Detalhes** (en **Details**; opens the run's own tab) and **Cancelar** (stops the run after the same confirmation the run screen asks today); a waiting card also shows "Aguardando sua aprovação" with a button that opens the approval step (for the Static site layout choice, **Revisar layout**); a queued card offers the actions of S18; a not-started card those of S23; an ended card offers **Ver resultado** (opens the run's tab) and **Dispensar** (removes the card); opening a run's detail also removes its ended card

**Scenario S7: Two runs of the same tool with no project**
- Given a Design System run with no project is running
- When the user starts another Design System run with no project
- Then both run at the same time, each has its own card with its own label, and each card opens its own run detail, from any screen

**Scenario S8: Unseen cards do not survive a restart**
- Given the panel holds unseen ended cards
- When the app is quit and opened again
- Then the panel holds no ended cards, and those runs are found in the Histórico (S31)

#### Minimize

**Scenario S9: Minimizing a run**
- Given a run's detail is on screen, running or waiting
- When the user presses **Minimizar** (en **Minimize**), closes the run's tab or opens another section or tab
- Then the run continues and its card is in the run panel; **Minimizar** closes the run's tab, returns to the screen the user came from and opens the panel

**Scenario S10: Starting a run**
- Given a tool intake or the Static site intake with every check passing and the project free
- When the user presses **Iniciar** (en **Start**)
- Then the run starts and the intake's tab becomes the run's tab, in the same position

**Scenario S11: An intake keeps what it holds until its tab closes**
- Given a tool intake or the Static site intake with files, a label, a destination, an AI tool or options already set, and nothing started
- When the user shows another tab and later opens the same tool (or Static site) again
- Then its tab is shown with the same content; closing the tab asks first and discards it, an untouched intake closes at once, starting or queueing the run ends it, quitting the app discards it, and each tool and Static site have their own tab

#### Run labels

**Scenario S12: Default label**
- Given a tool intake with at least one client file
- When the user leaves **Nome desta execução** (en **Name this run**) empty
- Then the run's label is "<Tool> · <first input file name>" (for example "Design System · acme-logo.png"); a Static site run's label is "Site estático · <project name>"

**Scenario S13: Naming a run**
- Given the optional **Nome desta execução** field under the client files in the intake
- When the user types a name
- Then the run's label is that name, trimmed; the field accepts at most 80 characters and no line breaks; a field left blank or with spaces only falls back to S12

**Scenario S14: Same label twice**
- Given a run labelled "Design System · acme-logo.png" is running, waiting, queued, not started or unseen
- When the user starts or queues another run whose label would be the same
- Then the new run's label is "Design System · acme-logo.png (2)", then " (3)" for a third, and that label, suffix included, is the one shown in every place S15 lists for the life of the run and afterwards in the Histórico

**Scenario S15: Where the label appears**
- Given a run with a label
- When the run shows anywhere
- Then the label is on its panel card, its Em andamento card, its Histórico row, its run detail header and **Entradas usadas**, its native notifications, its toasts, the queue line of a run waiting for it, and the quit confirmation

#### Queue for a busy project

**Scenario S16: Intake on a busy project**
- Given the user chose **In a project** for a tool and that project holds a running or waiting run, and every other check passes
- When the destination is shown
- Then the destination summary says "Projeto ocupado por '<label>' — esta execução entra na fila" (en "Project busy with '<label>' — this run will be queued"), where `<label>` is the blocking run's label or "uma execução iniciada fora do app" (en "a run started outside the app"), and the start button reads **Colocar na fila** (en **Add to queue**) instead of **Iniciar**

**Scenario S17: Queueing a run**
- Given the intake of S16
- When the user presses **Colocar na fila**
- Then nothing runs yet, the app returns to the screen the user came from, and the run panel opens on the new queued card

**Scenario S18: The queued card**
- Given a queued run
- When its card shows in the run panel or under Em andamento
- Then it shows a clock icon, its label, its project, the line "Na fila: aguardando '<label>' liberar o projeto <name>" (en "Queued: waiting for '<label>' to free project <name>"), where `<label>` is the blocking run's label (or "uma execução iniciada fora do app") and `<name>` the project's display name, its position when the project has more than one queued run ("2º na fila"), and how long it has waited ("na fila há 3 min") instead of a progress bar and elapsed time; its actions are **Ver o que está rodando** (opens the blocking run's detail; not offered when the blocker was started outside the app) and **Remover da fila**

**Scenario S19: Only a busy project queues**
- Given a tool run **In a project**
- When the start checks fail for any reason other than the project being busy (no AI tool, a missing input, a project not set up), alone or together with it
- Then the run is refused as before, with the failing check shown, and it is not queued

**Scenario S20: Runs that never queue**
- Given a tool run with no project, or a Static site run
- When the user starts it
- Then it starts at once in its own new folder, never queued, whatever else is running

**Scenario S21: A queued run starts on its own**
- Given a queued run is first in its project's queue
- When the run holding the project ends (Concluída, Falhou or Cancelada)
- Then the app runs every start check again and, when all pass, starts the queued run: its card becomes running, a toast says it started (no native notification), and the next queued run of that project now waits for it

**Scenario S22: The blocker waits on an approval or runs outside the app**
- Given a queued run's project is held by a run waiting on an approval, or by a run started outside the app (the CLI or another app window)
- When the blocker is still waiting or running
- Then the queued run stays queued; once a blocker started outside the app ends, the queued run starts within about 15 seconds

**Scenario S23: A queued run that cannot start**
- Given a queued run reaches the head of its queue and the project is free
- When a start check now fails (an input file was moved, the AI tool is no longer set up, the project was unbound)
- Then the run does not start, its card shows **Não iniciou** (en **Did not start**) with the failing check in plain words and the actions **Tentar de novo** (runs the checks again: starts it when all pass, queues it again at the end when only the project is busy, otherwise keeps **Não iniciou** with the new reason) and **Remover**; the next queued run of that project is tried right away

**Scenario S24: Queue order**
- Given two runs queued on the same project, and one queued on another project
- When the projects free up
- Then each project's queue starts its runs one at a time in the order they were queued, each waiting for the previous to end; a queue never waits for another project; queued runs cannot be reordered

**Scenario S25: Removing a queued run**
- Given a queued run
- When the user chooses **Remover da fila** and confirms the dialog
- Then the run leaves the queue and the run surfaces, nothing of it ran, it never appears in the Histórico, and the remaining queued runs keep their order with updated positions; dismissing the dialog keeps the run queued

**Scenario S26: Quitting with runs and a queue**
- Given runs are running or waiting and others are queued
- When the user quits the app
- Then the quit confirmation lists the running and waiting runs and, separately, the queued runs, by label; confirming stops the running ones (they show as **Interrompida** in the Histórico, and a waiting one as **Aguardando você**, S32) and drops the queue (queued runs appear nowhere after a restart); cancelling keeps everything as it was

#### Execuções screen

**Scenario S27: The Execuções section**
- Given the sidebar of any tab (ADR-0124)
- When the user selects the item at its foot
- Then **Execuções** (en **Runs**) sits at the foot of the sidebar, after the project and extension groups; it opens in the one **Runs** tab, filtered by the project when selected from a project tab (clearable) and unfiltered otherwise, and its screen opens with the line "O que está rodando agora e tudo o que já rodou neste computador, inclusive as execuções iniciadas pela CLI.", an **Em andamento** (en **In progress**) section with its count, and a **Histórico** (en **History**) section

**Scenario S28: Em andamento**
- Given runs that are running, waiting, queued or not started
- When the user opens the Execuções screen
- Then **Em andamento** lists them as cards larger than the panel's, with the content and actions of S4, S6, S18 and S23, in the order of S5 without the ended runs

**Scenario S29: Start cards**
- Given the Execuções screen, with or without runs, and with any filter
- When the user looks at it
- Then it always shows start cards for **Logo Kit**, **SEO Guide**, **Design System** and **Site estático**, each saying what the user gets (S50), and choosing one opens its intake

**Scenario S30: Histórico rows**
- Given ended runs on this machine
- When the user looks at the Histórico
- Then rows are grouped by day (Hoje, Ontem, then the date, as "3 de dez."), newest first, with the line "Mostrando N execuções, da mais recente para a mais antiga"; each row shows the tool icon, the label, the project or **Sem projeto**, the AI tool, the status (**Concluída**, **Falhou**, **Cancelada**, **Interrompida**, **Aguardando você** in amber), the start time, the duration and the number of files produced, plus a **via CLI** badge when the run was not started by the app; a **Falhou** row notes the failed step ("falhou na etapa 2: <step name>") an **Interrompida** row notes why when it is known ("o app foi fechado durante a execução"), and an **Aguardando você** row notes what it waits for (the layout approval, or the decision a step asked)

**Scenario S31: The Histórico survives a restart**
- Given runs ended, with a project and with no project, started from the app and from the CLI
- When the app is quit and opened again
- Then every one of them is in the Histórico with its label and status, and a CLI-started one carries **via CLI**

**Scenario S32: Statuses**
- Given a run ended
- When its Histórico row shows its status
- Then a run that finished every step is **Concluída**, one whose step failed is **Falhou**, one the user stopped is **Cancelada**, one that stopped waiting for the user (the Static site layout approval, or a decision a step asked) and is no longer live in the app, including one waiting when the app quit, is **Aguardando você**, and any other run that ended without its end being recorded, including a run stopped because the app quit while it was running, is **Interrompida**

**Scenario S33: Row actions**
- Given a Histórico row
- When the user looks at its actions
- Then it offers **Detalhes** (en **Details**; opens the run's tab) and, for a tool run, **Executar novamente** (S43); a Static site run offers **Retomar** (en **Resume**) instead, only while it can be resumed, and never **Executar novamente**; an **Aguardando você** row of a run in a project offers **Retomar** when the run can be resumed, which continues it in the app at the step that waits for the user; a run with no project never offers **Retomar**, in any status, and offers **Executar novamente** (S43) instead, as app-tools S20 defines; a run with no project also offers **Baixar .zip** and **Mostrar na pasta**, with the same rules as app-tools S16 and S21; every row's menu also offers **Baixar log** (S40)

**Scenario S34: Searching and filtering**
- Given the Histórico
- When the user types in **Buscar por nome**, picks a **Projeto** (Todos os projetos, Sem projeto, or a project that appears in the history), a **Período** (Qualquer data, Hoje, Ontem, Últimos 7 dias), a **Ferramenta** chip (Todas, Design System, Logo Kit, SEO Guide, Site estático) or a **Status** chip (Todos, Concluída, Falhou, Cancelada, Interrompida, Aguardando você)
- Then only runs matching all of them show, the search matching any part of the label regardless of case; one chip is active per chip group; the search and every filter apply to the whole history on this machine, so a matching run not yet loaded is found, and **Carregar mais** (S36) pages through the matching runs only

**Scenario S35: No match**
- Given filters that match no run
- When the Histórico is shown
- Then it says "Nenhuma execução encontrada com esses filtros." instead of rows

**Scenario S36: Loading more**
- Given more runs match than the first page shows
- When the user presses **Carregar mais** (en **Load more**)
- Then the next older matching runs are added under the shown ones, in the same day groups; the button is not shown once every matching run is listed

**Scenario S37: What never appears in the Histórico**
- Given queued runs that were removed, dropped by a quit, or never started (**Não iniciou**)
- When the user looks at the Histórico
- Then none of them appears, because none of them ran

#### Run detail

**Scenario S38: Opening a run's detail**
- Given a run in any state
- When the user opens it from a panel card, an Em andamento card, a Histórico row, a toast's **Ver resultado**, or **Resume a workflow…**
- Then its detail opens in the run's own tab, one per run, while the Execuções tab keeps showing the list

**Scenario S39: Detail header**
- Given a run's detail
- When the user reads its header
- Then it shows the tool icon, the label, the status, **via app** or **via CLI**, the tool, the project as a link that opens it (or **Sem projeto**), start, end and duration (start and elapsed time while running), and the actions **Executar de novo com os mesmos arquivos** (S43, for an ended tool run; an ended Static site run shows **Retomar** instead, only while it can be resumed) and **Ver na Biblioteca do projeto** (S49, when the run has a project), and **Baixar log** (S40)

**Scenario S40: Detail sections**
- Given an ended run's detail
- When the user reads it
- Then it shows, in this order, **O que foi feito** (a plain summary of what the run did), **Arquivos produzidos** with their count as a gallery of previews, each file with **Abrir** and **Mostrar na pasta**, and **Atividade** folded behind **Ver detalhes** / **Ocultar detalhes**; beside them, **Etapas** (each step with its state and time, and the total) and **Entradas usadas** (input file names, the project, the run's name and the AI tool)
- And **Baixar log** (an ended or failed run, and a start that died before it named a run) writes one text file of the run: its events and stderr as the app holds them, with `workflow status`. The home folder reads `~`, secret-shaped text is redacted, other user names read `<user>`, and lines dropped for the size limit are stated. A warning says the file can still hold client data. The app keeps up to 5,000 lines and 1,000,000 characters per run while it is open; after that only what the CLI recorded (300 events per step) is in the file. Check logs are lost when the app closes.
- And the file is written only when the user asks, to a path the user picks; nothing is sent anywhere

**Scenario S41: A live run's detail**
- Given a running or waiting run's detail
- When the run progresses
- Then the steps, the progress header ("Etapa 3 de 5") and the activity update as they happen, **Minimizar** and **Parar** stay visible while the page scrolls, **Atividade** starts folded, and a waiting run shows its approval step where the user approves as today

**Scenario S42: A past run's detail is read-only**
- Given an ended run, including one started from the CLI and one that ended before the last app restart
- When the user opens its detail
- Then every section of S40 shows from what was recorded, with no stop, approval or step action, and the files it produced can be opened and shown in their folder while they exist

**Scenario S43: Running again with the same files**
- Given an ended tool run
- When the user chooses **Executar de novo com os mesmos arquivos** in its detail or **Executar novamente** in its row
- Then nothing starts: the tool's intake opens filled in with the same client files, destination, AI tool and options, and a default label (S12); a client file that is no longer where it was is marked missing and blocks Start until the user replaces or removes it; Start (or **Colocar na fila**, S16) makes a new run and the earlier run stays in the Histórico

**Scenario S44: The failed-run variant**
- Given a run that **Falhou**
- When the user opens its detail
- Then the top says, in plain words, why it failed and at which step; that step shows as failed with an alert icon and the later steps as **Não executada**; the main action is **Executar novamente** with the same inputs (S43) for a tool run, or **Retomar** for a Static site run that can be resumed; a run that is **Aguardando você** in the Histórico opens with what it waits for at the top and, for a run in a project that can be resumed, **Retomar** as its main action with no **Executar novamente**; a run with no project never shows **Retomar** and shows **Executar novamente** (S43) instead, and when such a run is **Aguardando você** its waiting alert at the top carries the text "Esta execução parou para pedir a sua aprovação, e uma execução de ferramenta não pode ser retomada. Execute de novo para recomeçar." (or, when it stopped on a decision, "Esta execução parou porque uma etapa pediu uma decisão, e uma execução de ferramenta não pode ser retomada. Execute de novo para recomeçar.") and **Executar novamente** (S43) as the alert's action, disabled with the S46 line when the run folder is gone; **Arquivos produzidos** lists only what was written before the failure and may be empty; **Atividade** shows open below
- And a run that never started (its start died before it named a run) shows no **Retomar** and does not say that work was done; **Baixar log** is offered for it when a log exists

**Scenario S45: Entradas usadas shows names only**
- Given any run's detail
- When the user reads **Entradas usadas**
- Then each client file appears by its file name and type, never by its full path on disk, and no file content is shown there

**Scenario S46: Files of a past run that were moved**
- Given an ended run whose produced file, or whose run folder with no project, was moved or deleted since
- When the user opens its detail or its Histórico row
- Then that file shows **Não encontrado** (en **Not found**) and keeps **Abrir** and **Mostrar na pasta** visible but disabled, and **Baixar .zip** and **Mostrar na pasta** of a missing run folder are unavailable with a line saying the folder is gone; nothing else in the detail changes

**Scenario S62: Answers before the run**
- Given a tool run whose record holds the pre-run check (ADR-0120): at least one question, or a run that skipped the check
- When the user opens its detail, live or past
- Then below **Atividade** it shows a section **Respostas antes da execução** (en **Answers before the run**), folded behind **Ver respostas** / **Ocultar respostas** and announced as expanded or collapsed; a line under its title says **Verificada N vezes antes de executar** (en "Checked N times before running") when the check cleared, **Executada com dúvidas em aberto** (en "Ran with open questions") when the user ran anyway at the cap, or **Executada sem verificar** (en "Ran without checking") when the check was skipped, and a skipped run shows no list; each question is a numbered list item followed by the answer the run used, which is the user's own text, or the recommendation marked **Recomendação usada** (en **Recommendation used**) when the question took it, or **Sem resposta** (en **No answer**) when it had neither; everything is shown as plain text, with no Markdown rendering; a run with no recorded check, or a check that cleared with no questions, shows no such section

#### Biblioteca section

**Scenario S47: The section is always in the project's menu**
- Given a project, with or without outputs
- When the user looks at the sidebar of its tab
- Then **Biblioteca** (en **Library**) is listed in the Project group; it is never hidden, so its place does not change with the outputs. While the outputs are being read, its page shows "Lendo os arquivos…" (en "Reading the files…")

**Scenario S48: An empty project shows an empty state**
- Given a project with no output from a tool or the Static site workflow
- When the user opens its **Biblioteca** section
- Then the page shows the heading and the line "Este projeto ainda não tem arquivos gerados." (en "This project has no generated files yet."), and no list

**Scenario S49: Section content**
- Given the **Biblioteca** section is open
- When the user reads it
- Then the current outputs are grouped by source (**Logo kit**, **Guia de SEO**, **Design system**, **Briefing**, and the Static site steps: brand guide, content map, layouts, prototype, social share image), each item with its name, type, when it was produced, a link to the run that produced it (opening that run's detail; absent when that run is not in the Histórico), **Abrir** and **Mostrar na pasta**; images and the prototype show thumbnails; an item whose file was moved or deleted shows **Não encontrado** instead of disappearing, with **Abrir** and **Mostrar na pasta** visible but disabled, as in S46; a run detail's **Ver na Biblioteca do projeto** opens this section; when a run on the project ends, the list is read again and updates in place

#### Polish (baseline for the design audit)

**Scenario S50: Tools menu says what each tool gives**
- Given the **Ferramentas** (en **Tools**) menu
- When the user opens it
- Then each item shows, under the tool's name, one line on what the user gets (Logo Kit: "SVG, variações e paleta"), and the same lines appear on the start cards of S29

**Scenario S51: Intake files**
- Given a tool intake or the Static site intake
- When the user adds client files through the existing file picker
- Then image files show as thumbnails, other files by name and type, and the **Mais configurações** summary of app-tools S3 stays as it is

**Scenario S52: Results first on success**
- Given a tool run that ended **Concluída**
- When its detail shows its files
- Then the results come before the activity: a Logo Kit shows its logo variants as a grid, a Design System its color swatches, an SEO Guide the guide's headings

**Scenario S53: Approvals reach the user**
- Given a Static site run reaches the layout choice
- When the app window is not focused
- Then a native notification says that run (by label) is waiting for the user's approval, and its card in the panel and under Em andamento shows it as waiting

**Scenario S54: Completion notice**
- Given a run ends while its detail is not on screen
- When it ends (Concluída, Falhou or Cancelada)
- Then one toast names it by label with **Ver resultado**, and the native notification, when the app sends one, carries the label

**Scenario S55: Announcements and motion**
- Given a screen reader is on, or the system asks for reduced motion
- When runs change state
- Then a run ending, failing, waiting on an approval, starting from the queue or not starting is announced once, politely, and individual steps are not announced; with reduced motion, the spinner, progress and panel do not animate

#### CLI and compatibility

**Scenario S56: Labelling a run from the CLI**
- Given a CLI user running `devteam workflow run` with `--label <text>`
- When the label has at most 80 characters and no control characters
- Then the run carries that label in its record and in the history; a longer label or one with control characters is refused with a message and nothing runs; a run with no label is shown with the app's default (S12)

**Scenario S57: Listing the history from the CLI**
- Given runs started from the app and from the CLI, in projects and with no project
- When a CLI user runs `devteam workflow history`
- Then every run that started on this machine is listed newest first with its label, workflow or tool, project or run folder, AI tool, who started it (app or CLI), start, end and status, a run whose start was recorded with no end and no live run being reported as interrupted; `--path` limits the list to one project or run folder

**Scenario S58: History is kept**
- Given runs in the history
- When devteam is updated, a health check runs, or any devteam command runs
- Then no history entry and no kept run record is deleted or rotated, and the history holds no client file path, option value or file content

**Scenario S59: A newer app with an older devteam**
- Given the installed devteam does not offer the run history
- When the user uses the app
- Then queueing, labels and the run surfaces work for this app session, the **Histórico** shows this session's ended runs with a notice that the full history needs a devteam update, the **Biblioteca** section stays in the menu and shows the read error with a **Tentar de novo** (en **Try again**) button rather than hiding, and nothing fails

**Scenario S60: Interface language**
- Given the app language is Portuguese, then English
- When the user opens the status bar segment, the run panel, the Execuções screen, a run detail, the queue texts, the quit confirmation and the **Biblioteca** section
- Then every new text shows in that language, and the file-location action reads **Mostrar na pasta** in Portuguese on every platform

**Scenario S61: A run started outside the app while it runs**
- Given a run started from the CLI (or another app window) is still running
- When the user looks at the run panel, **Em andamento** and the **Histórico**
- Then it appears in none of them, except as the blocking run named by a queued run's line (S18); once it ends, it appears in the **Histórico** with **via CLI** like any other ended run

### Out of Scope
- Adding client files by dragging them onto the intake: files are added through the existing picker only
- Two runs in the same project folder at the same time; the queue sits in front of the one-run-per-project rule
- Reordering a project's queue; keeping the queue across a quit or restart
- Runs that outlive the app: quitting stops every run and drops the queue
- Deleting run folders, kept run records or history entries, from the app or the CLI
- Earlier numbered versions (`-v<N>`) of an output in the **Biblioteca** section: current outputs only
- Runs that ended before this feature shipped: the history starts with the first run after the update
- New tools or new Static site steps, and any change to what a tool writes
- Minimizing the app window itself (OS-level minimize)
- Any change to bind, sync, unbind, doctor, migrate, installers, the render engine, hooks, agents, commands or skills

### Dependencies
- **Depends on**: `app-tools` (the tools, their intake and run screens, and the run with no project)
- **Blocks**: none

### Amendment Log
- 2026-12-05 | product-analyst | drafted from the approved plan (D2 Biblioteca, D3 option A, D4 CLI history, D5 automatic queue) and the approved boards | plan step 1
- 2026-12-05 | product-analyst | user decisions recorded: search and filters cover the whole history (S34); Run again opens the filled-in intake (S43); a Static site run offers **Retomar** only, never Run again (S33, S39, S44); a CLI-started run shows only once it ends (S61 added); spec approved | user answered the four Open Decisions and approved the spec
- 2026-12-05 | product-analyst | D7: new Histórico status **Aguardando você** (amber) for a run that stopped waiting for the user and is no longer live, with **Retomar** when resumable; Context, S26, S30, S32, S33, S34 status chips and S44 updated | user decision D7
- 2026-12-05 | product-analyst | S51: files are added through the existing picker only; drag-and-drop moved to Out of Scope | user decision: drag-and-drop is out of scope
- 2026-12-05 | product-analyst | S33, S44: **Retomar** applies only to resumable runs in a project; a run with no project never offers it and offers **Executar novamente** instead | consistency with app-tools S20 and ADR-0092
- 2026-12-05 | product-analyst | S46 (and S49 to match): a **Não encontrado** file keeps **Abrir** and **Mostrar na pasta** visible but disabled | user approved the prototype showing them disabled
- 2026-12-17 | qa-specialist | S44: a waiting tool run with no project now carries **Executar novamente** inside its waiting alert, with text saying a tool run cannot be resumed and to run it again | the old text said Retomar with no action, which a run with no project never offers (ADR-0092 § 4)
- 2026-12-17 | frontend-developer | run detail shows the pre-run answers (ADR-0120) | approved plan plan-tool-pre-run-clarification.md step 13

- 2026-12-24 | frontend-developer | S27, S29: Runs opens in its own tab, filtered by the project it was opened from; the start cards are always shown (ADR-0124 amendment) | user-approved navigation adjustments
- 2026-12-30 | technical-writer | S33, S39, S40 (log and privacy line), S44 (never-started run, no Retomar) updated for Download log | What changed in branch fix/tool-runs-without-git

- 2026-12-30 | frontend-developer | S6, S9, S10, S11, S33, S38: intakes and runs open in tabs of their own; both run buttons read **Detalhes** (ADR-0124 amendment) | the user asked for it

---
Review the criteria above — tell me if anything needs to change before this becomes a sprint task.
