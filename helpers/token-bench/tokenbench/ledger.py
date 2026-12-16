"""Spend ledger behind the hard cap.

A launch is recorded with its reservation *before* the process starts, so a harness that dies
mid-run leaves the reservation counted as spent. ``settle`` replaces the reservation with the
measured cost; a run whose cost could not be measured keeps the reservation.
"""

from __future__ import annotations

import json
import os
import uuid
from contextlib import contextmanager
from pathlib import Path

try:
    import fcntl
except ImportError:  # pragma: no cover - Windows
    fcntl = None


class CapReached(Exception):
    pass


class Ledger:
    def __init__(self, path, cap):
        self.path = Path(path)
        self.cap = float(cap)

    @contextmanager
    def _locked(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(str(self.path) + ".lock", "a") as handle:
            if fcntl:
                fcntl.flock(handle, fcntl.LOCK_EX)
            yield

    def _read(self):
        if not self.path.exists():
            return []
        # An unreadable ledger raises: treating it as empty would reopen a spent cap.
        return json.loads(self.path.read_text(encoding="utf-8"))["entries"]

    def _write(self, entries):
        tmp = self.path.with_name(self.path.name + ".tmp")
        tmp.write_text(json.dumps({"entries": entries}, indent=2) + "\n", encoding="utf-8")
        os.replace(str(tmp), str(self.path))

    @staticmethod
    def _charged(entry):
        return entry["reserved"] if entry.get("actual") is None else entry["actual"]

    def spent(self):
        return sum(self._charged(entry) for entry in self._read())

    def reserve(self, label, wanted, minimum):
        """``(entry id, budget)`` with ``minimum <= budget <= wanted``, or raise ``CapReached``."""
        with self._locked():
            entries = self._read()
            remaining = self.cap - sum(self._charged(entry) for entry in entries)
            budget = min(float(wanted), remaining)
            if budget <= 0 or budget < min(float(minimum), float(wanted)):
                raise CapReached(
                    "cap ${:.2f}, remaining ${:.2f}, {} needs at least ${:.2f}".format(
                        self.cap, max(remaining, 0.0), label, min(float(minimum), float(wanted))
                    )
                )
            entry_id = uuid.uuid4().hex
            entries.append({"id": entry_id, "label": label, "reserved": round(budget, 4), "actual": None})
            self._write(entries)
            return entry_id, budget

    def settle(self, entry_id, actual):
        if actual is None:
            return
        with self._locked():
            entries = self._read()
            for entry in entries:
                if entry["id"] == entry_id:
                    entry["actual"] = round(float(actual), 4)
            self._write(entries)
