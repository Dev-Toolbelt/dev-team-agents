"""Safe, retryable local preparation for a GitHub project binding (ADR-0102)."""
from __future__ import annotations

import os
import subprocess
import tempfile
from pathlib import Path

from . import bind, gitignore, paths, provider_binary
from .errors import ConflictError, EnvError
from .integrations import github as github_module
from .integrations import http as integration_http
from .project_step import _auth_env, _origin_points_at, _remote_url, _scrub


def _run(root, *args, env=None, avoid=()):
    base = {"GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_TERMINAL_PROMPT": "0", "GIT_OPTIONAL_LOCKS": "0"}
    if env:
        base.update(env)
    avoided = (str(root), *(str(path) for path in avoid))
    prefix, missing = provider_binary.resolve("git", cwd=str(root), avoid=avoided)
    if not prefix or missing:
        return subprocess.CompletedProcess(["git", *args], 127, "", "git is unavailable")
    command = [*prefix, "--no-pager", "-c", "core.hooksPath=" + os.devnull, "-c", "core.fsmonitor=false", "-c", "credential.helper=", "-c", "http.followRedirects=false", "-c", "core.autocrlf=false", "-c", "protocol.allow=never", "-c", "submodule.recurse=false", "-c", "fetch.recurseSubmodules=false", "-c", "remote.origin.promisor=false", "-c", "remote.origin.partialclonefilter=", "-c", "filter.lfs.required=false", *args]
    try:
        return subprocess.run(command, cwd=str(root), text=True, stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              env=provider_binary.with_filtered_path({"PATH": os.environ.get("PATH", ""), **base}, avoid=avoided, cwd=str(root)), timeout=120)
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(command, 124, "", "timed out")


def _gitdir(root):
    return (root / ".git").exists()


def _assert_safe_git_layout(root):
    """Refuse a gitdir or hygiene destination which could escape the project."""
    dotgit = root / ".git"
    if dotgit.is_symlink() or (dotgit.exists() and not dotgit.is_dir()):
        raise ConflictError("project Git directory is not a local directory", details={"reason": "enclosing_repository"})
    if not dotgit.exists():
        return
    info = dotgit / "info"
    exclude = info / "exclude"
    if info.is_symlink() or exclude.is_symlink() or (info.exists() and not info.is_dir()):
        raise ConflictError("Git hygiene destination is not a local directory", details={"reason": "path_collision"})


def _assert_safe_repository_config(root):
    """Repository configuration must not redirect transport or execute project programs."""
    configured = _run(root, "config", "--local", "--includes", "--list")
    if configured.returncode not in (0, 1):
        raise EnvError("cannot inspect local Git configuration", details={"reason": "git_failed"})
    unsafe = ("include.", "includeif.", "url.", "protocol.", "filter.", "merge.", "diff.")
    for line in configured.stdout.splitlines():
        key = line.partition("=")[0].lower()
        if key.startswith(unsafe) or key.endswith(".uploadpack") or key.endswith(".receivepack"):
            raise ConflictError("local Git configuration blocks safe preparation", details={"reason": "git_failed"})


def _assert_owned_repository(root):
    """Refuse a planted gitfile or a project nested in somebody else's checkout."""
    top = _run(root, "rev-parse", "--show-toplevel")
    if top.returncode:
        raise ConflictError("project Git directory cannot be validated", details={"reason": "enclosing_repository"})
    try:
        actual = Path(top.stdout.strip()).resolve()
    except OSError:
        raise ConflictError("project Git directory cannot be validated", details={"reason": "enclosing_repository"})
    if actual != root.resolve():
        raise ConflictError("the project is inside another repository", details={"reason": "enclosing_repository"})


def _assert_no_local_execution_config(root):
    """FF checkout must not activate a repository-owned clean/smudge program."""
    configured = _run(root, "config", "--local", "--get-regexp", r"^(filter|diff|merge)\.")
    if configured.returncode not in (0, 1):
        raise EnvError("cannot inspect local Git execution configuration: " + _scrub(configured.stderr))
    if configured.returncode == 0 and configured.stdout.strip():
        raise ConflictError("local Git execution configuration blocks safe preparation", details={
            "reason": "git_failed",
        })


def _phase(rows, name, status, message):
    rows.append({"id": name, "status": status, "message": message[:300]})


def _hygiene(root, project_id):
    changed, _action, _exclude_action = bind.restore_git_hygiene(root, project_id)
    return changed


