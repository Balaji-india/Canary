"""eval/rq4_power.py bank simulation (Mission 4.2 B1; plan section 13 item 5 and section 15). Synthetic banks only.

The rates come from result files already analysed in 4.1 sitting 1; no ledger, sealed table or RQ4 batch is opened.
"""
import json

import numpy as np
import pytest
from scipy import stats

from canary import ledger, sealed, trust
from eval import rq4_power as rp


def _cell(kind, scenario, level, reviewer="union"):
    found = [c for c in rp.bank_cells() if (c["kind"], c["scenario"], c["level"], c["reviewer"]) ==
             (kind, scenario, level, reviewer)]
    assert len(found) == 1
    return found[0]


def _flat_rates(cell, rate=0.9):
    return {b: rate for b in sorted({b for b, _ in trust.support_variants(cell["support"])})}


EVERY_SHAPE = sorted({(c["kind"], c["scenario"], c["level"]) for c in rp.bank_cells()})


def test_the_cells_are_the_plans_kinds_levels_and_reviewers():
    shapes = {(k, s): sorted(level for kk, ss, level in EVERY_SHAPE if (kk, ss) == (k, s)) for k, s, _ in EVERY_SHAPE}
    assert shapes == {("A", "bank"): [0.0, 0.1, 0.2, 0.3, 0.5], ("B", "bank"): [0.0, 0.1, 0.3, 0.5],
                      ("C", "top_up"): [0.1, 0.3], ("C", "fallback"): [0.1, 0.2],
                      ("D", "top_up"): [0.0, 0.1, 0.3, 0.5], ("D", "fallback"): [0.0, 0.1, 0.3]}
    assert len(rp.bank_cells()) == len(EVERY_SHAPE) * 3
    assert [c["comparison_only"] for c in rp.bank_cells() if c["kind"] == "A"].count(True) == 3  # A at 0.20 only
    b, d_fb = _cell("B", "bank", 0.1), _cell("D", "fallback", 0.3)
    assert (b["audited"], b["cal_per_class"], b["cal_clean"], b["base_split"], b["leftover"]) == (60, 8, 60, True, "all")
    assert (d_fb["cal_per_class"], d_fb["unit"], d_fb["support"]) == (8, "variant", "real_guard_tested")
    assert _cell("C", "top_up", 0.3)["extra"] == [["B09", "obvious", 15], ["B09", "subtle", 15]]
    assert _cell("D", "top_up", 0.5)["extra"] == [["B06", "subtle", 10]]


def test_take_counts_follow_the_sims_rule():
    rng = np.random.default_rng(0)
    classes = [f"B{i:02d}" for i in range(1, 11)]
    assert rp.take_counts(rng, 30, classes, None, "none").tolist() == [3] * 10
    with pytest.raises(ValueError):  # kind A has no leftover rule, and never needs one
        rp.take_counts(rng, 6, classes, None, "none")
    for _ in range(50):  # kind C: B09 gets round(n * share), leftovers never go to B09 (rq4_bank_sim.py:52)
        take = rp.take_counts(rng, 10, classes, 0.4, "not_B09")
        others = np.delete(take, classes.index("B09"))
        assert take[classes.index("B09")] == 4 and take.sum() == 10 and others.max() <= 1 and others.sum() == 6
    got_b09 = [rp.take_counts(rng, 6, classes, None, "all")[classes.index("B09")] for _ in range(200)]
    assert set(got_b09) == {0, 1}  # kind B: leftovers among all 10 classes, B09 included (correction 2 item 3)


