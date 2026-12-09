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
        if isinstance(unit, DemoChart):
            rows.append((f"{unit.rule} demo chart ({SYNTHETIC})", DEMO_SOURCE[0], DEMO_SOURCE[1]))
        elif isinstance(unit, Pooled):
            add_rows(rows, unit.label, unit.parts(), f"{unit.text} = {unit.how}")
        elif isinstance(unit, Step):
            for cite in unit.cites:
                add_rows(rows, f"{unit.title} (plan heading)", cite.parts())
        elif isinstance(unit, (Short, Count, Marked)):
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


# ---- page 7: trust and drift ---------------------------------------------------------------------------------------

REVIEWERS = ("union", "skeptic_d", "tripwire_v1")
# Change C7, verbatim: the analysed batches each rate of eval/results/rq4/power.json comes from (found from code and
# plan text in Part 2; PROGRESS.md "Demo frontend, Part 2", C7 finding).
C7_LABELS = {
    "skeptic_d": "ceiling arm L (task-dev-2, ceiling-ext)",
    "tripwire_v1": "tripwire-test-1",
    "union": "ceiling-ext and task-dev-2 (task-dev-2 is tripwire development data)",
}
SUPPORT = "hidden_truth"  # the support with all ten classes (the file's "supports" input names it)
DESIGN_INPUT = "rate used as a design input"
SYNTHETIC = "synthetic demo, not data"
DEMO_SOURCE = ("canary/drift.py", "demo_scenarios()")
ILLUSTRATION_LABEL = "illustration, your inputs"
# Page 7's Rogan-Gladen widget (change C8): the slider settings and the formula as written on screen. These are
# illustration constants, not results; they are the only numbers the hand-typed check lets through (in this one
# assignment). The defaults are the hand-checked example of the test (Se 0.8, Sp 0.9, flag rate 0.3 -> 0.2857).
ILLUSTRATION = {
    "se": 0.8, "sp": 0.9, "flag_rate": 0.3, "low": 0.0, "high": 1.0, "step": 0.01,
    "formula": "share of buggy runs = (flag rate + Sp - 1) / (Se + Sp - 1), clipped to [0, 1]; computed only when "
               "Se + Sp > 1",
}


@dataclass(frozen=True)
class Count:
    """A count stored in power.json with the rate the simulation uses: 'k of n' plus 'rate used as a design input'.
    The file stores no interval for these, so none is shown and none is computed (Part 3b request, C7)."""

    label: str
    k: Num
    n: Num
    rate: Num

    @property
    def text(self) -> str:
        return f"{self.k.text} of {self.n.text}"

    @property
    def rate_text(self) -> str:
        return f"{DESIGN_INPUT}: {self.rate.text}"

    @property
    def source(self) -> str:
        return views.compact_source(self.k.file, [p.key for p in self.parts()])

    def parts(self) -> list:
        return [self.k, self.n, self.rate]


@dataclass(frozen=True)
class Marked:
    """A table cell: a class's count and design-input rate, marked when it is the reviewer's worst class."""

    label: str
    count: Count
    worst: bool

    @property
    def text(self) -> str:
        return f"{self.count.text} · {self.count.rate.text}" + (" · worst" if self.worst else "")

    def parts(self) -> list:
        return self.count.parts()


@dataclass(frozen=True)
class Pooled:
    """The pooled count of a reviewer: the sum of its class counts (not stored as one key, so derived and said so)."""

    label: str
    k: int
    n: int
    inputs: tuple
    how: str

    @property
    def text(self) -> str:
        return f"{self.k} of {self.n}"

    @property
    def source(self) -> str:
        return f"{self.text} = {self.how}"

    def parts(self) -> list:
        return list(self.inputs)


@dataclass(frozen=True)
class DemoChart:
    """One rule of the synthetic drift demo (`canary.drift.demo_scenarios`): counts per slice and the limits. Not data:
    built from made-up records in code, so it is not traced to a file and never enters H9."""

    rule: str
    title: str
    counts: tuple
    r1: int
    r2: int
    r3: int
    per_slice: int
    span: int
    fired_at: int

    @property
    def r1_label(self) -> str:
        return f"R1 limit ({self.r1} of {self.per_slice})"

    @property
    def r2_label(self) -> str:
        return f"R2 limit ({self.r2}, twice in a row)"

    @property
    def chart_title(self) -> str:
        return f"{self.rule} fires on the highlighted bar: {SYNTHETIC}"

    @property
    def caption(self) -> str:
        """The demo's own description from canary.drift, plus R3's window sum when R3 is the rule shown."""
        text = f"{SYNTHETIC.capitalize()}: {self.title}"
        if self.rule == "R3":
            total = sum(self.counts[max(0, self.fired_at - self.span + 1):self.fired_at + 1])
            text += f". R3 limit {self.r3} over the last {self.span} windows; their sum where it fires: {total}"
        return text

    def parts(self) -> list:
        return []


