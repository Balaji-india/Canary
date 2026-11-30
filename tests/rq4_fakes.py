"""Shared fakes for the row-10 B2 tests (rq4-b09, its gates, the review order): an in-memory ledger and a spy that
fails a test if anything opens the sealed plans or the sealed table. No file-backed ledger, so the tests stay fast."""
import builtins
import io
import json
import sqlite3

import pytest

from canary import ledger, sealed


class FakeLedger:
    """`entries()` and `append()` like canary.ledger.Ledger, in memory: no file, no hash chain, no status checks."""

    def __init__(self):
        self._entries: list[ledger.Entry] = []

    def append(self, hypothesis_id: str, status: str, payload: dict) -> ledger.Entry:
        entry = ledger.Entry(len(self._entries) + 1, hypothesis_id, status, json.loads(json.dumps(payload)), "t", "p",
                             f"h{len(self._entries) + 1}")
        self._entries.append(entry)
        return entry

    def entries(self, status: str | None = None) -> list[ledger.Entry]:
        return [e for e in self._entries if status is None or e.status == status]

    def head(self):
        return (self._entries[-1].seq, self._entries[-1].hash) if self._entries else None

    def add_run(self, run_id: str, results: bool = True, prereg: dict | None = None) -> ledger.Entry:
        """A run's proposed, preregistered and ran entries (3 entries). Returns the ran entry."""
        hypothesis = f"h-{run_id}"
        self.append(hypothesis, ledger.PROPOSED, {"hypothesis": "x"})
        self.append(hypothesis, ledger.PREREGISTERED, {"prereg": prereg or {}, "prereg_sha256": "x"})
        return self.append(hypothesis, ledger.RAN, {"run_id": run_id, "run_status": "ok" if results else "timeout",
                                                    "results_sha256": "r" if results else None, "reason": None})

    def pad(self, n: int) -> None:
        """n filler entries (other hypotheses' proposals) to move the next seq."""
        for _ in range(n):
            self.append(f"filler-{len(self._entries)}", ledger.PROPOSED, {})


@pytest.fixture
def no_sealed_reads(monkeypatch):
    """Record every file and database opened; the test then asserts none is a sealed plan or the sealed table."""
    opened: list[str] = []
    real_open, real_io_open, real_connect = builtins.open, io.open, sqlite3.connect

    def spy_open(file, *args, **kwargs):
        opened.append(str(file))
        return real_open(file, *args, **kwargs)

    def spy_io_open(file, *args, **kwargs):
        opened.append(str(file))
        return real_io_open(file, *args, **kwargs)

    def spy_connect(path, *args, **kwargs):
        opened.append(str(path))
        return real_connect(path, *args, **kwargs)

    def refuse(*args, **kwargs):
        raise AssertionError("the sealed table was opened")

    monkeypatch.setattr(builtins, "open", spy_open)
    monkeypatch.setattr(io, "open", spy_io_open)
    monkeypatch.setattr(sqlite3, "connect", spy_connect)
    monkeypatch.setattr(sealed, "SealedTable", refuse)
    yield opened
    names = [p.replace("\\", "/").lower() for p in opened]
    assert not [p for p in names if "sealed_plans" in p or p.endswith("sealed.db")], "a sealed file was opened"
