"""What pages 3-6 of the demo frontend show: one function per page, each value paired with its source.

Why a separate module: a page should only lay out values, never pick them. Each function here reads allowlisted files
through `app.loader` (which has already removed the per-run lists, HIDDEN_KEYS) and returns plain values, each one a
`Num` that knows its file and its key. So every number on screen can be traced to "<file> -> <key>" (Part 3a: the
short file name under the number, the full key in its help and in the page's Sources table, `source_rows`), and a test
can check that the number equals that key in the file (design test H9). Nothing here imports Streamlit, opens a file
itself, or contains a result number: a rate is shown as the file's own "k of n" with the file's own interval. The
computing is formatting (three decimals), reading the interval level out of the key's name, and the takeaway lines
(Part 3a): each claim in them is a comparison of file values, and the only computed counts are marked `Derived`.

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
class Derived:
    """A count written in a takeaway that is not stored as one key: the difference of two keys, or how many classes
    or tests a file lists (Part 3a). `how` names what it is computed from, and the Sources table shows it."""

    text: str
    file: str
    how: str
    inputs: tuple[Num, ...] = ()


@dataclass(frozen=True)
class Takeaway:
    """The one plain-words line under a page title (Part 3a). Built by code from file values: a claim such as "every
    run" is written only when the values make it true, and every number in it is a `Num` of `used` or a `Derived`."""

    text: str
    used: tuple[Num, ...]
    derived: tuple[Derived, ...] = ()

    def parts(self) -> list[Num]:
        return list(self.used) + [n for d in self.derived for n in d.inputs]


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


def units(view):
    """Every item a page shows as one block (Num, Rate, Estimate, Gate, Table, Image, Takeaway), in view order."""
    if isinstance(view, dict):
        for v in view.values():
            yield from units(v)
    elif isinstance(view, (list, tuple)):
        for v in view:
            yield from units(v)
    elif not isinstance(view, str):
        yield view


def short_file(file: str) -> str:
    """The file's own name, shown under a number (Part 3a: the full 'file -> key' is in the help and the Sources
    table, so the page stays readable on a projector)."""
    return file.rsplit("/", 1)[-1]


def label_of(unit) -> str:
    return unit.rate.label if isinstance(unit, Gate) else unit.label


def source_rows(view) -> list[tuple[str, str, str]]:
    """The Sources table at the bottom of a page: (shown as, file, keys), one row per shown value and file; a table
    gives one row per table row. Every key is written out in full (no shorthand), separated by '; ', so a test can
    find each shown number's own file and key."""
    rows = []

    def add(label: str, nums: list[Num], extra: tuple[Derived, ...] = ()) -> None:
        files = list(dict.fromkeys([n.file for n in nums] + [d.file for d in extra]))
        for file in files:
            keys = [key_text(n.key) for n in nums if n.file == file]
            keys += [f"{d.text} = {d.how}" for d in extra if d.file == file]
            rows.append((label, file, "; ".join(keys)))

    for unit in units(view):
        if isinstance(unit, Image):
            rows.append((f"{unit.label} (figure)", unit.file, "the whole image"))
        elif isinstance(unit, Table):
            for row in unit.rows:
                cells = [c for c in row if not isinstance(c, str)]
                add(f"{unit.title}: {row[0]}" if isinstance(row[0], str) else unit.title,
                    [p for c in cells for p in c.parts()])
        elif isinstance(unit, Takeaway):
            add("Takeaway line", list(unit.used), unit.derived)
        else:
            add(label_of(unit), unit.parts())
    return rows


NUMBER_WORDS = ("no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten")


def count_word(n: int) -> str:
    """A small count as a word for a takeaway sentence ('three'); larger counts as digits."""
    return NUMBER_WORDS[n] if 0 <= n < len(NUMBER_WORDS) else str(n)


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