def class_count(doc: views.Doc, reviewer: str, bug: str) -> Count:
    base = ("rates", reviewer, SUPPORT, bug)
    count = Count(f"{reviewer} {bug}", doc.num(f"{reviewer} {bug} caught", *base, "caught"),
                  doc.num(f"{reviewer} {bug} n", *base, "n"), doc.num(f"{reviewer} {bug} rate", *base, "rate"))
    if not all(isinstance(v, int) and not isinstance(v, bool) for v in (count.k.value, count.n.value)):
        raise ViewError(f"{doc.file}: rates.{reviewer}.{SUPPORT}.{bug} has no whole counts")
    views.require_numbers(count.rate)
    return count


def input_text(doc: views.Doc, name: str, label: str) -> Num:
    """An entry of the file's `inputs` list by its name, as a text value with its own index as the key."""
    found = [i for i, item in enumerate(doc.get(("inputs",))) if isinstance(item, dict) and item.get("input") == name]
    if len(found) != 1:
        raise ViewError(f"{doc.file}: no single input named {name!r}")
    return doc.num(label, "inputs", found[0], "value")


def reviewer_block(doc: views.Doc, reviewer: str) -> dict:
    counts = {bug: class_count(doc, reviewer, bug) for bug in views.CLASSES}
    if sorted(doc.get(("rates", reviewer, SUPPORT))) != list(views.CLASSES):
        raise ViewError(f"{doc.file}: rates.{reviewer}.{SUPPORT} does not list exactly the ten classes")
    lowest = min(c.rate.value for c in counts.values())
    worst = [bug for bug, c in counts.items() if c.rate.value == lowest]
    nums = [p for c in counts.values() for p in (c.k, c.n)]
    pooled = Pooled(f"{reviewer}: pooled over the classes", sum(c.k.value for c in counts.values()),
                    sum(c.n.value for c in counts.values()), tuple(nums),
                    f"sum of rates.{reviewer}.{SUPPORT}.<class>.caught of the sum of .n")
    spec = ("rates", reviewer)
    clean = Count(f"{reviewer}: clean runs passed", doc.num(f"{reviewer} clean passed", *spec, "specificity_counts", 0),
                  doc.num(f"{reviewer} clean runs", *spec, "specificity_counts", 1),
                  doc.num(f"{reviewer} specificity rate", *spec, "specificity"))
    views.require_numbers(clean.k, clean.n, clean.rate)
    return {"reviewer": reviewer, "from": C7_LABELS[reviewer], "pooled": pooled, "counts": counts,
            "worst": [Count(f"{reviewer}: worst class {bug}", counts[bug].k, counts[bug].n, counts[bug].rate)
                      for bug in worst], "clean": clean}


def trust_and_drift(root=None) -> dict:
    """Page 7: (a) per-class counts and design-input rates of rq4/power.json with the C7 labels, the worst class beside
    the pooled count; (b) the decisive share D and G10; (c) drift: status and reproduction booleans only (decision 4),
    plus the synthetic demo charts; (d) the Rogan-Gladen widget's settings (illustration)."""
    power = views.read("rq4_power", root)
    blocks = [reviewer_block(power, r) for r in REVIEWERS]
    table = Table("Canaries caught per class (all ten classes, both tiers)", ("Class",) + REVIEWERS,
                  tuple((bug,) + tuple(Marked(f"{b['reviewer']} {bug}", b["counts"][bug],
                                              any(w.label.endswith(f" {bug}") for w in b["worst"]))
                                       for b in blocks) for bug in views.CLASSES),
                  f"{power.file} -> rates.<reviewer>.{SUPPORT}.<class>.{{caught, n, rate}}")
    how_rates = input_text(power, "rates", "How the rates are made")
    supports = input_text(power, "supports", "Supports")

    ds = views.read("decisive_share", root)

    def share(label: str, measure: str) -> views.Estimate:
        base = ("pooled", measure, "base_level")
        estimate = views.Estimate(label, ds.num(f"{measure} share", *base, "share"),
                                  ds.num(f"{measure} interval", *base, "interval_bootstrap"),
                                  "bootstrap interval over bases")
        views.require_numbers(estimate.value, estimate.interval)
        return estimate

    decisive = {
        "estimates": [share("Decisive share D (base level)", "D"), share("G10 (base level)", "G10")],
        "bases": ds.num("Bases", "pooled", "D", "base_level", "bases"),
        "rule": ds.num("Rule", "rule"),
        "batches": ds.num("Batches", "batches"),
    }

    dp = views.read("drift_power", root)
    rows = []
    for key, value in dp.get(("reproduction",)).items():
        if isinstance(value, bool):
            rows.append((key, dp.num(key, "reproduction", key)))
        elif isinstance(value, dict) and value and all(isinstance(v, bool) for v in value.values()):
            rows += [(f"{key}: {k}", dp.num(f"{key}: {k}", "reproduction", key, k)) for k in value]
    if not rows:
        raise ViewError(f"{dp.file}: no reproduction booleans")
    drift_view = {
        "status": dp.num("Status", "status"),
        "reproduction": Table("Reproduction of the drift design study", ("Check", "Same as the design"),
                              tuple(rows), f"{dp.file} -> reproduction.<check>"),
        "demo": drift_demo(),
    }
    return {"takeaway": trust_takeaway(blocks, how_rates), "how_rates": how_rates, "supports": supports,
            "reviewers": blocks, "per_class": table, "rule_l1": tripwire_l1(root, blocks), "decisive": decisive,
            "drift": drift_view}


