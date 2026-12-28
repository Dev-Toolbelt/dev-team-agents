# Plan — Verify a local Autopilot checkpoint in Codex

**Status:** Approved in the conversation on 2026-12-21 for a local run only.

## Context and scope

Two approved plans stopped before their first step. Investigate prompt submission,
the asynchronous choice and the shell invocation. Fix the shared workflow and test
all providers before exercising the live checkpoint below. Keep the original
project and the base checkout unchanged. No push, PR, merge or deployment.

## Steps

| # | Action | Files / Areas Affected | Complexity | Par. |
|---|---|---|---|---|
| 1 | Verify local checkpoint | Run the focused consent tests, review their outcome and record the evidence in this plan in a local commit | Medium | — |

## Definition of done

Confirm the run has no remote grants, the completed step records the exact Git
commit, the working tree is clean and the run ends successfully. Report any
missing native event separately from the results of dispatcher tests.