def is_real(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def require_numbers(*nums: Num) -> None:
    """Review fix (Part 3a): a value that a takeaway, a pass rule or a chart compares or draws must be a number, and an
    interval two numbers; otherwise the page says why (ViewError) instead of crashing or drawing nonsense."""
    for num in nums:
        value = num.value
        ok = (len(value) == 2 and all(is_real(v) for v in value)) if isinstance(value, list) else is_real(value)
        if not ok:
            raise ViewError(f"{num.file}: {key_text(num.key)} is not a number or a two-number interval")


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
    """Skeptic A on rq1-full (aggregates only: the loader has removed `records`), Skeptic B beside it, the figures.

    Part 3a: Skeptic A is shown once, from rq1_skeptic_a.json (the RQ1 result), beside Skeptic B from
    rq1_comparison.json. Because the comparison's own Skeptic A entry is then not shown, the view refuses to build if
    it disagrees with the RQ1 file on any shown count, interval or J (and, as before, if the batches differ)."""
    a = read("rq1_skeptic_a", root)
    c = read("rq1_comparison", root)
    if c.get(("batch",)) != a.get(("batch",)):  # the page says "same batch" (review fix, Part 2)
        raise ViewError(f"{c.file} and {a.file} name different batches")
    pooled = ("overall", "any_flag_pooled")
    level = level_name("interval_90")  # the rates' key; trust.discrimination uses the same percentiles for J
    skeptic_a = {
        "label": "Skeptic A",
        "model": a.num("Skeptic A: model", "models"),
        "recall": a.rate("Skeptic A: canaries flagged", pooled, "successes", "n", "raw", "interval_90"),
        "specificity": a.rate("Skeptic A: clean runs passed", ("specificity", "combined"), "successes", "n", "raw",
                              "interval_90"),
        "j": Estimate("Skeptic A: Youden's J (observed)", a.num("Skeptic A: J observed", "discrimination",
                                                                "observed_j"),
                      a.num("Skeptic A: J interval", "discrimination", "interval"), f"{level} (posterior)"),
    }
    # After the shape checks of the rates above, so a malformed rate is reported as such.
    same = [(pooled, ("reviewers", "skeptic_a", "any_flag_recall")),
            (("specificity", "combined"), ("reviewers", "skeptic_a", "specificity", "combined"))]
    for mine, theirs in same:
        for key in ("successes", "n", "interval_90"):
            if a.get(mine + (key,)) != c.get(theirs + (key,)):
                raise ViewError(f"{c.file} and {a.file} disagree on Skeptic A ({key_text(mine + (key,))})")
    for mine, theirs in ((("discrimination", "observed_j"), ("reviewers", "skeptic_a", "youden_j", "observed_j")),
                         (("discrimination", "interval"), ("reviewers", "skeptic_a", "youden_j", "interval")),
                         (("models",), ("reviewers", "skeptic_a", "models"))):
        if a.get(mine) != c.get(theirs):
            raise ViewError(f"{c.file} and {a.file} disagree on Skeptic A ({key_text(mine)})")
    base = ("reviewers", "skeptic_b")
    skeptic_b = {
        "label": "Skeptic B",
        "model": c.num("Skeptic B: model", *base, "models"),
        "recall": c.rate("Skeptic B: canaries flagged", base + ("any_flag_recall",), "successes", "n", "raw",
                         "interval_90"),
        "specificity": c.rate("Skeptic B: clean runs passed", base + ("specificity", "combined"), "successes", "n",
                              "raw", "interval_90"),
        "j": Estimate("Skeptic B: Youden's J (observed)", c.num("Skeptic B: J observed", *base, "youden_j",
                                                                "observed_j"),
                      c.num("Skeptic B: J interval", *base, "youden_j", "interval"), f"{level} (posterior)"),
    }
    counts = [a.num("Runs reviewed", "reviewed"), a.num("Runs flagged", "flagged")]
    require_numbers(*counts, *(p for r in (skeptic_a, skeptic_b) for p in (r["j"].value, r["j"].interval)))
    return {
        "takeaway": rq1_takeaway(*counts, skeptic_a["recall"], skeptic_a["specificity"], skeptic_a["j"]),
        "batch": a.num("Batch", "batch"),
        "counts": counts,
        "reviewers": [skeptic_a, skeptic_b],
        "detail": [
            a.rate("Skeptic A: right bug class named", ("overall", "right_type_pooled"), "successes", "n", "raw",
                   "interval_90"),
            a.rate("Skeptic A: controls passed", ("specificity", "controls"), "successes", "n", "raw", "interval_90"),
            a.rate("Skeptic A: shams passed", ("specificity", "shams"), "successes", "n", "raw", "interval_90"),
        ],
        "figures": [Image("Recall per class", loader.ALLOWLIST["fig_rq1_recall"],
                          loader.read_png("fig_rq1_recall", root)),
                    Image("Specificity", loader.ALLOWLIST["fig_rq1_specificity"],
                          loader.read_png("fig_rq1_specificity", root))],
    }


def rq1_takeaway(reviewed: Num, flagged: Num, recall: Rate, specificity: Rate, j: Estimate) -> Takeaway:
    """'Skeptic A flagged every run ...' only when flagged equals reviewed, every canary was caught, no clean run
    passed and the J interval includes zero; otherwise the same facts as plain counts."""
    low, high = j.interval.value
    used = (reviewed, flagged, recall.k, recall.n, specificity.k, specificity.n, j.value, j.interval)
    every = (reviewed.value > 0 and flagged.value == reviewed.value and recall.n.value > 0
             and recall.k.value == recall.n.value and specificity.n.value > 0 and specificity.k.value == 0
             and low <= 0 <= high)
    if every:
        text = ("Skeptic A flagged every run: it caught every canary but passed no clean run, so it cannot tell "
                f"buggy from clean (Youden's J {j.text}; its interval, {j.interval.text}, includes zero).")
    else:
        text = (f"Skeptic A flagged {flagged.text} of {reviewed.text} runs: it caught {recall.text} canaries and "
                f"passed {specificity.text} clean runs (Youden's J {j.text}, interval {j.interval.text}).")
    return Takeaway(text, used)


# ---- page 4: bugs and controls -----------------------------------------------------------------------------------

def bugs_and_controls(root=None) -> dict:
    """The catalog (10 classes x 2 tiers, decision 3) and the decoy size-feature proof. The proof's result features
    (effect spread, effect size, top score) are not shown: the page is about script size, and no effect-size numbers
    appear in the demo.

    Part 3a: the proof is shown for its largest plan only (by the file's `runs`), decoys beside the old design, plus
    each other plan's two pass results. The plans are paired by name ('<plan>, decoys' / '<plan>, no decoys (old
    design)') and the file's `decoys` flag; both versions must have the same runs, buggy runs and features."""
    file = loader.ALLOWLIST["bug_catalog"]
    catalog = Doc("bug_catalog", loader.bug_catalog(root), file)
    if not isinstance(catalog.data, dict) or tuple(sorted(catalog.data)) != CLASSES:
        raise ViewError(f"{file}: expected exactly the classes {', '.join(CLASSES)}")
    rows = tuple((bug, catalog.num(f"{bug} name", bug, "name"), catalog.num(f"{bug} obvious", bug, TIERS[0]),
                  catalog.num(f"{bug} subtle", bug, TIERS[1])) for bug in CLASSES)
    catalog_table = Table("The saboteur's catalog", ("Class", "Name", "Obvious tier", "Subtle tier"), rows,
                          f"{file} -> <class>.{{name, obvious, subtle}}")

    proof = read("decoy_proof", root)
    pairs = decoy_pairs(proof)
    sizes = {prefix: proof.get(("script_features", pair[True], "runs")) for prefix, pair in pairs.items()}
    main = max(sizes, key=lambda p: sizes[p])
    if list(sizes.values()).count(sizes[main]) != 1:
        raise ViewError(f"{proof.file}: no single largest decoy plan to show")
    with_, without = pairs[main][True], pairs[main][False]
    w_base, o_base = ("script_features", with_), ("script_features", without)
    for key in ("runs", "buggy"):
        if proof.get(w_base + (key,)) != proof.get(o_base + (key,)):
            raise ViewError(f"{proof.file}: the two versions of {main} differ in {key}")
    features = list(proof.get(w_base + ("features",)))
    if features != list(proof.get(o_base + ("features",))):
        raise ViewError(f"{proof.file}: the two versions of {main} list different size features")

    def side(base: tuple, name: str, feature: str) -> tuple:
        key = base + ("features", feature)
        return (proof.num(f"{feature} AUC, {name}", *key, "auc"),
                proof.num(f"{feature} interval, {name}", *key, "interval_90_base"),
                proof.num(f"{feature} interval holds one half, {name}", *key, "contains_half"))

    rows = tuple((f,) + side(w_base, "decoys", f) + side(o_base, "old design", f) for f in features)
    require_numbers(*(row[i] for row in rows for i in (1, 2, 4, 5)))  # the chart draws these
    passes = [proof.num("Decoys plan passes", *w_base, "passes"), proof.num("Old design passes", *o_base, "passes")]
    others = [{"plan": prefix,
               "passes": [proof.num("Decoys plan passes", "script_features", pair[True], "passes"),
                          proof.num("Old design passes", "script_features", pair[False], "passes")]}
              for prefix, pair in pairs.items() if prefix != main]
    decoys = {
        "plan": main,
        "with_label": with_.rpartition(", ")[2],
        "without_label": without.rpartition(", ")[2],
        "interval_name": level_name("interval_90_base"),
        "passes": passes,
        "size": [proof.num("Runs", *w_base, "runs"), proof.num("Buggy runs", *w_base, "buggy")],
        "features": Table(main, ("Size feature", "AUC, decoys", "Interval, decoys", "Holds one half, decoys",
                                 "AUC, old design", "Interval, old design", "Holds one half, old design"), rows,
                          f"{proof.file} -> script_features[<plan>].features.<feature>.{{auc, interval_90_base, "
                          f"contains_half}}"),
        "others": others,
    }
    every_pass = passes + [p for o in others for p in o["passes"]]
    return {"takeaway": bugs_takeaway(catalog_table, every_pass), "catalog": catalog_table, "decoys": decoys}


def decoy_pairs(proof: Doc) -> dict[str, dict[bool, str]]:
    """The proof's plans grouped by name: '<plan>, decoys' and '<plan>, no decoys (old design)' share '<plan>'. Each
    group must hold exactly one plan with decoys and one without, as the file's own `decoys` flag says."""
    pairs: dict[str, dict[bool, str]] = {}
    for plan in proof.get(("script_features",)):
        prefix, sep, _ = plan.rpartition(", ")
        decoys = proof.get(("script_features", plan, "decoys"))
        if not sep or not isinstance(decoys, bool) or decoys in pairs.setdefault(prefix, {}):
            raise ViewError(f"{proof.file}: plan {plan!r} does not fit the '<plan>, decoys / no decoys' pattern")
        pairs[prefix][decoys] = plan
    if not pairs or any(len(pair) != 2 for pair in pairs.values()):
        raise ViewError(f"{proof.file}: every plan needs a version with decoys and one without")
    return pairs


def bugs_takeaway(catalog: Table, passes: list[Num]) -> Takeaway:
    """'... decoys remove the size cue that the old design left' only when every decoys plan passes and every old
    design fails (passes come in pairs: decoys, then old design); otherwise the pass results as they are."""
    n = len(catalog.rows)
    count = Derived(count_word(n).capitalize(), loader.ALLOWLIST["bug_catalog"], "number of classes listed")
    with_, without = passes[0::2], passes[1::2]
    head = f"{count.text} bug classes, each with an obvious and a subtle version"
    if all(p.value is True for p in with_) and all(p.value is False for p in without):
        text = f"{head}; decoys remove the size cue that the old design left."
    else:
        text = (f"{head}; decoy proof: decoys plans pass: {', '.join(p.text for p in with_)}; old design passes: "
                f"{', '.join(p.text for p in without)}.")
    return Takeaway(text, tuple(passes), (count,))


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
    for test in tests:  # the page writes "lower end above <bar> -> <lower end> -> passed" (Part 3a, P7)
        require_numbers(test.value, test.interval, test.bar)
        if(test.interval.value[0] > test.bar.value) is not test.passed.value:
            raise ViewError(f"{arm.file}: {key_text(test.passed.key)} does not match its interval's lower end and "
                            f"bar, so the pass rule line would be wrong")
    jeffreys = br.get(("interval",))
    if not isinstance(jeffreys, str):
        raise ViewError(f"{br.file}: no interval description")

    def br_rate(label: str, *base) -> Rate:
        return br.rate(label, base, "hits", "of", "value", "interval_95_jeffreys", jeffreys)

    outcome = arm.num("Outcome", "outcome", "outcome")
    model = arm.num("Model", *cell, "models", 0)
    return {
        "takeaway": ceiling_takeaway(outcome, tests, model),
        "outcome": outcome,
        "model": model,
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


def pass_rule(test: Estimate) -> str:
    """'Pass rule: lower end of the interval above <bar> -> <lower end> -> passed', every value from the file (the view
    has checked that the file's verdict matches its lower end and bar)."""
    verdict = "passed" if test.passed.value else "not passed"
    return f"Pass rule: lower end of the interval above {test.bar.text} -> {fmt(test.interval.value[0])} -> {verdict}"


def ceiling_takeaway(outcome: Num, tests: list[Estimate], model: Num) -> Takeaway:
    """'<cells.skeptic_d.models[0]> can do the task: all three locked tests passed' only when the file's outcome is
    SOLVABLE and every test's stored result is true; otherwise the outcome and each test's result as they are.

    Part 3b (F2): the model is named from the file (it said "A much larger model", which no file key states)."""
    passed = tuple(t.passed for t in tests)
    if outcome.value == "SOLVABLE" and all(p.value is True for p in passed):
        count = Derived(count_word(len(tests)), outcome.file, "number of locked tests: "
                        + ", ".join(key_text(p.key) for p in passed), passed)
        return Takeaway(f"{model.text} can do the task: all {count.text} locked tests passed.", (outcome, model),
                        (count,))
    results = ", ".join(f"{t.label.split(':')[0]} {'passed' if t.passed.value else 'not passed'}" for t in tests)
    return Takeaway(f"The ceiling check's outcome is {outcome.text}: {results}.", (outcome,) + passed)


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
    outcome = t.num("Locked test", "bars", "outcome")
    gates = [gate("Chain canaries fired", "recall_fired_chain"), gate("Clean runs passed", "specificity")]
    note = t.num("Tripwire headline", "headline", "note")
    try:  # only the takeaway's bracket needs these; without them the bracket is left out, the page still shows
        headline_specificity = (t.num("Headline clean runs passed (k)", "headline", "specificity", "successes"),
                                t.num("Headline clean runs passed (n)", "headline", "specificity", "n"))
    except ViewError:
        headline_specificity = None
    return {
        "takeaway": tripwires_takeaway(outcome, *gates, note, headline_specificity),
        "outcome": outcome,
        "batch": t.num("Batch", "batch"),
        "label": t.num("Label", "label"),
        "counts": [t.num("Runs", "runs"), t.num("Canaries", "canaries"), t.num("Clean runs", "clean")],
        "chain_classes": t.num("Chain classes", "bars", "chain_classes"),
        "gates": gates,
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


# The words of the file's headline note that say how specificity is counted (Part 3b, F1). The takeaway's bracket is
# written only when the note says this and the headline's specificity counts are the bars' own.
SPECIFICITY_NOTE = "specificity counts fired and unverifiable"


def tripwires_takeaway(outcome: Num, recall: Gate, specificity: Gate, note: Num,
                       headline_specificity: tuple[Num, Num] | None) -> Takeaway:
    """'The locked test passed: every chain canary fired, and <k> of <n> clean runs passed (the file counts a clean
    run that fired or could not be verified as not passed).' only when the stored outcome is PASSED and the chain
    recall is k == n. The bracket needs the file's headline note to say SPECIFICITY_NOTE, and the headline's
    specificity counts to equal bars.specificity (the note sits under `headline`); otherwise it is left out.
    Otherwise the counts as they are.

    Part 3b (F1): no "false alarm" wording, no computed count; k and n are bars.specificity's own keys."""
    rec, spec = recall.rate, specificity.rate
    used = (outcome, rec.k, rec.n, spec.k, spec.n)
    if outcome.value == "PASSED" and rec.n.value > 0 and rec.k.value == rec.n.value:
        text = (f"The locked test passed: every chain canary fired, and {spec.k.text} of {spec.n.text} clean runs "
                "passed")
        head_k, head_n = headline_specificity or (None, None)
        if (headline_specificity is not None and SPECIFICITY_NOTE in str(note.value)
                and (head_k.value, head_n.value) == (spec.k.value, spec.n.value)):
            return Takeaway(f"{text} (the file counts a clean run that fired or could not be verified as not "
                            "passed).", used + (note, head_k, head_n))
        return Takeaway(f"{text}.", used)
    return Takeaway(f"The locked test outcome is {outcome.text}: chain canaries fired {rec.text}; clean runs passed "
                    f"{spec.text}.", used)


PAGES = {"rq1": rq1, "bugs_and_controls": bugs_and_controls, "ceiling": ceiling, "tripwires": tripwires}
