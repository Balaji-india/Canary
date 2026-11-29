"""Mission 4.1 step 1: the trust-gate design simulation as tested code, re-run with measured reviewer rates.

Why: the design session (docs/plans/sims/trust_design_sim.py, 2026-11-15) sized the gate and the RQ4 bank with
ASSUMED reviewer rates. This module runs the same simulation through the estimator itself
(`trust.estimate_from_posteriors`), so the simulation cannot drift from the code that will make real decisions, and
re-runs it with the rates measured since:
  skeptic_d   the locked ceiling result, arm L (task-dev-2 + ceiling-ext, 120 runs),
  tripwire_v1 the locked tripwire test (tripwire-test-1, 360 runs, role tripwire_v1 in the ledger),
  union       per run, "flagged if either flags", on the runs both reviewers judged (ceiling-ext from the ledger;
              task-dev-2 with its tripwire records from the dev loop on disk). Never computed from the two rates.
Every count is read through `canary.trust` (the only module that joins with the sealed table) and checked against
the locked result files before it is used. Anything not measured is labelled "assumed".

This is design only: no threshold is chosen on these numbers and nothing is locked (plan section 6, trap 9).
In a simulated campaign the "true" recall of a class is the posterior mean of its measured counts, Beta(1 + s, 1 + f).

Run: python -m eval.rq4_power [--reps 1000] [--draws 1000]   (writes eval/results/rq4_power/design_rerun.json)

Mission 4.2 B1 adds `python -m eval.rq4_power bank` (the RQ4 bank simulation, eval/results/rq4/power.json; see the
section "Mission 4.2 B1" below). Unlike the design re-run above, it opens no ledger and no sealed table.
"""
from __future__ import annotations

import argparse
import dataclasses
import json
import os
import sys
import time
from pathlib import Path

import numpy as np
from scipy import integrate, stats

from canary import drift, ledger, sealed, tripwire_ledger, trust

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "eval" / "results"
OUT_PATH = RESULTS / "rq4_power" / "design_rerun.json"
ARM_L = RESULTS / "ceiling" / "arm_L.json"
ARM_L_BREAKDOWN = RESULTS / "ceiling" / "arm_L_breakdown.json"
TRIPWIRE_TEST = RESULTS / "tripwires" / "test_tripwire-test-1.json"
TRIPWIRE_DEV_TASK_DEV_2 = RESULTS / "tripwires" / "dev_task-dev-2.json"
TRIPWIRE_TEST_CEILING_EXT = RESULTS / "tripwires" / "test_ceiling-ext.json"

TAU, GATE_PCT = 0.10, trust.GATE_PERCENTILE  # the plan's fixed values, used only to report how often a gate opens
SIZES = ((6, 60, 30), (12, 60, 60), (20, 120, 60), (20, 120, 120), (40, 120, 120))  # canaries/class, clean, real
PREVALENCES = (0.0, 0.1, 0.3)
RQ4_SIZES = (60, 100, 150, 200)
RQ4_PREVALENCES = (0.0, 0.1, 0.3, 0.5)

# The design session's assumed reviewers (trust_design_sim.py), kept for the side-by-side comparison.
ASSUMED = {
    "llm_all10": ([0.94] * 8 + [0.05, 0.17], 0.98),
    "union_all10_B09_in": ([0.97] * 9 + [0.17], 0.98),
    "union_B09_out": ([0.97] * 9, 0.98),
    "llm_B06_B09_out": ([0.94] * 8, 0.98),
}


# ---- The simulation ---------------------------------------------------------------------------------------------

def class_names(k: int) -> list[str]:
    return [f"c{i:02d}" for i in range(k)]


def simulate(se_true, mix, sp_true: float, n_c: int, n_clean: int, n_real: int, pi_true: float, seed: int,
             reps: int = 1000, draws: int = 1000, leak: tuple[int, int] | None = None) -> dict:
    """Simulated campaigns: draw calibration and real-run counts from true rates, estimate with the real estimator.

    `mix` is how real bugs spread over the classes (it sets the true recall on real bugs, se_mix). Returned per
    figure (pooled, worst): the share of campaigns whose gate figure at the 90th percentile is at most tau, whether
    the 5-95% prevalence interval covers the truth, its mean width and the mean median estimate.
    """
    rng = np.random.default_rng(seed)
    se_true, mix = np.asarray(se_true, float), np.asarray(mix, float) / np.sum(mix)
    se_mix = float(se_true @ mix)
    p_true = pi_true * se_mix + (1 - pi_true) * (1 - sp_true)
    denominator = pi_true * (1 - se_mix) + (1 - pi_true) * sp_true
    cont_true = pi_true * (1 - se_mix) / denominator if denominator > 0 else 1.0
    names = class_names(len(se_true))
    rows = {k: {"open": 0, "cover": 0, "upper_ok": 0, "width": [], "mid": []} for k in ("pooled", "worst")}
    leak_posterior = trust.Posterior(leak[0], leak[1] - leak[0]) if leak else None
    for _ in range(reps):
        caught = rng.binomial(n_c, se_true)
        per_class = {name: trust.Posterior(int(c), n_c - int(c)) for name, c in zip(names, caught)}
        passed = int(rng.binomial(n_clean, sp_true))
        flags = int(rng.binomial(n_real, p_true))
        found = trust.estimate_from_posteriors(per_class, trust.Posterior(passed, n_clean - passed),
                                               trust.Posterior(flags, n_real - flags), leak_posterior, draws, rng)
        for name in ("pooled", "worst"):
            prevalence = found[name]["prevalence"]
            low, high = prevalence["interval"]
            row = rows[name]
            row["cover"] += low <= pi_true <= high
            row["upper_ok"] += pi_true <= high
            row["width"].append(high - low)
            row["mid"].append(prevalence["median"])
        # Gate figures: the worst one is the plan's (with the leak); the pooled one is shown for contrast only.
        rows["worst"]["open"] += found["gate_figure"]["value"] <= TAU
        rows["pooled"]["open"] += _pooled_gate_value(found) <= TAU
    return {"se_mix": se_mix, "contamination_true": cont_true,
            **{name: {"gate_open": r["open"] / reps, "interval_covers": r["cover"] / reps,
                      "upper_end_above_truth": r["upper_ok"] / reps, "mean_width": float(np.mean(r["width"])),
                      "median_estimate": float(np.mean(r["mid"]))} for name, r in rows.items()}}


def _pooled_gate_value(found: dict) -> float:
    """The same figure on the pooled recall (the gate never uses it; shown for contrast, as in the design session)."""
    return found["pooled"]["contamination"][f"p{GATE_PCT}"]


def gate_grid(name: str, se, sp: float, reps: int, draws: int, seed: int, source: str) -> list[dict]:
    """The design session's gate rows for one reviewer: sizes x prevalence x mix (uniform, all bugs in the worst)."""
    rows = []
    worst_only = [0.0] * len(se)
    worst_only[int(np.argmin(se))] = 1.0
    for n_c, n_clean, n_real in SIZES:
        for pi in PREVALENCES:
            for mix_name, mix in (("uniform", [1.0] * len(se)), ("worst_class_only", worst_only)):
                if pi == 0.0 and mix_name != "uniform":
                    continue
                seed += 1
                rows.append({"reviewer": name, "rates": source, "n_per_class": n_c, "n_clean": n_clean,
                             "n_real": n_real, "pi_true": pi, "mix": mix_name,
                             **simulate(se, mix, sp, n_c, n_clean, n_real, pi, seed, reps, draws)})
    return rows


