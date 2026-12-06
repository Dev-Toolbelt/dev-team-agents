"""The account's sign-in avatar: which provider image to use, and the machine-local cache of it.

* **Source.** A linked ``google`` or ``github`` identity's ``identity_data.avatar_url``, then
  ``identity_data.picture``. ``user_metadata`` is never read: the user can write it, so it could
  point the CLI at any address. The URL stays inside this module; no view, error or log has it.
* **Choice.** The identity of the account's sign-up method when it has an image, else the first
  linked Google or GitHub identity that has one, else none (initials). Unlinking falls back.
* **Fetch.** Only through :func:`..integrations.http.get_image` against :data:`ALLOWED_HOSTS`,
  PNG or JPEG, with a short deadline. A failure never raises out of :func:`refresh`: the stale
  cache is used, then initials, and the failure is remembered so the next
  :data:`BACKOFF_SECONDS` do not try again.
* **Cache.** ``<machine dir>/.avatar-cache/<account id>/provider.img`` plus ``state.json``
  (source, fetch time, the image's size and sha256, a SHA-256 of the account id and the URL, and
  the last attempt), written under the store lock and only while the session record still names
  the account. An image whose size or hash disagrees with the state, or that is a link, is no
  cache. A fresh image is reused for :data:`TTL_SECONDS` while the source and URL are unchanged.
  Sign-out removes the whole cache; deleting the account or switching to another one removes that
  account's directory.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import time
import uuid
from pathlib import Path

from . import jsonio, paths
from .errors import ConflictError, DevteamError
from .integrations import http
from .lock import store_lock

#: Exact hosts, no wildcard: Google serves profile photos from several numbered hosts.
ALLOWED_HOSTS = (
    "lh3.googleusercontent.com",
    "lh4.googleusercontent.com",
    "lh5.googleusercontent.com",
    "lh6.googleusercontent.com",
    "avatars.githubusercontent.com",
)
PROVIDERS = ("google", "github")
TTL_SECONDS = 7 * 24 * 3600
BACKOFF_SECONDS = 10 * 60
FETCH_TIMEOUT = 3
CACHE_DIR = ".avatar-cache"
IMAGE_FILE = "provider.img"
STATE_FILE = "state.json"
STATE_SCHEMA = 2
LOCK_NAME = "avatar-cache"
LOCK_TIMEOUT = 10.0
INITIALS = "initials"

#: Test seams: widen the fetch to a loopback ``http`` server. Nothing in the CLI sets them.
_allow_loopback_http = False
_extra_hosts = ()


def _account_dir_name(account_id):
    """The canonical directory name for an account id, or ``None`` when it is not a UUID."""
    try:
        return str(uuid.UUID(str(account_id)))
    except (ValueError, AttributeError, TypeError):
        return None


def _hosts():
    return ALLOWED_HOSTS + tuple(_extra_hosts)


def _root(base):
    return Path(os.path.abspath(str(Path(base) / CACHE_DIR)))


def cache_root():
    """The absolute path of the cache directory, whether or not it exists yet."""
    base = paths.known_machine_dir()
    return str(_root(base if base is not None else paths.machine_dir()))


def _account_dir(base, account_id):
    """The account's cache directory, or ``None`` when the id is not a UUID or the path would
    resolve outside the cache root (a symlinked ancestor must not relocate a write or removal)."""
    name = _account_dir_name(account_id)
    if name is None:
        return None
    root = _root(base)
    target = root / name
    if paths.is_link(root) or paths.is_link(target):
        return None
    if Path(os.path.realpath(str(target))).parent != Path(os.path.realpath(str(root))):
        return None
    return target


def _iso(epoch):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(epoch)) if isinstance(epoch, int) else None


def _url_hash(account_id, url):
    return hashlib.sha256("{}\n{}".format(account_id, url).encode("utf-8")).hexdigest()


def _initials():
    return {"source": INITIALS, "path": None, "updated_at": None}


# ── choice ────────────────────────────────────────────────────────────────────


def candidates(user):
    """``[(provider, url)]`` for each linked Google or GitHub identity with a usable image URL,
    in identity order. Reads ``identity_data`` only."""
    out = []
    identities = user.get("identities") if isinstance(user, dict) else None
    for item in identities if isinstance(identities, list) else []:
        if not isinstance(item, dict) or item.get("provider") not in PROVIDERS:
            continue
        data = item.get("identity_data")
        if not isinstance(data, dict):
            continue
        for key in ("avatar_url", "picture"):
            url = http.validate_asset_url(data.get(key), _hosts(), _allow_loopback_http)
            if url:
                out.append((item["provider"], url))
                break
    return out


def choose(user, signup_method):
    """``(provider, url)`` to use, or ``None`` for initials."""
    found = candidates(user)
    for provider, url in found:
        if provider == signup_method:
            return provider, url
    return found[0] if found else None


# ── cache ─────────────────────────────────────────────────────────────────────


def _read_state(directory):
    """The state record when it is well formed, else ``None``. Says nothing about the image."""
    state = jsonio.read_json(directory / STATE_FILE, default=None)
    if not isinstance(state, dict) or state.get("schema") != STATE_SCHEMA:
        return None
    attempt = state.get("attempt")
    if not isinstance(attempt, dict) or not isinstance(attempt.get("at"), int) or not isinstance(attempt.get("ok"), bool):
        return None
    image = (state.get("source"), state.get("url_hash"), state.get("fetched_at"), state.get("size"), state.get("sha256"))
    if all(value is None for value in image):
        return state
    if state["source"] not in PROVIDERS or not isinstance(state["url_hash"], str):
        return None
    if not all(isinstance(state[key], int) for key in ("fetched_at", "size")) or not isinstance(state["sha256"], str):
        return None
    return state


def _has_image(directory, state):
    """Whether the cached file is a regular file that is the one the state describes."""
    if state is None or state.get("source") is None:
        return False
    image = directory / IMAGE_FILE
    if paths.is_link(image):
        return False
    try:
        if not image.is_file() or image.stat().st_size != state["size"] or state["size"] > http.IMAGE_MAX_BYTES:
            return False
        return hashlib.sha256(image.read_bytes()).hexdigest() == state["sha256"]
    except OSError:
        return False


def _cached_view(directory, state):
    if not _has_image(directory, state):
        return _initials()
    return {
        "source": state["source"],
        "path": str(directory / IMAGE_FILE),
        "updated_at": _iso(state["fetched_at"]),
    }


def _remove_tree(target):
    if paths.is_link(target):
        paths.remove_link(target)
    elif target.is_dir():
        shutil.rmtree(str(target), ignore_errors=True)
    elif target.exists():
        target.unlink()


def _removing(action):
    """Run a cache removal under the cache lock.

    A sign-out or an account deletion must never be refused because the lock is busy, so when it
    times out the removal runs without it. The lock only orders a removal against a write, and
    :func:`_write` refuses to write once the session record stops naming the account.
    """
    try:
        with store_lock(LOCK_NAME, timeout=LOCK_TIMEOUT):
            action()
    except ConflictError:
        action()


def cached(account_id):
    """The cached avatar as ``{"source", "path", "updated_at"}``; no network, no write."""
    try:
        base = paths.known_machine_dir()
        directory = _account_dir(base, account_id) if base is not None else None
        if directory is None:
            return _initials()
        return _cached_view(directory, _read_state(directory))
    except (DevteamError, OSError, ValueError):
        return _initials()


def forget(account_id):
    """Remove one account's cache. Never raises."""
    try:
        base = paths.known_machine_dir()
        directory = _account_dir(base, account_id) if base is not None else None
        if directory is not None and directory.exists():
            _removing(lambda: _remove_tree(directory))
    except (DevteamError, OSError, ValueError):
        pass


