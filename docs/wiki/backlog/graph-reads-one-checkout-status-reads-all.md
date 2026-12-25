# Sprint graph reads one checkout, status reads the freshest copy

**Origin:** embedded learn pass, readable sprint status (`/devteam:sprint status`) | 2026-12-25
**Tags:** sprint_graph, _freshest_copy, _unmerged, _status_entries, devteam backlog status, sprint dependency graph, sprint integration worktree, structurally_ready

> Build the sprint graph once per report and take each sprint's state from the status entries, not from the graph: a sprint running in its integration worktree still looks pending in the graph.

---

## What it is

`scripts/lib/devteam/backlog.py` has two readers of the sprint files, and they see different copies:

- `sprint_graph(root, scope)` reads sprint files only from the checkout it is given. It returns nodes, edges and declared conflicts.
- `status(root, scope)` gives each sprint the copy that is furthest along. It picks the copy with `_freshest_copy`, which can be a worktree.

## How it works

1. `status_report` calls `_dependencies`, which calls `sprint_graph(base)` once for the whole project (only when some sprint is open).
2. `_index_graph` turns that result into lookup maps. `_scope_graph` cuts one scope from those maps, so the files are not read again per scope.
3. The state of each sprint comes from `status()` entries. The graph supplies only edges, adjacency and conflicts.
4. `_unmerged` lists the sprints that read as done from a worktree while the main checkout's own copy is not done.
5. `_off_base` names the branch of the main checkout when it is not the base branch, so the text can say what "merged" means.

Per-scope `sprint_graph(root, scope)` calls cost too much: one call per scope took 43.5 s with 100 scopes.

## Gotchas

- **State comes from status, not the graph.** A sprint running or finished in its integration worktree is still `pending` in the main checkout's graph. Read its state from the status entries.
- **"Read from a worktree" does not mean "not merged".** On a tie, a live claim makes the worktree copy win even when the main checkout's copy is also done. `_unmerged` checks the main checkout's own copy, so a merged sprint is not reported as "done, not merged yet".
- **"Done in the main checkout" depends on its branch.** The check uses whatever branch the main checkout is on. When that branch is not the base branch, the text names it. Otherwise a sprint can look merged on a feature branch.
- **`structurally_ready` is not integration proof.** `sprint_graph` marks a sprint ready when its predecessors are `done` in the checkout it reads. It does not prove the commits reached the base branch.
- **Legacy sprints have no scope.** `sprint-<n>` files are kept whole under the `legacy` scope, and only their own errors are reported.

## References

- `scripts/lib/devteam/backlog.py` § `sprint_graph`, `_freshest_copy`, `_unmerged`, `_off_base`, `_index_graph`, `_scope_graph`.
- `docs/development/plan-readable-sprint-status.md`.
