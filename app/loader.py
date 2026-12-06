"""The only reader of the demo frontend: an allowlist of exact files, and a read-only ledger verify.

Why one module: the frontend must never show blind data (rq4-bank-1, the sealed table, sealed plans, run folders).
A denylist can miss a new file; an allowlist cannot. Every page asks for a file by a logical name from ALLOWLIST and
gets nothing else: there is no function that takes a path, and nothing here lists a folder.

The ledger is read through a SQLite `mode=ro` URI, so this module cannot write it. `canary.ledger.Ledger` is not
used, because its constructor and `verify` open the database read-write (and `canary.cli ledger verify` also hashes
every run's files, the blind bank's included). The chain loop below is the same as `Ledger.verify` without
`runs_dir`, plus the same anchor check, and a test proves both give the same problems.

ROOT comes from this file's own location, not from `canary.config` (design change C3). The only canary import is
`canary.ledger`, for the hash function and the genesis hash; importing it opens no file and no connection.

Design: docs/plans/demo_frontend.md.
"""
from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

import yaml

from canary.ledger import GENESIS_HASH, _entry_hash

ROOT = Path(__file__).resolve().parents[1]

# Logical name -> exact path relative to the repository root (forward slashes). Each entry is finished, analysed work
# per PROGRESS.md (design section 2). Adding a file here is a design change: say why in docs/plans/demo_frontend.md.
ALLOWLIST: dict[str, str] = {
    "rq1_skeptic_a": "eval/results/rq1_skeptic_a.json",
    "rq1_comparison": "eval/results/rq1_comparison.json",
    "fig_rq1_recall": "eval/figures/rq1_recall.png",
    "fig_rq1_specificity": "eval/figures/rq1_specificity.png",
    "ceiling_arm_l": "eval/results/ceiling/arm_L.json",
    "ceiling_arm_l_breakdown": "eval/results/ceiling/arm_L_breakdown.json",
    "tripwire_test": "eval/results/tripwires/test_tripwire-test-1.json",
    "decoy_proof": "eval/results/padding_v2/dry_proof.json",
    "decisive_share": "eval/results/decisive_share.json",
    "drift_power": "eval/results/drift/power.json",
    "rq4_power": "eval/results/rq4/power.json",
    "bug_catalog": "config/bug_classes.yaml",
    "rq4_plan": "docs/plans/mission_4_2_hidden_truth.md",
    "ledger_anchor": "ledger_anchor.json",
}
# The ledger database: read only by the two ledger functions below, never by read_* (it is not a document).
LEDGER_DB = "data/canary.db"
# Entry contents shown on screen: Missions 1.4 and 1.5 (2026-10-31). Nothing else is ever selected (decision 6).
DISPLAY_SEQS = range(1, 13)

KINDS = {".json": "json", ".png": "png", ".yaml": "text", ".md": "text"}
# Keys removed by read_json before any page sees the data (review fix, Part 1): per-run lists (run IDs with run types
# of analysed batches; the design never shows them) and drift's provisional measured part (decision 4). A page cannot
# show what it never receives.
HIDDEN_KEYS: dict[str, tuple[tuple[str, ...], ...]] = {
    "rq1_skeptic_a": (("records",),),
    "tripwire_test": (("misses",), ("false_alarms",), ("no_op_canaries",), ("unverifiable_canaries",),
                      ("bars", "specificity", "false_alarm_runs"), ("bars", "recall_fired_chain", "missed_runs")),
    "drift_power": (("measured",),),
}
# Paths under these prefixes may never be allowlisted (blind or not needed). eval/results/rq4/ holds future files of
# the blind RQ4 batches; only the B1 simulation (power.json) is allowed there.
FORBIDDEN_PREFIXES = ("data/", "eval/results/rq4/", "eval/figures/rq4", ".env", ".venv/", ".git/")
ALLOWED_EXCEPTIONS = {LEDGER_DB, "eval/results/rq4/power.json"}


class LoaderError(ValueError):
    """A request outside the allowlist, or an allowlist entry that breaks the rules."""