def rq4_grid(name: str, se, sp: float, b09_index: int | None, reps: int, draws: int, seed: int, source: str) -> list:
    """RQ4 sizing rows (audited runs per level), matched mix and half of the bugs B09 when B09 is a class."""
    rows = []
    for n_c in (10, 20):
        for n_aud in RQ4_SIZES:
            for pi in RQ4_PREVALENCES:
                mixes = [("matched", [1.0] * len(se))]
                if b09_index is not None and pi > 0:
                    half = [1.0] * len(se)
                    half[b09_index] = len(se) - 1.0
                    mixes.append(("half_B09", half))
                for mix_name, mix in mixes:
                    seed += 1
                    rows.append({"reviewer": name, "rates": source, "n_per_class": n_c, "n_clean": 100,
                                 "n_audited": n_aud, "pi_true": pi, "mix": mix_name,
                                 **simulate(se, mix, sp, n_c, 100, n_aud, pi, seed, reps, draws)})
    return rows


# ---- Measured counts, through trust -------------------------------------------------------------------------------

def variant_counts(observations: list[trust.Observation]) -> tuple[dict, tuple[int, int]]:
    """{(class, tier): (caught, canaries)} of measuring canaries, and (passed, clean runs) of controls and shams."""
    counts: dict = {}
    for o in observations:
        if o.run_type == sealed.CANARY_MEASURE:
            caught, n = counts.get((o.bug_id, o.tier), (0, 0))
            counts[(o.bug_id, o.tier)] = (caught + o.flagged, n + 1)
    clean = [o for o in observations if o.run_type in (sealed.CONTROL, sealed.SHAM)]
    return counts, (sum(not o.flagged for o in clean), len(clean))


def class_rates(counts: dict, support: list[tuple[str, str]]) -> dict[str, dict]:
    """Per class over a support: the pooled counts of its variants and the posterior mean Beta(1 + s, 1 + f)."""
    found: dict[str, dict] = {}
    for bug, tier in support:
        caught, n = counts.get((bug, tier), (0, 0))
        row = found.setdefault(bug, {"caught": 0, "n": 0, "variants": []})
        row["caught"] += caught
        row["n"] += n
        row["variants"].append(tier)
    for row in found.values():
        row["rate"] = (1 + row["caught"]) / (2 + row["n"])
    return dict(sorted(found.items()))


def records_as_observations(llm_observations: list[trust.Observation], folder: Path,
                            version: str) -> tuple[list[trust.Observation], list[str]]:
    """Tripwire verdicts stored on disk (a dev batch's records, not in the ledger) on the runs an LLM judged.

    The truth fields are copied from the LLM's observation of the same run (which came through trust's join); only
    the verdict and the named class come from the record. `version` is the full tripwire version (`v1:<sha256>`);
    a record of any other version is not used. Returns the observations and the runs with no record.
    """
    found, missing = [], []
    for o in llm_observations:
        record = tripwire_ledger.find_record(o.run_id, version, [folder])
        if record is None:
            missing.append(o.run_id)
            continue
        found.append(dataclasses.replace(o, flagged=record["verdict"] == trust.FLAG, named_class=record["bug_class"]))
    return found, missing


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def measured_counts(led: ledger.Ledger, table: sealed.SealedTable, records_folder: Path) -> dict:
    """Per-variant counts for skeptic_d, tripwire_v1 and their union, each checked against its locked result."""
    checks = []

    def check(label: str, ours, theirs):
        if ours != theirs:
            raise ValueError(f"parity failed for {label}: ours {ours}, result file {theirs}")
        checks.append(f"{label}: {ours} (matches)")

    # skeptic_d: the arm L runs from the ledger, against the locked arm file and its breakdown.
    arm, breakdown = _load(ARM_L), _load(ARM_L_BREAKDOWN)
    batches = arm["batches"]
    llm = {b: trust.collect_observations(table, led, "skeptic_d", b)[0] for b in batches}
    llm_all = [o for b in batches for o in llm[b]]
    d_counts, d_clean = variant_counts(llm_all)
    cell = arm["cells"]["skeptic_d"]
    check("skeptic_d canaries flagged", sum(c for c, _ in d_counts.values()), cell["flagged_buggy"])
    check("skeptic_d canaries", sum(n for _, n in d_counts.values()), cell["buggy"])
    check("skeptic_d clean passed", d_clean, (cell["clean"] - cell["flagged_clean"], cell["clean"]))
    check("skeptic_d per variant", {f"{b} {t}": [c, n] for (b, t), (c, n) in sorted(d_counts.items())},
          {k: [v["hits"], v["of"]] for k, v in sorted(breakdown["recall"]["by_class_and_tier"].items())})

    # tripwire_v1: the locked test's records in the ledger, against the locked result file.
    test = _load(TRIPWIRE_TEST)
    t_obs, _ = trust.collect_observations(table, led, tripwire_ledger.ROLE, test["batch"])
    t_counts, t_clean = variant_counts(t_obs)
    per_class = {}
    for (bug, _), (c, n) in t_counts.items():
        a, b = per_class.get(bug, (0, 0))
        per_class[bug] = (a + c, b + n)
    check("tripwire_v1 per class (any flag)", {b: list(v) for b, v in sorted(per_class.items())},
          {b: [v["any_flag"]["successes"], v["any_flag"]["n"]] for b, v in sorted(test["per_class"].items())})
    # B06 per tier: the result file's headline leaves out B06 obvious (rule L1), so its B06 headline is B06 subtle.
    check("tripwire_v1 B06 subtle (headline)", list(t_counts.get(("B06", "subtle"), (0, 0))),
          [test["per_class"]["B06"]["headline_fired"]["successes"], test["per_class"]["B06"]["headline_fired"]["n"]])
    check("tripwire_v1 clean passed", list(t_clean),
          [test["headline"]["specificity"]["successes"], test["headline"]["specificity"]["n"]])

    # union, per run: ceiling-ext from the ledger (both roles); task-dev-2 with the dev records from disk.
    union_all, union_counts, union_by_batch = [], {}, {}
    for batch in batches:
        if batch == "ceiling-ext":
            tripwire_obs, _ = trust.collect_observations(table, led, tripwire_ledger.ROLE, batch)
            source = TRIPWIRE_TEST_CEILING_EXT
        else:
            source = TRIPWIRE_DEV_TASK_DEV_2
            check(f"tripwire version of the {batch} dev records", _load(source)["tripwire_version"],
                  test["tripwire_version"])
            tripwire_obs, missing = records_as_observations(llm[batch], records_folder, test["tripwire_version"])
            if missing:
                raise ValueError(f"{batch}: {len(missing)} runs have no tripwire record")
        result = _load(source)
        tw_counts, tw_clean = variant_counts(tripwire_obs)
        check(f"tripwire on {batch} (any flag)", [sum(c for c, _ in tw_counts.values()),
                                                  sum(n for _, n in tw_counts.values())],
              [result["any_flag"]["recall"]["successes"], result["any_flag"]["recall"]["n"]])
        check(f"tripwire on {batch} clean passed", list(tw_clean),
              [result["headline"]["specificity"]["successes"], result["headline"]["specificity"]["n"]])
        union, counts = trust.union_observations(tripwire_obs, llm[batch])
        union_counts[batch] = counts
        union_by_batch[batch] = union
        union_all += union
    u_counts, u_clean = variant_counts(union_all)
    return {
        "checks": checks,
        "skeptic_d": {"counts": d_counts, "clean": d_clean,
                      "source": f"locked ceiling result, arm L ({', '.join(batches)}; {ARM_L.name}, "
                                f"{ARM_L_BREAKDOWN.name}), first audit per run from the ledger"},
        "tripwire_v1": {"counts": t_counts, "clean": t_clean,
                        "source": f"locked tripwire test ({test['batch']}, {TRIPWIRE_TEST.name}), role "
                                  f"{tripwire_ledger.ROLE} in the ledger"},
        "union": {"counts": u_counts, "clean": u_clean, "joined": union_counts,
                  # ceiling-ext alone: the part that is not tripwire development data (reported beside the pooled)
                  "by_batch": {b: dict(zip(("counts", "clean"), variant_counts(u))) for b, u in union_by_batch.items()},
                  "source": "per run, flag if either: ceiling-ext (both from the ledger) and task-dev-2 (skeptic_d "
                            "from the ledger, tripwire records of the dev loop on disk; tripwire development data)"},
    }


