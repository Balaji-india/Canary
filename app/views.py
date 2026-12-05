"""What pages 3-6 of the demo frontend show: one function per page, each value paired with its source.

Why a separate module: a page should only lay out values, never pick them. Each function here reads allowlisted files
through `app.loader` (which has already removed the per-run lists, HIDDEN_KEYS) and returns plain values, each one a
`Num` that knows its file and its key. So every number on screen can carry the caption "source: <file> -> <key>", and
a test can check that the number equals that key in the file (design test H9). Nothing here imports Streamlit, opens a
file itself, computes a result number, or contains one: a rate is shown as the file's own "k of n" with the file's own
interval. The only computing is formatting (three decimals) and reading the interval level out of the key's name.

Design: docs/plans/demo_frontend.md (sections 2 and 6, changes C6 and C7).
"""
from __future__ import annotations

from dataclasses import dataclass, field

from app import loader

CLASSES = tuple(f"B{i:02d}" for i in range(1, 11))  # the catalog's class ids; a view checks the files agree
TIERS = ("obvious", "subtle")


class ViewError(ValueError):
    """A file does not have the shape a page needs. The page shows this instead of a wrong or partial number."""


def key_text(key: tuple) -> str:
    """A key path as text: dots between plain names, ["..."] around names with spaces or dashes, [i] for an index."""
    out = ""
    for part in key:
        if isinstance(part, int):
            out += f"[{part}]"
        elif part.isidentifier():
            out += f".{part}" if out else part
        else:
            out += f'["{part}"]'
    return out


def fmt(value) -> str:
    """How a value from a file is written on screen. Formatting only: no rounding of what is stored."""
    if value is None:
        return "none"
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return f"{value:.3f}"
    if isinstance(value, dict):
        return ", ".join(str(k) for k in value)
    if isinstance(value, (list, tuple)):
        if len(value) == 2 and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in value):
            return f"{fmt(value[0])} to {fmt(value[1])}"
        return ", ".join(fmt(v) for v in value)
    return str(value)


def compact_source(file: str, keys: list[tuple]) -> str:
    """'source: <file> -> <key>' for one or more keys of one file; keys that differ only in their last part share
    their prefix: specificity.combined.{successes, n, interval_90}."""
    if len(keys) > 1 and len({k[:-1] for k in keys}) == 1 and keys[0][:-1] and all(isinstance(k[-1], str)
                                                                                  for k in keys):
        tail = ", ".join(k[-1] for k in keys)
        return f"{file} -> {key_text(keys[0][:-1])}.{{{tail}}}"
    return f"{file} -> " + ", ".join(key_text(k) for k in keys)


@dataclass(frozen=True)
class Num:
    """One value as stored in one allowlisted file, at one key."""

    label: str
    value: object
    file: str
    key: tuple

    @property
    def text(self) -> str:
        return fmt(self.value)

    @property
    def source(self) -> str:
        return compact_source(self.file, [self.key])

    def parts(self) -> list[Num]:
        return [self]


@dataclass(frozen=True)
class Rate:
    """A rate as 'k of n' with the file's own interval. `point` (the file's point estimate) is drawn in charts only."""

    label: str
    k: Num
    n: Num
    point: Num
    interval: Num
    interval_name: str

    @property
    def text(self) -> str:
        return f"{self.k.text} of {self.n.text}"

    @property
    def interval_text(self) -> str:
        return f"{self.interval_name}: {self.interval.text}"

    @property
    def source(self) -> str:
        return compact_source(self.k.file, [p.key for p in self.parts()])

    def parts(self) -> list[Num]:
        return [self.k, self.n, self.point, self.interval]


@dataclass(frozen=True)
class Estimate:
    """A statistic with its interval, and optionally the bar it is tested against and the stored test result."""

    label: str
    value: Num
    interval: Num
    interval_name: str
    bar: Num | None = None
    passed: Num | None = None

    @property
    def text(self) -> str:
        return self.value.text

    @property
    def interval_text(self) -> str:
        return f"{self.interval_name}: {self.interval.text}"

    @property
    def source(self) -> str:
        return compact_source(self.value.file, [p.key for p in self.parts()])

    def parts(self) -> list[Num]:
        return [p for p in (self.value, self.interval, self.bar, self.passed) if p is not None]


