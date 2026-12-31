// @vitest-environment jsdom
/** The pre-run questions of a tool, drawn from the model's state: structure, labels, focus and the choices (ADR-0120, S22 to S30). */
import "./setup.js";
import "@testing-library/jest-dom/vitest";
import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useReducer } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { PreRunQuestions, type PreRunQuestionsProps } from "../../src/renderer/tools/PreRunQuestions.js";
import { clarifyReducer, initialClarifyState, type ClarifyAction, type ClarifyState } from "../../src/renderer/tools/clarifyModel.js";
import type { ToolClarifyOutcome, ToolClarifyQuestion } from "../../src/shared/api.js";

afterEach(() => cleanup());

const question = (n: number, overrides: Partial<ToolClarifyQuestion> = {}): ToolClarifyQuestion => ({
  n,
  id: `logo-kit.q${n}`,
  step: "logo-kit",
  text: `Which color for item ${n}?`,
  recommended: n === 1 ? "Blue" : null,
  ...overrides,
});
const reach = (...actions: ClarifyAction[]): ClarifyState => actions.reduce(clarifyReducer, initialClarifyState("k1"));
const outcome = (value: ToolClarifyOutcome): ClarifyAction => ({ type: "outcome", outcome: value });
const begin: ClarifyAction = { type: "begin", key: "k1" };
const asked = (count: number, round = 1, status: "questions" | "cap-reached" = "questions") =>
  reach(begin, outcome({ status, round, questions: Array.from({ length: count }, (_, index) => question(index + 1)) }));

const handlers = () => ({
  onEdit: vi.fn(),
  onUseRecommendation: vi.fn(),
  onCheckAgain: vi.fn(),
  onRunAnyway: vi.fn(),
  onCancel: vi.fn(),
  onDismiss: vi.fn(),
  onRetry: vi.fn(),
});
const view = (state: ClarifyState, props: Partial<PreRunQuestionsProps> = {}) => {
  const given = handlers();
  const result = render(<PreRunQuestions state={state} activity={null} disabled={false} notReady={false} {...given} {...props} />);
  return { ...given, ...result };
};

