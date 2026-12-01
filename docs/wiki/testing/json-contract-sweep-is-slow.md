# The JSON Contract Sweep Takes Minutes, Not Seconds

**Origin:** devteam git cleanup scoped test run | 2026-12-01
**Tags:** test_json_contract, ContractSweepTest, json contract sweep, slow test, scoped backend tests, unittest, test timeout, incomplete run

> `tests/test_json_contract.py` takes about ten minutes. An agent that caps the run or waits silently reports a false "incomplete" result, so run it in the background and wait for the finish.

---

## What it is
`ContractSweepTest` in `tests/test_json_contract.py` runs three sweeps over the CLI's `--json` output. It is the contract check for every subcommand (ADR-0014), so it cannot be skipped when CLI output changes.

## How it works
Measured on a loaded machine:

| Sweep | Time |
|-------|------|
| First sweep | ~335 s |
| Second sweep | ~135 s |
| Third sweep | ~120 s |
| Total | ~10 min |

The full scoped backend set takes ~19 min. Run it through the CI command, `python3 -m unittest`. No system `pytest` is installed on this machine.

## Gotchas
- A run that finishes in under a minute did not run the sweeps. Check the test count before reporting a pass.
- A foreground command with a short timeout kills the sweep mid-run. Report that as "timed out", not "incomplete".
- Start the run in the background, then wait for its exit status before reporting a result.

## References
- ADR-0014 (CLI `--json` contract)
- `tests/test_json_contract.py`
- `skills/shared/scoped-test-execution/SKILL.md`