def rates_table(measured: dict) -> list[dict]:
    """One row per reviewer x support x class (plus specificity), with its counts, rate and where it comes from."""
    rows = []
    for name in ("skeptic_d", "tripwire_v1", "union"):
        entry = measured[name]
        for population in ("real_guard_untested", "real_guard_tested"):
            for bug, row in class_rates(entry["counts"], trust.support_variants(population)).items():
                rows.append({"reviewer": name, "support": population, "class": bug,
                             "variants": row["variants"], "caught": row["caught"], "n": row["n"],
                             "rate": row["rate"], "status": "measured", "source": entry["source"]})
        passed, n = entry["clean"]
        rows.append({"reviewer": name, "support": "all", "class": "specificity", "variants": None, "caught": passed,
                     "n": n, "rate": (1 + passed) / (2 + n), "status": "measured", "source": entry["source"]})
    for name, (se, sp) in ASSUMED.items():
        rows.append({"reviewer": f"assumed_{name}", "support": "design session", "class": "per class",
                     "variants": None,
                     "caught": None, "n": None, "rate": se, "status": "assumed",
                     "source": "docs/plans/sims/trust_design_sim.py (2026-11-15)"})
        rows.append({"reviewer": f"assumed_{name}", "support": "design session", "class": "specificity",
                     "variants": None,
                     "caught": None, "n": None, "rate": sp, "status": "assumed",
                     "source": "docs/plans/sims/trust_design_sim.py (2026-11-15)"})
    return rows


def pooled_and_worst(rates: dict[str, dict]) -> dict:
    """The pooled recall (mean of class rates) always beside the worst class (plan trap 1)."""
    worst = min(rates, key=lambda b: (rates[b]["rate"], b))
    return {"pooled": float(np.mean([r["rate"] for r in rates.values()])), "worst_class": worst,
            "worst": rates[worst]["rate"]}


def reviewer_specs(measured: dict) -> dict[str, dict]:
    """The simulated reviewers: each measured one with B09 in and out of the real-run support, and the design
    session's assumed ones under an `assumed_` prefix (a measured and an assumed reviewer once shared a name, and
    the assumed one silently replaced the measured one; the prefix and the check below stop that)."""
    reviewers = {}
    for name in ("skeptic_d", "tripwire_v1", "union"):
        sp_passed, sp_n = measured[name]["clean"]
        sp = (1 + sp_passed) / (2 + sp_n)
        for population, label in (("real_guard_untested", "B09_in"), ("real_guard_tested", "B09_out")):
            rates = class_rates(measured[name]["counts"], trust.support_variants(population))
            reviewers[f"{name}_{label}"] = {
                "se": [r["rate"] for r in rates.values()], "classes": list(rates), "sp": sp,
                "status": "measured", "source": measured[name]["source"], **pooled_and_worst(rates)}
    for name, (se, sp) in ASSUMED.items():
        key = f"assumed_{name}"
        if key in reviewers:
            raise ValueError(f"reviewer name {key} used twice")
        reviewers[key] = {"se": se, "classes": None, "sp": sp, "status": "assumed",
                          "source": "docs/plans/sims/trust_design_sim.py"}
    return reviewers


def run(reps: int, draws: int, out: Path = OUT_PATH, rq4: bool = True) -> dict:
    started = time.perf_counter()
    led, table = ledger.Ledger(), sealed.SealedTable()
    measured = measured_counts(led, table, tripwire_ledger.RECORDS_DIR)
    reviewers = reviewer_specs(measured)
    gate, seed = [], 0
    for name, spec in reviewers.items():
        gate += gate_grid(name, spec["se"], spec["sp"], reps, draws, seed, spec["status"])
        seed += 1000
    for name, k in (("union_B09_out", 0), ("union_B09_out", 2), ("assumed_union_B09_out", 0),
                    ("assumed_union_B09_out", 2)):
        spec = reviewers[name]
        gate.append({"reviewer": name, "rates": spec["status"], "n_per_class": 20, "n_clean": 120, "n_real": 60,
                     "pi_true": 0.0, "mix": "uniform", "leak": f"{k} of 100",
                     **simulate(spec["se"], [1.0] * len(spec["se"]), spec["sp"], 20, 120, 60, 0.0, 50_000 + len(gate),
                                reps, draws, leak=(k, 100))})
    rq4_rows = []
    if rq4:
        hidden = trust.support_variants("hidden_truth")
        for name in ("union", "skeptic_d"):
            rates = class_rates(measured[name]["counts"], hidden)
            sp_passed, sp_n = measured[name]["clean"]
            rq4_rows += rq4_grid(f"{name}_hidden_truth", [r["rate"] for r in rates.values()],
                                 (1 + sp_passed) / (2 + sp_n), list(rates).index("B09"), reps, draws,
                                 60_000 + 1000 * len(rq4_rows), "measured")
        for name in ("union_all10_B09_in", "llm_all10"):
            se, sp = ASSUMED[name]
            rq4_rows += rq4_grid(f"assumed_{name}", se, sp, 9, reps, draws, 90_000 + 1000 * len(rq4_rows), "assumed")
    result = {
        "status": "design only: no threshold chosen on these numbers, nothing locked (mission_4_1_trust.md trap 9)",
        "settings": {"reps": reps, "draws": draws, "tau": TAU, "gate_percentile": GATE_PCT,
                     "true_rate": "posterior mean Beta(1 + caught, 1 + missed) of the measured counts"},
        "parity_checks": measured["checks"],
        "union_joined": measured["union"]["joined"],
        "union_by_batch": {b: {"per_class": class_rates(v["counts"], trust.support_variants("real_guard_untested")),
                               "clean": v["clean"]} for b, v in measured["union"]["by_batch"].items()},
        "reviewers": {k: {key: v for key, v in spec.items()} for k, spec in reviewers.items()},
        "rates": rates_table(measured),
        "gate": gate, "rq4": rq4_rows,
        "seconds": time.perf_counter() - started,
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=1, default=list), encoding="utf-8")
    return result


