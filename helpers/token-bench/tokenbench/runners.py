"""How one task is launched headless on each provider, and how its cost is read back.

The launch line is owned by the harness and not borrowed from ``headless-run.json``: that file
is product code the arms under test are allowed to change, and a baseline has to stay comparable.
Only the ``claude`` runner feeds the full metrics. ``opencode`` and ``codex`` build an argv and
parse usage totals from their event streams; neither has been exercised against a live session.
"""

from __future__ import annotations

import json
import os

UNATTENDED_MARKER = "[DEVTEAM:UNATTENDED]"

# Aliases in agent frontmatter move over time; both arms must resolve them to the same ids.
CLAUDE_MODELS = {
    "ANTHROPIC_DEFAULT_SONNET_MODEL": "claude-sonnet-5-5",
    "ANTHROPIC_DEFAULT_OPUS_MODEL": "claude-opus-5-5",
}

_DENIED_HOME_PATHS = (
    "~/.ssh", "~/.aws", "~/.gnupg", "~/.config/gcloud", "~/.azure", "~/.kube", "~/.docker",
    "~/.config/gh", "~/.netrc", "~/.npmrc", "~/.git-credentials", "~/.codex/auth.json",
    "~/.claude/.credentials.json",
)

_ENV_NAMES = {
    "PATH", "HOME", "USER", "LOGNAME", "SHELL", "LANG", "TERM", "TMPDIR", "SYSTEMROOT",
    "SSL_CERT_FILE", "SSL_CERT_DIR", "NODE_EXTRA_CA_CERTS", "HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY",
    "CLAUDE_CONFIG_DIR", "CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN",
    "ANTHROPIC_BASE_URL", "OPENAI_API_KEY", "CODEX_API_KEY", "CODEX_HOME",
}


def command_prompt(provider, task):
    args = "{} {}".format(task["args"], UNATTENDED_MARKER)
    if provider == "claude":
        return "/devteam:{} {}".format(task["command"], args)
    if provider == "codex":
        return "$devteam-{} {}".format(task["command"], args)
    if provider == "opencode":
        return args
    raise ValueError("no runner for provider {!r}".format(provider))


def argv(provider, task, session_id, budget, core_dir, deny_read):
    prompt = command_prompt(provider, task)
    if provider == "claude":
        denied = list(_DENIED_HOME_PATHS) + [str(path) for path in deny_read]
        settings = {
            "permissions": {
                "additionalDirectories": [str(core_dir)],
                "allow": ["Read(/{}/**)".format(core_dir)],
                "deny": ["Edit(/{}/**)".format(core_dir)]
                + ["Read({}/**)".format(p if p.startswith("~") else "/" + p) for p in denied],
            },
            "sandbox": {
                "enabled": True,
                "autoAllowBashIfSandboxed": True,
                "allowUnsandboxedCommands": False,
                "failIfUnavailable": True,
                "network": {"allowedDomains": []},
                "filesystem": {"denyRead": denied, "denyWrite": [str(core_dir)]},
            },
        }
        return [
            "claude", "-p", prompt,
            "--session-id", session_id,
            "--model", CLAUDE_MODELS["ANTHROPIC_DEFAULT_SONNET_MODEL"],
            "--max-budget-usd", "{:.2f}".format(budget),
            "--output-format", "stream-json", "--verbose",
            "--permission-mode", "acceptEdits", "--permission-prompts", "none",
            "--strict-mcp-config", "--setting-sources", "project",
            "--disallowedTools", "WebFetch", "WebSearch",
            "--settings", json.dumps(settings, separators=(",", ":")),
        ]
    if provider == "codex":
        return [
            "codex", "exec", "--json", "--ignore-user-config", "--ignore-rules", "--skip-git-repo-check",
            "--ephemeral", "--sandbox", "workspace-write",
            "-c", 'approval_policy="never"', "-c", 'web_search="disabled"',
            "-c", "sandbox_workspace_write.network_access=false", prompt,
        ]
    return ["opencode", "run", "--format", "json", "--command", "devteam:" + task["command"], prompt]


def child_env(provider, store, shim_dir):
    env = {key: value for key, value in os.environ.items() if key in _ENV_NAMES or key.startswith("LC_")}
    env["PATH"] = os.pathsep.join([str(shim_dir), env.get("PATH", "")])
    env["DEVTEAM_HOME"] = str(store)
    env["DEVTEAM_PLATFORM"] = "linux"
    env["DEVTEAM_UNATTENDED_RUN"] = "1"
    if provider == "claude":
        env.update(CLAUDE_MODELS)
        env["DISABLE_AUTOUPDATER"] = "1"
        env["CLAUDE_CODE_DISABLE_AUTO_MEMORY"] = "1"
    if provider == "opencode":
        env["OPENCODE_CONFIG_CONTENT"] = json.dumps({"permission": {"webfetch": "deny", "websearch": "deny"}})
    return env


def parse_events(provider, lines):
    """``{"usage", "cost_usd", "text", "error"}`` from a provider's JSON event stream.

    ``cost_usd`` is None when the stream carries no price.
    """
    usage = {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0}
    cost, text, error = None, "", None
    for line in lines:
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if not isinstance(event, dict):
            continue
        kind = event.get("type")
        if provider == "claude" and kind == "result":
            raw = event.get("usage") or {}
            usage = {
                "input": raw.get("input_tokens", 0), "output": raw.get("output_tokens", 0),
                "cache_read": raw.get("cache_read_input_tokens", 0),
                "cache_write": raw.get("cache_creation_input_tokens", 0),
            }
            cost = event.get("total_cost_usd")
            text = event.get("result") or ""
            if event.get("is_error"):
                error = event.get("subtype") or "error"
        elif provider == "codex":
            if kind == "turn.completed":
                raw = event.get("usage") or {}
                cached = raw.get("cached_input_tokens", 0)
                usage["input"] += raw.get("input_tokens", 0) - cached
                usage["cache_read"] += cached
                usage["output"] += raw.get("output_tokens", 0)
            elif kind == "item.completed" and (event.get("item") or {}).get("type") == "agent_message":
                text = event["item"].get("text") or text
            elif kind in ("turn.failed", "error"):
                error = kind
        elif provider == "opencode":
            part = event.get("part") or {}
            if kind == "step_finish":
                tokens = part.get("tokens") or {}
                cache = tokens.get("cache") or {}
                usage["input"] += tokens.get("input", 0)
                usage["output"] += tokens.get("output", 0) + tokens.get("reasoning", 0)
                usage["cache_read"] += cache.get("read", 0)
                usage["cache_write"] += cache.get("write", 0)
                if part.get("cost") is not None:
                    cost = (cost or 0) + part["cost"]
            elif kind == "text":
                text = part.get("text") or text
            elif kind == "error":
                error = "error"
    return {"usage": usage, "cost_usd": cost, "text": text, "error": error}
