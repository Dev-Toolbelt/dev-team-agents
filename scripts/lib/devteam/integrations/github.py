"""GitHub (github.com and GitHub Enterprise Server) over the REST API."""

from __future__ import annotations

import re
import subprocess
import urllib.parse

from ..errors import UsageError
from . import http
from .base import check_token, fact, field

DEFAULT_API_URL = "https://api.github.com"
# Owner and name may contain dots, but neither may be only dots (`.`, `..`): the value
# will one day be part of an API path, and must never walk out of it.
_REPO_RE = re.compile(r"^(?!\.+/)[A-Za-z0-9_.-]+/(?!\.+$)[A-Za-z0-9_.-]+$")


#: Inline review threads of the most recently merged pull requests (ADR-0050). Resolution and
#: outdatedness exist only in GraphQL; the REST comment list carries neither.
REVIEW_THREADS_QUERY = (
    "query($owner:String!,$name:String!,$prs:Int!){repository(owner:$owner,name:$name){"
    "pullRequests(states:MERGED,first:$prs,orderBy:{field:UPDATED_AT,direction:DESC}){nodes{"
    "number url reviewThreads(first:50){nodes{isResolved isOutdated path "
    "comments(first:1){nodes{body}}}}}}}}"
)


class GitHub:
    name = "github"
    origin_key = "api_url"
    title = "GitHub"
    description = "Read repositories and sign in with a personal access token."
    homepage = "https://github.com"
    auth = {
        "kind": "token",
        "label": "Personal access token",
        "help": "A fine-grained or classic personal access token. It is stored in the OS "
        "secret store, never in a file the project shares.",
    }
    fields = [
        field(
            "api_url", "account", "API URL", required=True, default=DEFAULT_API_URL,
            placeholder="https://api.github.com",
            help="https://api.github.com, or https://<host>/api/v3 for GitHub Enterprise Server.",
        ),
        field(
            "repository", "project", "Repository", placeholder="owner/name", resource="repos",
            help="The repository this project works against. Suggested from the git remote "
            "when its host matches the API URL's.", prepare=True,
        ),
    ]

    def normalize(self, key, value):
        value = value.strip()
        if key == "api_url":
            return http.validate_base_url(value, "api_url")
        if key == "repository":
            if not _REPO_RE.match(value):
                raise UsageError("repository must look like owner/name")
            return value
        raise UsageError("unknown field {!r}".format(key))

    def _headers(self, token):
        return {
            "Authorization": "Bearer {}".format(check_token(token)),
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }

    def test(self, account, token):
        data, headers = http.get_json(account["api_url"], "/user", self._headers(token))
        if not isinstance(data, dict) or not data.get("login"):
            raise http.FetchError("unreachable", "The server did not answer like the GitHub API")
        scopes = headers.get("X-OAuth-Scopes")
        if scopes is None:
            scope_text = "fine-grained"
        else:
            scope_text = scopes.strip() or "none"
        facts = [fact("Account", data["login"], "positive")]
        if data.get("name"):
            facts.append(fact("Name", data["name"]))
        facts.append(fact("Token scopes", scope_text))
        remaining, limit = headers.get("X-RateLimit-Remaining"), headers.get("X-RateLimit-Limit")
        if remaining is not None and limit is not None:
            low = remaining.strip().isdigit() and int(remaining) < 50
            facts.append(fact("Rate limit", "{} / {} remaining".format(remaining, limit),
                              "warning" if low else "neutral"))
        return {"ok": True, "state": "connected",
                "summary": "Signed in as {}".format(data["login"]), "facts": facts}

    def resources(self, kind, account, token):
        if kind == "owners":
            # Where a new repository can go: the token's own login first, then each organisation it
            # belongs to. Membership is not permission to create there; the repository check of a
            # workflow's preflight is what decides that.
            login = self.login(account, token)
            partial = False
            try:
                found = self.organizations(account, token)
            except http.FetchError as exc:
                # A token that may not list organisations (a fine-grained one, or one without
                # `read:org`) still has its own account to offer; the list is marked partial.
                if exc.http_status not in (403, 404):
                    raise
                found, partial = [], True
            organisations = sorted(set(found) - {login}, key=str.lower)
            items = [{"value": login, "label": login, "kind": "user"}]
            items += [{"value": name, "label": name, "kind": "organization"} for name in organisations]
            return {"items": items, "truncated": partial or len(found) >= 100}
        if kind != "repos":
            raise UsageError("unknown resource kind {!r} for github".format(kind),
                             hint="Available: repos, owners")
        data, headers = http.get_json(
            account["api_url"], "/user/repos", self._headers(token),
            query={"per_page": "100", "sort": "updated"},
        )
        if not isinstance(data, list):
            raise http.FetchError("unreachable", "The server did not answer like the GitHub API")
        items = [
            {"value": repo["full_name"], "label": repo["full_name"]}
            for repo in data
            if isinstance(repo, dict) and isinstance(repo.get("full_name"), str)
        ]
        truncated = 'rel="next"' in (headers.get("Link") or "")
        return {"items": items, "truncated": truncated}

    def review_threads(self, account, token, repository, merged_prs=50):
        """The GraphQL ``pullRequests`` nodes for ``repository`` (``owner/name``), newest merged first."""
        owner, _, name = repository.partition("/")
        base = http.validate_base_url(account["api_url"], "api_url")
        # GitHub Enterprise Server serves GraphQL at <host>/api/graphql, beside /api/v3.
        base = base[: -len("/v3")] if base.endswith("/api/v3") else base
        data, _headers = http.post_json(
            base, "/graphql", self._headers(token),
            {"query": REVIEW_THREADS_QUERY, "variables": {"owner": owner, "name": name, "prs": merged_prs}},
        )
        try:
            return data["data"]["repository"]["pullRequests"]["nodes"]
        except (KeyError, TypeError):
            raise http.FetchError("unreachable", "The server did not answer like the GitHub API") from None

    def login(self, account, token):
        """The login the token belongs to (read-only: ``GET /user``)."""
        data, _headers = http.get_json(account["api_url"], "/user", self._headers(token))
        if not isinstance(data, dict) or not isinstance(data.get("login"), str) or not data["login"]:
            raise http.FetchError("unreachable", "The server did not answer like the GitHub API")
        return data["login"]

    def organizations(self, account, token):
        """Logins of the organisations the token's user belongs to (read-only)."""
        data, _headers = http.get_json(
            account["api_url"], "/user/orgs", self._headers(token), query={"per_page": "100"}
        )
        if not isinstance(data, list):
            raise http.FetchError("unreachable", "The server did not answer like the GitHub API")
        return [org["login"] for org in data if isinstance(org, dict) and isinstance(org.get("login"), str)]

    def get_repository(self, account, token, owner, name):
        """The repository object, or ``None`` when it does not exist (read-only)."""
        try:
            data, _headers = http.get_json(
                account["api_url"], _repo_path(owner, name), self._headers(token)
            )
        except http.FetchError as exc:
            if exc.http_status == 404:
                return None
            raise
        if not isinstance(data, dict):
            raise http.FetchError("unreachable", "The server did not answer like the GitHub API")
        return data

    def pull_requests(self, account, token, owner, name, state):
        """``(rows, has_next)``: the newest page (100) of the repository's pull requests in ``state`` (read-only)."""
        data, headers = http.get_json(
            account["api_url"], _repo_path(owner, name) + "/pulls", self._headers(token),
            query={"state": state, "sort": "updated", "direction": "desc", "per_page": "100"},
        )
        if not isinstance(data, list):
            raise http.FetchError("unreachable", "The server did not answer like the GitHub API")
        return data, 'rel="next"' in (headers.get("Link") or "")

    def get_branch(self, account, token, owner, name, branch):
        """``GET /repos/{owner}/{name}/branches/{branch}``: the payload with ``protected`` and ``commit.sha`` (read-only)."""
        data, _headers = http.get_json(
            account["api_url"], _repo_path(owner, name) + "/branches/" + _branch_path(branch), self._headers(token)
        )
        if not isinstance(data, dict):
            raise http.FetchError("unreachable", "The server did not answer like the GitHub API")
        return data

    def protected_branches(self, account, token, owner, name):
        """The first page (100) of the branches GitHub lists as protected (read-only; ADR-0125)."""
        data, _headers = http.get_json(
            account["api_url"], _repo_path(owner, name) + "/branches", self._headers(token),
            query={"protected": "true", "per_page": "100"},
        )
        if not isinstance(data, list):
            raise http.FetchError("unreachable", "The server did not answer like the GitHub API")
        return data

    def delete_branch(self, account, token, owner, name, branch):
        """``DELETE /repos/{owner}/{name}/git/refs/heads/{branch}`` (a write; ADR-0084).

        Returns ``None`` on success. A refusal (403 protected or no permission, 404 already gone, 422)
        raises ``http.FetchError`` carrying ``http_status``.
        """
        http.request_json(
            "DELETE", account["api_url"], _repo_path(owner, name) + "/git/refs/heads/" + _branch_path(branch),
            self._headers(token),
        )

    def repository_has_commits(self, account, token, owner, name):
        """True when the repository has at least one commit; an empty one answers HTTP 409."""
        try:
            data, _headers = http.get_json(
                account["api_url"], _repo_path(owner, name) + "/commits", self._headers(token),
                query={"per_page": "1"},
            )
        except http.FetchError as exc:
            if exc.http_status == 409:
                return False
            raise
        return bool(data)

    def create_repository(self, account, token, owner, name, private):
        """Create ``owner/name`` under the token's user or under the organisation ``owner``.

        The user endpoint is chosen when ``owner`` is the token's own login, the organisation
        endpoint otherwise. Returns the created repository object.
        """
        owner, name = self.normalize("repository", "{}/{}".format(owner, name)).split("/", 1)
        if owner.lower() == self.login(account, token).lower():
            path = "/user/repos"
        else:
            path = "/orgs/{}/repos".format(urllib.parse.quote(owner, safe=""))
        data, _headers = http.post_json(
            account["api_url"], path, self._headers(token),
            {"name": name, "private": bool(private), "auto_init": False},
        )
        if not isinstance(data, dict) or not data.get("full_name"):
            raise http.FetchError("unreachable", "The server did not answer like the GitHub API")
        return data

    def detect(self, project_root, account):
        web_host = (urllib.parse.urlsplit(web_origin(account["api_url"])).hostname or "").lower()
        try:
            out = subprocess.run(
                ["git", "remote", "get-url", "origin"], cwd=str(project_root),
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=5, check=False,
            )
        except (OSError, subprocess.SubprocessError):
            return {}
        if out.returncode != 0:
            return {}
        repo = parse_remote(out.stdout.decode("utf-8", "replace").strip(), web_host)
        return {"repository": repo} if repo else {}