def _assert_safe_hygiene_paths(root):
    for relative in (".gitignore", ".git/info/exclude"):
        candidate = root / relative
        if candidate.is_symlink():
            raise ConflictError("refusing Git hygiene through a symbolic link", details={
                "reason": "path_collision", "paths": [relative],
            })


def _relative_paths(output):
    paths = []
    for line in output.split("\0"):
        if len(line) < 4:
            continue
        value = line[3:]
        candidate = Path(value.replace('"', ""))
        if candidate.is_absolute() or ".." in candidate.parts:
            raise ConflictError("Git returned an unsafe worktree path", details={"reason": "dirty_worktree"})
        paths.append(candidate.as_posix())
    return paths[:20]


def _is_remote_machine_local_path(relative):
    """Classify project-state records without treating its managed ignore file as one."""
    candidate = Path(relative)
    if not candidate.parts or candidate.parts[0] != ".dev-team-agents":
        return False
    return len(candidate.parts) > 1 and paths.path_is_machine_local(Path(*candidate.parts[1:]))


def _remote_tree(root, branch):
    """Return remote tree paths after rejecting an unsafe .gitignore symlink."""
    result = _run(root, "ls-tree", "-rz", "origin/" + branch)
    if result.returncode:
        raise EnvError("cannot inspect fetched branch: " + _scrub(result.stderr))
    paths = []
    for entry in result.stdout.split("\0"):
        if not entry:
            continue
        try:
            metadata, value = entry.split("\t", 1)
            mode, kind, _sha = metadata.split(" ", 2)
        except ValueError:
            raise ConflictError("Git returned an unsafe repository tree", details={"reason": "path_collision"})
        candidate = Path(value)
        if candidate.is_absolute() or ".." in candidate.parts or not value:
            raise ConflictError("Git returned an unsafe repository path", details={"reason": "path_collision"})
        relative = candidate.as_posix()
        if relative == ".gitignore" and mode == "120000":
            raise ConflictError("remote .gitignore is a symbolic link", details={
                "reason": "path_collision", "paths": [relative],
            })
        if kind != "blob":
            continue
        paths.append(relative)
    return paths


def _local_path_collision(root, relative):
    """Return a blocking local file or link on a remote path's ancestry."""
    target = root / relative
    for candidate in (target, *target.parents):
        if candidate == root:
            break
        if not candidate.exists() and not candidate.is_symlink():
            continue
        if candidate == target or candidate.is_symlink() or not candidate.is_dir():
            return candidate.relative_to(root).as_posix()
    return None


def _checkout_collisions(root, branch, project_id):
    collisions = []
    managed_ignore = False
    manifest = bind.read_manifest(project_id)
    managed = {item.get("path") for item in manifest.get("artifacts", [])
               if item.get("kind") in bind.MACHINE_LOCAL_KINDS}
    for relative in _remote_tree(root, branch):
        path = root / relative
        if relative in managed or _is_remote_machine_local_path(relative):
            raise ConflictError("remote tracks a managed bind artifact", details={
                "reason": "tracked_managed_artifact", "paths": [relative],
            })
        collision = _local_path_collision(root, relative)
        if collision is None:
            continue
        if relative == ".gitignore":
            try:
                if not path.is_symlink() and not _without_managed_block(path.read_text(encoding="utf-8")).strip():
                    managed_ignore = True
                    continue
            except OSError:
                pass
        collisions.append(collision)
        if len(collisions) == 20:
            break
    if collisions:
        raise ConflictError("remote files collide with local files", details={"reason": "path_collision", "paths": collisions})
    return managed_ignore