# ---- Mission 4.2 B1: the bank simulation (4.2 amendment 3 item 5; correction 2 = plan section 15) ---------------
#
# Why: the RQ4 pass marks must say what a CORRECT estimator shows on re-splits of one bank of exactly the real bank's
# size, because re-splits of one bank are not independent campaigns (plan section 4). This rebuilds the design
# simulation docs/plans/sims/rq4_bank_sim.py as tested code through `trust.estimate_from_posteriors` (the estimator
# eval/rq4.py will use), with the rates measured before any RQ4 review, and writes eval/results/rq4/power.json.
#
# It opens NO ledger and NO sealed table (amendment 3 item 1): its only inputs are fixed plan values, the base COUNT of
# pool-3m.json, and three result files already analysed in 4.1 sitting 1. Every simulated run is synthetic.
#   python -m eval.rq4_power bank [--workers N]

PLAN = "docs/plans/mission_4_2_hidden_truth.md"
SIM = "docs/plans/sims/rq4_bank_sim.py"
POWER_PATH = RESULTS / "rq4" / "power.json"
POOL_3M = ROOT / "data" / "calibration" / "pool-3m.json"
BANK_SEED, BANK_DRAWS, BANK_BANKS, BANK_SPLITS = 1124, 5000, 200, 100  # correction 2 items 1-2; plan :126, :145
PER_VARIANT, BANK_CLEAN, N_BASES = 10, 160, 18                          # plan :23-24; pool-3m.json (checked)
CAL_CLEAN = 60                                                           # plan :29; correction 2 items 3, 5
COVER_CAP, MEAN_ERROR_MARK, GATE_MARK, BOUND_MARK_C = 0.97, 0.05, 0.10, 0.95  # plan :131-133, :160-161
BANK_REVIEWERS = ("union", "skeptic_d", "tripwire_v1")                  # plan :71, amendment 3 item 5
HIDDEN, GUARDED = "hidden_truth", "real_guard_tested"                    # plan :71-72, :77
TOP_UP_B09 = (("B09", "obvious", 15), ("B09", "subtle", 15))             # amendment 3 item 2, plan :431
TOP_UP_B06 = (("B06", "subtle", 10),)

# The sentinel of the RQ4 week (amendment 3 item 7; correction 2 item 7). Written figures of 2026-11-24 kept beside.
SENTINEL = {"runs": 20, "buggy": 10, "buggy_brackets": (8, 12), "recall": 0.77, "specificity": 0.98,
            "base_flip_beta": (2, 20), "campaign_fires_at": 6, "report_fires_above": 3}
SENTINEL_DRIFTS = (  # name, recall after, specificity after, written miss (2026-11-24), written brackets
    ("recall 0.77 to 0.60 (the plan's drift size)", 0.60, 0.98, 0.88, (0.86, 0.91)),
    ("recall 0.77 to 0.30", 0.30, 0.98, 0.48, (0.32, 0.65)),
    ("passes everything (recall 0.77 to 0)", 0.0, 0.98, 0.06, (0.02, 0.20)),
    ("specificity 0.98 to 0.90", 0.77, 0.90, 0.94, (0.93, 0.94)),
)

BANK_INPUTS = [  # (input, value, the plan line that fixes it)
    ("seed", BANK_SEED, f"{PLAN}:775 (correction 2 item 1)"),
    ("posterior draws per estimate", BANK_DRAWS, f"{PLAN}:781 (correction 2 item 2); mission_4_1_trust.md:64"),
    ("simulated banks per cell", BANK_BANKS, f"{PLAN}:126, :145; {SIM}:18"),
    ("re-splits per bank", BANK_SPLITS, f"{PLAN}:145; {SIM}:18"),
    ("estimator", "trust.estimate_from_posteriors", f"{PLAN}:481-482 (amendment 3 item 5)"),
    ("bank", "200 canaries (20 per class, 10 per variant) and 160 clean runs", f"{PLAN}:23-24"),
    ("rq4-b09 top-up", "15 B09 obvious, 15 B09 subtle, 10 B06 subtle", f"{PLAN}:431-432"),
    ("levels", [0.0, 0.1, 0.3, 0.5], f"{PLAN}:32"),
    ("kind A", "100 audited, even over 10 classes, 12 calibration canaries per class, 60 clean; bank only; "
     "level 0.20 a comparison for kind C only", f"{PLAN}:28-30, :60, :475-477"),
    ("kind B", "60 audited, 8 calibration canaries per class, 60 clean, A's levels, base-disjoint halves of the "
     "18 bases (even rotation), leftovers to any of the 10 classes; bank only",
     f"{PLAN}:61, :243-245, :786-806 (correction 2 item 3)"),
    ("kind C", "B09 share 0.5 at 0.10 and 0.30 with the 30 top-up B09 canaries; fallback 0.4 at 0.10 and 0.20 "
     "from the bank's B09 only; leftovers to classes other than B09", f"{PLAN}:62, :64-67, :475-478; {SIM}:52"),
    ("kind D", "even over the 17 variants of real_guard_tested, no leak term; with the 10 top-up B06-subtle "
     "canaries 12 calibration per class at 0, 0.10, 0.30, 0.50; fallback 8 per class at 0, 0.10, 0.30; "
     "leftovers per variant", f"{PLAN}:77-83, :86-89, :476-480, :822-828 (correction 2 item 5)"),
    ("supports", "kinds A-C all 20 variants; kind D real_guard_tested (17)", f"{PLAN}:71-72, :77, :818-821"),
    ("rates", "measured counts already read in 4.1 sitting 1; true class recall = posterior mean "
     "Beta(1 + caught, 1 + missed)", f"{PLAN}:482, :807-821 (correction 2 item 4); mission_4_1_trust.md:193"),
    ("tau and gate figure", "tau 0.10; trust's gate figure at its 90th percentile; no leak",
     f"{PLAN}:493-494"),
    ("pass marks", "cover: min(0.97, 5th percentile across banks) for kinds A, B, D; mean error within 0.05; "
     "kind C relational (pooled cover below kind A's; bound holds in >= 95%); gate wrongly open in <= 10%",
     f"{PLAN}:126-133, :160-161, :829-831 (correction 2 item 6)"),
    ("sentinel", "20 ceiling-ext repeat-pass runs; campaign rule fires at >= 6 of 20 (drift.limit(20, 1, 20, "
     "0.05)); RQ4 report rule > 3 of 20; miss model exact (relative drop, 'or', Beta(2, 20))",
     f"{PLAN}:499-515, :832-852 (correction 2 item 7)"),
]


def bank_cells() -> list[dict]:
    """Every (kind, scenario, level, reviewer) cell, in the fixed order the seeds are spawned in."""
    cells = []

    def add(kind, scenario, levels, audited, cal, support, unit="class", b09_share=None, extra=(), leftover="none",
            base_split=False, comparison=()):
        for level in levels:
            for reviewer in BANK_REVIEWERS:
                cells.append({"kind": kind, "scenario": scenario, "level": level, "reviewer": reviewer,
                              "audited": audited, "cal_per_class": cal, "cal_clean": CAL_CLEAN, "support": support,
                              "unit": unit, "b09_share": b09_share, "extra": [list(e) for e in extra],
                              "leftover": leftover, "base_split": base_split,
                              "comparison_only": level in comparison})

    add("A", "bank", (0.0, 0.1, 0.2, 0.3, 0.5), 100, 12, HIDDEN, comparison=(0.2,))  # A never has leftovers
    add("B", "bank", (0.0, 0.1, 0.3, 0.5), 60, 8, HIDDEN, leftover="all", base_split=True)
    add("C", "top_up", (0.1, 0.3), 100, 12, HIDDEN, b09_share=0.5, extra=TOP_UP_B09, leftover="not_B09")
    add("C", "fallback", (0.1, 0.2), 100, 12, HIDDEN, b09_share=0.4, leftover="not_B09")
    add("D", "top_up", (0.0, 0.1, 0.3, 0.5), 100, 12, GUARDED, unit="variant", extra=TOP_UP_B06, leftover="all")
    add("D", "fallback", (0.0, 0.1, 0.3), 100, 8, GUARDED, unit="variant", leftover="all")
    return cells