def validate_allowlist(allowlist: dict[str, str], ledger_db: str = LEDGER_DB) -> None:
    """Refuse an allowlist that could reach blind data: relative POSIX paths only, no '..', a known file kind, and
    nothing under a forbidden prefix except the listed exceptions. Run at import, so a bad edit fails at once."""
    for name, rel in {**allowlist, "<ledger>": ledger_db}.items():
        pure = PurePosixPath(rel)
        if (not rel or "\\" in rel or ":" in rel or pure.is_absolute() or ".." in pure.parts or rel != pure.as_posix()
                or rel.startswith("./")):
            raise LoaderError(f"{name}: {rel!r} is not a plain relative path")
        if any(rel.startswith(p) for p in FORBIDDEN_PREFIXES) and rel not in ALLOWED_EXCEPTIONS:
            raise LoaderError(f"{name}: {rel!r} is under a forbidden prefix")
        if name != "<ledger>" and pure.suffix not in KINDS:
            raise LoaderError(f"{name}: {rel!r} is not a json, png, yaml or md file")
        if name != "<ledger>" and rel == ledger_db:
            raise LoaderError(f"{name}: the ledger is read only through the ledger functions")


validate_allowlist(ALLOWLIST)
if not set(HIDDEN_KEYS) <= set(ALLOWLIST):
    raise LoaderError(f"HIDDEN_KEYS names outside the allowlist: {sorted(set(HIDDEN_KEYS) - set(ALLOWLIST))}")


def _base(root: Path | None) -> Path:
    """The repository root, or a test's fake one outside it. A folder inside or above the repository is refused, so
    no caller can shift the allowlist onto data/, another subfolder or a parent folder."""
    base = (root or ROOT).resolve()
    if base != ROOT and (ROOT in base.parents or base in ROOT.parents):
        raise LoaderError(f"{base}: a root inside or above the repository must be the repository root itself")
    return base


def _exact(rel: str, root: Path | None) -> Path:
    """The file at `rel` under `root`, refused if resolving it lands anywhere else (a link or junction)."""
    base = _base(root)
    path = base.joinpath(*PurePosixPath(rel).parts)
    if path.resolve() != path:
        raise LoaderError(f"{rel}: resolves outside its exact allowlisted path")
    return path


def _path_for(name: str, root: Path | None = None) -> Path:
    """The exact path of an allowlisted name. Any other name is refused. Private: pages get contents, never paths."""
    if name not in ALLOWLIST:
        raise LoaderError(f"{name!r} is not in the allowlist")
    return _exact(ALLOWLIST[name], root)


def _read(name: str, kind: str, root: Path | None) -> bytes:
    rel = ALLOWLIST.get(name)
    if rel is None:
        raise LoaderError(f"{name!r} is not in the allowlist")
    if KINDS[PurePosixPath(rel).suffix] != kind:
        raise LoaderError(f"{name!r} is a {KINDS[PurePosixPath(rel).suffix]} file, not {kind}")
    return _path_for(name, root).read_bytes()


def read_json(name: str, root: Path | None = None):
    """The parsed file, without its HIDDEN_KEYS."""
    data = json.loads(_read(name, "json", root).decode("utf-8"))
    for path in HIDDEN_KEYS.get(name, ()):
        holder = data
        for key in path[:-1]:
            holder = holder.get(key) if isinstance(holder, dict) else None
        if isinstance(holder, dict):
            holder.pop(path[-1], None)
    return data


def read_text(name: str, root: Path | None = None) -> str:
    return _read(name, "text", root).decode("utf-8")


def read_png(name: str, root: Path | None = None) -> bytes:
    return _read(name, "png", root)


def bug_catalog(root: Path | None = None) -> dict:
    """config/bug_classes.yaml parsed (decision 3: the catalog may be shown)."""
    return yaml.safe_load(read_text("bug_catalog", root))


def plan_text(root: Path | None = None) -> str:
    """docs/plans/mission_4_2_hidden_truth.md as text (page 8 quotes its headings; Part 3b). Like `bug_catalog`, a
    named reader of one allowlisted file, so pages never need the generic `read_text`."""
    return read_text("rq4_plan", root)


# ---- the ledger, read-only ---------------------------------------------------------------------------------------

@dataclass(frozen=True)
class VerifyResult:
    """What page 2 may show (design change C1): no counts per status, no entry contents."""

    ok: bool
    entries: int
    anchor_entry: int | None
    anchor_match: bool
    head_hash12: str
    problems: list[str] = field(default_factory=list)

    def __str__(self) -> str:
        anchor = f"anchor entry {self.anchor_entry} match {self.anchor_match}" if self.anchor_entry else "no anchor"
        return (f"Ledger verify (read-only): {'OK' if self.ok else 'FAILED'}, {self.entries} entries, {anchor}, "
                f"head {self.head_hash12 or '-'}" + "".join(f"\n  [FAIL] {p}" for p in self.problems))


