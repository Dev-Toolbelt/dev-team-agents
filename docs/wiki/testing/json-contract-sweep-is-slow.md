# The JSON Contract Sweep Takes Minutes, Not Seconds

**Origin:** devteam git cleanup scoped test run | 2026-12-01
**Tags:** test_json_contract, test_json_contract_sweep_, json contract sweep, slow test, scoped backend tests, unittest, test timeout, incomplete run

> The CLI `--json` contract sweeps take about ten minutes in total (measured before the split). An agent that caps the run or waits silently reports a false "incomplete" result, so run them in the background and wait for the finish.

---

## What it is
Five modules run the sweeps over the CLI's `--json` output: `tests/test_json_contract_sweep_empty.py` (empty store), `tests/test_json_contract_sweep_unbound.py` (installed, unbound store) and `tests/test_json_contract_sweep_bound_1.py` to `_bound_3.py` (installed and bound project). `tests/test_json_contract.py` keeps the discovery and surface checks. It is the contract check for every subcommand (ADR-0014), so it cannot be skipped when CLI output changes. The split is ADR-0108 section 3, amended by ADR-0132.

## How it works
Measured on a loaded machine before the split into five modules, when one class ran three sweeps:

| Sweep | Time |
|-------|------|
| First sweep | ~335 s |
| Second sweep | ~135 s |
| Third sweep | ~120 s |
| Total | ~10 min |

The full scoped backend set took ~19 min before the split. Run the five sweep modules from `tests/`:

```bash
python3 -m unittest discover -p 'test_json_contract_sweep_*.py'
```

Before a run, list the modules the pattern matches: `ls test_json_contract_sweep_*.py` from `tests/` must show five files. No system `pytest` is installed on this machine.

## Gotchas
- A run that finishes in under a minute did not run the sweeps. Check the test count before reporting a pass.
- A foreground command with a short timeout kills the sweep mid-run. Report that as "timed out", not "incomplete".
- Start the run in the background, then wait for its exit status before reporting a result.

## References
- ADR-0014 (CLI `--json` contract)
- `tests/test_json_contract.py` and `tests/test_json_contract_sweep_*.py`
- `tests/json_contract_support.py` (`ContractSweepBase`)
- `skills/shared/scoped-test-execution/SKILL.md`
