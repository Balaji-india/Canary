"""A tiny fake repository for the demo frontend's tests: every allowlisted file as a stub, plus a small real ledger.

Built in tmp_path only, so no test reads the real data/ folder. Entries after seq 12 carry a BLIND marker, so a test
can prove that nothing past the display range ever comes back from the loader.
"""
from __future__ import annotations

import json
import sqlite3
import struct
import zlib
from contextlib import closing
from pathlib import Path

import yaml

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


# ---- Part 2: result files with the real files' shapes and made-up values (pages 3-6) -------------------------------
# Every value differs from the real file's, so a page that typed a real number by hand would fail test H9. Hidden
# per-run keys and the result features page 4 must not show carry markers that must never reach a page.

CLASSES = [f"B{i:02d}" for i in range(1, 11)]
NOT_SHOWN = "NOT-SHOWN-MARKER"


def _post(k: int, n: int, i: int, *, interval: str = "interval_90", point: str = "raw", k_key: str = "successes",
          n_key: str = "n") -> dict:
    """A rate entry in one of the real files' layouts; the interval is made up and differs per i."""
    return {k_key: k, n_key: n, point: k / n if n else None, "mean": (k + 1) / (n + 2),
            interval: [round(0.011 * i + 0.003, 6), round(0.6 + 0.008 * i, 6)]}


