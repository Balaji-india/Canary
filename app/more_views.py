"""What pages 2, 7 and 8 of the demo frontend show (Part 3b): one function per page, each value paired with its source.

Why a second module: `app/views.py` (pages 3-6) reads result files only, and its tests pin exactly that. These pages
also read the ledger's first entries and run the read-only chain verify (page 2), and use the synthetic drift demo
(page 7, `canary.drift.demo_scenarios`, design section 7). The rules are the same as in `app/views.py`: everything is
read through `app.loader`; every value is a `views.Num` that knows its file and key, so a test can check it against
that key (design test H9) and the page's Sources table lists it; no result number is typed here; a takeaway claim is
written only when the values make it true, and every count in it is a file value or a marked `views.Derived`.

Ledger values: the "file" is `data/canary.db` and the key starts with the entry, e.g. `["seq 6"].payload.verdict`.
Only seq 1-12 are ever read for contents (`loader.ledger_entries_ro`); the verify reads every row to hash it but
returns only the design's C1 fields. Run IDs are never put in a view, and no raw payload is shown.

Design: docs/plans/demo_frontend.md (sections 3 and 6, decisions 4-6, changes C1, C7, C8; amendment 1).
"""
from __future__ import annotations

from dataclasses import dataclass

from app import loader, views
from app.views import Derived, Num, Takeaway, Table, ViewError, count_word, key_text

LEDGER_FILE = loader.LEDGER_DB


# ---- value types of these pages ----------------------------------------------------------------------------------

@dataclass(frozen=True)
class Short:
    """A hash shown by its first characters (C1: the head hash and the pre-registration SHA-256, first 12). `value`
    is the full stored hash, so a test can compare it with its key; only the start is written on screen."""

    label: str
    value: str
    file: str
    key: tuple
    length: int

    @property
    def text(self) -> str:
        return str(self.value)[:self.length]

    @property
    def source(self) -> str:
        return views.compact_source(self.file, [self.key])

    def parts(self) -> list:
        return [self]


@dataclass(frozen=True)
class Pair:
    """An interval stored as two keys (a verdict's ci_low and ci_high): 'low to high'."""

    label: str
    low: Num
    high: Num

    @property
    def text(self) -> str:
        return f"{self.low.text} to {self.high.text}"

    def parts(self) -> list:
        return [self.low, self.high]


@dataclass(frozen=True)
class Fields:
    """The few values of one ledger entry that page 2 shows, written in one table cell as 'label: value; ...'."""

    items: tuple

    @property
    def text(self) -> str:
        return "; ".join(f"{item.label}: {item.text}" for item in self.items)

    def parts(self) -> list:
        return [p for item in self.items for p in item.parts()]


def source_rows(view) -> list[tuple[str, str, str]]:
    """The Sources table of pages 2, 7 and 8: `views.source_rows` for the shared types, plus the types of this
    module."""
    rows = []
    for unit in views.units(view):
        if isinstance(unit, Short):
            add_rows(rows, unit.label, unit.parts())
        else:
            rows += views.source_rows([unit])
    return rows


def add_rows(rows: list, label: str, nums: list, extra: str = "") -> None:
    """One row per file of `nums`, every key written out in full (as `views.source_rows` does)."""
    for file in dict.fromkeys(n.file for n in nums):
        keys = [key_text(n.key) for n in nums if n.file == file] + ([extra] if extra else [])
        rows.append((label, file, "; ".join(keys)))


# ---- page 2: lab notebook ----------------------------------------------------------------------------------------

PROPOSED, PREREGISTERED, RAN, GRAVEYARD, AUDITED = "proposed", "preregistered", "ran", "graveyard", "audited"
HASH_SHOWN = 12  # characters of a hash on screen (design change C1)