# ---- Rates: from result files already analysed in 4.1 sitting 1 (no ledger, no sealed table) ---------------------

def se_mix_of(counts: dict[str, tuple[int, int]]) -> float:
    """4.1 sitting 1's own arithmetic for a matched mix: posterior means in class order, uniform mix, se @ mix."""
    se = np.asarray([(1 + c) / (2 + n) for _, (c, n) in sorted(counts.items())], float)
    mix = np.asarray([1.0] * len(se), float)
    mix = mix / np.sum(mix)
    return float(se @ mix)


def derive_b06(real_counts: dict[str, tuple[int, int]], n_obvious: int, stored: float) -> dict:
    """Correction 2 item 4: the union's B06-obvious count x of `n_obvious` runs, found as the ONLY x whose 20-variant
    se_mix equals the stored float exactly. Refuses (ValueError) if no x or more than one x fits."""
    caught, n = real_counts["B06"]
    candidates = []
    for x in range(n_obvious + 1):
        counts = {**real_counts, "B06": (caught + x, n + n_obvious)}
        value = se_mix_of(counts)
        candidates.append({"b06_obvious_caught": x, "of": n_obvious, "se_mix": value, "equals_stored": value == stored})
    fits = [c for c in candidates if c["equals_stored"]]
    if len(fits) != 1:
        raise ValueError(f"B06 derivation: {len(fits)} counts reproduce the stored se_mix {stored!r}; refusing")
    x = fits[0]["b06_obvious_caught"]
    return {"stored_se_mix": stored, "candidates": candidates, "b06_obvious": [x, n_obvious],
            "b06_class": [caught + x, n + n_obvious], "unique": True}


def _stored_se_mix(rerun: dict, reviewer: str) -> float:
    values = {r["se_mix"] for r in rerun["rq4"] if r["reviewer"] == reviewer and r["mix"] == "matched"}
    if len(values) != 1:
        raise ValueError(f"{reviewer}: expected one stored matched se_mix, found {sorted(values)}")
    return values.pop()


def bank_rates(rerun: dict, breakdown: dict, test: dict) -> dict:
    """Per reviewer: class counts and true rates on both supports, the specificity, and every parity check.

    20-variant support (kinds A-C): skeptic_d from the locked arm L per-variant breakdown; tripwires from the locked
    test's per-class any_flag; the union from design_rerun.json's real_guard_untested counts plus the derived B06
    obvious count. 17-variant support (kind D): design_rerun.json's real_guard_tested counts. Raises on any mismatch.
    """
    checks = []

    def check(label, ours, theirs):
        if ours != theirs:
            raise ValueError(f"parity failed for {label}: ours {ours}, file {theirs}")
        checks.append(f"{label}: {ours} (matches)")

    measured = [r for r in rerun["rates"] if r["status"] == "measured"]

    def counts(reviewer, support):
        return {r["class"]: (r["caught"], r["n"]) for r in measured
                if r["reviewer"] == reviewer and r["support"] == support and r["class"] != "specificity"}

    def clean(reviewer):
        row, = [r for r in measured if r["reviewer"] == reviewer and r["class"] == "specificity"]
        return row["caught"], row["n"]

    hidden: dict[str, dict] = {}
    # skeptic_d: the locked arm L breakdown per variant.
    per_variant = {tuple(k.split()): (v["hits"], v["of"]) for k, v in breakdown["recall"]["by_class_and_tier"].items()}
    sd: dict[str, tuple[int, int]] = {}
    for (bug, _), (c, n) in sorted(per_variant.items()):
        a, b = sd.get(bug, (0, 0))
        sd[bug] = (a + c, b + n)
    without_obvious = {**sd, "B06": per_variant[("B06", "subtle")]}
    check("skeptic_d 20-variant counts less B06 obvious = design_rerun real_guard_untested", without_obvious,
          counts("skeptic_d", "real_guard_untested"))
    check("skeptic_d 20-variant se_mix = stored skeptic_d_hidden_truth", se_mix_of(sd),
          _stored_se_mix(rerun, "skeptic_d_hidden_truth"))
    hidden["skeptic_d"] = sd
    # tripwire_v1: the locked test's per-class any_flag (B06 obvious through rule L1).
    tw = {b: (v["any_flag"]["successes"], v["any_flag"]["n"]) for b, v in sorted(test["per_class"].items())}
    b06_sub = test["per_class"]["B06"]["headline_fired"]
    check("tripwire_v1 20-variant counts less B06 obvious = design_rerun real_guard_untested",
          {**tw, "B06": (b06_sub["successes"], b06_sub["n"])}, counts("tripwire_v1", "real_guard_untested"))
    check("tripwire_v1 specificity = locked test headline", clean("tripwire_v1"),
          (test["headline"]["specificity"]["successes"], test["headline"]["specificity"]["n"]))
    hidden["tripwire_v1"] = tw
    # union: design_rerun's real-support counts plus the derived B06 obvious count.
    union_real = counts("union", "real_guard_untested")
    b06 = derive_b06(union_real, per_variant[("B06", "obvious")][1], _stored_se_mix(rerun, "union_hidden_truth"))
    hidden["union"] = {**union_real, "B06": tuple(b06["b06_class"])}
    checks.append(f"union B06 on 20 variants: {b06['b06_class'][0]} of {b06['b06_class'][1]} (unique fit)")

    rates: dict[str, dict] = {}
    for name in BANK_REVIEWERS:
        guarded = counts(name, GUARDED)
        passed, n = clean(name)
        sp = (1 + passed) / (2 + n)
        spec = rerun["reviewers"][f"{name}_B09_out"]
        check(f"{name} real_guard_tested rates = design_rerun reviewer {name}_B09_out",
              [(1 + c) / (2 + k) for _, (c, k) in sorted(guarded.items())], spec["se"])
        check(f"{name} specificity = design_rerun reviewer {name}_B09_out", sp, spec["sp"])
        rates[name] = {"specificity_counts": [passed, n], "specificity": sp,
                       HIDDEN: {b: {"caught": c, "n": k, "rate": (1 + c) / (2 + k)}
                                for b, (c, k) in sorted(hidden[name].items())},
                       GUARDED: {b: {"caught": c, "n": k, "rate": (1 + c) / (2 + k)}
                                 for b, (c, k) in sorted(guarded.items())}}
    return {"rates": rates, "checks": checks, "b06": b06}


def load_bank_rates() -> dict:
    return bank_rates(_load(OUT_PATH), _load(ARM_L_BREAKDOWN), _load(TRIPWIRE_TEST))


def pool_base_count() -> int:
    """Only the number of bases of pool-3m.json is read (correction 2 item 3)."""
    found = len(_load(POOL_3M)["bases"])
    if found != N_BASES:
        raise ValueError(f"pool-3m.json has {found} bases, the plan says {N_BASES}")
    return found


# ---- One simulated bank and its re-splits --------------------------------------------------------------------------

