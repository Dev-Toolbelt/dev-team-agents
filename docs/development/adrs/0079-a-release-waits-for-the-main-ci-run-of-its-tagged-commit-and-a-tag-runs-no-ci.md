# ADR-0079: A release waits for the main CI run of its tagged commit, and a tag runs no CI

**Date:** 2026-11-30
**Status:** Accepted
**Deciders:** dev-team-agents maintainers; `software-architect`
**Applies to:** `.github/workflows/ci.yml`, `.github/workflows/release.yml`, `.github/workflows/ci-retry.yml`, `.github/workflows/tag-name.yml`, `.github/scripts/ci/ci_runs.py`

## Context

Releasing `v2.51.0` and `app-v0.2.0` took most of a day. Little of it was testing:

- Pushing a tag ran the whole `ci.yml` again on a commit `main` had just tested. On `v2.51.0` that
  second run took 5 h 20 min, almost all of it one macOS job waiting for a runner.
- macOS jobs ended again and again with "The job was not acquired by Runner of type hosted even after
  multiple attempts". Each loss needed a manual re-run before the release could go on.
- Each CI run asked for five macOS runners, three of them for provider-contract jobs that finish in
  under a minute.
- `release.yml` did not wait for CI at all. It ran beside the tag's CI and could publish while that CI
  was red or cancelled.

## Decision

1. **A tag runs no CI.** `ci.yml` triggers on pull requests and pushes to `main` only.
   `tag-name.yml` checks every pushed tag's name, malformed ones included, which `release.yml` cannot
   do because it starts only on names that already match.
2. **A release builds nothing until the CI run of `main` for the tagged commit ended green.**
   `release.yml`'s first job, `ci-passed`, runs `ci_runs.py wait-green`, and every root job of the
   release `needs` it. It waits up to 90 minutes. A commit `main` never ran CI for is refused after five
   minutes, so **a release is always a commit of `main`**; a hotfix tag on another branch is not
   possible without changing this decision.
3. **No run of `main` is ever cancelled or superseded.** A push to `main` gets a concurrency group of
   its own commit, so a newer merge cannot take away the verdict a tag depends on. Pull-request runs
   still cancel the run they supersede.
4. **Jobs that never got a runner are re-run, and nothing else is.** `ci-retry.yml`, on the end of a
   failed CI or Release run of this repository, re-runs the failed jobs only when every red job has no
   runner, no step and the runner-loss annotation, up to attempt 4. `wait-green` counts such a run as
   still running, and reports it red if no retry starts within 10 minutes.
5. **One macOS job runs the provider contracts.** Linux keeps one job per provider (each on a clean
   machine); macOS runs every provider in turn, each with a `HOME` of its own, and fails at the end
   naming the failed ones. `tests/test_ci_runs.py` checks both lists against `ALL_PROVIDERS`.
6. **The decisions live in a tested script, not in YAML.** `ci_runs.py` holds them as pure functions
   over the GitHub API's JSON; the workflows only call it.

## Consequences

- One full CI run per release less, and three macOS runner requests per CI run instead of five.
- Coverage is unchanged: the commit a release publishes is the one CI tested, now required to be green.
  The release is stricter than before, since it can no longer publish beside a red CI.
- A burst of merges runs one full CI per commit, macOS included, because no `main` run is cancelled.
- `ci-retry.yml` acts only once it is on the default branch, since `workflow_run` runs the default
  branch's copy. Whether a re-run requested with `GITHUB_TOKEN` fires `workflow_run` again, so that
  attempts 2 to 4 chain, is not confirmed; if it does not, one automatic retry happens and
  `wait-green`'s 10-minute grace reports the rest.
- When `ci-passed` gives up, the recovery is to re-run the failed `main` jobs and then the release;
  nothing was published, and `ci-passed` checks again.
- The gate protects release quality, not access. `release.yml` runs from the tagged commit, so whoever
  can push a tag can change the gate on that commit. Limiting who may create `v*` and `app-v*` tags (a
  tag ruleset) and putting the signing secrets behind an environment with reviewers is a repository
  setting this decision does not make.

## Alternatives Considered

| Alternative | Why rejected |
|-------------|-------------|
| Keep CI on tags and only retry runner losses | Still one duplicate full run per release on the same commit, macOS included |
| A merge queue running CI once per change | Needs branch protection or rulesets on `main`, a repository setting outside this change; it can follow later |
| Paid larger macOS runners or a self-hosted Mac | A cost decision, and a self-hosted runner on a public repository must never run pull-request jobs from forks |
| Retry every failed job a fixed number of times | Would turn a flaky or real test failure green by repetition |