class Entry:
    """One ledger entry of seq 1-12, handing out `Num`s by key (file data/canary.db, key '["seq n"]...')."""

    def __init__(self, row: dict):
        self.row = row
        self.seq = row["seq"]
        self.head = f"seq {self.seq}"

    def get(self, key: tuple):
        value = self.row
        for part in key:
            try:
                value = value[part]
            except (KeyError, IndexError, TypeError):
                raise ViewError(f"{LEDGER_FILE}: entry {self.seq} has no {key_text(key)}") from None
        return value

    def num(self, label: str, *key) -> Num:
        return Num(label, self.get(key), LEDGER_FILE, (self.head,) + key)

    def short(self, label: str, *key) -> Short:
        value = self.get(key)
        if not isinstance(value, str) or len(value) < HASH_SHOWN:
            raise ViewError(f"{LEDGER_FILE}: entry {self.seq} {key_text(key)} is not a hash")
        return Short(label, value, LEDGER_FILE, (self.head,) + key, HASH_SHOWN)

    def has(self, *key) -> bool:
        try:
            self.get(key)
        except ViewError:
            return False
        return True


def entry_fields(e: Entry) -> Fields:
    """Only the fields page 2 needs, per entry type (never the raw payload, never a run ID)."""
    status = e.get(("status",))
    if status == PROPOSED:
        items = [e.num("Hypothesis", "payload", "hypothesis")]
    elif status == PREREGISTERED:
        items = [e.short(f"Pre-registration SHA-256 (first {HASH_SHOWN} characters)", "payload",
                         "prereg_sha256")]
    elif status == RAN:
        items = [e.num("Run", "payload", "run_status"), e.num("Verdict", "payload", "verdict", "outcome")]
        if e.get(("payload", "verdict", "ci_low")) is not None:
            mean = e.num("Mean effect", "payload", "verdict", "mean_effect")
            interval = Pair("Interval", e.num("Interval low", "payload", "verdict", "ci_low"),
                            e.num("Interval high", "payload", "verdict", "ci_high"))
            alpha = e.num("Alpha", "payload", "verdict", "alpha")
            views.require_numbers(mean, *interval.parts(), alpha)
            items += [mean, interval, alpha]
        elif e.has("payload", "verdict", "reason"):
            items.append(e.num("Reason", "payload", "verdict", "reason"))
    elif status == GRAVEYARD:
        items = [e.num("Cause", "payload", "cause")]
    elif status == AUDITED:
        items = [e.num("Reviewer role", "payload", "role"), e.num("Audit verdict", "payload", "audit", "verdict"),
                 e.num("Bug class", "payload", "audit", "bug_class"),
                 e.num("Confidence", "payload", "audit", "confidence")]
    else:
        items = []
    return Fields(tuple(items))


def lab_notebook(root=None) -> dict:
    """Ledger entries seq 1-12 (Missions 1.4 and 1.5) as a short timeline, and the takeaway built from them."""
    try:
        rows = loader.ledger_entries_ro(root)
    except Exception as exc:  # LoaderError (a ValueError) or sqlite3.Error: the page says why, never a traceback
        raise ViewError(f"{LEDGER_FILE}: the first entries cannot be read read-only ({type(exc).__name__}: {exc})"
                        ) from None
    if not rows or [r["seq"] for r in rows] != list(range(1, len(rows) + 1)) or len(rows) > len(loader.DISPLAY_SEQS):
        raise ViewError(f"{LEDGER_FILE}: expected the entries from the first one on, at most the display range")
    entries = [Entry(r) for r in rows]
    timeline = Table("Ledger entries", ("Entry", "Type", "What it records"),
                     tuple((e.num("Entry", "seq"), e.num("Type", "status"), entry_fields(e)) for e in entries),
                     f"{LEDGER_FILE} -> <entry>.{{seq, status, payload fields}}")
    return {"takeaway": notebook_takeaway(entries), "timeline": timeline}