def tripwire_l1(root, blocks: list[dict]) -> list[Num]:
    """Review fix (Part 3b): tripwire_v1's B06 count in power.json includes the obvious-tier B06 canaries that rule L1
    plants and catches the same way; the tripwire test file says so ("true by definition, not evidence"). Shown under
    the per-class table, from that file, only when it is the batch of the C7 label and its B06 canaries equal the n
    page 7 shows (so the two files describe the same canaries); otherwise nothing is claimed."""
    t = views.read("tripwire_test", root)
    shown = next(b for b in blocks if b["reviewer"] == "tripwire_v1")["counts"]["B06"]
    try:
        batch = t.get(("batch",))
        canaries = t.num("B06 canaries in the tripwire test", "per_class", "B06", "canaries")
    except ViewError:
        return []
    if batch != C7_LABELS["tripwire_v1"] or canaries.value != shown.n.value:
        return []
    left = t.num("Of them, obvious-tier canaries left to rule L1", "rule_b06_obvious", "canaries")
    caught = t.num("Caught by rule L1", "rule_b06_obvious", "caught_by_rule")
    views.require_numbers(canaries, left, caught)
    return [canaries, left, caught, t.num("Rule L1", "rule_b06_obvious", "note")]


def trust_takeaway(blocks: list[dict], how_rates: Num) -> Takeaway:
    """"Each reviewer's pooled count hides a weak class: union 55 of 60 pooled, worst B09 1 of 6; ..." only when every
    worst class's share is below its pooled share; otherwise the same facts without the claim. The closing "measured
    counts, used as RQ4 design inputs" only when the file's rates input says "measured counts"."""
    parts, used, derived = [], [], []
    weak = True
    for b in blocks:
        pooled = b["pooled"]
        derived.append(Derived(pooled.text, b["pooled"].inputs[0].file, pooled.how, pooled.inputs))
        worst = ", ".join(f"{w.label.rsplit(' ', 1)[1]} {w.text}" for w in b["worst"])  # ties: every worst class
        parts.append(f"{b['reviewer']} {pooled.text} pooled, worst {worst}")
        for w in b["worst"]:
            used += [w.k, w.n]
            weak = weak and w.k.value * pooled.n < pooled.k * w.n.value
    lead = "Each reviewer's pooled count hides a weak class: " if weak else "Pooled count and worst class: "
    text = lead + "; ".join(parts) + "."
    if "measured counts" in str(how_rates.value):
        text += " These are measured counts, used as RQ4 design inputs."
        used.append(how_rates)
    return Takeaway(text, tuple(used), tuple(derived))


def drift_demo() -> list[DemoChart]:
    """The R1, R2, R3 demo of Mission 4.3 (synthetic records made in code; no file, no ledger, no model). Each
    scenario must fire exactly its own rule once, as `canary.drift.demo` itself checks."""
    from canary.drift import demo_scenarios, fired_list  # imports numpy and scipy only (design C3 check)
    charts_ = []
    for expected, title, state, _accepted in demo_scenarios():
        fired = fired_list(state)
        if [f[0] for f in fired] != [expected]:
            raise ViewError(f"drift demo {expected}: expected exactly one {expected}, got {fired}")
        rule, half, index = fired[0]
        part = state["halves"][half] if state["chart"] == "sentinel" else state
        limits = part["limits"]
        charts_.append(DemoChart(rule, title, tuple(part["counts"]), limits["R1"], limits["R2"], limits["R3"],
                                 limits["m"], limits["W"], index))
    return charts_


