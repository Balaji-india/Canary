"""A tiny fake repository for the demo frontend's tests: every allowlisted file as a stub, plus a small real ledger.

Built in tmp_path only, so no test reads the real data/ folder. Entries after seq 12 carry a BLIND marker, so a test
can prove that nothing past the display range ever comes back from the loader.
"""
from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from pathlib import Path

from app import loader
from canary import ledger

PNG_STUB = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16
CATALOG = "B01: {name: preprocessing_leakage, obvious: fit on all rows, subtle: same fit inside a helper}\n"
BLIND = "BLIND-MARKER"


def doc_path(root: Path, name: str) -> Path:
    return root.joinpath(*loader.ALLOWLIST[name].split("/"))


def write_documents(root: Path) -> None:
    """One stub per allowlisted name, each holding its own name so a test can see which file was read."""
    for name, rel in loader.ALLOWLIST.items():
        path = doc_path(root, name)
        path.parent.mkdir(parents=True, exist_ok=True)
        if rel.endswith(".json"):
            path.write_text(json.dumps({"fixture": name}), encoding="utf-8")
        elif rel.endswith(".png"):
            path.write_bytes(PNG_STUB)
        elif rel.endswith(".yaml"):
            path.write_text(CATALOG, encoding="utf-8")
        else:
            path.write_text(f"# {name}\n", encoding="utf-8")


def ledger_db(root: Path) -> Path:
    return root.joinpath(*loader.LEDGER_DB.split("/"))


def anchor_file(root: Path) -> Path:
    return doc_path(root, "ledger_anchor")


def write_ledger(root: Path, entries: int = 30, anchor_at: int | None = 30) -> Path:
    """`entries` real ledger entries (3 per hypothesis: proposed, preregistered, ran) through canary.ledger, anchored
    after `anchor_at` entries (None: no anchor file)."""
    db = ledger_db(root)
    db.parent.mkdir(parents=True, exist_ok=True)
    anchor = anchor_file(root)
    anchor.unlink(missing_ok=True)
    led = ledger.Ledger(db, anchor_path=anchor)
    flow = (ledger.PROPOSED, ledger.PREREGISTERED, ledger.RAN)
    for i in range(entries):
        seq = i + 1
        payload = {"note": f"entry {seq}"} if seq <= 12 else {"note": f"{BLIND} {seq}"}
        led.append(f"h{i // 3}", flow[i % 3], payload)
        if anchor_at == seq:
            ledger.write_anchor(led, anchor)
    return db


def build_root(root: Path, entries: int = 30, anchor_at: int | None = 30) -> Path:
    write_documents(root)
    write_ledger(root, entries, anchor_at)
    return root


def rewrite_from(db: Path, seq: int, payload: dict) -> None:
    """Edit one entry and recompute every hash from there on: a rewritten chain only the anchor can catch."""
    with closing(sqlite3.connect(db)) as con, con:
        rows = con.execute("SELECT seq, hypothesis_id, status, payload, created_at, prev_hash FROM ledger "
                           "ORDER BY seq").fetchall()
        prev = None
        for s, hypothesis_id, status, payload_text, created_at, prev_hash in rows:
            if s < seq:
                prev = con.execute("SELECT hash FROM ledger WHERE seq = ?", (s,)).fetchone()[0]
                continue
            if s == seq:
                payload_text = json.dumps(payload)
            prev_hash = prev if prev is not None else ledger.GENESIS_HASH
            new_hash = ledger._entry_hash(s, hypothesis_id, status, payload_text, created_at, prev_hash)
            con.execute("UPDATE ledger SET payload = ?, prev_hash = ?, hash = ? WHERE seq = ?",
                        (payload_text, prev_hash, new_hash, s))
            prev = new_hash