describe("the questions", () => {
  // [spec:app-tools#S23]
  it("S23 draws a numbered ordered list with one labelled field per question, the label carrying its number and text", () => {
    // Act
    view(asked(2));

    // Assert
    const list = screen.getByRole("list");
    expect(list.tagName).toBe("OL");
    expect(within(list).getAllByRole("listitem")).toHaveLength(2);
    expect(screen.getByRole("textbox", { name: "1. Which color for item 1?" })).toBeInTheDocument();
    expect(screen.getByRole("textbox", { name: "2. Which color for item 2?" })).toBeInTheDocument();
  });

  // [spec:app-tools#S23]
  it("S23 offers Use the recommendation only where the question has one, named by its number, and says what it recommends", async () => {
    // Arrange
    const user = userEvent.setup();
    const { onUseRecommendation } = view(asked(2));

    // Assert
    expect(screen.getByText("Recommended: Blue")).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: /Use the recommendation/ })).toHaveLength(1);
    await user.click(screen.getByRole("button", { name: "Use the recommendation for question 1" }));
    expect(onUseRecommendation).toHaveBeenCalledWith("logo-kit.q1");
    expect(screen.getByRole("textbox", { name: /1\./ })).toHaveAccessibleDescription(/Recommended: Blue/);
  });

  // [spec:app-tools#S23]
  it("S23 counts the characters of each answer out of 1000 and ties the count to the field", () => {
    // Arrange
    const state = clarifyReducer(asked(1), { type: "edit", id: "logo-kit.q1", text: "Navy" });

    // Act
    view(state);

    // Assert
    expect(screen.getByText("4 of 1000 characters")).toBeInTheDocument();
    expect(screen.getByRole("textbox", { name: /1\./ })).toHaveAttribute("maxlength", "1000");
    expect(screen.getByRole("textbox", { name: /1\./ })).toHaveAccessibleDescription(/4 of 1000 characters/);
  });

  // [spec:app-tools#S23]
  it("S23 reports typing to the screen and shows a multi-line answer as it is", async () => {
    // Arrange
    const user = userEvent.setup();
    const { onEdit } = view(asked(1));

    // Act
    await user.type(screen.getByRole("textbox", { name: /1\./ }), "a{Enter}b");

    // Assert
    expect(onEdit).toHaveBeenLastCalledWith("logo-kit.q1", "b");
    view(clarifyReducer(asked(1), { type: "edit", id: "logo-kit.q1", text: "one\ntwo" }));
    expect(screen.getAllByRole("textbox", { name: /1\./ }).at(-1)).toHaveValue("one\ntwo");
  });

  // [spec:app-tools#S22]
  it("S22 has a polite live region that is always there and announces the state", () => {
    // Act
    const { rerender, ...given } = view(initialClarifyState("k1"));
    const region = () => document.querySelector("[aria-live='polite']")!;

    // Assert
    expect(region()).toHaveTextContent(/checks whether it has questions/);
    rerender(<PreRunQuestions state={asked(2)} activity={null} disabled={false} notReady={false} {...given} />);
    expect(region()).toHaveTextContent("2 questions to answer.");
    rerender(<PreRunQuestions state={reach(begin, outcome({ status: "clear", round: 1 }))} activity={null} disabled={false} notReady={false} {...given} />);
    expect(region()).toHaveTextContent(/No questions/);
  });

  // [spec:app-tools#S23]
  it("S23 moves focus to the first field when a check brings questions", () => {
    // Arrange
    const given = handlers();
    const checking = reach(begin);
    const { rerender } = render(<PreRunQuestions state={checking} activity={null} disabled={false} notReady={false} {...given} />);
    expect(screen.getByRole("button", { name: "Cancel" })).toHaveFocus();

    // Act
    rerender(<PreRunQuestions state={clarifyReducer(checking, outcome({ status: "questions", round: 1, questions: [question(1), question(2)] }))} activity={null} disabled={false} notReady={false} {...given} />);

    // Assert
    expect(screen.getByRole("textbox", { name: /1\./ })).toHaveFocus();
  });

  // [spec:app-tools#S29]
  it("S29 does not take focus when the questions are only prefilled", () => {
    // Act
    view(initialClarifyState("k1", [{ id: "logo-kit.q1", step: "logo-kit", question: "Earlier?", recommended: null, answer: "Yes" }]));

    // Assert
    expect(screen.getByRole("textbox", { name: "1. Earlier?" })).toHaveValue("Yes");
    expect(screen.getByRole("textbox")).not.toHaveFocus();
  });

  // [spec:app-tools#S24]
  it("S24 Check again shows on a round with questions and is off while an answer holds a marker", async () => {
    // Arrange
    const user = userEvent.setup();
    const { onCheckAgain, rerender, ...given } = view(asked(1));

    // Act
    await user.click(screen.getByRole("button", { name: "Check again" }));
    rerender(<PreRunQuestions state={clarifyReducer(asked(1), { type: "edit", id: "logo-kit.q1", text: "<!-- x" })} activity={null} disabled={false} notReady={false} onCheckAgain={onCheckAgain} {...given} />);

    // Assert
    expect(onCheckAgain).toHaveBeenCalledTimes(1);
    expect(screen.getByRole("button", { name: "Check again" })).toBeDisabled();
    expect(screen.getByText(/cannot contain/)).toBeInTheDocument();
    expect(screen.getByRole("textbox", { name: /1\./ })).toBeInvalid();
  });
});