@pytest.mark.parametrize("shape", EVERY_SHAPE)
def test_a_resplit_never_puts_a_run_in_both_sets(shape):
    cell = _cell(*shape)
    layout = rp.bank_layout(cell, _flat_rates(cell))
    rng = np.random.default_rng(3)
    n_bug = round(cell["audited"] * cell["level"])
    for _ in range(20):
        sel = rp.resplit(rng, cell, layout)
        assert sel is not None  # the fit check of correction 2 item 3: no kind is ever short
        aud, cal = sel["audited_canaries"], np.concatenate(sel["calibration_canaries"])
        assert len(aud) == n_bug and len(set(aud)) == n_bug
        assert not set(aud) & set(cal) and len(set(cal)) == len(cal)
        assert [len(c) for c in sel["calibration_canaries"]] == [cell["cal_per_class"]] * len(layout["classes"])
        assert not set(sel["audited_clean"]) & set(sel["calibration_clean"])
        assert (len(sel["audited_clean"]), len(sel["calibration_clean"])) == (cell["audited"] - n_bug, rp.CAL_CLEAN)
        for c, idx in enumerate(sel["calibration_canaries"]):
            assert set(layout["cls_of"][idx]) <= {c}
        if cell["base_split"]:  # kind B: the audited and calibration sets share no base
            aud_bases = set(layout["can_base"][aud]) | set(layout["clean_base"][sel["audited_clean"]])
            cal_bases = set(layout["can_base"][cal]) | set(layout["clean_base"][sel["calibration_clean"]])
            assert not aud_bases & cal_bases
        if cell["kind"] == "C":  # the stated B09 share
            b09 = layout["classes"].index("B09")
            assert (layout["cls_of"][aud] == b09).sum() == round(n_bug * cell["b09_share"])
        if cell["kind"] == "D":  # evenly over the 17 supported variants; never B09 or B06 obvious
            assert len(layout["variants"]) == 17
            per_variant = np.bincount(layout["var_of"][aud], minlength=17)
            assert per_variant.max() - per_variant.min() <= 1 and per_variant.min() == n_bug // 17


def test_the_kind_b_layout_is_an_even_rotation_over_18_bases():
    layout = rp.bank_layout(_cell("B", "bank", 0.0), _flat_rates(_cell("B", "bank", 0.0)))
    bases = np.concatenate([layout["can_base"], layout["clean_base"]])
    assert len(bases) == 360 and np.bincount(bases).tolist() == [20] * 18
    assert layout["can_base"][:3].tolist() == [0, 1, 2] and layout["clean_base"][0] == 200 % 18
    assert rp.pool_base_count() == 18  # only the count of pool-3m.json's bases is read


def test_a_perfect_reviewer_recovers_every_level_exactly():
    """Recall 1 and specificity 1: the audited set's flags are exactly its planted buggy runs at every kind and
    level, and the estimate's interval covers the truth in every re-split."""
    for shape in EVERY_SHAPE:
        cell = _cell(*shape)
        layout = rp.bank_layout(cell, _flat_rates(cell, 1.0))
        rng = np.random.default_rng(1)
        flag_can = rng.random(len(layout["var_of"])) < layout["rate"]
        assert flag_can.all()
        sel = rp.resplit(rng, cell, layout)
        assert flag_can[sel["audited_canaries"]].sum() / cell["audited"] == round(cell["audited"] * cell["level"]) / \
            cell["audited"]
        row = rp.run_cell(cell, _flat_rates(cell, 1.0), 1.0, 7, banks=2, splits=3, draws=400)
        assert row["cover_per_bank"]["mean"] == 1.0 and row["bound_holds"]["mean"] == 1.0
        assert row["skipped_resplits"] == 0


def test_run_cell_is_seeded_repeatable_and_calls_the_estimator(monkeypatch):
    cell = _cell("A", "bank", 0.3)
    args = (cell, _flat_rates(cell), 0.98)
    one = rp.run_cell(*args, 5, banks=2, splits=3, draws=300)
    assert one == rp.run_cell(*args, 5, banks=2, splits=3, draws=300)
    assert one != rp.run_cell(*args, 6, banks=2, splits=3, draws=300)
    calls = []
    real = trust.estimate_from_posteriors
    def spy(*a, **k):
        calls.append(a)
        return real(*a, **k)

    monkeypatch.setattr(trust, "estimate_from_posteriors", spy)
    rp.run_cell(*args, 5, banks=2, splits=3, draws=300)
    assert len(calls) == 6  # one estimate per re-split, through the estimator itself
    for per_class, _specificity, real_flags, leak, draws, _rng in calls:
        assert leak is None and draws == 300 and real_flags.n == 100  # flags only, on the 100 audited runs
        assert sorted(per_class) == [f"B{i:02d}" for i in range(1, 11)]