@dataclass(frozen=True)
class Gate:
    """A locked bar: the rate, the bar it had to clear (on the interval's lower end) and the stored verdict."""

    rate: Rate
    bar: Num
    meets: Num

    @property
    def source(self) -> str:
        return compact_source(self.rate.k.file, [p.key for p in self.parts()])

    def parts(self) -> list[Num]:
        return self.rate.parts() + [self.bar, self.meets]


@dataclass(frozen=True)
class Table:
    """Rows of cells; a cell is a plain label (a class id or feature name taken from the file's keys) or a value."""

    title: str
    columns: tuple[str, ...]
    rows: tuple[tuple, ...]
    source: str

    def parts(self) -> list[Num]:
        return [p for row in self.rows for cell in row if not isinstance(cell, str) for p in cell.parts()]


@dataclass(frozen=True)
class Image:
    """A figure made earlier by an eval script, shown as stored."""

    label: str
    file: str
    data: bytes = field(repr=False)

    @property
    def source(self) -> str:
        return self.file

    def parts(self) -> list[Num]:
        return []


def numbers(view) -> list[Num]:
    """Every value a view shows, in order: what H9 checks and what the printout lists."""
    if isinstance(view, dict):
        return [n for v in view.values() for n in numbers(v)]
    if isinstance(view, (list, tuple)):
        return [n for v in view for n in numbers(v)]
    if isinstance(view, str):
        return []
    return view.parts()


# ---- reading values out of a file ------------------------------------------------------------------------------

class Doc:
    """One allowlisted file's parsed data, handing out `Num`s by key. A missing key raises ViewError naming it."""

    def __init__(self, name: str, data, file: str | None = None):
        self.name, self.data = name, data
        self.file = file or loader.ALLOWLIST[name]

    def get(self, key: tuple):
        value = self.data
        for part in key:
            try:
                value = value[part]
            except (KeyError, IndexError, TypeError):
                raise ViewError(f"{self.file}: no key {key_text(key)}") from None
        return value

    def num(self, label: str, *key) -> Num:
        return Num(label, self.get(key), self.file, key)

    def rate(self, label: str, base: tuple, k: str, n: str, point: str, interval: str,
             interval_name: str | None = None) -> Rate:
        """A rate, refused unless the file holds whole counts and a two-number interval (review fix, Part 2): a
        rate is never shown without its interval."""
        rate = Rate(label, self.num(f"{label} (k)", *base, k), self.num(f"{label} (n)", *base, n),
                    self.num(f"{label} (point)", *base, point), self.num(f"{label} (interval)", *base, interval),
                    interval_name or level_name(interval))
        counts = (rate.k.value, rate.n.value)
        ends = rate.interval.value
        if (not all(isinstance(v, int) and not isinstance(v, bool) for v in counts)
                or not isinstance(ends, list) or len(ends) != 2
                or not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in ends)):
            raise ViewError(f"{self.file}: {key_text(base)} is not a k of n with a two-number interval")
        return rate


def read(name: str, root=None) -> Doc:
    return Doc(name, loader.read_json(name, root))


def level_name(key_name: str) -> str:
    """The interval's description from its key name, so the level is the file's own: 'interval_90' -> '90% interval',
    'beta_90' -> '90% Beta interval', 'interval_90_base' -> '90% base-level bootstrap interval'."""
    words = key_name.split("_")
    digits = [w for w in words if w.isdigit()]
    if len(digits) != 1:
        raise ViewError(f"{key_name}: the interval level is not in the key name")
    kind = "Beta interval" if words[0] == "beta" else "base-level bootstrap interval" if "base" in words else "interval"
    return f"{digits[0]}% {kind}"


# ---- page 3: RQ1 -------------------------------------------------------------------------------------------------