def forget_all():
    """Remove every account's cache and the cache directory itself (full sign-out). Never raises."""
    try:
        base = paths.known_machine_dir()
        if base is None:
            return
        root = _root(base)

        def wipe():
            if paths.is_link(root):
                paths.remove_link(root)
                return
            if not root.is_dir():
                return
            for entry in root.iterdir():
                _remove_tree(entry)
            try:
                root.rmdir()
            except OSError:
                pass

        _removing(wipe)
    except (DevteamError, OSError, ValueError):
        pass


def _fetch(url):
    return http.get_image(
        url,
        _hosts(),
        allow_loopback_http=_allow_loopback_http,
        timeout=FETCH_TIMEOUT,
        total_deadline=FETCH_TIMEOUT,
    )


def _session_names(account_id):
    """Whether the signed-in session record still names ``account_id``."""
    from . import auth_session

    meta = auth_session.read_meta()
    return bool(meta) and meta.get("account_id") == account_id


def _write(directory, account_id, state, payload=None):
    """Write the record (and the image when given) under the lock; a no-op once the session
    no longer names the account, so a fetch that outlives a sign-out writes nothing."""
    with store_lock(LOCK_NAME, timeout=LOCK_TIMEOUT):
        if not _session_names(account_id):
            return False
        if payload is not None:
            jsonio.write_bytes_atomic(directory / IMAGE_FILE, payload)
        jsonio.write_json_atomic(directory / STATE_FILE, state)
        return True