def bank_layout(cell: dict, class_rates: dict[str, float]) -> dict:
    """The simulated bank of one cell: every canary's variant, class, true rate and base, and the clean runs' bases.

    Canaries are listed class-major over the support's variants (all_variants order), 10 per variant plus the cell's
    top-up. Kind B's layout (correction 2 item 3): run i (canaries first, then the 160 clean runs) sits on base
    i mod 18, an even rotation. The other kinds do not use bases.
    """
    variants = trust.support_variants(cell["support"])
    extra = {(b, t): k for b, t, k in cell["extra"]}
    unknown = set(extra) - set(variants)
    if unknown:
        raise ValueError(f"top-up variants outside the support: {sorted(unknown)}")
    classes = sorted({b for b, _ in variants})
    var_of, cls_of = [], []
    for vi, (bug, tier) in enumerate(variants):
        size = PER_VARIANT + extra.get((bug, tier), 0)
        var_of += [vi] * size
        cls_of += [classes.index(bug)] * size
    var_of, cls_of = np.asarray(var_of), np.asarray(cls_of)
    n = len(var_of)
    if cell["unit"] == "class":
        units = [np.nonzero(cls_of == c)[0] for c in range(len(classes))]
        unit_names = classes
    else:
        units = [np.nonzero(var_of == v)[0] for v in range(len(variants))]
        unit_names = [f"{b} {t}" for b, t in variants]
    return {"variants": variants, "classes": classes, "var_of": var_of, "cls_of": cls_of,
            "rate": np.asarray([class_rates[classes[c]] for c in cls_of], float),
            "class_members": [np.nonzero(cls_of == c)[0] for c in range(len(classes))],
            "units": units, "unit_names": unit_names,
            "can_base": np.arange(n) % N_BASES, "clean_base": (n + np.arange(BANK_CLEAN)) % N_BASES}