def rq1(root=None) -> dict:
    """Skeptic A on rq1-full (aggregates only: the loader has removed `records`), Skeptic B beside it, the figures."""
    a = read("rq1_skeptic_a", root)
    c = read("rq1_comparison", root)
    if c.get(("batch",)) != a.get(("batch",)):  # the page says "same batch" (review fix, Part 2)
        raise ViewError(f"{c.file} and {a.file} name different batches")
    pooled = ("overall", "any_flag_pooled")
    level = level_name("interval_90")  # the rates' key; trust.discrimination uses the same percentiles for J

    def reviewer(role: str, label: str) -> dict:
        base = ("reviewers", role)
        return {
            "label": label,
            "model": c.num(f"{label}: model", *base, "models"),
            "recall": c.rate(f"{label}: canaries flagged", base + ("any_flag_recall",), "successes", "n", "raw",
                             "interval_90"),
            "specificity": c.rate(f"{label}: clean runs passed", base + ("specificity", "combined"), "successes",
                                  "n", "raw", "interval_90"),
            "j": Estimate(f"{label}: Youden's J (observed)", c.num(f"{label}: J observed", *base, "youden_j",
                                                                     "observed_j"),
                          c.num(f"{label}: J interval", *base, "youden_j", "interval"), f"{level} (posterior)"),
        }

    return {
        "batch": a.num("Batch", "batch"),
        "model": a.num("Reviewer model", "models"),
        "counts": [a.num("Runs reviewed", "reviewed"), a.num("Runs flagged", "flagged")],
        "headline": [
            a.rate("Canaries flagged", pooled, "successes", "n", "raw", "interval_90"),
            a.rate("Clean runs passed", ("specificity", "combined"), "successes", "n", "raw", "interval_90"),
            Estimate("Youden's J (observed)", a.num("Youden's J observed", "discrimination", "observed_j"),
                     a.num("Youden's J interval", "discrimination", "interval"), f"{level} (posterior)"),
        ],
        "detail": [
            a.rate("Right bug class named", ("overall", "right_type_pooled"), "successes", "n", "raw", "interval_90"),
            a.rate("Controls passed", ("specificity", "controls"), "successes", "n", "raw", "interval_90"),
            a.rate("Shams passed", ("specificity", "shams"), "successes", "n", "raw", "interval_90"),
        ],
        "comparison": [reviewer("skeptic_a", "Skeptic A"), reviewer("skeptic_b", "Skeptic B")],
        "figures": [Image("Recall per class", loader.ALLOWLIST["fig_rq1_recall"],
                          loader.read_png("fig_rq1_recall", root)),
                    Image("Specificity", loader.ALLOWLIST["fig_rq1_specificity"],
                          loader.read_png("fig_rq1_specificity", root))],
    }


# ---- page 4: bugs and controls -----------------------------------------------------------------------------------

def bugs_and_controls(root=None) -> dict:
    """The catalog (10 classes x 2 tiers, decision 3) and the decoy size-feature proof. The proof's result features
    (effect spread, effect size, top score) are not shown: the page is about script size, and no effect-size numbers
    appear in the demo."""
    file = loader.ALLOWLIST["bug_catalog"]
    catalog = Doc("bug_catalog", loader.bug_catalog(root), file)
    if not isinstance(catalog.data, dict) or tuple(sorted(catalog.data)) != CLASSES:
        raise ViewError(f"{file}: expected exactly the classes {', '.join(CLASSES)}")
    rows = tuple((bug, catalog.num(f"{bug} name", bug, "name"), catalog.num(f"{bug} obvious", bug, TIERS[0]),
                  catalog.num(f"{bug} subtle", bug, TIERS[1])) for bug in CLASSES)
    catalog_table = Table("The saboteur's catalog", ("Class", "Name", "Obvious tier", "Subtle tier"), rows,
                          f"{file} -> <class>.{{name, obvious, subtle}}")

    proof = read("decoy_proof", root)
    plans = []
    for plan in proof.get(("script_features",)):
        base = ("script_features", plan)
        features = tuple(
            (feature, proof.num(f"{plan}: {feature} AUC", *base, "features", feature, "auc"),
             proof.num(f"{plan}: {feature} interval", *base, "features", feature, "interval_90_base"),
             proof.num(f"{plan}: {feature} interval holds one half", *base, "features", feature, "contains_half"))
            for feature in proof.get(base + ("features",)))
        plans.append({
            "name": plan,
            "decoys": proof.num("Decoys", *base, "decoys"),
            "passes": proof.num("This plan passes", *base, "passes"),
            "runs": proof.num("Runs", *base, "runs"),
            "buggy": proof.num("Buggy runs", *base, "buggy"),
            "features": Table(plan, ("Size feature", "AUC (buggy vs clean)", level_name("interval_90_base"),
                                     "Interval holds one half (no cue)"), features,
                              f"{proof.file} -> {key_text(base)}.features.<feature>.{{auc, interval_90_base, "
                              f"contains_half}}"),
        })
    return {"catalog": catalog_table, "rule": proof.num("Rule", "rule"), "passes": proof.num("Proof passes", "passes"),
            "plans": plans}