def _secure_fetch(root, url, auth, token, basic):
    """Fetch credentials only in a new bare repository, never in project config."""
    if not isinstance(url, str) or not url.startswith("https://"):
        raise EnvError("refused non-HTTPS Git transport", details={"reason": "git_failed"})
    with tempfile.TemporaryDirectory(prefix="devteam-git-fetch-") as directory:
        bare = Path(directory) / "remote.git"
        made = _run(Path(directory), "init", "--bare", str(bare), avoid=(root,))
        if made.returncode:
            raise EnvError("cannot create isolated Git transport", details={"reason": "git_failed"})
        added = _run(bare, "remote", "add", "origin", url, avoid=(root,))
        if added.returncode:
            raise EnvError("cannot configure isolated Git transport", details={"reason": "git_failed"})
        fetched = _run(bare, "-c", "protocol.https.allow=always", "fetch", "--no-tags", "origin", "+refs/heads/*:refs/heads/*", "refs/tags/*:refs/tags/*", env=auth, avoid=(root,))
        if fetched.returncode:
            raise EnvError("git fetch failed", details={"reason": "git_failed"})
        branches = _run(bare, "for-each-ref", "--format=%(refname:strip=2)", "refs/heads/", avoid=(root,))
        if branches.returncode:
            raise EnvError("cannot inspect fetched branches", details={"reason": "git_failed"})
        fresh_branches = {line.strip() for line in branches.stdout.splitlines() if line.strip()}
        imported = _run(root, "-c", "protocol.file.allow=always", "fetch", "--no-tags", str(bare), "+refs/heads/*:refs/remotes/origin/*")
        if imported.returncode:
            raise EnvError("cannot import fetched branches", details={"reason": "git_failed"})
        imported_tags = _run(root, "-c", "protocol.file.allow=always", "fetch", "--no-tags", str(bare), "refs/tags/*:refs/tags/*")
        if imported_tags.returncode and "would clobber existing tag" not in imported_tags.stderr:
            raise EnvError("cannot import fetched tags", details={"reason": "git_failed"})
        return fresh_branches


def _without_managed_block(text):
    lines, kept, inside = text.splitlines(keepends=True), [], False
    for line in lines:
        marker = line.rstrip("\r\n")
        if marker == gitignore.BEGIN:
            if kept and kept[-1] in ("\n", "\r\n"):
                kept.pop()
            inside = True
            continue
        if marker == gitignore.END and inside:
            inside = False
            continue
        if not inside:
            kept.append(line)
    return "".join(kept)


def _managed_only_ignore_change(root):
    current = root / ".gitignore"
    if not current.is_file():
        return False
    head = _run(root, "show", "HEAD:.gitignore")
    if head.returncode not in (0, 128):
        return False
    baseline = "" if head.returncode else head.stdout
    try:
        local = current.read_text(encoding="utf-8")
    except OSError:
        return False
    return _without_managed_block(local) == _without_managed_block(baseline)


def _fast_forward_collisions(root, branch, project_id):
    manifest = bind.read_manifest(project_id)
    managed = {item.get("path") for item in manifest.get("artifacts", [])
               if item.get("kind") in bind.MACHINE_LOCAL_KINDS}
    listed = _run(root, "ls-files", "-z")
    if listed.returncode:
        raise EnvError("cannot list tracked files: " + _scrub(listed.stderr))
    tracked = {item for item in listed.stdout.split("\0") if item}
    collisions = []
    for relative in _remote_tree(root, branch):
        if relative in managed or _is_remote_machine_local_path(relative):
            raise ConflictError("remote tracks a managed bind artifact", details={
                "reason": "tracked_managed_artifact", "paths": [relative],
            })
        collision = _local_path_collision(root, relative)
        if collision is None:
            continue
        if relative == ".gitignore" and _managed_only_ignore_change(root):
            continue
        if relative not in tracked:
            collisions.append(collision)
            if len(collisions) == 20:
                break
    if collisions:
        raise ConflictError("remote files collide with local files", details={"reason": "path_collision", "paths": collisions})


def _prepare_managed_ignore_for_fast_forward(root, target):
    """Temporarily remove only bind-owned ignore text before an incoming edit."""
    changed = _run(root, "diff", "--quiet", "HEAD", target, "--", ".gitignore")
    if changed.returncode == 0:
        return None
    if changed.returncode not in (0, 1):
        raise EnvError("cannot inspect incoming .gitignore", details={"reason": "git_failed"})
    ignore_path = root / ".gitignore"
    if ignore_path.is_symlink():
        raise ConflictError("refusing managed ignore through a symbolic link", details={"reason": "path_collision", "paths": [".gitignore"]})
    if not _managed_only_ignore_change(root):
        return None
    staged = _run(root, "diff", "--cached", "--quiet", "--", ".gitignore")
    if staged.returncode == 1:
        raise ConflictError("staged .gitignore changes block safe preparation", details={"reason": "dirty_worktree", "paths": [".gitignore"]})
    if staged.returncode:
        raise EnvError("cannot inspect staged .gitignore", details={"reason": "git_failed"})
    original = ignore_path.read_bytes() if ignore_path.exists() else None
    head = _run(root, "cat-file", "-e", "HEAD:.gitignore")
    if head.returncode == 0:
        restored = _run(root, "checkout", "HEAD", "--", ".gitignore")
        if restored.returncode:
            raise EnvError("cannot restore tracked .gitignore", details={"reason": "git_failed"})
    elif head.returncode in (1, 128):
        try:
            ignore_path.unlink(missing_ok=True)
        except OSError as exc:
            raise ConflictError("cannot safely replace managed .gitignore", details={"reason": "path_collision"}) from exc
    else:
        raise EnvError("cannot inspect tracked .gitignore", details={"reason": "git_failed"})
    return original