def _repo_path(owner, name):
    return "/repos/{}/{}".format(urllib.parse.quote(owner, safe=""), urllib.parse.quote(name, safe=""))


_BRANCH_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9._/+@#-]*$")


def _branch_path(branch):
    """``branch`` as the tail of an API path; names git would refuse, or that could walk out of it, are refused."""
    if (not isinstance(branch, str) or _BRANCH_RE.fullmatch(branch) is None or ".." in branch or "//" in branch
            or branch.endswith(("/", ".", ".lock")) or "/." in branch or "@{" in branch):
        raise UsageError("not a branch name this adapter will send")
    return urllib.parse.quote(branch, safe="/")


def web_origin(api_url):
    """``scheme://host`` of the web site behind ``api_url`` (no path, no credentials)."""
    parts = urllib.parse.urlsplit(api_url)
    host = (parts.hostname or "").lower()
    if host == "api.github.com":
        return "https://github.com"
    return "{}://{}".format(parts.scheme, parts.netloc.rsplit("@", 1)[-1].lower())


_SCP_RE = re.compile(r"^(?:[^@/]+@)?(?P<host>[^:/]+):(?P<path>[^/].*)$")


def parse_remote(url, web_host):
    """``owner/name`` when ``url`` points at ``web_host``, else ``None``."""
    host = path = None
    if "://" in url:
        try:
            parsed = urllib.parse.urlsplit(url)
            host, path = parsed.hostname, parsed.path
        except ValueError:
            return None
    else:
        match = _SCP_RE.match(url)
        if match:
            host, path = match.group("host"), match.group("path")
    if not host or host.lower() != web_host:
        return None
    path = path.strip("/")
    if path.endswith(".git"):
        path = path[:-4]
    return path if _REPO_RE.match(path) else None