def test_the_cover_pass_mark_is_capped_at_0_97_for_kinds_a_b_d_only():
    for shape in (("A", "bank", 0.1), ("B", "bank", 0.5), ("D", "fallback", 0.0)):
        row = rp.run_cell(_cell(*shape), _flat_rates(_cell(*shape)), 0.98, 2, banks=3, splits=4, draws=300)
        assert row["cover_pass_mark"] == min(0.97, row["cover_per_bank"]["p05"])
    for shape in (("C", "top_up", 0.3), ("A", "bank", 0.2)):  # relational marks; A at 0.20 is a comparison only
        row = rp.run_cell(_cell(*shape), _flat_rates(_cell(*shape)), 0.98, 2, banks=1, splits=2, draws=300)
        assert "cover_pass_mark" not in row


def test_the_b06_derivation_takes_the_only_count_that_fits_and_refuses_otherwise():
    real = {f"B{i:02d}": (6, 6) for i in range(1, 11)} | {"B06": (3, 3), "B09": (1, 6)}
    stored = rp.se_mix_of(real | {"B06": (6, 6)})
    found = rp.derive_b06(real, 3, stored)
    assert found["b06_obvious"] == [3, 3] and found["b06_class"] == [6, 6]
    assert [c["equals_stored"] for c in found["candidates"]] == [False, False, False, True]
    assert stored == pytest.approx(0.8125)  # (8 * 7/8 + 2/8 + 7/8) / 10
    with pytest.raises(ValueError):
        rp.derive_b06(real, 3, 0.9)


def test_the_measured_rates_come_from_the_4_1_result_files_and_pass_every_parity_check():
    found = rp.load_bank_rates()
    assert found["b06"]["b06_class"] == [6, 6] and found["b06"]["unique"]
    union = found["rates"]["union"]
    assert union["hidden_truth"]["B06"] == {"caught": 6, "n": 6, "rate": 7 / 8}
    assert union["hidden_truth"]["B09"]["rate"] == 2 / 8 and "B09" not in union["real_guard_tested"]
    assert found["rates"]["tripwire_v1"]["specificity_counts"] == [159, 160]
    assert found["rates"]["skeptic_d"]["hidden_truth"]["B06"]["caught"] == 0
    assert all(line.endswith("(matches)") or "unique fit" in line for line in found["checks"])


def test_the_bank_run_opens_no_ledger_and_no_sealed_table(monkeypatch, tmp_path):
    def refuse(*_a, **_k):
        raise AssertionError("the bank simulation must not open the ledger or the sealed table")

    monkeypatch.setattr(ledger.Ledger, "__init__", refuse)
    monkeypatch.setattr(sealed.SealedTable, "__init__", refuse)
    opened = []
    real_load = rp._load
    monkeypatch.setattr(rp, "_load", lambda path: opened.append(path) or real_load(path))
    cells = [_cell("A", "bank", 0.1), _cell("D", "top_up", 0.0, "tripwire_v1")]
    rp.run_bank(banks=1, splits=1, draws=100, cells=cells)
    assert set(opened) == {rp.OUT_PATH, rp.ARM_L_BREAKDOWN, rp.TRIPWIRE_TEST, rp.POOL_3M}
    assert not any("sealed" in str(p) for p in opened)


