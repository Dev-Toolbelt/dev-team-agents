"""The signed-in session: what is stored, where, and how a refresh stays safe (ADR-0029).

Two records and one in-memory value:

* the **refresh token** goes through :mod:`secrets` on the default backend, under the
  reference :func:`context_ref` names: :data:`REF` in the default store, a suffixed one in
  any other store or under the test seam (SR-16, amendment 2026-10-26). When that backend is
  ``insecure`` the file stays mode 0600 and every report says so in plain words and in
  ``secret_backend``;
* ``account-session.json`` in the machine-local state directory holds the non-secret
  facts: the account id the entitlement's ``sub`` is checked against, the email, which
  backend holds the token, and when the entitlement was last fetched. It lets an offline
  ``status`` answer without touching the keychain;
* the **access token** lives in this process's memory only and is never written anywhere.

A refresh runs under the store lock (SR-17). A second process that waited on the lock
re-reads the stored token instead of presenting the one it read earlier, so the rotated
token is never presented twice and reuse detection never fires. Threads of one process
share the in-memory access token, so only the first of them exchanges a token.

No function here puts a token in an exception, a log line or a return value that a caller
prints: the callers receive plain dicts and are written not to render them.
"""

from __future__ import annotations

import hashlib
import os
import threading
import time

from . import auth_avatar, creds, entitlement, jsonio, paths
from . import secrets as secrets_module
from .auth_gotrue import REASON_SESSION_EXPIRED, Rejected
from .errors import ConflictError, EnvError
from .lock import store_lock

REF = "account.session.refresh_token"
META_FILE = "account-session.json"
META_SCHEMA = 1
#: Written for a record whose ``secret_ref`` is not :data:`REF`. An older CLI accepts only
#: schema 1 and would read :data:`REF`; it treats a schema 2 record as unreadable instead.
ISOLATED_META_SCHEMA = 2
_META_SCHEMAS = (META_SCHEMA, ISOLATED_META_SCHEMA)
LOCK_NAME = "auth-session"
LOCK_TIMEOUT = 45.0
#: No one holds the lock during a network call; a busy lock only means another writer is
#: touching the record right now, so a routine refresh waits this long and then stands down.
CLAIM_LOCK_TIMEOUT = 2.0
CLAIMED = "claimed"
NOT_CLAIMED = "not_claimed"
SIGNED_OUT = "signed_out"
#: An access token this close to its expiry is treated as expired.
ACCESS_SKEW_SECONDS = 60
#: A token fetched this long ago is stale; a usable one is then refreshed when online.
REFRESH_AFTER_SECONDS = 24 * 3600
#: A ``trial_expired`` or ``banned`` answer is rechecked sooner: the user may have been
#: cleared, and nothing else tells this machine.
BLOCKED_RECHECK_SECONDS = 3600
#: After a failed online attempt a usable cached token is trusted for this long before the
#: next attempt, so an offline machine does not pay a network timeout on every command.
RETRY_AFTER_FAILURE_SECONDS = 900

_memory = {}
_memory_lock = threading.Lock()
#: Serialises refreshes among the threads of one process; the store lock does it across
#: processes. Taken first, so a thread never holds the store lock while waiting on another.
_refresh_gate = threading.Lock()


def context_ref():
    """The secret reference this store and seam own; the only one this process touches.

    The keychain is global to the OS user and ignores ``DEVTEAM_HOME`` and the test seam, so
    a fixed name would let a throwaway store or a local test stack overwrite and delete the
    real session's token. The default store with no valid seam keeps :data:`REF` (existing
    sessions stay readable); any other context gets a suffix of its own. The suffix
    separates contexts; it is not an access control.
    """
    home = paths.devteam_home()
    seam_url, _ = entitlement._seam(os.environ, {})
    if home is None and seam_url is None:
        return REF
    basis = "{}\n{}".format(
        os.path.normcase(os.path.realpath(str(home))) if home is not None else "", seam_url or ""
    )
    return "{}.{}".format(REF, hashlib.sha256(basis.encode("utf-8")).hexdigest()[:16])


def _bound(data):
    """Whether a record belongs to this context. A record without ``secret_ref`` predates
    namespacing and holds its token under :data:`REF`, so it is bound only where
    :func:`context_ref` is :data:`REF`. Another context's, a planted or a malformed one is not,
    and is treated as no session."""
    return data.get("secret_ref", REF) == context_ref()


def meta_path():
    return paths.machine_dir() / META_FILE


def _read_raw():
    base = paths.known_machine_dir()
    if base is None:
        return None
    try:
        data = jsonio.read_json(base / META_FILE)
    except EnvError:
        return None
    if not isinstance(data, dict) or data.get("schema") not in _META_SCHEMAS:
        return None
    if not isinstance(data.get("account_id"), str) or not data["account_id"]:
        return None
    return data


def read_meta():
    """The session record, or ``None`` when signed out. Regenerable, so a bad one is ignored.

    A record bound to another context is signed out here, never read through.
    """
    data = _read_raw()
    return data if data is not None and _bound(data) else None


