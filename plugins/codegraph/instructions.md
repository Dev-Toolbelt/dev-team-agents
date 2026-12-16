## CodeGraph

To find a definition, its callers or what a change would touch, ask this project's code index before searching raw files: the `codegraph_explore` MCP tool or, without it (as in some subagents), `CODEGRAPH_TELEMETRY=0 codegraph explore "<question>"`. Search only when the index does not answer.

`.codegraph/` is git-ignored; never commit it. Rebuild with `devteam plugin run codegraph index`; never run `codegraph install`.