@pytest.mark.slow  # 0.74-1.24 s (2026-11-30 durations); keeps the default run under 28 s
def test_power_json_holds_every_item_5_field_and_the_same_seed_gives_the_same_bytes(tmp_path):
    cells = [_cell(*s, r) for s in (("A", "bank", 0.2), ("C", "fallback", 0.2), ("D", "fallback", 0.3))
             for r in ("union",)] + [_cell("A", "bank", 0.2, "skeptic_d")]
    result = rp.run_bank(banks=2, splits=2, draws=100, cells=cells)
    one = rp.write_power(result, tmp_path / "one.json")
    two = rp.write_power(rp.run_bank(banks=2, splits=2, draws=100, cells=cells), tmp_path / "two.json")
    assert one == two and b"\r\n" not in one
    other = rp.write_power(rp.run_bank(banks=2, splits=2, draws=100, cells=cells, seed=1125), tmp_path / "x.json")
    assert other != one
    data = json.loads(one)
    for key in ("seed", "draws", "banks", "splits_per_bank", "inputs", "rates", "parity_checks", "b06_check",
                "kind_b_layout", "pass_marks", "kind_c_simulated_expectation", "fallback_cover", "cells", "sentinel"):
        assert key in data
    assert data["seed"] == 1124 and data["plan_values"] is False  # small counts: not the plan's run
    assert all("plan" in i and i["plan"] for i in data["inputs"])
    row = data["cells"][0]
    for key in ("cover_per_bank", "mean_error", "share_within_0_10", "bound_holds", "worst_upper_median", "gate",
                "contamination", "skipped_resplits"):
        assert key in row
    assert set(row["cover_per_bank"]) == {"mean", "p05", "p50"} and row["comparison_only"] is True
    assert {(f["kind"], f["level"]) for f in data["fallback_cover"]} == {("C", 0.2), ("D", 0.3)}
    assert data["kind_c_simulated_expectation"][0]["kind_a_pooled_cover_mean"] == row["cover_per_bank"]["mean"]
    assert "sealed" in data["kind_b_layout"]["limit"]


def test_a_small_run_can_never_overwrite_power_json(monkeypatch, tmp_path):
    target = tmp_path / "power.json"
    monkeypatch.setattr(rp, "POWER_PATH", target)
    with pytest.raises(SystemExit):
        rp.main(["bank", "--banks", "1", "--out", str(target)])
    assert not target.exists()


def test_the_sentinel_without_a_drift_is_the_beta_binomial_of_drift_limit():
    for fires_at in (4, 6):
        miss = rp.sentinel_miss(10, 20, 0.77, 0.77, 0.98, 0.98, fires_at)
        assert miss == pytest.approx(stats.betabinom.cdf(fires_at - 1, 20, 2, 20), abs=1e-9)
    numbers = rp.sentinel_numbers()
    assert numbers["campaign_rule"]["fires_at"] == 6
    assert numbers["campaign_rule"]["false_fire"] == pytest.approx(0.0397, abs=5e-5)  # amendment 3 item 7: 0.040


def test_the_sentinel_miss_by_hand():
    # every run buggy and flagged, the reviewer then passes everything: all 20 differ, the rule never misses
    assert rp.sentinel_miss(20, 20, 1.0, 0.0, 0.98, 0.98, 6) == pytest.approx(0.0, abs=1e-12)
    # every run clean and passed, specificity falls to 0: all 20 differ
    assert rp.sentinel_miss(0, 20, 0.77, 0.77, 1.0, 0.0, 6) == pytest.approx(0.0, abs=1e-12)
    # relative drop and "or": 20 buggy runs all flagged, recall halves, so each differs with 1 - (1 - r)/2 = (1 + r)/2;
    # checked against a direct simulation of r ~ Beta(2, 20) and the binomial count
    miss = rp.sentinel_miss(20, 20, 1.0, 0.5, 0.98, 0.98, 6)
    rng = np.random.default_rng(0)
    r = rng.beta(2, 20, 400_000)
    assert miss == pytest.approx(np.mean(rng.binomial(20, (1 + r) / 2) < 6), abs=0.002)
    sizes = [rp.sentinel_miss(10, 20, 0.77, after, 0.98, 0.98, 6) for after in (0.77, 0.60, 0.30, 0.0)]
    assert sizes == sorted(sizes, reverse=True)  # a bigger drop is missed less often
    with pytest.raises(ValueError):
        rp.sentinel_miss(10, 20, 0.77, 0.9, 0.98, 0.98, 6)  # a rise is not a drift of this model


@pytest.mark.slow
def test_the_result_does_not_depend_on_the_number_of_workers(tmp_path):
    cells = [_cell("A", "bank", 0.1), _cell("B", "bank", 0.3, "skeptic_d"), _cell("D", "top_up", 0.5)]
    one = rp.write_power(rp.run_bank(banks=2, splits=2, draws=200, cells=cells, workers=1), tmp_path / "1.json")
    two = rp.write_power(rp.run_bank(banks=2, splits=2, draws=200, cells=cells, workers=2), tmp_path / "2.json")
    assert one == two