def update_meta(**fields):
    """Merge ``fields`` into the record under the session lock; a no-op when signed out."""
    with store_lock(LOCK_NAME, timeout=LOCK_TIMEOUT):
        meta = read_meta()
        if meta is None:
            return None
        meta.update(fields)
        jsonio.write_json_atomic(meta_path(), meta)
        return meta


def _forget_memory():
    with _memory_lock:
        _memory.clear()


def _remember(access_token, expires_in, account_id):
    with _memory_lock:
        _memory.update(
            access_token=access_token,
            expires_at=time.time() + expires_in,
            account_id=account_id,
        )


def _remembered(account_id):
    with _memory_lock:
        if (
            _memory.get("account_id") == account_id
            and _memory.get("access_token")
            and _memory.get("expires_at", 0) - ACCESS_SKEW_SECONDS > time.time()
        ):
            return _memory["access_token"]
    return None


def backend_view(meta):
    """``(backend_name, insecure)`` for reports; ``(None, False)`` when signed out."""
    backend = (meta or {}).get("backend")
    return backend, backend == "insecure"


def insecure_warning():
    if os.name == "nt":
        return (
            "the session is stored in a plain file in your user profile because no OS "
            "credential store is available on this machine"
        )
    return (
        "the session is stored in a plain file (mode 0600) because no OS keychain is "
        "available on this machine"
    )


def _display_name(user):
    meta = user.get("user_metadata") if isinstance(user, dict) else None
    value = meta.get("display_name") if isinstance(meta, dict) else None
    return value if isinstance(value, str) and value else None


def _provider(user, default):
    app = user.get("app_metadata") if isinstance(user, dict) else None
    value = app.get("provider") if isinstance(app, dict) else None
    return value if isinstance(value, str) and value else default


def save_session(session, provider, now=None):
    """Persist a fresh session: the token in the secret store, the facts in the record.

    Returns the record. A different account than the one stored before clears that
    account's cached entitlement, so a token for the old one is never evaluated for the new.
    """
    user = session["user"]
    now = int(time.time() if now is None else now)
    with store_lock(LOCK_NAME, timeout=LOCK_TIMEOUT):
        previous = read_meta()
        backend = secrets_module.default_backend()
        ref = context_ref()
        secrets_module.put(ref, session["refresh_token"], backend)
        if previous and previous.get("backend") not in (None, backend):
            _delete_quietly(ref, previous["backend"])
        same_account = bool(previous) and previous["account_id"] == user["id"]
        meta = {
            "schema": META_SCHEMA if ref == REF else ISOLATED_META_SCHEMA,
            "account_id": user["id"],
            "email": user.get("email") if isinstance(user.get("email"), str) else None,
            "display_name": _display_name(user) or (previous.get("display_name") if same_account else None),
            "provider": _provider(user, provider),
            "backend": backend,
            "secret_ref": ref,
            "signed_in_at": previous["signed_in_at"] if same_account and previous.get("signed_in_at") else now,
            "last_online_check": previous.get("last_online_check") if same_account else None,
            "last_online_attempt": None,
        }
        jsonio.write_json_atomic(meta_path(), meta)
        if previous and not same_account:
            entitlement.clear_cache()
            auth_avatar.forget(previous["account_id"])
    _remember(session["access_token"], session["expires_in"], user["id"])
    return meta


def _delete_quietly(ref, backend):
    if ref != context_ref():
        return
    try:
        secrets_module.delete(ref, backend)
    except EnvError:
        pass


def _stored_refresh_token(meta):
    try:
        return creds.read_system_secret(
            context_ref(), meta.get("backend") or secrets_module.default_backend(), "account.session"
        )
    except EnvError:
        raise EnvError(
            "cannot read the stored session from the secret store",
            hint="Unlock your keychain and try again, or sign in again with `devteam auth login`.",
            details={"reason": "secret_store"},
        ) from None


def access_token(client):
    """A valid access token for the signed-in account, refreshing under the lock if needed.

    Raises :class:`Rejected` (``session_expired``) when there is no session or the server
    refuses the refresh token for good; network trouble raises the client's own errors and
    leaves the session alone.
    """
    meta = read_meta()
    if meta is None:
        raise Rejected("not_signed_in", hint="Run `devteam auth login`.")
    token = _remembered(meta["account_id"])
    if token:
        return token
    with _refresh_gate:
        meta = read_meta()
        if meta is None:
            raise Rejected("not_signed_in", hint="Run `devteam auth login`.")
        token = _remembered(meta["account_id"])
        if token:
            return token
        with store_lock(LOCK_NAME, timeout=LOCK_TIMEOUT):
            meta = read_meta()
            if meta is None:
                raise Rejected("not_signed_in", hint="Run `devteam auth login`.")
            token = _remembered(meta["account_id"])
            if token:
                return token
            stored = _stored_refresh_token(meta)
            if not stored:
                raise Rejected(
                    REASON_SESSION_EXPIRED, hint="Sign in again with `devteam auth login`."
                )
            session = client.refresh(stored)
            if session["user"]["id"] != meta["account_id"]:
                raise Rejected(
                    REASON_SESSION_EXPIRED, hint="Sign in again with `devteam auth login`."
                )
            secrets_module.put(context_ref(), session["refresh_token"], meta["backend"])
            _remember(session["access_token"], session["expires_in"], meta["account_id"])
            return session["access_token"]