def _ledger_path(root: Path | None) -> Path:
    return _exact(LEDGER_DB, root)


def _ro_connect(db: Path) -> sqlite3.Connection:
    """The only database connection of the frontend: read-only by URI, refused if a journal file is beside the
    database (an interrupted write; a read-only reader must not touch it) or the file is missing."""
    for suffix in ("-journal", "-wal"):
        if db.with_name(db.name + suffix).exists():
            raise LoaderError(f"{db.name}{suffix} exists: not read while a write may be unfinished")
    if not db.is_file():
        raise LoaderError(f"{db.name}: no ledger database")
    return sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)


def _chain_problems(rows: list[tuple]) -> list[str]:
    """The same checks and messages as `canary.ledger.Ledger.verify` without `runs_dir`."""
    problems = []
    expected_prev, expected_seq = GENESIS_HASH, 1
    for seq, hypothesis_id, status, payload_text, created_at, prev_hash, stored in rows:
        if seq != expected_seq:
            problems.append(f"entry {seq}: expected number {expected_seq} (an entry is missing)")
        if prev_hash != expected_prev:
            problems.append(f"entry {seq}: does not link to the entry before it")
        if _entry_hash(seq, hypothesis_id, status, payload_text, created_at, prev_hash) != stored:
            problems.append(f"entry {seq}: content does not match its hash (edited)")
        expected_prev, expected_seq = stored, seq + 1
    return problems


def _anchor_problems(anchor: dict, hashes: dict[int, str], newest: int) -> list[str]:
    """The same checks and messages as `canary.ledger.Ledger.anchor_problems`."""
    number, expected = anchor["entries"], anchor["head_hash"]
    if number not in hashes:
        return [f"anchor: entry {number} (anchored {anchor['anchored_at']}) is missing; the ledger ends at entry "
                f"{newest}, so entries were removed"]
    if hashes[number] != expected:
        return [f"anchor: entry {number} does not hold the anchored hash {expected[:12]}... (the chain was rewritten)"]
    return []


def ledger_verify_ro(root: Path | None = None) -> VerifyResult:
    """Chain and anchor check of data/canary.db, read-only. Fails closed: any error gives a FAILED result.

    The payloads are read into memory only to recompute their hashes; none is returned."""
    try:
        with closing(_ro_connect(_ledger_path(root))) as db:
            rows = db.execute("SELECT seq, hypothesis_id, status, payload, created_at, prev_hash, hash "
                              "FROM ledger ORDER BY seq").fetchall()
    except (LoaderError, sqlite3.Error) as exc:
        return VerifyResult(False, 0, None, False, "", [f"cannot verify read-only: {exc}"])
    problems = _chain_problems(rows)
    hashes = {row[0]: row[6] for row in rows}
    newest = rows[-1][0] if rows else 0
    anchor_entry, anchor_match = None, False
    if _path_for("ledger_anchor", root).exists():
        try:
            anchor = read_json("ledger_anchor", root)
            anchor_entry = int(anchor["entries"])
            found = _anchor_problems(anchor, hashes, newest)
        except (ValueError, KeyError, TypeError) as exc:  # unreadable anchor: fail closed, never crash the page
            anchor_entry, found = None, [f"anchor: ledger_anchor.json is unreadable ({type(exc).__name__})"]
        problems += found
        anchor_match = not found
    ok = not problems and anchor_match
    return VerifyResult(ok, len(rows), anchor_entry, anchor_match, rows[-1][6][:12] if rows else "", problems)


def ledger_entries_ro(root: Path | None = None) -> list[dict]:
    """Contents of the displayable entries only (seq 1-12). Rows outside DISPLAY_SEQS are never selected."""
    with closing(_ro_connect(_ledger_path(root))) as db:
        rows = db.execute("SELECT seq, hypothesis_id, status, payload, created_at FROM ledger "
                          "WHERE seq BETWEEN ? AND ? ORDER BY seq", (DISPLAY_SEQS.start, DISPLAY_SEQS.stop - 1)
                          ).fetchall()
    return [{"seq": r[0], "hypothesis_id": r[1], "status": r[2], "payload": json.loads(r[3]), "created_at": r[4]}
            for r in rows if r[0] in DISPLAY_SEQS]