def page_documents() -> dict[str, object]:
    """name -> parsed content of the files pages 3-6 read (the PNGs and the catalog are bytes and YAML)."""
    rq1_a = {
        "batch": "rq1-full", "models": {"fake-model:1b": "d" * 64}, "reviewed": 37, "flagged": 31,
        "overall": {"any_flag_pooled": _post(23, 25, 1), "right_type_pooled": _post(4, 25, 2)},
        "specificity": {"controls": _post(5, 6, 3), "shams": _post(3, 6, 4), "combined": _post(8, 12, 5)},
        "discrimination": {"observed_j": 0.123, "youden_j": 0.111, "interval": [-0.052, 0.317]},
        "records": [{"run_id": f"{BLIND}-run-1", "run_type": "canary"}],
    }

    def reviewer(model: str, k: int, sp: int, j: float, i: int) -> dict:
        return {"models": {model: "e" * 64}, "any_flag_recall": _post(k, 25, i),
                "specificity": {"combined": _post(sp, 12, i + 1)},
                "youden_j": {"observed_j": j, "youden_j": j - 0.01, "interval": [j - 0.2, j + 0.2]}}

    # Part 3a: page 3 shows Skeptic A once, from rq1_skeptic_a.json, and refuses if the comparison's own Skeptic A
    # entry disagrees with it, so the comparison's Skeptic A carries the same counts, intervals and J.
    skeptic_a = {"models": dict(rq1_a["models"]), "any_flag_recall": dict(rq1_a["overall"]["any_flag_pooled"]),
                 "specificity": {"combined": dict(rq1_a["specificity"]["combined"])},
                 "youden_j": {"observed_j": rq1_a["discrimination"]["observed_j"], "youden_j": 0.111,
                              "interval": list(rq1_a["discrimination"]["interval"])}}
    rq1_cmp = {"batch": "rq1-full", "reviewers": {"skeptic_a": skeptic_a,
                                                  "skeptic_b": reviewer("other-model:2b", 19, 7, 0.271, 8)}}
    cell = {"runs": 44, "buggy": 26, "clean": 18, "bases": 13, "flagged_buggy": 17, "flagged_clean": 2,
            "youden_j": {"value": 0.517, "interval_975_base": [0.211, 0.733]},
            "auc_verdict": {"value": 0.758, "interval_975_base": [0.605, 0.866]},
            "gap_vs_strongest_feature": {"value": 0.244, "interval_975_base": [0.031, 0.402],
                                         "strongest_observed": "helper_chars"},
            "tests": {"T1": True, "T2": False, "T3": True, "void": False, "passes": False},
            "models": ["fake/cloud-model"]}
    arm = {"arm": "L", "batches": ["fake-dev", "fake-ext"], "level": 0.95, "bars": {"J": 0.05, "AUC": 0.65, "gap": 0.01},
           "cells": {"skeptic_d": cell}, "outcome": {"outcome": "INCONCLUSIVE", "cells": [], "subcase": None},
           "sensitivity_focus_level": {"agrees": False}, "claim": "a made-up claim for the tests"}
    j = "interval_95_jeffreys"
    breakdown = {
        "status": "exploratory: made-up status", "interval": "made-up interval description",
        "recall": {"overall": _post(17, 26, 9, interval=j, point="value", k_key="hits", n_key="of"),
                   "by_tier": {"obvious": _post(9, 13, 10, interval=j, point="value", k_key="hits", n_key="of"),
                               "subtle": _post(8, 13, 11, interval=j, point="value", k_key="hits", n_key="of")},
                   "by_class": {b: _post(i % 3, 3 + i % 2, 12 + i, interval=j, point="value", k_key="hits",
                                         n_key="of") for i, b in enumerate(CLASSES)},
                   "by_class_and_tier": {"B06 subtle": _post(1, 2, 25, interval=j, point="value", k_key="hits",
                                                             n_key="of")}},
        "specificity": {"overall": _post(16, 18, 30, interval=j, point="value", k_key="hits", n_key="of")},
    }

    def tw(k: int, n: int, i: int) -> dict:
        return _post(k, n, i, interval="beta_90")

    tripwire = {
        "batch": "tripwire-test-1", "label": "made-up label", "held_out_shapes": "made-up held-out note",
        "b09": "made-up B09 note", "runs": 91, "canaries": 51, "clean": 40,
        "rule_b06_obvious": {"note": "made-up rule note", "canaries": 6, "caught_by_rule": 5},
        "headline": {"note": "made-up: B06 obvious left out", "control_specificity": tw(19, 20, 31),
                     "sham_specificity": tw(18, 20, 32)},
        # Part 3b: page 7 shows rule L1's note only when this B06 "canaries" equals tripwire_v1's B06 n in
        # trust_documents (13): the two files then describe the same canaries.
        "per_class": {b: {"headline_fired": tw(4 + i % 2, 5, 33 + i), "rule_canaries_outside_headline": i % 2}
                      | ({"canaries": 13} if b == "B06" else {}) for i, b in enumerate(CLASSES)},
        "bars": {"chain_classes": "made-up chain classes", "outcome": "FAILED",
                 "recall_fired_chain": {**tw(40, 43, 44), "bar": 0.85, "meets_bar": False,
                                        "missed_runs": [f"{BLIND}-run-2"]},
                 "specificity": {**tw(37, 40, 45), "bar": 0.91, "meets_bar": True,
                                 "false_alarm_runs": [f"{BLIND}-run-3"]}},
        "misses": [{"run_id": f"{BLIND}-run-4"}], "false_alarms": [{"run_id": f"{BLIND}-run-5"}],
        "no_op_canaries": [f"{BLIND}-run-6"], "unverifiable_canaries": [f"{BLIND}-run-7"],
    }

    def feature(auc: float, i: int, contains: bool) -> dict:
        return {"auc": auc, "interval_90_base": [round(auc - 0.07 - 0.001 * i, 6), round(auc + 0.05 + 0.001 * i, 6)],
                "contains_half": contains}

    proof = {
        "rule": "made-up rule text", "passes": False,
        "script_features": {
            "fake plan A, decoys": {"decoys": True, "passes": True, "runs": 22, "buggy": 11,
                                    "features": {"line_count": feature(0.512, 1, True),
                                                 "helper_chars": feature(0.477, 2, True)}},
            "fake plan A, no decoys (old design)": {"decoys": False, "passes": False, "runs": 22, "buggy": 11,
                                                    "features": {"line_count": feature(0.523, 3, True),
                                                                 "helper_chars": feature(0.181, 4, False)}},
            # Part 3a: a smaller second plan, shown as one line (the real file's task-dev-2 plan).
            "fake plan B (9 runs), decoys": {"decoys": True, "passes": True, "runs": 9, "buggy": 4,
                                             "features": {"line_count": feature(0.444, 5, True)}},
            "fake plan B (9 runs), no decoys (old design)": {"decoys": False, "passes": False, "runs": 9,
                                                             "buggy": 4,
                                                             "features": {"line_count": feature(0.222, 6, False)}},
        },
        "result_features": {"batches": [NOT_SHOWN], "features": {"effect_size": {"auc": 0.987654, "note": NOT_SHOWN}}},
    }
    return {"rq1_skeptic_a": rq1_a, "rq1_comparison": rq1_cmp, "ceiling_arm_l": arm,
            "ceiling_arm_l_breakdown": breakdown, "tripwire_test": tripwire, "decoy_proof": proof}


def page_catalog() -> dict:
    return {b: {"name": f"made_up_name_{i}", "obvious": f"made-up obvious bug {i}", "subtle": f"made-up subtle bug {i}"}
            for i, b in enumerate(CLASSES)}


def tiny_png(rgb: tuple[int, int, int]) -> bytes:
    """A valid one-pixel PNG (pages hand figure bytes to st.image, which decodes them)."""
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    return (PNG_STUB[:8] + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"\x00" + bytes(rgb))) + chunk(b"IEND", b""))