def _restore_ignore_bytes(root, original):
    if original is None:
        (root / ".gitignore").unlink(missing_ok=True)
    else:
        (root / ".gitignore").write_bytes(original)


def _dirty(root, project_id):
    result = _run(root, "status", "--porcelain", "-z", "-uno")
    if result.returncode:
        raise EnvError("git status failed: " + _scrub(result.stderr))
    paths = _relative_paths(result.stdout)
    manifest = bind.read_manifest(project_id)
    managed = {item.get("path") for item in manifest.get("artifacts", []) if item.get("kind") in bind.MACHINE_LOCAL_KINDS}
    unsafe = []
    for path in paths:
        if path in managed:
            continue
        if path == ".gitignore" and _managed_only_ignore_change(root):
            continue
        unsafe.append(path)
    return unsafe


def prepare(project_root, project_id, adapter, account, token, repository):
    root = Path(project_root).resolve()
    owner, name = repository.split("/", 1)
    executable, unavailable = provider_binary.resolve("git", cwd=str(root), avoid=(str(root),))
    if not executable or unavailable:
        raise EnvError("Git is unavailable", details={"reason": "git_unavailable"})
    try:
        existing = adapter.get_repository(account, token, owner, name)
    except integration_http.FetchError as exc:
        raise EnvError("cannot read the selected repository", details={"reason": "repository_unreadable"}) from exc
    if existing is None:
        raise ConflictError("{} does not exist or cannot be read".format(repository), details={"reason": "repository_not_found"})
    phases = []
    _assert_safe_git_layout(root)
    if not _gitdir(root):
        enclosing = _run(root, "rev-parse", "--show-toplevel")
        if enclosing.returncode == 0:
            raise ConflictError("the project is inside another repository", details={"reason": "enclosing_repository"})
        made = _run(root, "init")
        if made.returncode:
            raise EnvError("git init failed", details={"reason": "git_failed"})
        _phase(phases, "git-init", "done", "initialized Git")
    else:
        _assert_owned_repository(root)
        _phase(phases, "git-init", "skipped", "Git already initialized")
    _assert_safe_git_layout(root)
    _assert_safe_repository_config(root)
    _assert_safe_hygiene_paths(root)
    _hygiene(root, project_id)
    _phase(phases, "bind-exclusions", "done", "restored managed bind exclusions")
    origin = _run(root, "remote", "get-url", "origin")
    url = origin.stdout.strip() if origin.returncode == 0 else None
    if url and not _origin_points_at(account, url, owner, name):
        raise ConflictError("origin already points somewhere else", details={"reason": "origin_mismatch"})
    needs_origin = not url
    if not needs_origin:
        _phase(phases, "origin", "skipped", "origin already matches")
    auth, basic = _auth_env(account, token)
    fresh_branches = _secure_fetch(root, _remote_url(account, owner, name), auth, token, basic)
    _phase(phases, "fetch", "done", "fetched remote branches and tags")
    declared_default = existing.get("default_branch") if isinstance(existing, dict) else None
    default = declared_default if isinstance(declared_default, str) else None
    if not default or default not in fresh_branches:
        if fresh_branches:
            raise ConflictError("the remote default branch cannot be found", details={"reason": "default_branch_missing"})
        if needs_origin:
            added = _run(root, "remote", "add", "origin", _remote_url(account, owner, name))
            if added.returncode:
                raise EnvError("git remote add failed", details={"reason": "git_failed"})
            _phase(phases, "origin", "done", "configured origin")
        return {"repository": repository, "default_branch": None, "active_branch": None, "phases": phases}
    has_head = _run(root, "rev-parse", "--verify", "-q", "HEAD").returncode == 0
    if needs_origin and has_head:
        branch_for_check = _run(root, "symbolic-ref", "--short", "HEAD").stdout.strip() or default
        remote_ref = "origin/" + (branch_for_check if branch_for_check in fresh_branches else default)
        compatible = _run(root, "merge-base", "--is-ancestor", "HEAD", remote_ref)
        reverse = _run(root, "merge-base", "--is-ancestor", remote_ref, "HEAD")
        if compatible.returncode and reverse.returncode:
            raise ConflictError("local history is unrelated to the selected repository", details={"reason": "diverged"})
        if compatible.returncode == 0 and _run(root, "rev-parse", "HEAD").stdout.strip() != _run(root, "rev-parse", remote_ref).stdout.strip():
            dirty = _dirty(root, project_id)
            if dirty:
                raise ConflictError("worktree has local changes", details={"reason": "dirty_worktree", "paths": dirty})
    if needs_origin:
        added = _run(root, "remote", "add", "origin", _remote_url(account, owner, name))
        if added.returncode:
            raise EnvError("git remote add failed: " + _scrub(added.stderr, token))
        _phase(phases, "origin", "done", "configured origin")
    if not has_head:
        _assert_no_local_execution_config(root)
        managed_ignore = _checkout_collisions(root, default, project_id)
        saved_ignore = None
        if managed_ignore:
            try:
                ignore_path = root / ".gitignore"
                saved_ignore = ignore_path.read_text(encoding="utf-8")
                ignore_path.unlink()
            except OSError as exc:
                raise ConflictError("cannot safely replace managed .gitignore", details={"reason": "path_collision"}) from exc
        try:
            checkout = _run(root, "checkout", "--no-overwrite-ignore", "--track", "-b", default, "origin/" + default)
            if checkout.returncode:
                raise ConflictError("checkout would overwrite local files", details={"reason": "path_collision"})
            _hygiene(root, project_id)
        except Exception:
            if saved_ignore is not None:
                (root / ".gitignore").write_text(saved_ignore, encoding="utf-8")
            raise
        _phase(phases, "checkout", "done", "checked out remote default branch")
    branch = _run(root, "symbolic-ref", "--short", "HEAD").stdout.strip()
    upstream = _run(root, "rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}")
    has_upstream = upstream.returncode == 0
    target = None
    if branch and upstream.returncode and branch in fresh_branches:
        target = "origin/" + branch
    elif branch and has_upstream and upstream.stdout.strip() != "origin/" + branch:
        raise ConflictError("active branch tracks a different upstream", details={"reason": "diverged"})
    elif branch and has_upstream and branch in fresh_branches:
        target = upstream.stdout.strip()
    if branch and target and _run(root, "rev-parse", "--verify", "-q", "HEAD").returncode == 0:
        current = _run(root, "rev-parse", "HEAD").stdout.strip()
        remote = _run(root, "rev-parse", target).stdout.strip()
        if current != remote:
            _assert_no_local_execution_config(root)
            ancestor = _run(root, "merge-base", "--is-ancestor", "HEAD", target)
            reverse = _run(root, "merge-base", "--is-ancestor", target, "HEAD")
            if ancestor.returncode and reverse.returncode:
                raise ConflictError("local and remote history diverged", details={"reason": "diverged"})
            if ancestor.returncode == 0:
                dirty = _dirty(root, project_id)
                if dirty:
                    raise ConflictError("worktree has local changes", details={"reason": "dirty_worktree", "paths": dirty})
                _fast_forward_collisions(root, branch, project_id)
                saved_ignore = _prepare_managed_ignore_for_fast_forward(root, target)
                try:
                    ff = _run(root, "merge", "--ff-only", "--no-overwrite-ignore", target)
                    if ff.returncode:
                        raise EnvError("git fast-forward failed", details={"reason": "git_failed"})
                    if saved_ignore is not None:
                        _hygiene(root, project_id)
                except Exception:
                    if saved_ignore is not None:
                        _restore_ignore_bytes(root, saved_ignore)
                    raise
                _phase(phases, "fast-forward", "done", "fast-forwarded active branch")
        else:
            _phase(phases, "fast-forward", "skipped", "active branch is current")
        if not has_upstream:
            tracked = _run(root, "branch", "--set-upstream-to=" + target, branch)
            if tracked.returncode:
                raise EnvError("cannot configure branch upstream", details={"reason": "git_failed"})
            _phase(phases, "upstream", "done", "configured branch upstream")
    return {"repository": repository, "default_branch": default, "active_branch": branch or None, "phases": phases}
