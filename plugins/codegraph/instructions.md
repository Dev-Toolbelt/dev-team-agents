## CodeGraph

This project has a CodeGraph index of its code in `.codegraph/`. To find where a symbol is defined, who calls it, or what a change would touch, ask the index before searching raw files: the `codegraph_explore` MCP tool, or, where that tool is not available (as in some subagents), `CODEGRAPH_TELEMETRY=0 codegraph explore "<question>"` from the shell. Fall back to search tools only when the index does not answer.

`.codegraph/` is git-ignored and never committed. Rebuild it with `devteam plugin run codegraph index`; never run `codegraph install`.
