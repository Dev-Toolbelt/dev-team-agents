# Design spec: runs in the background, run history and project outputs (desktop app)

**Status:** Decisions closed 2026-12-05 (§ 17). For the `frontend-developer` steps 6, 7 and 8 of
[`plan-app-run-center`](../development/plan-app-run-center.md). Approved visual reference: the three
canvas boards (https://claude.ai/artifact/Pe36EWPwFWS6B8CDTxxys4): **A — Barra de status + painel**,
**Execuções — histórico**, **Detalhe de uma execução**. No new prototype was built for them. The parts they do not
cover (§ 7.3 empty state, § 8.3, § 10, § 12) have four prototype artboards on the same canvas:
`RunsEmpty`, `ToolIntakeQueue`, `RunFiles`, `ProjectLibrary` (decision 3, § 17). Build steps 7 and 8
from those boards, not from the prose alone.
**Companion:** [`docs/specs/app-run-center.md`](../specs/app-run-center.md) owns the `S<n>` acceptance
criteria; this file owns how the feature looks and behaves.
**Copy:** Portuguese (Brasil) is the wording of the boards; the English text is the catalog source
(ADR-0090, `en` is the per-text fallback).

---

## 1. Method and limits of the audit

- Read in full: `tools/ToolsMenu.tsx`, `ToolIntakeScreen.tsx`, `ToolResults.tsx`, `tools/copy.ts`,
  `newProject/RunScreen.tsx`, `StepCard.tsx`, `stepStatus.tsx`, `RunBanner.tsx`, `InputPicker.tsx`. Read
  for structure: `newProject/IntakeScreen.tsx` (static site), `NavMenu.tsx`, `App.tsx` (shell and
  `StatusBar`), the `ProjectSettings.tsx` tab strip, `index.css`, `toasts.tsx`.
- The app was **not run**: starting Electron plus the CLI is not cheap, and every finding below is visible
  in code. Nothing was left running.
- Desktop only. The window minimum is 1024 x 680 (`main/windowSize.ts`), so the breakpoints of the
  `mobile-design` skill do not apply; § 13 states how each screen behaves at the minimum instead.

## 2. UX audit of today's screens

Severity: **ISSUE** = breaks WCAG AA or the established design language; **GAP** = missing for this
feature; **SUGGESTION** = worth doing in the same pass.

| # | Screen | Finding | Evidence | Sev. | Fix |
|---|---|---|---|---|---|
| A1 | Shell | The status bar is not rendered on the **Board** tab, nor on the Account page. A status-bar segment alone would be invisible on one of four top-level tabs | `App.tsx`: `screen === 'tabs' && tab === 'board' ? null : <StatusBar/>` | GAP | § 4.3 floating pill on Board |
| A2 | Shell | The toast host is `bottom-right`, the corner the Run dock takes | `<Toaster position="bottom-right">` | GAP | § 4.2 toasts move to `top-right` while the dock is open |
| A3 | Run screen | The only exit is a **Back** link; nothing says the run keeps going, so leaving looks like stopping | `RunScreen` `BackNav`, `COPY.run.back` | ISSUE | § 8.1 **Minimizar** with a hint |
| A4 | Run screen | **Parar** sits in the scrolling header and scrolls away when step cards are open; progress is one line of text | `RunScreen` header | GAP | § 8.1 sticky header, segmented progress |
| A5 | Run screen | On success the first block after the alert is a mono-spaced list of relative paths; the files themselves (images, palette, prototype) are only previewed inside folded step cards | `ToolResults.tsx`, `defaultOpen()` | GAP | § 8.3 results first, as a gallery |
| A6 | Run screen | Failure puts the CLI's raw `step.message` (`whitespace-pre-wrap`) in the alert; reason and next action are one paragraph | `EndNotice` | GAP | § 8.4 |
| A7 | Run screen | The **done** step status is `text-emerald-600` at 12 px on a light card: about 3.8:1, below 4.5:1 | `stepStatus.tsx` `ICONS.done`; the `Fixed` pill in `StepCard` | ISSUE | `text-emerald-700 dark:text-emerald-400` (about 5.5:1) |
| A8 | Run banner | One `role="status"` per live run re-announces every step title of every run; it shows on the Projects tab only | `RunBanner.tsx` | ISSUE | Replaced; one polite region (§ 9) |
| A9 | Tool intake | Files come only through a native dialog; the empty state is a bare sentence | `InputPicker.tsx`; no `onDrop` in the renderer | SUGGESTION | Out of scope (decision 2, § 10.5) |
| A10 | Both intakes | Why Start is off is `text-xs` beside the button, and the action row scrolls with the page, so Start can sit below the fold at 680 px height | footer of `ToolIntakeScreen` and `IntakeScreen` | GAP | § 10.4 sticky bar; the busy notice is an `Alert` |
| A11 | Tool intake | No way to name a run; two runs of one tool differ only by folder path | whole screen | GAP | § 10.1 |
| A12 | Tool intake | The draft lives in component state, so leaving loses files and choices | `useState<ToolDraft>` | GAP | § 10.6 |
| A13 | Tools menu | The hint says what a tool *is* ("Rebuild a logo as SVG..."), only for the three known tools; an unknown tool shows none | `KNOWN_HINTS` in `tools/copy.ts` | SUGGESTION | § 11 outcome-first hints with `definition.description` as fallback |
| A14 | Static-site intake | Four numbered sections and a privacy line with no fold: the longest intake, in a different shape from the already simplified Tools intake | `IntakeScreen.tsx` | SUGGESTION | § 10.1, § 10.2 (label, notice), § 10.4 (sticky bar). The numbering stays: the order matters there |
| A15 | Projects list | A project with a run shows nothing on its row; the only cue was the banner above the list | `ProjectRow.tsx` | GAP | § 4.4 row chip, as board A shows |
| A16 | Run screen | Raw activity is the first thing in every open step | `StepCard` order: message, parts, findings, activity, documents | SUGGESTION | § 8.2 log folded behind **Ver detalhes** |

Kept, because they work: the folded **Mais configurações** with its destination and AI-tool summary and
the auto-open on a blocking problem (app-tools S3); locked pending steps in `StepCard`; the stop
confirmation dialog; `BackNav` for detail screens (`app_drilldown_back`).

## 3. Tokens and the status vocabulary

The boards use hex values from a mock palette. Implement with the app's tokens
(`app/src/renderer/index.css`); never copy a board hex. Light and dark both come from the tokens.

### 3.1 Board-to-token map

| Board value | Use | Real token / class |
|---|---|---|
| `#FAFAFA` page, `#fff` card | surfaces | `bg-background`, `bg-card` |
| `#E5E5E5` hairlines | borders | `border` (`--border`) |
| `#38363B` text | text | `text-foreground`; secondary `text-muted-foreground` |
| `#C65E26` bar fill | progress | `bg-primary`; track `bg-muted` |
| `#964217` button, white label | primary action | `<Button>` default: orange fill with the app's **near-black** label (`--primary-foreground`; white on this orange is not AA). Do not copy the board's white label |
| `#F2F2F2` tile | icon tile | `bg-muted text-foreground`, `size-9 rounded-lg` (dock), `size-10` (screen) |
| amber `#FDE9B8`, `#FFF8E6`, border `#D99A1F` | waiting | card `border-warning bg-warning/10`; callout `bg-warning/20`; solid chip `bg-warning text-warning-foreground`; tile `bg-warning/25 text-warning-foreground` |
| blue chip `#E8F1FC` | running | `bg-info/15 text-branch-head` (the token whose AA is stated on a 12 % tint) |
| grey chip `#EDEDED` | queued, cancelled | `bg-muted text-muted-foreground` |
| green chip `#E3F4EA` | completed | `bg-success/15 text-emerald-700 dark:text-emerald-400` (the pair the code already uses for done) |
| red chip `#FBE4E0` | failed, not started | `bg-destructive/10 text-destructive`; where a measured pair is under 4.5:1 use `text-foreground` with a `text-destructive` icon |
| purple chip `#ECE6F7` | interrupted | `bg-merged/12 text-merged` |
| `#A32D1A` ghost | Cancelar, Remover | `Button variant="ghost"` with `text-destructive hover:text-destructive` |
| radius 10 and 12, shadow | shape | cards `rounded-lg` (`--radius` is 8 px), panel `rounded-xl shadow-lg` |

No new tokens. Put the tone choices in one `runTones.ts` map next to `RunCard`, so a later rename is a
one-file change.

### 3.2 Status vocabulary (one table for every surface)

Each status is an icon **and** a word; colour never carries it alone. The chip is `Badge variant="ghost"`
with the classes above.

| Status | Icon (lucide) | pt-BR | en | Tone |
|---|---|---|---|---|
| running | `Loader2`, `motion-safe:animate-spin` | Em andamento | Running | running |
| waiting (approval) | `Hand` | Aguardando você | Waiting for you | waiting |
| queued | `Clock` | Na fila | Queued | queued |
| not started | `CircleAlert` | Não iniciou | Did not start | failed |
| completed | `CheckCircle2` | Concluída | Completed | completed |
| failed | `CircleAlert` | Falhou | Failed | failed |
| stopped, cancelled | `OctagonX` | Cancelada | Cancelled | queued |
| interrupted | `CircleSlash` | Interrompida | Interrupted | interrupted |

Tool icons come from `toolIcon()`; **Site estático** uses `Globe`. AI-tool names and marks come from
`ProviderIcon` / `providerLabel` (`app_provider_display`).

## 4. Status-bar segment and Run dock (option A)

### 4.1 Segment

- **Where:** right end of the `StatusBar` footer (`ml-auto`): `Button variant="ghost" size="xs"` (24 px)
  with `aria-expanded` and `aria-controls` pointing at the dock.
- **Content:** a state icon (`Loader2` spinning while anything runs, else the icon of the first part), the
  word **Execuções** in `font-semibold`, then these parts, each only when its count is above zero:
  1. `N em andamento` (tabular numerals)
  2. `N aguardando você` as a solid `bg-warning text-warning-foreground` pill, the one loud part
  3. `N na fila`
  4. `N concluída(s)` or `N falhou` for finished-unseen runs (`text-destructive` for a failure)
- **Hidden** when all four counts are zero. If the dock is open when the last card goes, it shows one line
  "Nenhuma execução ativa." for that tick and closes with the segment.
- **Accessible name** is the visible text read as a sentence ("Execuções: 2 em andamento, 1 aguardando
  você"); `aria-describedby` adds the verb ("Abrir painel" / "Fechar painel"). Plural forms are catalog
  `.one` / `.other` keys.
- **Narrow:** below 1100 px of window width the parts collapse to icon plus number, and the full text moves
  to a `Hint` (the bar also carries the app and harness versions on its left).
- **Shortcut:** `Cmd+J` (macOS) or `Ctrl+J` toggles the dock from any top-level screen. A renderer
  `keydown` handler ignores events from `input`, `textarea` and `contenteditable`. Check `installMenu`
  for a clashing accelerator before wiring it. Show the shortcut in the segment's `Hint`.

### 4.2 Run dock

- **Anchor:** `fixed right-4 bottom-10` (just above the status bar), `w-96 max-w-[calc(100vw-2rem)]`
  (384 px, nearest to the board's 392; the plan's "about 360" wraps the queued line to three lines),
  `max-h-[calc(100vh-9rem)]`, `rounded-xl border bg-popover shadow-lg z-30`. Non-modal: the page behind
  stays usable, so no focus trap and no scrim.
- **Structure:** `<section role="region" aria-labelledby>`. Header `px-4 py-3 border-b` with
  `<h2 tabIndex={-1}>Execuções · 5 no total</h2>` and a collapse `Button variant="ghost" size="icon"`
  (`ChevronDown`, label "Recolher painel de execuções"). Body: `<ul class="space-y-2 p-3 overflow-auto">`
  of `RunCard variant="dock"`. Footer `border-t bg-background px-4 py-2.5 text-sm` with a link-styled
  button **Ver todas as execuções** that opens the Runs tab and closes the dock.
- **Sort:** waiting, not started, running, queued, finished-unseen. Within a group the oldest start first;
  finished-unseen newest first. (The plan lists four groups; **not started** is added second because it
  needs a decision from the user and has no other place to be noticed.)
- **Open and close:**
  - Click on the segment or `Cmd/Ctrl+J` toggles it. Opening this way moves focus to the dock heading.
  - **Auto-open once per run**, when the user minimizes it or starts it queued: it opens without taking
    focus and never re-opens for that run. A run that starts waiting while the dock is closed does not
    open it (the segment pill and the notification carry it).
  - `Esc` inside the dock, the collapse button, and a pointer-down outside close it. Focus returns to the
    segment, or to the element that had it before a shortcut open. A click on a toast is not outside.
- **Toasts:** while the dock is open the shell's `<Toaster>` takes `position="top-right"`; otherwise
  `bottom-right` as today. One prop.
- **Motion:** 120 ms fade and 4 px rise, `motion-safe:` only; bar width `motion-safe:transition-[width]`.

### 4.3 Frames without a status bar

The floating pill that the Board used is removed (ADR-0124). The footer shows on every signed-in screen,
the Board and Account included, so the segment is always in the footer. A run keeps running on any
screen, and its end still raises the native notification.

### 4.4 Project row chip (board A, project list)

`ProjectRow` gets a trailing chip when the project has a live or queued run: **Execução em andamento**
(running tone), **Aguardando você** (waiting tone) or **Na fila** (queued tone), one chip, priority in that
order of urgency (waiting, running, queued). Clicking it opens the run, or the dock for a queue. The row's
own buttons stay.

## 5. RunCard: five states

One component, two densities: `variant="dock"` and `variant="screen"`. Anatomy, top to bottom:

1. **Head:** icon tile · text column · chip at the top right.
   - label `text-sm font-semibold`, `line-clamp-2`, full text in `title`; the ` (2)`, ` (3)` collision
     suffix is applied by `RunsProvider`, never by the card;
   - destination line `text-xs text-muted-foreground`: **Projeto: Acme Site** or **Sem projeto**, then
     ` · 14:32` (tabular). The run folder path is not shown; it lives in the detail and in a `title`
     tooltip on this line;
   - state line `text-xs`: what is happening now.
2. **Body**, per state, below.
3. **Actions:** `flex justify-end gap-2`, `Button size="sm"` (32 px). The primary action is `outline`, the
   destructive one `ghost` with `text-destructive`. A card never carries two filled buttons.

| State | Surface | Chip | State line | Body | Actions: primary, secondary |
|---|---|---|---|---|---|
| **running** | `bg-card border` | Em andamento | current step title | `role="progressbar"`, `aria-valuenow` = steps done over total x 100, `aria-valuetext` "Etapa 3 de 5"; 6 px track `bg-muted`, fill `bg-primary`; under it "Etapa 3 de 5" left, elapsed "4m12s" right | **Restaurar** (opens the live run) · **Cancelar** (existing stop dialog) |
| **waiting** | `border-warning bg-warning/10` | Aguardando você | the approval step's summary ("Propostas de layout prontas para a sua revisão") | callout `bg-warning/20 rounded-md px-2.5 py-2`: **Aguardando sua aprovação** and a filled `Button size="sm"` **Revisar layout** (the noun comes from the approval step; fallback **Revisar**): the only filled button on the card | **Restaurar** · **Cancelar** |
| **queued** | `bg-muted/40 border` | Na fila, plus "2º na fila" when more than one waits for that project | "Na fila: aguardando 'Design System · acme-logo.png' liberar o projeto Acme Site", two lines at most (`app_support_copy`); an unsupervised blocker reads "uma execução iniciada fora do app" | no bar, no elapsed; one muted line "na fila há 3 min", refreshed each minute and not announced | **Ver o que está rodando** (opens the blocker) · **Remover da fila** (confirm dialog) |
| **finished-unseen** | `bg-card border`, 3 px left border in the tone colour | Concluída, Falhou, Cancelada or Interrompida | "Concluída há 2 min"; for a failure the plain reason "Falhou na etapa 2: vetorização do símbolo" | completed with files: "3 arquivos" in muted text | completed: **Ver resultado** · **Dispensar**. Others: **Ver o que houve** · **Dispensar**. Opening the run also marks it seen |
| **not started** | `border-destructive/50 bg-destructive/5` | Não iniciou | the preflight reason in plain words ("O arquivo acme-logo.png não existe mais.") | none | **Tentar de novo** (full preflight again) · **Remover** (no confirm: nothing ran) |

Rules for every card:

- The card is an `<li>`; only the actions are interactive, so a screen reader reads label, destination,
  state, then the actions.
- Icon plus word in the chip on every state (§ 3.2).
- Text that changes (step, elapsed, "na fila há") is **not** a live region; § 9 owns announcements.
- `variant="screen"` (Runs tab, **Em andamento**) uses `p-4`, a 40 px tile and an 8 px bar, and its
  queued line names the project in full. Otherwise identical.
- At 384 px the chip never wraps (`whitespace-nowrap`), long labels truncate, and the actions wrap onto a
  second row.

## 6. What the design needs from `RunsProvider`

View facts per card: tool name, label (already deduplicated), destination kind and project name, start
time, step index and count, current step title, elapsed seconds, end kind and time, approval summary, queue
position and blocker label, not-started reason, seen flag. Keys: live runs by folder, queued by queue id,
finished-unseen by `run_id` (plan, design decision 3).

## 7. Execuções screen (boards "Execuções — histórico")

**Execuções** / **Runs** sits at the foot of the sidebar and opens in its own tab, at most one, filtered by the
project it was opened from (ADR-0124). Its page is the one the section table in `navigation/sections.ts` names
as `runs`.

### 7.1 Frame

`TabsContent` with the Integrations frame: `mx-auto max-w-6xl space-y-6`; `h2` **Execuções**
(`text-base font-semibold`, like the Projects heading) and one sentence, two lines at most: "O que está
rodando agora e tudo o que já rodou neste computador, inclusive as execuções iniciadas pela CLI." The tab
stays mounted (`forceMount`) like its siblings; the history is read when the tab becomes active and when a
run ends; `useOnDeactivate` resets filters on leaving.

### 7.2 Em andamento

`h3` **Em andamento** with a count `Badge variant="secondary"`; a grid of `RunCard variant="screen"`,
`grid gap-3 lg:grid-cols-2`, waiting first. Hidden when empty. A waiting card shows **Revisar layout**
here too, so the user can answer without opening the detail.

Only runs this app started or queued appear here. A run started from the CLI that is still running is
**not** listed: it shows up in **Histórico** once it ends, with the **via CLI** badge (it can still be the
blocker named in a queued card, as "uma execução iniciada fora do app").

### 7.3 Histórico

- **Filters** (`flex flex-wrap items-end gap-3`):
  - search: `Input type="search"` with a real `Label` **Buscar por nome** and the board's placeholder,
    250 ms debounce, matching label and project name;
  - **Projeto** `select` (`NATIVE_SELECT_CLASS`): Todos os projetos, Sem projeto, then the bound projects
    that appear in the loaded history;
  - **Período** `select`: Qualquer data, Hoje, Ontem, Últimos 7 dias;
  - **Ferramenta** chip group: Todas plus one chip per tool the CLI lists plus **Site estático**;
    **Status** chip group: Todos, Concluída, Falhou, Cancelada, Interrompida. Chips are `Button size="xs"`
    with `aria-pressed`; pressed = `bg-foreground text-background border-foreground`, unpressed =
    `variant="outline"`; one choice per group; each group has `role="group"` and an `aria-label`;
  - **Limpar filtros** (`Button variant="link" size="xs"`), shown only while a filter is active.
- **List:** one semantic `<table>` (`components/ui/table.tsx`), one `<tbody>` per day, each opened by a row
  whose `<th scope="rowgroup" colSpan>` is the day: **Hoje**, **Ontem**, then the short localized date
  ("3 de dez.") from `i18n/format.ts`. Newest first. Column widths at 1024 px (`table-fixed`):
  Execução 34 %, Ferramenta de IA 13 %, Status 11 %, Início 8 %, Duração 9 %, Arquivos 8 %, actions 17 %.
  - **Execução:** 32 px tool tile, label (`font-medium`, truncated), then a line with the project or
    **Sem projeto**, a **via CLI** `Badge variant="outline"` when `origin` is `cli`, and for failed or
    interrupted runs a muted note ("falhou na etapa 2: vetorização do símbolo", "o app foi fechado
    durante a execução").
  - **Ferramenta de IA:** `ProviderIcon` and `providerLabel`; an em dash when the record has none.
  - **Status:** chip of § 3.2. **Início** `14:26`. **Duração** via `formatDuration` (`3m08s`), `—` for a
    run with no end. **Arquivos** a number or `—`.
  - **Actions:** **Abrir** (`Button variant="outline" size="sm"`, `aria-label` "Abrir <label>") and a
    `MoreHorizontal` icon button opening a `DropdownMenu` labelled **Mais ações** with **Executar
    novamente** (tool runs only: a **Site estático** row never offers it, its failed or interrupted run
    offers **Retomar** instead); for a run with no project also **Baixar .zip** and **Mostrar na pasta**; for a run with a
    project **Ver na Biblioteca do projeto** (when the project has outputs). An item that cannot work
    (inputs gone, run folder gone) is `disabled` with the reason in its `title`.
  - A row is not clickable as a whole: **Abrir** is the target, so text selection and tab order stay
    predictable.
- **Paging:** `workflow history --limit 50`. Footer: "Mostrando 12 execuções, da mais recente para a mais
  antiga" and **Carregar mais** (`Button variant="outline"`). Search and filters cover the **whole** history, not only the pages loaded
  so far, so a match is never hidden behind **Carregar mais**. The footer counts the matches ("Mostrando 12
  de 87 execuções") and **Carregar mais** pages through the filtered result. A filter with no match shows
  the plain empty line with **Limpar filtros**.
- **Empty and error states:**
  - no history, no filter: "Nenhuma execução ainda." under the four start cards, which are always shown
    above the history, in the empty state and when there is history (`grid sm:grid-cols-2
    lg:grid-cols-4`): Design System, Logo Kit, SEO Guide, Site estático, each with its icon, the outcome
    hint of § 11 and a `Button size="sm"` **Começar**;
  - filters active, no match: "Nenhuma execução encontrada com esses filtros." and **Limpar filtros**;
  - loading: "Lendo o histórico…" with a spinner, `role="status"`;
  - older CLI (contract fallback): `Alert` "Esta versão da CLI não guarda o histórico completo. Mostrando
    só as execuções desta sessão."; live and unseen runs still list.

## 8. Run detail (live and past; boards "Detalhe de uma execução")

Reached from **Abrir**, **Restaurar**, **Ver resultado**, a notification, the Biblioteca run link, or the
start of a run. It is a screen inside the Runs tab: `mx-auto max-w-6xl space-y-5`, body
`lg:grid lg:grid-cols-[minmax(0,1fr)_20rem] lg:gap-6`.

### 8.1 Header

- **Navigation:** a live run shows **Minimizar** (`Button variant="ghost" size="sm"`, `PanelBottomClose`)
  with a `Hint` "A execução continua em segundo plano"; it returns to the screen the user came from. A past
  run shows `BackNav` **Execuções** (`app_drilldown_back`). A live run opened from the list shows both.
- **Title block:** 48 px tool tile · `h2` label (`text-lg font-semibold`, focus target on mount) · status
  chip · origin chip **via app** / **via CLI** (`Badge variant="outline"`) · an inline `dl`: Ferramenta,
  Projeto (a link to the project, else **Sem projeto**), Início, Fim, Duração, Ferramenta de IA.
- **Actions** (right; under the title below 1100 px):
  - live: **Parar** (`Button variant="outline" size="sm"`, `Square`; the existing dialog);
  - completed tool run: **Executar de novo com os mesmos arquivos** (`Button size="sm"`, `RotateCcw`, the
    one filled button) and **Ver na Biblioteca do projeto** (outline, only for a project that has outputs);
  - failed, cancelled, interrupted tool run: the filled button reads **Executar novamente**;
  - **Static site** runs never offer **Executar de novo** or **Executar novamente**: a completed one shows
    only **Ver na Biblioteca do projeto**; a failed, cancelled or interrupted one offers **Retomar** (the
    existing resume) as the filled button, when resuming is possible;
  - no project: **Baixar .zip** and **Mostrar na pasta** (outline) in the same row.
  - **Executar de novo** opens the tool intake **prefilled** (files, destination, AI tool, options, label)
    and does not start by itself: a run spends AI-tool time and the destination may now be busy (§ 10.2).
    If an input file is gone the button is disabled and its `Hint` says "Os arquivos usados não estão mais
    disponíveis".
- A live run's header is `sticky top-0 z-10 border-b bg-background/95 backdrop-blur`, with a segmented
  progress strip under it: one segment per step up to 8 steps, one continuous bar above that;
  `role="progressbar"`, `aria-valuetext` "Etapa 3 de 5: Gerar os tokens"; elapsed at the right. Segment
  colours: done `bg-emerald-600 dark:bg-emerald-400` (decorative, the words carry it), current `bg-primary`
  with `motion-safe:animate-pulse`, pending `bg-muted`.

### 8.2 Main column, top to bottom

1. **Approval panel** (live waiting run): the existing `ApprovalPanel`, first.
2. **Failure reason** (failed variant, § 8.4).
3. **O que foi feito** (`h3`): two or three sentences built from run facts by catalog templates, never free
   text from a model: tool, input names, destination, file count. Example: "A execução leu acme-logo.png e
   montou o design system do projeto Acme Site. Os 5 arquivos produzidos estão abaixo." A live run shows
   the present step instead ("Agora: gerando tokens").
4. **Arquivos produzidos** (`h3` with a count): § 8.3.
5. **Atividade** (`h3`) with a disclosure button **Ver detalhes** / **Ocultar detalhes** (`aria-expanded`,
   `aria-controls`). Closed by default for a completed run; open by default for a failed, interrupted or
   live run. Content: the step cards (`StepCard`, which already hold each step's message, findings and
   `ActivityLog`) in order. Log text stays `font-mono text-xs`, `max-h-80 overflow-auto`.

### 8.3 Produced files

`ArtifactGallery` in a `FileGrid`: `grid-cols-[repeat(auto-fill,minmax(14rem,1fr))] gap-3`. Each file is a
card with a 96 px preview, the name (`text-sm font-medium`, truncated, full in `title`), "Tipo · tamanho"
(`text-xs text-muted-foreground`) and two `Button size="xs"`: **Abrir** and **Mostrar na pasta**
(`aria-label` includes the file name).

- Preview by kind: images and SVG, the thumbnail from `usePreviews` on `checker-bg`; palette files, the
  swatches read from the file; tokens and markdown, the first three non-empty lines in `font-mono
  text-[11px]` on `bg-muted`; anything else, the type icon from `fileKind`.
- One line of section aside: "Mostrar na pasta abre a pasta do projeto" for a project run, "abre a pasta da
  execução" for a run with no project. Not repeated per card.
- A run with no files shows "Esta execução não escreveu arquivos." in place of the grid.
- `ToolResults`' mono list is removed. Its **Baixar .zip** and **Mostrar na pasta** buttons move to the
  header actions of a run with no project.

### 8.4 Failed variant (the board's note)

- First in the main column: `Alert variant="destructive"` titled **Falhou na etapa 2: Vetorizar o
  símbolo**, with one plain sentence for the reason. The raw `step.message` is not repeated there; it sits
  in the failed step card, expanded, under **Atividade**.
- The failed step is red with `CircleAlert`; the steps after it read **Não executada** (muted, dashed, like
  locked steps today).
- The filled action is **Executar novamente** with the same inputs, in the header and repeated in the
  alert for a live view.
- **Arquivos produzidos** lists only what was written before the failure, or the empty line.
- **Atividade** is open.

### 8.5 Aside

- **Etapas:** `<ol>` of compact rows: status icon (16 px), "n. nome", the status word under it for
  anything but done, time at the right (tabular). A **Total** row at the foot. Each row is a link that
  scrolls to its `StepCard` and opens it.
- **Entradas usadas:** `dl` with **Arquivo de entrada** (name and type, one line per file), **Projeto**,
  **Nome desta execução**, **Ferramenta de IA**. File names only, never paths (ADR-0094 § 2); the folder
  path is a `Hint` on **Projeto** or on **Pasta da execução**.
- Below 1024 px of content width the aside moves under the main column.

### 8.6 Past-run rules

Read-only: no **Parar**, no step actions, no approval buttons. A past run is replayed with
`snapshotFromRecord`. A record the CLI can no longer read shows the `Problem` component with **Tentar de
novo**, never a blank page.

## 9. Announcements, notifications, toasts

- **One polite live region** (`role="status"`, `sr-only`), mounted once by the run-surface host, replaces
  every per-run region of the dock, the cards and `RunBanner`. It speaks at most once a second and only
  for: a run ended, a run needs approval, a queued run started, a queued run did not start. Wording:
  "<label> terminou.", "<label> precisa da sua aprovação.", "<label> falhou.", "<label> saiu da fila e
  começou.", "<label> não iniciou: <motivo>." Step changes are not announced from the surface; the run
  screen's own step region keeps doing that while it is on screen.
- **Toast on completion** when the run ends and its detail is not on screen: `toastInfo` with an action
  **Ver resultado** (the toast helpers gain an optional action; sonner supports it). A failure uses the
  refusal style, persists until closed, and offers **Ver o que houve**; a stable `id` per run replaces
  earlier toasts (`app_write_result_toast`). A queued run that starts gets a plain toast "Começou:
  <label>", no notification.
- **Native notification** (main process, `notification.*`): carries the label ("Design System ·
  acme-logo.png concluída", "... precisa da sua aprovação", "... falhou"); clicking it opens the run
  detail. Fired for approval and end while the window is not focused.

## 10. Intake changes (tool intake and static-site intake)

### 10.1 Nome desta execução

An optional `Input` under the file pickers, label **Nome desta execução**. The placeholder is the default
label computed live ("Design System · acme-logo.png"), so the user sees what the run is called if they type
nothing. One-line helper: "Aparece no painel de execuções e no histórico." `maxLength` 80, control
characters stripped on paste (ADR-0094 § 6), errors inline with `aria-describedby`. The static-site intake
gets the same field after the project name. When the label matches a live run the helper adds "Já existe
uma execução com esse nome; esta será “... (2)”."

### 10.2 Busy project: notice and button

Only a tool run **In a project** queues. When the chosen project is busy:

- An `Alert` (info tone, `Clock` icon) sits directly above the action bar. Title **Projeto ocupado**; body,
  two lines at most: "O projeto Acme Site está ocupado por 'Design System · acme-logo.png'. Esta execução
  entra na fila e começa sozinha quando ele ficar livre." An unsupervised blocker reads "uma execução
  iniciada fora do app". When others already wait, add "Você será o 3º da fila."
- The primary button reads **Colocar na fila** with `ListPlus` instead of **Iniciar** with `Play`, and
  **Colocando na fila…** while sending.
- The notice is announced once through the intake's existing status line when it appears or goes away. If
  the blocker ends while the user is on the screen, the notice goes and the button returns to **Iniciar**.
- After **Colocar na fila** the user stays where they were (the screen they opened the Tools menu from), a
  `toastInfo` "Colocada na fila: <label>" carries the action **Ver**, and the dock auto-opens once on the
  queued card.
- **No project** and Static site never queue and never show the notice. A project blocked for any other
  reason keeps today's `SectionProblems` and a disabled Start; the notice never hides a real problem.

### 10.3 Start

After **Iniciar** the user lands on the run detail in Runs (plan, design decision 4); **Minimizar** there
returns to where the intake was opened.

### 10.4 Sticky action bar (both intakes)

The last row becomes `sticky bottom-0 z-10 border-t bg-background/95 py-3 backdrop-blur`: the status line
(`text-xs`, `role="status"`, always mounted) at the left, the primary button at the right. The busy
`Alert` sits just above it in the scroll area. The reason Start is off keeps today's wording and counts
(`COPY.intake.checks.summary`).

### 10.5 Drop target (out of scope)

Drag-and-drop of input files is out of scope (decision 2): it needs a preload path helper and a main-side
add call. The empty state of `InputPicker` keeps today's sentence and **Escolher arquivos** button. The
prototype boards do not draw a drop zone.

### 10.6 Draft per tool

The draft (files, destination, project, AI tool, options, label) is kept by the run provider for the
session, keyed by tool name. The intake has no run to minimize, so its back control stays **Voltar** and
keeps the draft without a confirmation. The Tools menu marks a tool that has a draft with a muted `Badge
variant="outline"` **Rascunho**; choosing it restores the draft. A draft is dropped when its run starts or
queues.

## 11. Tools menu

Same `DropdownMenu`. Each item: tool icon, title, an **outcome-first** second line (`text-xs
text-muted-foreground`, one line, about 55 characters at most) and the **Rascunho** badge when set. A tool
the app does not know uses `definition.description`, else nothing. The trigger's loading, failed and empty
states and their `aria-disabled` wording stay as they are.

| Tool | en | pt-BR |
|---|---|---|
| Design System | Tokens, palette and usage guide from a brand image | Tokens, paleta e guia de uso a partir da imagem da marca |
| Logo Kit | Vector master, variants and a color board | SVG vetorial, variações e paleta de cores |
| SEO Guide | Search intents, site structure and AEO/GEO plan | Intenções de busca, estrutura do site e plano de AEO/GEO |

The Runs start cards (§ 7.3) reuse these strings, so the copy exists once.

## 12. Biblioteca section (project detail, D2)

- **Section:** **Biblioteca** / **Library** sits in the Project group of the sidebar, after Board and before Git (ADR-0124).
  It is always listed. The page reads the outputs when it is first opened, and again when a run for the
  project ends. While it reads, it shows "Reading the files…". When the read fails it shows the problem
  with a **Try again** button. When the project has no outputs it shows the empty state. Nothing is hidden,
  so the sidebar does not change with the outputs.
- **Header:** `h3` **Biblioteca**, one line "Arquivos gerados pelas ferramentas e pelo fluxo de site para
  este projeto." and the total.
- **Groups**, in this order, each a `<section>` with an `h4` and a count, only when it has items:
  **Design system**, **Logo kit**, **Guia de SEO**, **Briefing**, **Site estático** (labelled by step:
  guia de marca, mapa de conteúdo, layouts, protótipo, imagem de compartilhamento).
  Inside a source, outputs are grouped **by run**: one block per run, headed by "Execução: <label> ·
  data" (a link to the run detail, plus **via CLI** when it applies), newest run first. The prototype
  board `ProjectLibrary` shows this.
- **Items:** images, SVGs and the prototype render as `ArtifactGallery` cards (§ 8.3, same preview and
  actions). Other files are rows: icon, name, "Tipo · tamanho", "Gerado há 2 dias", "Por: <run label>" (a
  link to the run detail in Runs), **Abrir**, **Mostrar na pasta**. Newest first inside a group.
- **Missing file:** the card or row stays, dimmed (`opacity-70`), with `Badge variant="outline"` **Não
  encontrado** (`FileX`); **Abrir** and **Mostrar na pasta** are disabled; the run link still works.
- **From a run:** **Ver na Biblioteca do projeto** selects the tab and scrolls to the run's items. If the
  read is still pending the panel shows "Lendo os arquivos…" for that navigation only; if the answer is
  empty the screen falls back to Métricas with a `toastInfo` "Este projeto ainda não tem arquivos
  gerados."
- **Refresh:** re-read at run end, no animation; a polite "Biblioteca atualizada" only when the tab is the
  active one.
- The component stays `ProjectRunOutputs.tsx`; the catalog area stays `projects.runOutputs.*`.

## 13. Behaviour at 1024 x 680, in dark, with reduced motion

- **Minimum window:** the dock leaves 640 px of page and, at 680 px height, room for about three cards
  before it scrolls. The history table is `table-fixed`; below 1100 px **Ferramenta de IA** shows the icon
  only (name in `title`) and **Arquivos** hides before **Duração**. The detail aside drops under the main
  column below 1024 px of content.
- **Dark:** token-only, so no per-component dark rules except the `emerald` text (given in § 3.1) and
  `checker-bg` (identical in both themes). Verify the five card surfaces and chips against the dark card
  (`oklch(0.225 0 0)`) with the project's contrast check before merge.
- **Motion:** every spinner, pulse, rise and width change is `motion-safe:`; with reduced motion the
  segment shows a static `Loader2` and the bar jumps. Nothing flashes more than three times a second.
- **Targets:** pointer-driven desktop app. Card and table actions are 32 px (`size="sm"`), chips 24 px
  (`size="xs"`, the WCAG 2.2 AA minimum).
- **Mobile:** not applicable (desktop app, 1024 px floor). Recorded so the `mobile-design` requirement is
  closed on purpose.

## 14. Accessibility checklist

| Check | Requirement |
|---|---|
| Text contrast | 4.5:1 normal and 3:1 large and UI, measured on the real tint (chips, callout, the `bg-muted/40` card) in both themes; A7 fixed |
| Colour only | Never: icon plus word on every status; the progress bar has a text twin ("Etapa 3 de 5") |
| Keyboard | Segment, dock, cards, filters, table actions, menus and disclosures reachable by Tab; `Esc` closes the dock and any menu; `Cmd/Ctrl+J` toggles; focus returns to the opener |
| Focus | Visible ring everywhere (the `Button` and `Badge` styles provide it); the dock heading and the detail `h2` take focus only when the user opened them |
| Names | Every icon-only button has an `aria-label`; per-row actions name the run; chip groups carry `aria-label` and `aria-pressed` |
| Landmarks | The dock is a labelled region; the status bar stays the page `contentinfo`; the Runs tab has one `h2` and `h3` sections |
| Live regions | The surface region (§ 9), the run screen's step region, the intake's status line. No `role="status"` on cards |
| Tables | Real `<table>`, `th scope="col"`, day rows as `scope="rowgroup"` |
| Disclosures | **Ver detalhes** and the dock collapse use `aria-expanded` and `aria-controls` |
| Reduced motion | § 13 |

## 15. i18n key areas (ADR-0090)

Every new string goes into the catalog in the same change, `en` and `ptBR`, plurals as `.one` / `.other`,
and `app/i18n-baseline.json` is updated. Portuguese follows `GLOSSARY.md` ("execução", "fila", "app";
**Biblioteca** is the decided noun).

| Area (file) | Holds |
|---|---|
| `runs.*` (new `shared/i18n/runs.ts`, added to `EnglishTables` in `index.ts`) | `runs.status.*` (§ 3.2), `runs.card.*` (state lines, actions, the queued sentence, not-started reasons, "na fila há {minutes}"), `runs.screen.*` (heading, intro, section titles, empty states, start cards, fallback alert), `runs.filters.*`, `runs.table.*`, `runs.detail.*` (header facts, summary templates per tool, files, activity, steps, inputs, failed variant, past-run problems), `runs.draft.*`, `runs.toast.*`, `runs.quit.*` (the quit dialog lists live and queued runs separately) |
| `runs.surface.*` (same file) | `runs.surface.segment.*` (parts, plural labels, accessible name, shortcut hint), `runs.surface.dock.*` (heading, total, collapse label, footer link, empty line), `runs.surface.live.*` (the announcements of § 9), `runs.surface.projectChip.*` |
| `projects.runOutputs.*` (`shared/i18n/projects.ts`) | tab label, header text, group titles, item metadata, **Não encontrado**, loading, updated, empty-redirect toast |
| `tools.*` | The Tools copy lives in `onboarding.tools.*` today (`tools/copy.ts` builds that prefix). New keys (outcome hints, label field, busy notice, **Colocar na fila**, sticky bar, results, failed variant) extend **that** area instead of starting a second one (decision 1) |
| `notification.*` (existing) | native notification texts with `{label}` |
| `onboarding.newProject.run.*` (existing) | static-site run strings that change (the Minimizar hint, progress text) |

Rules: no literal in JSX, `title` or `aria-label`; labels, project names and file names are interpolated
variables, never concatenated; durations and dates use the regional format helpers; the default label
("Design System · acme-logo.png") is built from the localized tool title and the file name through one
template key, so both languages order it the same way.

## 16. Reuse and hand-off

Reuse, do not rebuild: `Button`, `Badge`, `Alert`, `Dialog`, `DropdownMenu`, `Collapsible`, `Tabs`,
`Table`, `Hint`, `Input`, `Label`, `NATIVE_SELECT_CLASS`, `BackNav`, `useOnDeactivate`, `ArtifactGallery`,
`FileGrid`, `FileCard`, `usePreviews`, `useFileOpener`, `StepCard`, `StepStatus`, `ActivityLog`,
`ApprovalPanel`, `Elapsed`, `useNow`, `formatDuration`, `toolIcon`, `ProviderIcon`, `providerLabel`,
`toastInfo`, `toastRefusal`. The reuse rows `app_support_copy`, `app_write_result_toast`,
`app_drilldown_back` and `app_provider_display` apply.

| Plan step | Files this spec feeds | Sections |
|---|---|---|
| 6 shell surface | `App.tsx` (`StatusBar`, Toaster position), `runs/RunSurface*.tsx`, `ProjectRow.tsx` chip | 3, 4, 9, 14 |
| 7 run state and Runs screen | tab strip and `NavMenu`, `runs/**`, `RunCard`, `RunScreen.tsx` header and Minimizar, `ToolIntakeScreen.tsx` label, notice, button, draft | 3, 5, 6, 7, 8, 10 |
| 8 content | `ProjectSettings.tsx` tab, `ProjectRunOutputs.tsx`, `RunScreen.tsx` results and failure blocks, `IntakeScreen.tsx`, `tools/**` (menu hints; `ToolResults` folds into the gallery) | 2 (A5 to A7, A13, A14, A16), 8, 10, 11, 12 |

Small additions to existing code the developer will need: an optional `action` on the toast helpers, a
`position` prop on the shell's `<Toaster>`, the `runTones.ts` map, `aria-pressed` styling for the chip
toggles, and the A7 colour fix.

## 17. Decisions, documented-answer lists, open decisions

### Decisions (closed 2026-12-05, by the user)

| # | Decision |
|---|---|
| 1 | New Tools strings extend `onboarding.tools.*`; no second `tools.*` file |
| 2 | Drag-and-drop of input files is out of scope |
| 3 | The four parts the boards do not cover are prototyped before steps 7 and 8: `RunsEmpty.dc.html`, `ToolIntakeQueue.dc.html`, `RunFiles.dc.html`, `ProjectLibrary.dc.html` on the same canvas, row "Telas sem maquete — protótipo" |
| 4 | Toasts move to the top right while the dock is open (§ 4.2) |
| 5 | Search and filters in **Histórico** cover the whole history (§ 7.3) |
| 6 | **Executar de novo** opens the prefilled intake and never starts the run itself (§ 8.1) |
| 7 | **Static site** offers **Retomar** only, never **Executar de novo** (§ 7.3, § 8.1) |
| 8 | A CLI-started run that is still running appears only in **Histórico**, once it ends (§ 7.2) |

`docs/specs/app-run-center.md` is approved and owns the acceptance criteria for 5 to 8.

### Answered from (Documented Answer First, in lookup order)

The approved plan (scope, D2 to D5, card sort, queued sentence, state actions, the "plan wins" list, the
label field name, Biblioteca groups and hide rule); ADR-0094 (label at most 80 characters, `origin`, no
input paths in the index, queue rules); the three boards; `reuse-guidelines.md`; the code (tokens,
components, window minimum, status bar absent on Board, Toaster position); the user's answers above.

### Assumptions (made, not asked)

1. **O que foi feito** is composed from run facts with catalog templates; no CLI field carries prose.
2. File previews for tokens and markdown reuse the reads `useStepArtifacts` already makes; where a preview
   cannot be read the card shows the type icon.
3. The 1024 px window minimum is a hard floor.
4. The intake has nothing to minimize: its control stays **Voltar** with the draft kept; **Minimizar**
   exists only on a live run.
5. **Not started** uses the failed tone, **cancelled** the neutral one.
6. Chip text colours the token pairs cannot prove at 4.5:1 get a measured fallback (§ 3.1).
7. A completed Static site run has no re-run action at all; **Ver na Biblioteca do projeto** is its only
   header action besides navigation.

### Deviations from the boards

All forced by the real tokens or the plan: the primary button keeps the app's near-black label; the
boards' "Restaurar / Cancelar" on every card is placeholder data in their script, so actions differ per
state (§ 5); the dock is 384 px (boards 392, plan about 360); chip tones come from the token map.

## Open Decisions

None.