# ---- page 5: ceiling -----------------------------------------------------------------------------------------------

def ceiling(root=None) -> dict:
    """Ceiling arm L: the locked outcome with T1-T3 and their intervals; the breakdown, labelled exploratory."""
    arm = read("ceiling_arm_l", root)
    br = read("ceiling_arm_l_breakdown", root)
    cell = ("cells", "skeptic_d")
    level = arm.get(("level",))
    if not isinstance(level, float) or not 0 < level < 1:
        raise ViewError(f"{arm.file}: level is not a proportion")
    arm_level = f"{level * 100:g}% base-level bootstrap interval"
    tests = [
        Estimate("T1: Youden's J", arm.num("J", *cell, "youden_j", "value"),
                 arm.num("J interval", *cell, "youden_j", "interval_975_base"), arm_level,
                 arm.num("J bar", "bars", "J"), arm.num("T1 passed", *cell, "tests", "T1")),
        Estimate("T2: AUC of the verdict", arm.num("AUC", *cell, "auc_verdict", "value"),
                 arm.num("AUC interval", *cell, "auc_verdict", "interval_975_base"), arm_level,
                 arm.num("AUC bar", "bars", "AUC"), arm.num("T2 passed", *cell, "tests", "T2")),
        Estimate("T3: gap over the strongest trivial feature", arm.num("gap", *cell, "gap_vs_strongest_feature",
                                                                        "value"),
                 arm.num("gap interval", *cell, "gap_vs_strongest_feature", "interval_975_base"), arm_level,
                 arm.num("gap bar", "bars", "gap"), arm.num("T3 passed", *cell, "tests", "T3")),
    ]
    jeffreys = br.get(("interval",))
    if not isinstance(jeffreys, str):
        raise ViewError(f"{br.file}: no interval description")

    def br_rate(label: str, *base) -> Rate:
        return br.rate(label, base, "hits", "of", "value", "interval_95_jeffreys", jeffreys)

    return {
        "outcome": arm.num("Outcome", "outcome", "outcome"),
        "model": arm.num("Model", *cell, "models", 0),
        "batches": arm.num("Batches", "batches"),
        "claim": arm.num("Claim", "claim"),
        "tests": tests,
        "strongest": arm.num("Strongest trivial feature", *cell, "gap_vs_strongest_feature", "strongest_observed"),
        "counts": [arm.num("Runs", *cell, "runs"), arm.num("Canaries", *cell, "buggy"),
                   arm.num("Clean runs", *cell, "clean")],
        "bases": arm.num("Bases (bootstrap clusters)", *cell, "bases"),
        "sensitivity_agrees": arm.num("Focus-level sensitivity agrees", "sensitivity_focus_level", "agrees"),
        "exploratory": {
            "status": br.num("Status", "status"),
            "interval": br.num("Interval", "interval"),
            "overall": [br_rate("Canaries flagged", "recall", "overall"),
                        br_rate("Clean runs passed", "specificity", "overall")],
            "tiers": [br_rate(f"{tier.capitalize()} tier flagged", "recall", "by_tier", tier) for tier in TIERS],
            "by_class": Table("Canaries flagged per class (exploratory)", ("Class", "Flagged", "Interval"),
                              tuple((bug, br_rate(bug, "recall", "by_class", bug)) for bug in CLASSES),
                              f"{br.file} -> recall.by_class.<class>.{{hits, of, value, interval_95_jeffreys}}"),
        },
    }


# ---- page 6: tripwires -----------------------------------------------------------------------------------------------

C6_LABEL = "different batches (ceiling arm L and tripwire-test-1), not a paired comparison"  # change C6, verbatim