def notebook_takeaway(entries: list[Entry]) -> Takeaway:
    """'The loop really ran: three hypotheses were proposed, locked by SHA-256 and run; one run crashed and went to
    the graveyard; the Skeptic (skeptic_a) audited the other two and flagged both, naming B01. ...' Each part only when
    the entries make it true (matched by hypothesis and run inside this function; no ID is shown). Otherwise the
    counts per type of these entries. The audits are never called false alarms: no entry states a run's type."""
    by = {s: [e for e in entries if e.get(("status",)) == s] for s in (PROPOSED, PREREGISTERED, RAN, GRAVEYARD,
                                                                        AUDITED)}

    def count(status: str) -> Derived:
        group = by[status]
        return Derived(count_word(len(group)), LEDGER_FILE, f"entries with status {status}",
                       tuple(e.num("Type", "status") for e in group))

    chain = ("Every entry is hash-chained to the one before, so a quiet edit fails the check below.")
    hyps = {e.get(("hypothesis_id",)) for e in by[PROPOSED]}
    locked = {e.get(("hypothesis_id",)) for e in by[PREREGISTERED] if e.has("payload", "prereg_sha256")}
    ran = {e.get(("hypothesis_id",)) for e in by[RAN]}
    loop_ran = bool(hyps) and hyps == locked == ran and len(by[PROPOSED]) == len(by[PREREGISTERED]) == len(by[RAN])
    crashed = [e for e in by[RAN] if e.get(("payload", "run_status")) == "crash"]
    ok_runs = [e for e in by[RAN] if e.get(("payload", "run_status")) == "ok"]
    buried = {e.get(("payload", "run_id")) for e in by[GRAVEYARD] if e.has("payload", "run_id")}
    to_graveyard = bool(crashed) and buried == {e.get(("payload", "run_id")) for e in crashed} and len(
        by[GRAVEYARD]) == len(crashed)
    audits = by[AUDITED]
    audited = [e.get(("payload", "run_id")) for e in audits if e.has("payload", "run_id")]
    roles = {e.get(("payload", "role")) for e in audits if e.has("payload", "role")}
    classes = {e.get(("payload", "audit", "bug_class")) for e in audits if e.has("payload", "audit", "bug_class")}
    all_flag = bool(audits) and all(e.has("payload", "audit", "verdict")
                                    and e.get(("payload", "audit", "verdict")) == "flag" for e in audits)
    audits_ok = (bool(audits) and sorted(audited) == sorted(e.get(("payload", "run_id")) for e in ok_runs)
                 and len(ok_runs) + len(crashed) == len(by[RAN]) and len(roles) == 1 and len(classes) == 1
                 and all_flag)
    if not (loop_ran and to_graveyard and audits_ok):
        parts = [count(s) for s in (PROPOSED, PREREGISTERED, RAN, GRAVEYARD, AUDITED)]
        listed = ", ".join(f"{d.text} {s}" for d, s in zip(parts, (PROPOSED, PREREGISTERED, RAN, GRAVEYARD,
                                                                    AUDITED)))
        return Takeaway(f"The first ledger entries record: {listed}. {chain}", (), tuple(parts))
    first = audits[0]
    role, bug = first.num("Reviewer role", "payload", "role"), first.num("Bug class", "payload", "audit", "bug_class")
    n_hyp, n_crash, n_audit = count(PROPOSED), Derived(count_word(len(crashed)), LEDGER_FILE,
                                                       "ran entries with run_status crash",
                                                       tuple(e.num("Run", "payload", "run_status") for e in crashed)
                                                       ), count(AUDITED)
    both = "both" if len(audits) == 2 else f"all {n_audit.text}"
    runs = "run" if len(crashed) == 1 else "runs"
    text = (f"The loop really ran: {n_hyp.text} hypotheses were proposed, locked by SHA-256 and run; {n_crash.text} "
            f"{runs} crashed and went to the graveyard; the Skeptic ({role.text}) audited the other {n_audit.text} "
            f"and flagged {both}, naming {bug.text}. {chain}")
    return Takeaway(text, (role, bug), (n_hyp, n_crash, n_audit))


VERIFY_KEY = "live verify"  # the key prefix of the verify's values: computed now, read-only, from the whole ledger


def verify_now(root=None) -> dict:
    """The read-only chain and anchor check, run anew on every call (page 2's button; never cached). Only the C1
    fields: OK or FAILED, entries, anchor entry and match, head hash (12 characters). Never the problems list (it
    names entries outside seq 1-12) and never a count per status."""
    result = loader.ledger_verify_ro(root)

    def num(label: str, name: str, value) -> Num:
        return Num(label, value, LEDGER_FILE, (VERIFY_KEY, name))

    return {
        "status": num("Chain check", "ok", "OK" if result.ok else "FAILED"),
        "entries": num("Entries", "entries", result.entries),
        "anchor_entry": num("Anchor entry", "anchor_entry", result.anchor_entry),
        "anchor_match": num("Anchor matches", "anchor_match", result.anchor_match),
        "head": Short("Head hash", result.head_hash12, LEDGER_FILE, (VERIFY_KEY, "head_hash12"), HASH_SHOWN),
    }