describe("while a check runs", () => {
  // [spec:app-tools#S22]
  it("S22 marks the section busy, shows the CLI's activity line and locks the fields", () => {
    // Arrange
    const state = clarifyReducer(asked(1), begin);

    // Act
    view(state, { activity: "Reading logo.png" });

    // Assert
    expect(screen.getByRole("region", { name: "Tool questions" })).toHaveAttribute("aria-busy", "true");
    expect(screen.getByText("Reading logo.png")).toBeInTheDocument();
    expect(screen.getByRole("textbox", { name: /1\./ })).toBeDisabled();
    expect(screen.getByText("Check 2 of 3")).toBeInTheDocument();
  });

  // [spec:app-tools#S27]
  it("S27 offers Cancel while checking, and not otherwise", async () => {
    // Arrange
    const user = userEvent.setup();
    const { onCancel, unmount } = view(reach(begin));

    // Act
    await user.click(screen.getByRole("button", { name: "Cancel" }));

    // Assert
    expect(onCancel).toHaveBeenCalledTimes(1);
    unmount();
    view(asked(1));
    expect(screen.queryByRole("button", { name: "Cancel" })).not.toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Tool questions" })).toHaveAttribute("aria-busy", "false");
  });

  // [spec:app-tools#S27]
  it("S27 says the check was cancelled and that the answers are kept", () => {
    // Act
    view(reach(begin, { type: "cancel" }));

    // Assert
    expect(document.querySelector("[aria-live='polite']")).toHaveTextContent("The check was cancelled");
  });

  // [spec:app-tools#S27]
  it("S27 says a cancelled re-check was cancelled while the questions and the typed answers stay", () => {
    // Arrange
    const typed = clarifyReducer(asked(2), { type: "edit", id: "logo-kit.q2", text: "Green" });

    // Act
    view(clarifyReducer(clarifyReducer(typed, begin), { type: "cancel" }));

    // Assert
    const live = document.querySelector("[aria-live='polite']");
    expect(live).toHaveTextContent("The check was cancelled. Your answers are kept.");
    expect(live).toHaveTextContent("2 questions to answer.");
    expect(screen.getByRole("textbox", { name: /2\./ })).toHaveValue("Green");
    expect(screen.queryByRole("button", { name: "Cancel" })).not.toBeInTheDocument();
  });
});

describe("where focus goes as a check starts and ends", () => {
  const heading = () => screen.getByRole("heading", { name: /Tool questions/ });

  // [spec:app-tools#S22]
  it("S22 moves focus to Cancel when a check starts, so the keyboard is not left on a control that went away", () => {
    // Arrange
    const given = handlers();
    const { rerender } = render(<PreRunQuestions state={asked(1)} activity={null} disabled={false} notReady={false} {...given} />);

    // Act
    rerender(<PreRunQuestions state={clarifyReducer(asked(1), begin)} activity={null} disabled={false} notReady={false} {...given} />);

    // Assert
    expect(screen.getByRole("button", { name: "Cancel" })).toHaveFocus();
  });

  // [spec:app-tools#S27]
  it("S27 moves focus to the section heading after a cancel, which is a place to land and not a tab stop", () => {
    // Arrange
    const given = handlers();
    const checking = reach(begin);
    const { rerender } = render(<PreRunQuestions state={checking} activity={null} disabled={false} notReady={false} {...given} />);

    // Act
    rerender(<PreRunQuestions state={clarifyReducer(checking, { type: "cancel" })} activity={null} disabled={false} notReady={false} {...given} />);

    // Assert
    expect(heading()).toHaveFocus();
    expect(heading()).toHaveAttribute("tabindex", "-1");
  });

  // [spec:app-tools#S26]
  it("S26 moves focus to the section heading when the check fails", () => {
    // Arrange
    const given = handlers();
    const checking = reach(begin);
    const { rerender } = render(<PreRunQuestions state={checking} activity={null} disabled={false} notReady={false} {...given} />);

    // Act
    rerender(<PreRunQuestions state={clarifyReducer(checking, outcome({ status: "failed", message: "Not signed in", signin: null }))} activity={null} disabled={false} notReady={false} {...given} />);

    // Assert
    expect(heading()).toHaveFocus();
  });
});