def tripwires(root=None) -> dict:
    """The locked tripwire test (bars, per class, B09 not covered) and, beside it, the LLM's B06/B09 from ceiling arm
    L: different batches, each with its own k of n (change C6). Never the run-ID lists (removed by the loader)."""
    t = read("tripwire_test", root)
    arm = read("ceiling_arm_l", root)
    br = read("ceiling_arm_l_breakdown", root)
    if arm.get(("arm",)) != "L" or t.get(("batch",)) != "tripwire-test-1":
        raise ViewError("the C6 label names ceiling arm L and tripwire-test-1, but the files say otherwise")
    jeffreys = br.get(("interval",))
    if "B06 obvious" not in str(t.get(("headline", "note"))):
        raise ViewError(f"{t.file}: the headline note does not say B06 obvious is left out; the B06 label would be "
                        "wrong")

    def gate(label: str, key: str) -> Gate:
        return Gate(t.rate(label, ("bars", key), "successes", "n", "raw", "beta_90"),
                    t.num(f"{label} bar", "bars", key, "bar"), t.num(f"{label} meets bar", "bars", key, "meets_bar"))

    per_class = tuple(
        (bug, t.rate(bug, ("per_class", bug, "headline_fired"), "successes", "n", "raw", "beta_90"),
         t.num(f"{bug} left out by rule L1", "per_class", bug, "rule_canaries_outside_headline"))
        for bug in CLASSES)
    return {
        "outcome": t.num("Locked test", "bars", "outcome"),
        "batch": t.num("Batch", "batch"),
        "label": t.num("Label", "label"),
        "counts": [t.num("Runs", "runs"), t.num("Canaries", "canaries"), t.num("Clean runs", "clean")],
        "chain_classes": t.num("Chain classes", "bars", "chain_classes"),
        "gates": [gate("Chain canaries fired", "recall_fired_chain"), gate("Clean runs passed", "specificity")],
        "split": [t.rate("Controls passed", ("headline", "control_specificity"), "successes", "n", "raw", "beta_90"),
                  t.rate("Shams passed", ("headline", "sham_specificity"), "successes", "n", "raw", "beta_90")],
        "b09": t.num("B09", "b09"),
        "held_out": t.num("Held-out shapes", "held_out_shapes"),
        "rule_note": t.num("Rule L1", "rule_b06_obvious", "note"),
        "per_class": Table("Tripwires per class (headline: fired)", ("Class", "Fired", level_name("beta_90"),
                                                                     "Left out by rule L1"),
                           per_class, f"{t.file} -> per_class.<class>.{{headline_fired.{{successes, n, raw, beta_90}},"
                                      f" rule_canaries_outside_headline}}"),
        "c6": {
            "label": C6_LABEL,
            "llm_batches": arm.num("LLM batches", "batches"),
            "llm_model": arm.num("LLM model", "cells", "skeptic_d", "models", 0),
            "tripwire_batch": t.num("Tripwire batch", "batch"),
            # The tripwires' B06 headline leaves out the obvious tier (rule L1 plants and detects the same thing), so
            # the LLM's B06 subtle tier is shown too, and the tripwire side carries the headline's own note.
            "llm": [br.rate("LLM B06, both tiers", ("recall", "by_class", "B06"), "hits", "of", "value",
                            "interval_95_jeffreys", jeffreys),
                    br.rate("LLM B06, subtle tier", ("recall", "by_class_and_tier", "B06 subtle"), "hits", "of",
                            "value", "interval_95_jeffreys", jeffreys),
                    br.rate("LLM B09, both tiers", ("recall", "by_class", "B09"), "hits", "of", "value",
                            "interval_95_jeffreys", jeffreys)],
            "tripwire_note": t.num("Tripwire headline", "headline", "note"),
            "tripwires": [t.rate("Tripwires B06, headline (subtle tier)", ("per_class", "B06", "headline_fired"),
                                 "successes", "n", "raw", "beta_90"),
                          t.rate("Tripwires B09, both tiers", ("per_class", "B09", "headline_fired"), "successes",
                                 "n", "raw", "beta_90")],
        },
    }


PAGES = {"rq1": rq1, "bugs_and_controls": bugs_and_controls, "ceiling": ceiling, "tripwires": tripwires}