def rogan_gladen(se: float, sp: float, flag_rate: float) -> float | None:
    """The widget's estimate (C8): (flag rate + Sp - 1) / (Se + Sp - 1), clipped to [0, 1], only when Se + Sp > 1.
    Otherwise None: the reviewer is no better than chance, and the page says "not computed" (canary.trust gives the
    worst case, 1, there; a test checks both agree wherever this one computes)."""
    den = se + sp - 1
    if den <= 0:
        return None
    return min(1, max(0, (flag_rate + sp - 1) / den))


# ---- page 8: what comes next ---------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Step:
    """One step of the RQ4 week in plain words (written here), with the plan headings it rests on (quoted from the
    plan file through the loader, each a `Num` whose key is its line). `points` are sub-steps shown as a list."""

    title: str
    words: str
    cites: tuple
    points: tuple = ()

    def parts(self) -> list:
        return list(self.cites)


# Plan headings page 8 quotes, each found by the words it must contain (exactly one "## " heading may contain all of
# them); the claims of the steps rest on these words. Found by words, not by section number, so a renumbered plan
# still works and no number is typed here.
PLAN_HEADINGS = {
    "question": ("The question",),
    "design": ("The design in plain words", "one reviewed bank"),
    "week": ("Amendment", "the sentinel rule", "the week's order", "the RQ4 lock"),
    "order": ("correction", "fixed order"),
}


def plan_heading(text: str, name: str) -> Num:
    needed = PLAN_HEADINGS[name]
    found = [(i, line) for i, line in enumerate(text.splitlines())
             if line.startswith("## ") and all(word in line for word in needed)]
    if len(found) != 1:
        raise ViewError(f"{loader.ALLOWLIST['rq4_plan']}: no single heading with all of {list(needed)}")
    number, line = found[0]
    return Num("Plan heading", line[len("## "):], loader.ALLOWLIST["rq4_plan"], (f"line {number + 1}",))


def what_comes_next(root=None) -> dict:
    """Page 8: the RQ4 hidden-truth week in plain words, each step resting on quoted plan headings, and at most four
    numbers of rq4/power.json labelled "design simulation, no data" (decision 5). Nothing of rq4-bank-1 or rq4-b09."""
    text = loader.plan_text(root)
    h = {name: plan_heading(text, name) for name in PLAN_HEADINGS}
    steps = [
        Step("Before the week, steps B3 to B6", "Build the last pieces and lock them before any review:",
             (h["week"],), (
                 "B3, in the student's own window: build the small top-up batch rq4-b09 with its gates and checks, "
                 "write its tripwire records, verify the ledger and anchor it.",
                 "B4: the analysis code (eval/rq4.py), tested on made-up data and run only in its dry mode.",
                 "B5: the RQ4 lock code (eval/rq4_lock.py) and its manifest.",
                 "B6: the locked plan, its SHA-256 and a git tag, after the student's go-ahead. RQ4 is locked "
                 "before any analysis.")),
        Step("The review week", "The sealed bank rq4-bank-1 is reviewed blind by the LLM reviewer in a fixed order, "
             "with rq4-b09 spread through it, in short sessions in the student's own window.",
             (h["order"], h["design"])),
        Step("Sentinel drift checks", "A fixed set of runs reviewed before is asked again at the opening and at the "
             "close of the week, so a reviewer that changes mid-week is noticed.", (h["week"],)),
        Step("Then the analysis, once", "The estimator gets only the reviewer's flags; code compares its interval "
             "with the hidden true share of buggy runs at several levels.", (h["question"], h["design"])),
    ]
    power = views.read("rq4_power", root)
    design = [power.num("Simulated banks per cell", "banks"), power.num("Re-splits per bank", "splits_per_bank"),
              power.num("Pass mark: mean error within", "pass_marks", "mean_error_within"),
              power.num("Pass mark: gate wrongly open in at most this share", "pass_marks",
                        "gate_wrongly_open_at_most")]
    views.require_numbers(*design)
    takeaway = Takeaway("After 15 Dec, the sealed bank is reviewed blind in a fixed order, sentinel checks watch for "
                        "drift, and RQ4 is locked before any analysis.", (h["order"], h["week"]))
    return {"takeaway": takeaway, "steps": steps, "design": design}