def _state(image, attempt):
    record = {"schema": STATE_SCHEMA, "source": None, "url_hash": None, "fetched_at": None, "size": None, "sha256": None}
    record.update(image or {})
    record["attempt"] = attempt
    return record


def refresh(user, signup_method, account_id=None, force=False, now=None):
    """Make the cache match the account, fetching only when it is missing, older than
    :data:`TTL_SECONDS` or for another source or URL, and not within :data:`BACKOFF_SECONDS` of a
    failed attempt; returns the view of :func:`cached`.

    Never raises for a network, lock or filesystem problem: the stale cache is returned, else
    initials.
    """
    account_id = account_id or (user.get("id") if isinstance(user, dict) else None)
    now = int(time.time() if now is None else now)
    try:
        base = paths.machine_dir()
        directory = _account_dir(base, account_id)
        if directory is None:
            return _initials()
        state = _read_state(directory)
        found = candidates(user)
        picked = choose(user, signup_method)
        if picked is None:
            forget(account_id)
            return _initials()
        if state is not None and state["source"] not in {provider for provider, _ in found} | {None}:
            forget(account_id)
            state = None
        source, url = picked
        digest = _url_hash(account_id, url)
        image = state if _has_image(directory, state) else None
        if (
            image is not None
            and not force
            and image["source"] == source
            and image["url_hash"] == digest
            and 0 <= now - image["fetched_at"] < TTL_SECONDS
        ):
            return _cached_view(directory, image)
        attempt = state["attempt"] if state else None
        if (
            attempt is not None
            and not force
            and not attempt["ok"]
            and attempt.get("source") == source
            and attempt.get("url_hash") == digest
            and 0 <= now - attempt["at"] < BACKOFF_SECONDS
        ):
            return _cached_view(directory, image)
        kept = {key: image[key] for key in ("source", "url_hash", "fetched_at", "size", "sha256")} if image else None
        try:
            payload, _kind = _fetch(url)
        except (DevteamError, http.FetchError, OSError, ValueError):
            try:
                failed = {"at": now, "ok": False, "source": source, "url_hash": digest}
                _write(directory, account_id, _state(kept, failed))
            except (DevteamError, OSError):
                pass
            return _cached_view(directory, image)
        try:
            fresh = {
                "source": source,
                "url_hash": digest,
                "fetched_at": now,
                "size": len(payload),
                "sha256": hashlib.sha256(payload).hexdigest(),
            }
            _write(directory, account_id, _state(fresh, {"at": now, "ok": True, "source": source, "url_hash": digest}), payload)
        except (DevteamError, OSError):
            return _cached_view(directory, image)
        return _cached_view(directory, _read_state(directory))
    except (DevteamError, OSError, ValueError):
        return cached(account_id)


def public_view(view):
    """The ``--json`` shape inside ``auth profile show``: no path, no URL."""
    return {"source": view["source"], "updated_at": view["updated_at"]}