PNG_RECALL = tiny_png((31, 95, 191))
PNG_SPECIFICITY = tiny_png((139, 146, 156))


def build_page_root(root: Path) -> Path:
    """The Part 1 fake repository with the files of pages 3-6 replaced by realistic made-up content."""
    build_root(root)
    for name, content in page_documents().items():
        doc_path(root, name).write_text(json.dumps(content), encoding="utf-8")
    doc_path(root, "bug_catalog").write_text(yaml.safe_dump(page_catalog()), encoding="utf-8")
    doc_path(root, "fig_rq1_recall").write_bytes(PNG_RECALL)
    doc_path(root, "fig_rq1_specificity").write_bytes(PNG_SPECIFICITY)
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


# ---- Part 3b: a ledger whose first 12 entries have the real entries' shapes (made-up values), for page 2 -----------

NOTEBOOK_SHA = ["a1" * 32, "b2" * 32, "c3" * 32]
NOTEBOOK_RUNS = [f"{BLIND}-nb-run-{i}" for i in range(3)]  # run IDs: never shown on a page


def notebook_payloads() -> list[tuple[str, str, dict]]:
    """(hypothesis_id, status, payload) for seq 1-12: three hypotheses, one crashed run buried, two audits."""
    out = []
    hyps = [f"hyp-{i}" for i in range(3)]
    verdicts = [{"ci_high": None, "ci_low": None, "mean_effect": None, "n_seeds": 0, "outcome": "inconclusive",
                 "reason": "run failed: crash (made-up reason)"},
                {"alpha": 0.07, "ci_high": 0.071, "ci_low": -0.023, "mean_effect": 0.024, "min_effect": 0.004,
                 "n_seeds": 4, "outcome": "inconclusive"},
                {"alpha": 0.07, "ci_high": 0.088, "ci_low": 0.012, "mean_effect": 0.05, "min_effect": 0.004,
                 "n_seeds": 4, "outcome": "supported"}]
    for i, h in enumerate(hyps):
        out.append((h, ledger.PROPOSED, {"hypothesis": f"made-up hypothesis {i} (model {9 - i}/{i + 1})",
                                         "model": "made-up-model"}))
        out.append((h, ledger.PREREGISTERED, {"prereg": {"note": NOT_SHOWN}, "prereg_sha256": NOTEBOOK_SHA[i]}))
        out.append((h, ledger.RAN, {"prereg_sha256": NOTEBOOK_SHA[i], "run_id": NOTEBOOK_RUNS[i],
                                    "run_status": "crash" if i == 0 else "ok", "results_sha256": NOT_SHOWN,
                                    "reason": None, "verdict": verdicts[i]}))
    out.append((hyps[0], "graveyard", {"cause": "run failed: crash (made-up cause)", "run_id": NOTEBOOK_RUNS[0]}))
    for i in (1, 2):
        out.append((hyps[i], "audited", {"attempts": 1, "audit": {"bug_class": "B04", "confidence": 0.81 + i / 100,
                                                                   "evidence": NOT_SHOWN, "verdict": "flag"},
                                         "model": "made-up-reviewer", "role": "skeptic_x", "prompt_sha256": NOT_SHOWN,
                                         "run_id": NOTEBOOK_RUNS[i]}))
    return out


def write_notebook_ledger(root: Path, later: int = 18) -> Path:
    """A ledger: the 12 notebook entries, then `later` entries whose statuses and payloads carry the BLIND marker
    (they stand for the bank's rows: neither their contents nor any count of their statuses may reach a page),
    anchored at the head."""
    db = ledger_db(root)
    db.parent.mkdir(parents=True, exist_ok=True)
    db.unlink(missing_ok=True)
    anchor = anchor_file(root)
    anchor.unlink(missing_ok=True)
    led = ledger.Ledger(db, anchor_path=anchor)
    for hypothesis_id, status, payload in notebook_payloads():
        led.append(hypothesis_id, status, payload)
    flow = (ledger.PROPOSED, ledger.PREREGISTERED, ledger.RAN, ledger.AUDITED, ledger.AUDITED, ledger.AUDITED)
    for i in range(later):
        led.append(f"{BLIND}-h{i // len(flow)}", flow[i % len(flow)],
                   {"note": f"{BLIND} {i}", "audit": {"verdict": "pass", "bug_class": "B07"}})
    ledger.write_anchor(led, anchor)
    return db


def build_notebook_root(root: Path) -> Path:
    """The page fixture repository (pages 3-6) with the notebook ledger in place of the plain one."""
    build_page_root(root)
    write_notebook_ledger(root)
    return root


# ---- Part 3b: files of pages 7 and 8 with the real files' shapes and made-up values ---------------------------------