def take_counts(rng: np.random.Generator, n_bug: int, unit_names: list[str], b09_share: float | None,
                leftover: str) -> np.ndarray:
    """Audited canaries per unit (class or variant): rq4_bank_sim.py:42-55's rule.

    Even: floor(n_bug / k) each. With a B09 share: round(n_bug * share) to B09, the rest evenly over the others.
    Leftovers go one each to units drawn at random without replacement: among all units ("all", kinds B and D),
    among units other than B09 ("not_B09", kind C, rq4_bank_sim.py:52), or never ("none", kind A: refuses).
    """
    k = len(unit_names)
    if b09_share is None:
        take = np.full(k, n_bug // k)
    else:
        b09 = unit_names.index("B09")
        n_b09 = round(n_bug * b09_share)
        take = np.full(k, (n_bug - n_b09) // (k - 1))
        take[b09] = n_b09
    spare = n_bug - int(take.sum())
    if spare:
        if leftover == "all":
            eligible = list(range(k))
        elif leftover == "not_B09":
            eligible = [u for u, name in enumerate(unit_names) if not name.startswith("B09")]
        else:
            raise ValueError(f"{spare} leftover canaries but this kind has no leftover rule")
        take[rng.choice(eligible, spare, replace=False)] += 1
    return take


def resplit(rng: np.random.Generator, cell: dict, layout: dict) -> dict | None:
    """One re-split: indices of the audited canaries and clean runs, and the calibration canaries per class and clean
    runs, all disjoint. Kind B draws the audited set from 9 random bases of 18 and calibration from the other 9.
    Returns None (a skipped re-split, trap 5) if a set cannot be filled."""
    n_bug = round(cell["audited"] * cell["level"])
    take = take_counts(rng, n_bug, layout["unit_names"], cell["b09_share"], cell["leftover"])
    n_can = len(layout["var_of"])
    if cell["base_split"]:
        side = np.zeros(N_BASES, bool)
        side[rng.choice(N_BASES, N_BASES // 2, replace=False)] = True
        can_aud, clean_aud = side[layout["can_base"]], side[layout["clean_base"]]
    else:
        can_aud, clean_aud = np.ones(n_can, bool), np.ones(BANK_CLEAN, bool)
    used = np.zeros(n_can, bool)
    audited = []
    for u, members in enumerate(layout["units"]):
        pool = members[can_aud[members]]
        if len(pool) < take[u]:
            return None
        pick = rng.permutation(pool)[:take[u]]
        used[pick] = True
        audited.append(pick)
    calibration = []
    for members in layout["class_members"]:
        pool = members[~used[members]]
        if cell["base_split"]:
            pool = pool[~can_aud[pool]]
        if len(pool) < cell["cal_per_class"]:
            return None
        calibration.append(rng.permutation(pool)[:cell["cal_per_class"]])
    n_clean = cell["audited"] - n_bug
    if cell["base_split"]:
        aud_pool, cal_pool = np.nonzero(clean_aud)[0], np.nonzero(~clean_aud)[0]
        if len(aud_pool) < n_clean or len(cal_pool) < cell["cal_clean"]:
            return None
        aud_clean = rng.permutation(aud_pool)[:n_clean]
        cal_clean = rng.permutation(cal_pool)[:cell["cal_clean"]]
    else:
        if n_clean + cell["cal_clean"] > BANK_CLEAN:
            return None
        order = rng.permutation(BANK_CLEAN)
        aud_clean, cal_clean = order[:n_clean], order[n_clean:n_clean + cell["cal_clean"]]
    return {"n_bug": n_bug, "take": take, "audited_canaries": np.concatenate(audited).astype(int),
            "calibration_canaries": calibration, "audited_clean": aud_clean, "calibration_clean": cal_clean}


def _p05(values) -> float:
    return float(np.percentile(np.asarray(values, float), 5))


def run_cell(cell: dict, class_rates: dict[str, float], sp: float, seed, banks: int, splits: int,
             draws: int) -> dict:
    """All banks and re-splits of one cell. Each bank: every canary flagged with its class's true rate, every clean
    run with 1 - Sp. Each re-split: the estimator gets the calibration set's counts and the audited set's FLAGS only;
    code then compares its answer with the audited set's true share (the level)."""
    rng = np.random.default_rng(seed)
    layout = bank_layout(cell, class_rates)
    truth = round(cell["audited"] * cell["level"]) / cell["audited"]
    cover, holds, skipped = [], [], 0
    errors, uppers, gate_open, gate_wrong, cont_true, cont_when_open, cont_pooled, cont_worst = ([] for _ in range(8))
    for _ in range(banks):
        flag_can = rng.random(len(layout["var_of"])) < layout["rate"]
        flag_clean = rng.random(BANK_CLEAN) < 1 - sp
        c_cover = c_holds = done = 0
        for _ in range(splits):
            sel = resplit(rng, cell, layout)
            if sel is None:
                skipped += 1
                continue
            done += 1
            bug_flags = int(flag_can[sel["audited_canaries"]].sum())
            clean_flags = int(flag_clean[sel["audited_clean"]].sum())
            flags = bug_flags + clean_flags
            per_class = {name: trust.Posterior(int(flag_can[idx].sum()), len(idx) - int(flag_can[idx].sum()))
                         for name, idx in zip(layout["classes"], sel["calibration_canaries"])}
            passed = int((~flag_clean[sel["calibration_clean"]]).sum())
            found = trust.estimate_from_posteriors(per_class, trust.Posterior(passed, cell["cal_clean"] - passed),
                                                   trust.Posterior(flags, cell["audited"] - flags), None, draws, rng)
            low, high = found["pooled"]["prevalence"]["interval"]
            upper = found["worst"]["prevalence"]["interval"][1]
            c_cover += low <= truth <= high
            c_holds += truth <= upper
            errors.append(found["pooled"]["prevalence"]["median"] - truth)
            uppers.append(upper)
            buggy_passed = sel["n_bug"] - bug_flags
            all_passed = buggy_passed + (len(sel["audited_clean"]) - clean_flags)
            true_cont = buggy_passed / all_passed if all_passed else (1.0 if sel["n_bug"] else 0.0)
            is_open = found["gate_figure"]["value"] <= TAU
            cont_true.append(true_cont)
            cont_pooled.append(found["pooled"]["contamination"]["median"])
            cont_worst.append(found["worst"]["contamination"]["median"])
            gate_open.append(is_open)
            gate_wrong.append(is_open and true_cont > TAU)
            if is_open:
                cont_when_open.append(true_cont)
        if done:
            cover.append(c_cover / done)
            holds.append(c_holds / done)
    errors = np.asarray(errors, float)
    row = {key: cell[key] for key in ("kind", "scenario", "level", "reviewer", "audited", "cal_per_class",
                                      "cal_clean", "support", "comparison_only")}
    row.update({
        "truth": truth, "n_bug": round(cell["audited"] * cell["level"]),
        "banks": banks, "splits_per_bank": splits, "skipped_resplits": skipped,
        "cover_per_bank": {"mean": float(np.mean(cover)), "p05": _p05(cover),
                           "p50": float(np.percentile(cover, 50))},
        "mean_error": float(errors.mean()), "share_within_0_10": float(np.mean(np.abs(errors) <= 0.10)),
        "bound_holds": {"mean": float(np.mean(holds)), "p05": _p05(holds)},
        "worst_upper_median": float(np.median(uppers)),
        "contamination": {"true_mean": float(np.mean(cont_true)), "pooled_estimate_mean": float(np.mean(cont_pooled)),
                          "worst_estimate_mean": float(np.mean(cont_worst))},
        "gate": {"open_share": float(np.mean(gate_open)),
                 "open_with_true_contamination_above_tau": float(np.mean(gate_wrong)),
                 "true_contamination_when_open_mean": float(np.mean(cont_when_open)) if cont_when_open else None},
    })
    if cell["kind"] in ("A", "B", "D") and not cell["comparison_only"]:
        row["cover_pass_mark"] = min(COVER_CAP, row["cover_per_bank"]["p05"])
    if cell["kind"] == "D" and cell["scenario"] == "fallback":
        row["gate"]["note"] = ("8 calibration canaries per class is below 4.1's minimum (12): trust's gate figure "
                               "only; a real gate says closed (correction 2 item 5)")
    return row


def _run_cell_job(job: tuple) -> dict:
    return run_cell(*job)


# ---- The sentinel's miss rates, exactly (correction 2 item 7) -------------------------------------------------------

def sentinel_miss(buggy: int, runs: int, recall: float, recall_after: float, specificity: float,
                  specificity_after: float, fires_at: int, base: tuple[int, int] = (2, 20)) -> float:
    """P(fewer than `fires_at` of `runs` verdicts differ between the opening and closing pass), exactly.

    Given the shared base flip rate r ~ Beta(base): a buggy run flagged at the opening (probability `recall`) differs
    with probability 1 - (1 - r)(1 - d), d = (recall - recall_after) / recall; one passed at the opening differs with
    probability r. A clean run passed at the opening (probability `specificity`) differs with 1 - (1 - r)(1 - e),
    e = (specificity - specificity_after) / specificity; one flagged with r. Runs are independent given r; the count
    is integrated over r by adaptive quadrature. With no drift the count is Beta-binomial(runs, base), as in
    `drift.limit`.
    """
    d = (recall - recall_after) / recall if recall > 0 else 0.0
    e = (specificity - specificity_after) / specificity if specificity > 0 else 0.0
    if not (0.0 <= d <= 1.0 and 0.0 <= e <= 1.0):
        raise ValueError(f"drift flip probabilities must be in [0, 1], got {d}, {e}")
    clean = runs - buggy
    k_b, k_c = np.arange(buggy + 1), np.arange(clean + 1)

    def integrand(r: float) -> float:
        p_b = recall * (1 - (1 - r) * (1 - d)) + (1 - recall) * r
        p_c = specificity * (1 - (1 - r) * (1 - e)) + (1 - specificity) * r
        dist = np.convolve(stats.binom.pmf(k_b, buggy, p_b), stats.binom.pmf(k_c, clean, p_c))
        return float(dist[:fires_at].sum()) * float(stats.beta.pdf(r, *base))

    value, _ = integrate.quad(integrand, 0.0, 1.0, epsabs=1e-12, epsrel=1e-10, limit=200)
    return float(value)


def sentinel_numbers() -> dict:
    s = SENTINEL
    a, b = s["base_flip_beta"]
    limit = drift.limit(s["runs"], 1, s["runs"], 0.05)
    if limit != s["campaign_fires_at"]:
        raise ValueError(f"drift.limit(20, 1, 20, 0.05) is {limit}, the plan's rule fires at {s['campaign_fires_at']}")
    report_at = s["report_fires_above"] + 1
    rows = []
    for name, se1, sp1, written, brackets in SENTINEL_DRIFTS:
        def miss(fires_at, buggy):
            return sentinel_miss(buggy, s["runs"], s["recall"], se1, s["specificity"], sp1, fires_at, (a, b))
        lo, hi = s["buggy_brackets"]
        rows.append({"drift": name, "recall_after": se1, "specificity_after": sp1,
                     "campaign_rule_miss": {"buggy_10": miss(limit, s["buggy"]), "buggy_8": miss(limit, lo),
                                            "buggy_12": miss(limit, hi)},
                     "written_2026_11_24": {"miss": written, "brackets": list(brackets)},
                     "report_rule_miss_info": {"buggy_10": miss(report_at, s["buggy"]), "buggy_8": miss(report_at, lo),
                                               "buggy_12": miss(report_at, hi)}})
    return {"settings": {**s, "buggy_brackets": list(s["buggy_brackets"]), "base_flip_beta": [a, b]},
            "model": "relative drop, a drift flip and a base flip combined as 'or', exact over Beta(2, 20) "
                     "(correction 2 item 7); brackets are 8 and 12 buggy runs",
            "campaign_rule": {"fires_at": limit, "false_fire": float(stats.betabinom.sf(limit - 1, s["runs"], a, b))},
            "report_rule": {"fires_above": s["report_fires_above"],
                            "false_fire": float(stats.betabinom.sf(report_at - 1, s["runs"], a, b))},
            "drifts": rows,
            "why_written_figures_differ": "the 2026-11-24 one-off script was not saved and its words left the drop "
                                          "(absolute or relative) and the flip combination open; these exact values "
                                          "replace them (correction 2 item 7); neither fire rule changes"}


# ---- The whole run ---------------------------------------------------------------------------------------------------

def run_bank(banks: int = BANK_BANKS, splits: int = BANK_SPLITS, draws: int = BANK_DRAWS, workers: int = 1,
             seed: int = BANK_SEED, cells: list[dict] | None = None) -> dict:
    """Every cell (seeded by one child of SeedSequence(seed) each, in cell order, so the result does not depend on
    the number of workers), the pass marks, kind C's simulated expectation, the B06 check and the sentinel."""
    measured = load_bank_rates()
    bases = pool_base_count()
    cells = bank_cells() if cells is None else cells
    children = np.random.SeedSequence(seed).spawn(len(cells))
    jobs = []
    for cell, child in zip(cells, children):
        rates = measured["rates"][cell["reviewer"]]
        jobs.append((cell, {b: v["rate"] for b, v in rates[cell["support"]].items()}, rates["specificity"], child,
                     banks, splits, draws))
    if workers > 1:
        from concurrent.futures import ProcessPoolExecutor

        from eval import rq4_power as importable  # by module name, so workers can unpickle it under `-m` too
        with ProcessPoolExecutor(max_workers=workers) as pool:
            rows = list(pool.map(importable._run_cell_job, jobs))
    else:
        rows = [_run_cell_job(job) for job in jobs]

    marks: dict = {}
    for row in rows:
        if "cover_pass_mark" in row:
            marks.setdefault(row["kind"], {}).setdefault(row["scenario"], {}).setdefault(str(row["level"]), {})[
                row["reviewer"]] = row["cover_pass_mark"]
    by_key = {(r["kind"], r["scenario"], r["level"], r["reviewer"]): r for r in rows}
    kind_c = []
    for row in rows:
        if row["kind"] != "C":
            continue
        a = by_key[("A", "bank", row["level"], row["reviewer"])]
        kind_c.append({"scenario": row["scenario"], "level": row["level"], "reviewer": row["reviewer"],
                       "pooled_cover_mean": row["cover_per_bank"]["mean"],
                       "kind_a_pooled_cover_mean": a["cover_per_bank"]["mean"],
                       "below_kind_a": row["cover_per_bank"]["mean"] < a["cover_per_bank"]["mean"],
                       "bound_holds_mean": row["bound_holds"]["mean"],
                       "bound_holds_at_least_0_95": row["bound_holds"]["mean"] >= BOUND_MARK_C})
    return {
        "what": "RQ4 bank simulation (4.2 amendment 3 item 5; correction 2 = plan section 15): what a correct "
                "estimator shows on re-splits of one simulated bank of the real bank's size. Simulated "
                "expectations, not results; no ledger, sealed table or review of rq4-bank-1 or rq4-b09 was read.",
        "seed": seed, "draws": draws, "banks": banks, "splits_per_bank": splits,
        "plan_values": [banks, splits, draws, seed] == [BANK_BANKS, BANK_SPLITS, BANK_DRAWS, BANK_SEED],
        "inputs": [{"input": name, "value": value, "plan": line} for name, value, line in BANK_INPUTS],
        "rates": measured["rates"], "parity_checks": measured["checks"], "b06_check": measured["b06"],
        "kind_b_layout": {"bases": bases, "rule": "run i (canaries class-major, then the 160 clean runs) on base "
                          "i mod 18; per re-split 9 random bases audited, the other 9 calibration",
                          "limit": "simulation limit: the real base assignment is sealed and was not read, and the "
                                   "simulated reviewer does not depend on the base, so kind B's simulated marks show "
                                   "only its smaller sizes and the base-disjoint draw (correction 2 item 3)"},
        "pass_marks": {"cover": marks, "cover_rule": "min(0.97, 5th percentile of per-bank cover across banks), "
                       "kinds A, B and D; the union is the primary reviewer (plan :128)",
                       "mean_error_within": MEAN_ERROR_MARK, "gate_wrongly_open_at_most": GATE_MARK,
                       "kind_c": "relational: pooled cover below kind A's at the same level; worst-class bound "
                                 f"holds in at least {BOUND_MARK_C} of re-splits (plan :132)"},
        "kind_c_simulated_expectation": kind_c,
        "fallback_cover": [{"kind": r["kind"], "level": r["level"], "reviewer": r["reviewer"],
                            "cover_per_bank": r["cover_per_bank"], "cover_pass_mark": r.get("cover_pass_mark")}
                           for r in rows if r["scenario"] == "fallback"],
        "cells": rows,
        "sentinel": sentinel_numbers(),
    }


def write_power(result: dict, out: Path = POWER_PATH) -> bytes:
    """LF bytes, no time stamp: the same seed gives the same bytes."""
    data = (json.dumps(result, indent=1) + "\n").encode("utf-8")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(data)
    return data


def bank_main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="python -m eval.rq4_power bank",
                                     description="RQ4 bank simulation; writes eval/results/rq4/power.json")
    parser.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) // 2))
    parser.add_argument("--banks", type=int, default=BANK_BANKS, help="timing runs only (needs --out)")
    parser.add_argument("--splits", type=int, default=BANK_SPLITS, help="timing runs only (needs --out)")
    parser.add_argument("--draws", type=int, default=BANK_DRAWS, help="timing runs only (needs --out)")
    parser.add_argument("--out", type=Path, default=POWER_PATH)
    args = parser.parse_args(argv)
    planned = (args.banks, args.splits, args.draws) == (BANK_BANKS, BANK_SPLITS, BANK_DRAWS)
    if not planned and args.out.resolve() == POWER_PATH.resolve():
        parser.error("power.json is written only with the plan's banks, re-splits and draws; give --out elsewhere")
    started = time.perf_counter()
    result = run_bank(args.banks, args.splits, args.draws, args.workers)
    write_power(result, args.out)
    for line in result["parity_checks"]:
        print("parity", line)
    for kind, scenarios in result["pass_marks"]["cover"].items():
        for scenario, levels in scenarios.items():
            for level, by_reviewer in levels.items():
                print(f"cover pass mark {kind} {scenario} {level}: " +
                      ", ".join(f"{r} {v:.3f}" for r, v in by_reviewer.items()))
    s = result["sentinel"]
    print(f"sentinel false fire: >= {s['campaign_rule']['fires_at']} of 20 {s['campaign_rule']['false_fire']:.4f}, "
          f"> {s['report_rule']['fires_above']} of 20 {s['report_rule']['false_fire']:.4f}")
    for row in s["drifts"]:
        m = row["campaign_rule_miss"]
        print(f"sentinel miss, {row['drift']}: {m['buggy_10']:.3f} ({m['buggy_8']:.3f} at 8, {m['buggy_12']:.3f} at 12)"
              f"; written {row['written_2026_11_24']['miss']}")
    print(f"wrote {args.out}: {len(result['cells'])} cells, {time.perf_counter() - started:.0f} s, "
          f"{args.workers} workers")
    return 0


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else list(argv)
    if argv[:1] == ["bank"]:
        return bank_main(argv[1:])
    parser = argparse.ArgumentParser(prog="python -m eval.rq4_power", description=__doc__.split("\n")[0])
    parser.add_argument("--reps", type=int, default=1000)
    parser.add_argument("--draws", type=int, default=1000)
    parser.add_argument("--no-rq4", action="store_true", help="gate rows only")
    args = parser.parse_args(argv)
    result = run(args.reps, args.draws, rq4=not args.no_rq4)
    for line in result["parity_checks"]:
        print("parity", line)
    for name, spec in result["reviewers"].items():
        if spec["status"] == "measured":
            print(f"{name}: pooled {spec['pooled']:.3f}, worst {spec['worst_class']} {spec['worst']:.3f}, "
                  f"specificity {spec['sp']:.3f} ({spec['status']})")
    print(f"wrote {OUT_PATH.relative_to(ROOT)}: {len(result['gate'])} gate rows, {len(result['rq4'])} rq4 rows, "
          f"{result['seconds']:.0f} s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