def fetch_entitlement(client, identity, access):
    """Ask the server for a token, cache it, and stamp the fetch time. Returns the result."""
    meta = read_meta()
    token = client.entitlement(access)
    result = entitlement.store_token(token, identity, meta["account_id"] if meta else None)
    now = int(time.time())
    if result.status != entitlement.STATUS_INVALID:
        update_meta(last_online_check=now, last_online_attempt=now)
    else:
        # An unusable token (an unknown kid after a key rotation) is a failed attempt: without
        # the stamp every command would ask again and exhaust the server's issuance limit.
        update_meta(last_online_attempt=now)
    return result


def sync_entitlement(client, identity):
    """Refresh the access token if needed, then fetch and cache the entitlement."""
    return fetch_entitlement(client, identity, access_token(client))


def should_refresh(result, meta, now=None):
    """Whether an online check is due, given what the cache says and when it last ran.

    A failed attempt backs off for :data:`RETRY_AFTER_FAILURE_SECONDS` whatever the cached
    status, so an offline machine pays a network timeout at most once per window.
    """
    now = time.time() if now is None else now
    if meta is None:
        return False
    last = meta.get("last_online_check")
    attempt = meta.get("last_online_attempt")
    if isinstance(attempt, int) and 0 <= now - attempt < RETRY_AFTER_FAILURE_SECONDS and (
        not isinstance(last, int) or attempt > last
    ):
        return False
    if result.status in (entitlement.STATUS_NEEDS_ONLINE_CHECK, entitlement.STATUS_INVALID):
        return True
    window = (
        BLOCKED_RECHECK_SECONDS
        if result.status in (entitlement.STATUS_TRIAL_EXPIRED, entitlement.STATUS_BANNED)
        else REFRESH_AFTER_SECONDS
    )
    return not isinstance(last, int) or now < last or now - last >= window


def claim_refresh_attempt(result):
    """Stamp ``last_online_attempt`` before going online, so only one caller wins a due refresh.

    Returns :data:`CLAIMED`, :data:`SIGNED_OUT` when the session vanished meanwhile, or
    :data:`NOT_CLAIMED` when the lock is busy, the stamp could not be written, or another
    process already claimed or finished the refresh.
    """
    try:
        with store_lock(LOCK_NAME, timeout=CLAIM_LOCK_TIMEOUT):
            meta = read_meta()
            if meta is None:
                return SIGNED_OUT
            if not should_refresh(result, meta):
                return NOT_CLAIMED
            meta["last_online_attempt"] = int(time.time())
            jsonio.write_json_atomic(meta_path(), meta)
            return CLAIMED
    except (ConflictError, OSError):
        return NOT_CLAIMED


def note_failed_attempt():
    update_meta(last_online_attempt=int(time.time()))


def clear_local():
    """Remove every local trace of the session; returns what was removed.

    Runs under the session lock, so a refresh in another process cannot write the token back
    after it was deleted. Each step runs even when an earlier one fails (SR-20), and the
    report says which parts succeeded; if the lock cannot be taken the steps still run
    unlocked, because a sign-out must never be refused. The in-memory token is dropped first.
    """
    _forget_memory()
    base = paths.known_machine_dir()
    if base is None:
        # This machine has no id, so no session was ever stored here (the record, the
        # file-backed secret and the cache all live under the machine subtree); do not
        # create the store just to find that out.
        return {"refresh_token_removed": True, "entitlement_removed": True, "session_record_removed": True}
    try:
        with store_lock(LOCK_NAME, timeout=LOCK_TIMEOUT):
            return _clear_steps(base / META_FILE)
    except ConflictError:
        return _clear_steps(base / META_FILE)


def _clear_steps(meta_file):
    report = {"refresh_token_removed": True, "entitlement_removed": True, "session_record_removed": True}
    meta = read_meta()
    ref = context_ref()
    raw = _read_raw()
    foreign = raw is not None and meta is None
    backends = []
    if meta and meta.get("backend"):
        backends.append(meta["backend"])
    for name in secrets_module.available_backends():
        if name not in backends:
            backends.append(name)
    for name in backends:
        try:
            secrets_module.delete(ref, name)
        except EnvError:
            report["refresh_token_removed"] = False
    if foreign:
        # The record and the cached entitlement belong to a session of another context
        # (the real one, when a seam is set in the default store); sign-out here leaves both.
        # The ``*_removed`` flags mean "nothing of this context remains", not "the file is gone".
        return report
    try:
        entitlement.clear_cache()
    except (EnvError, ConflictError):
        report["entitlement_removed"] = False
    try:
        meta_file.unlink()
    except FileNotFoundError:
        pass
    except OSError:
        report["session_record_removed"] = False
    # After the record is gone: a fetch still in flight checks the record before it writes.
    auth_avatar.forget_all()
    return report