def _class_rates(caught: dict[str, int], n: int, n_b06: int | None = None) -> dict:
    return {b: {"caught": c, "n": n_b06 if (b == "B06" and n_b06) else n,
                "rate": round((c + 1) / ((n_b06 if (b == "B06" and n_b06) else n) + 2), 6)} for b, c in caught.items()}


def trust_documents() -> dict[str, object]:
    """name -> content of rq4/power.json, decisive_share.json and drift/power.json (made up; every value differs from
    the real files', so a page that typed a real number would fail H9). Keys a page must not show carry NOT_SHOWN."""
    union = {b: 5 for b in CLASSES} | {"B03": 2}
    skeptic = {b: 4 for b in CLASSES} | {"B07": 1, "B08": 1}  # a tie for the worst class
    trip = {b: 11 for b in CLASSES} | {"B09": 3}
    power = {
        "what": f"made-up simulation note {NOT_SHOWN}", "seed": 4242, "draws": 1234, "banks": 77,
        "splits_per_bank": 33,
        "inputs": [{"input": "seed", "value": 4242, "plan": "made-up"},
                   {"input": "supports", "value": "made-up supports text: kinds A-C all variants", "plan": "made-up"},
                   {"input": "rates", "value": "measured counts (made up); true class recall = posterior mean",
                    "plan": "made-up"}],
        "rates": {
            "union": {"specificity_counts": [41, 43], "specificity": round(42 / 45, 6),
                      "hidden_truth": _class_rates(union, 7), "real_guard_tested": {"B01": {"caught": 1, "n": 1,
                                                                                         "rate": 0.667}}},
            "skeptic_d": {"specificity_counts": [39, 43], "specificity": round(40 / 45, 6),
                          "hidden_truth": _class_rates(skeptic, 7), "real_guard_tested": {}},
            "tripwire_v1": {"specificity_counts": [150, 153], "specificity": round(151 / 155, 6),
                            "hidden_truth": _class_rates(trip, 13), "real_guard_tested": {}},
        },
        "pass_marks": {"mean_error_within": 0.0625, "gate_wrongly_open_at_most": 0.1875,
                       "cover_rule": f"made-up {NOT_SHOWN}"},
        "cells": [{"kind": "A", "note": NOT_SHOWN, "cover_per_bank": {"mean": 0.123456}}],
        "sentinel": {"settings": {"runs": 99}, "note": NOT_SHOWN},
    }
    decisive = {
        "rule": "made-up rule text naming a made-up plan section", "batches": ["fake-a", "fake-b"],
        "outcomes": {"supported": 9, "not_supported": 8, "inconclusive": 7},
        "pooled": {"runs": 24, "bases": 11,
                   "D": {"base_level": {"bases": 11, "share": 0.6543, "interval_bootstrap": [0.5432, 0.7654]},
                         "run_level": {"count": 17, "n": 24, "share": 0.7083, "interval_beta": [0.55, 0.82]}},
                   "G10": {"base_level": {"bases": 11, "share": 0.0432, "interval_bootstrap": [0.0123, 0.0876]},
                           "run_level": {"count": 1, "n": 24, "share": 0.0417, "interval_beta": [0.01, 0.15]}}},
        "per_batch": {"fake-a": {"note": NOT_SHOWN}},
    }
    drift = {
        "status": "made-up status: design only, provisional",
        "settings": {"campaigns": 321, "note": NOT_SHOWN},
        "reproduction": {"choice": {"N": 61, "k": 21, "note": NOT_SHOWN}, "same_choice_as_design": True,
                         "same_worst_case_table_as_design": False,
                         "same_fresh_charts_as_design": {"fake_chart_a": True, "fake_chart_b": True},
                         "fresh_chosen_tails": {"fake_chart_a": "standard"}},
        "measured": {"note": f"{BLIND} provisional"},
        "seconds": 12.5,
    }
    return {"rq4_power": power, "decisive_share": decisive, "drift_power": drift}


PLAN_TEXT = """# Plan: a made-up RQ4 plan

## 1. The question
made-up text 9.87 with a number that must not be shown

## 2. The design in plain words: one reviewed bank, many made-up populations
made-up text

## 13. Amendment 3 (made up): the sentinel rule, the week's order and the RQ4 lock
made-up text

## 14. Amendment 3, correction 1 (made up): spread through the week (fixed order)
made-up text
"""


def build_part3b_root(root: Path) -> Path:
    """The notebook repository (pages 2-6) plus the files of pages 7 and 8."""
    build_notebook_root(root)
    for name, content in trust_documents().items():
        doc_path(root, name).write_text(json.dumps(content), encoding="utf-8")
    doc_path(root, "rq4_plan").write_text(PLAN_TEXT, encoding="utf-8")
    return root