describe("the tool's own words on a failed check", () => {
  const failedWith = (answer?: string) => reach(begin, outcome({ status: "failed", message: "The check failed", signin: null, ...(answer !== undefined ? { answer } : {}) }));

  it("shows the message, then the answer under its label, with markup as literal text", () => {
    // Arrange
    const answer = '<a href="https://example.com">x</a> **bold** [link](https://example.com)';

    // Act
    const { container } = view(failedWith(answer));

    // Assert
    const said = screen.getByRole("region", { name: "What the tool said" });
    expect(said).toHaveTextContent(answer, { normalizeWhitespace: false });
    expect(said.children).toHaveLength(0);
    expect(container.querySelector("a")).toBeNull();
    expect(within(screen.getByRole("group", { name: "What needs attention in this section" })).getByText("The check failed").compareDocumentPosition(said) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("wraps a long answer in a bounded, scrollable, focusable box", () => {
    // Act
    view(failedWith("x".repeat(1000)));

    // Assert
    const said = screen.getByRole("region", { name: "What the tool said" });
    expect(said).toHaveClass("max-h-40", "overflow-y-auto", "[overflow-wrap:anywhere]");
    expect(said).toHaveAttribute("tabindex", "0");
  });

  // [spec:app-tools#S26]
  it("S26 announces the failure message in the live region, without the tool's own words", () => {
    // Arrange
    const given = handlers();
    const checking = reach(begin);
    const { rerender } = render(<PreRunQuestions state={checking} activity={null} disabled={false} notReady={false} {...given} />);
    const live = document.querySelector("[aria-live='polite']")!;

    // Act
    rerender(<PreRunQuestions state={failedWith("A long explanation")} activity={null} disabled={false} notReady={false} {...given} />);

    // Assert
    expect(document.querySelector("[aria-live='polite']")).toBe(live);
    expect(live).toHaveTextContent("The check failed");
    expect(live).not.toHaveTextContent("A long explanation");
    expect(within(live as HTMLElement).getByText("The check failed")).toHaveClass("sr-only");
  });

  it("adds nothing when the failure carries no answer", () => {
    // Act
    view(failedWith());

    // Assert
    expect(screen.queryByText("What the tool said")).not.toBeInTheDocument();
    expect(screen.getAllByRole("region")).toHaveLength(1);
  });
});

describe("a question's text and the refusal of a marker", () => {
  // [spec:app-tools#S23]
  it("S23 a marker in an answer is announced as an alert, tied to the field", () => {
    // Act
    view(clarifyReducer(asked(1), { type: "edit", id: "logo-kit.q1", text: "see <!-- here" }));

    // Assert
    expect(screen.getByRole("alert")).toHaveTextContent(/cannot contain/);
    expect(screen.getByRole("textbox", { name: /1\./ })).toHaveAccessibleDescription(/cannot contain/);
  });

  // [spec:app-tools#S23]
  it("S23 lets a long question and a long recommendation without a space break, so they never push the screen wider", () => {
    // Arrange
    const state = reach(begin, outcome({ status: "questions", round: 1, questions: [question(1, { text: "x".repeat(300), recommended: "y".repeat(200) })] }));

    // Act
    view(state);

    // Assert
    expect(screen.getByText(/^1\. x+$/)).toHaveClass("break-words");
    expect(screen.getByText(/^Recommended: y+$/)).toHaveClass("break-words");
  });
});

describe("at the cap", () => {
  // [spec:app-tools#S25]
  it("S25 offers Run anyway and Cancel and no Check again, and says why", async () => {
    // Arrange
    const user = userEvent.setup();
    const { onRunAnyway, onDismiss } = view(asked(2, 3, "cap-reached"));

    // Assert
    expect(screen.queryByRole("button", { name: "Check again" })).not.toBeInTheDocument();
    expect(document.querySelector("[aria-live='polite']")).toHaveTextContent(/still has questions after 3 checks/);
    await user.click(screen.getByRole("button", { name: "Run anyway" }));
    await user.click(screen.getByRole("button", { name: "Cancel" }));
    expect(onRunAnyway).toHaveBeenCalledTimes(1);
    expect(onDismiss).toHaveBeenCalledTimes(1);
    expect(screen.getByText("Check 3 of 3")).toBeInTheDocument();
  });

  // [spec:app-tools#S25]
  it("S25 Run anyway is off while an answer holds a marker or the screen is starting a run", () => {
    // Act
    const marked = clarifyReducer(asked(1, 3, "cap-reached"), { type: "edit", id: "logo-kit.q1", text: "[DEVTEAM:x]" });
    const { unmount } = view(marked);

    // Assert
    expect(screen.getByRole("button", { name: "Run anyway" })).toBeDisabled();
    unmount();
    view(asked(1, 3, "cap-reached"), { disabled: true });
    expect(screen.getByRole("button", { name: "Run anyway" })).toBeDisabled();
    expect(screen.getByRole("textbox", { name: /1\./ })).toBeDisabled();
  });
});

describe("when the destination cannot take a run", () => {
  // [spec:app-tools#S26]
  it("S26 turns off Check again, Retry and Run anyway, and leaves the fields editable", () => {
    // Act
    const { unmount } = view(asked(1, 1, "cap-reached"), { notReady: true });

    // Assert
    expect(screen.getByRole("button", { name: "Run anyway" })).toBeDisabled();
    expect(screen.getByRole("textbox", { name: /1\./ })).toBeEnabled();
    unmount();
    const second = view(asked(1), { notReady: true });
    expect(screen.getByRole("button", { name: "Check again" })).toBeDisabled();
    second.unmount();
    view(reach(begin, outcome({ status: "failed", message: "Broke", signin: null })), { notReady: true });
    expect(screen.getByRole("button", { name: "Check again" })).toBeDisabled();
  });
});

describe("when the check fails", () => {
  it("offers the check's log beside Check again, and only when there is one", async () => {
    const onDownloadLog = vi.fn();
    const failed = reach(begin, outcome({ status: "failed", message: "Broke", signin: null }));
    const without = view(failed);
    expect(screen.queryByRole("button", { name: "Download log" })).not.toBeInTheDocument();
    without.unmount();
    view(failed, { onDownloadLog });
    await userEvent.setup().click(screen.getByRole("button", { name: "Download log" }));
    expect(onDownloadLog).toHaveBeenCalledTimes(1);
  });

  // [spec:app-tools#S26]
  it("S26 shows the CLI's message in the section's problems with a Retry that asks again", async () => {
    // Arrange
    const user = userEvent.setup();
    const { onRetry } = view(reach(begin, outcome({ status: "failed", message: "The provider exited with code 2", signin: null })));

    // Assert
    const problems = screen.getByRole("group", { name: "What needs attention in this section" });
    expect(within(problems).getByText("The provider exited with code 2")).toBeInTheDocument();
    expect(within(problems).getByText("Fix what the message says, then check again.")).toBeInTheDocument();
    await user.click(within(problems).getByRole("button", { name: "Check again" }));
    expect(onRetry).toHaveBeenCalledTimes(1);
  });

  // [spec:app-tools#S26]
  it("S26 a missing sign-in names the command to copy and says to sign in", () => {
    // Act
    view(reach(begin, outcome({ status: "failed", message: "Not signed in", signin: "claude login" })));

    // Assert
    expect(screen.getByText(/Sign in to the AI tool/)).toBeInTheDocument();
    expect(screen.getByText("claude login")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Copy command" })).toBeInTheDocument();
  });

  // [spec:app-tools#S26]
  it("S26 draws the CLI's text as text, never as markup", () => {
    // Act
    view(reach(begin, outcome({ status: "failed", message: "<img src=x onerror=alert(1)>", signin: null })));

    // Assert
    expect(within(screen.getByRole("group", { name: "What needs attention in this section" })).getByText("<img src=x onerror=alert(1)>")).toBeInTheDocument();
    expect(document.querySelector("img")).toBeNull();
  });
});

describe("a stale result", () => {
  // [spec:app-tools#S28]
  it("S28 says once that the questions were dropped and shows no fields", () => {
    // Act
    const stale = clarifyReducer(asked(1), { type: "keyChanged", key: "k2" });
    view(stale);

    // Assert
    expect(document.querySelector("[aria-live='polite']")).toHaveTextContent(/earlier questions were dropped/);
    expect(screen.queryByRole("textbox")).not.toBeInTheDocument();
  });
});

describe("a question's text in the state of the screen", () => {
  // [spec:app-tools#S23]
  it("S23 edits made through the reducer show in the field (controlled input)", async () => {
    // Arrange
    const user = userEvent.setup();
    function Harness() {
      const [state, dispatch] = useReducer(clarifyReducer, asked(1));
      return <PreRunQuestions state={state} activity={null} disabled={false} notReady={false} {...handlers()} onEdit={(id, text) => dispatch({ type: "edit", id, text })} />;
    }
    render(<Harness />);

    // Act
    await user.type(screen.getByRole("textbox", { name: /1\./ }), "Line one{Enter}Line two");

    // Assert
    expect(screen.getByRole("textbox", { name: /1\./ })).toHaveValue("Line one\nLine two");
  });
});
