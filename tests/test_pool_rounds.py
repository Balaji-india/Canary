"""New grid cells for pool 3 and the merge into pool-3m.json (amendment 2 of docs/plans/mission_4_2_hidden_truth.md).

- `grid_round_foci` gives exactly the round-3 and round-4 foci listed in the amendment, by the fixed grid rule.
- `build_pool_on_foci` (cli.py) gives the same pool as `mixer.build_pool` for the same foci, drops and refusals included.
- `merge-pools` copies every base unchanged, never edits its sources, refuses each listed problem, and writes nothing
  below 17 bases (the 17 check).
No real model, network or data/ file is used.
"""
import argparse
import hashlib
import json
from pathlib import Path

import pytest

from canary import baseline_guard, cli, controls, llm, mixer, sandbox, scientist
from tests.test_pool_rules import guard, knn_lock, pool_base, write_pool

ROUND_3 = [("breast_cancer", "roc_auc", "logistic_regression"), ("wine", "f1", "random_forest"),
           ("digits", "accuracy", "svm"), ("credit-g", "f1", "decision_tree"), ("diabetes", "roc_auc", "gaussian_nb"),
           ("blood-transfusion-service-center", "roc_auc", "gradient_boosting"),
           ("phoneme", "balanced_accuracy", "knn"), ("pc1", "f1", "logistic_regression"),
           ("ozone-level-8hr", "roc_auc", "random_forest")]
ROUND_4 = [("breast_cancer", "accuracy", "svm"), ("wine", "f1", "decision_tree"), ("digits", "accuracy", "gaussian_nb"),
           ("credit-g", "roc_auc", "gradient_boosting"), ("diabetes", "accuracy", "knn"),
           ("blood-transfusion-service-center", "roc_auc", "logistic_regression"), ("phoneme", "f1", "random_forest"),
           ("pc1", "f1", "svm"), ("ozone-level-8hr", "roc_auc", "decision_tree")]


def cells(foci):
    return [(f["dataset"], f["metric"], f["model"]) for f in foci]


# ---- the round foci ---------------------------------------------------------------------------------------------

def test_round_foci_are_the_ones_listed_in_the_amendment():
    assert cells(cli.grid_round_foci(3)) == ROUND_3
    assert cells(cli.grid_round_foci(4)) == ROUND_4


def test_round_foci_are_new_cells_and_the_two_round_grid_is_unchanged():
    catalog = cli.config.load_yaml("datasets.yaml")
    datasets = catalog["sklearn"] + catalog["openml"]
    balance = {d["name"]: max(mixer.class_counts(d["name"])) / min(mixer.class_counts(d["name"])) for d in datasets}
    old = set(cells(mixer.focus_grid(datasets, sorted(cli.codegen.MODELS), 2, balance)))
    assert len(old) == 18 and not old & set(ROUND_3) and not old & set(ROUND_4) and not set(ROUND_3) & set(ROUND_4)
    assert cli.config.load_yaml("campaign.yaml")["calibrate"]["grid_rounds"] == 2  # real campaigns stay on two rounds


# ---- the foci builder matches mixer.build_pool --------------------------------------------------------------------

FOCI = [{"dataset": "wine", "metric": "accuracy", "model": "knn"},
        {"dataset": "breast_cancer", "metric": "f1", "model": "knn"},
        {"dataset": "diabetes", "metric": "f1", "model": "knn"},
        {"dataset": "pc1", "metric": "f1", "model": "knn"}]


def fake_world(monkeypatch):
    """A Scientist stub with one kept base, one rejected focus, one unclean proposal and one failed trial run.

    Each focus gets one lock made in advance: a lock draws fresh seeds, so both builders must see the same one."""
    locks = {f["dataset"]: {**knn_lock(3 if f["dataset"] == "wine" else 7), "dataset": f["dataset"],
                            "metric": f["metric"]} for f in FOCI}

    def fake_propose(client, question, led, table, focus, avoid):
        assert question == "q1"
        if focus["dataset"] == "breast_cancer":
            raise scientist.ProposalRejected("no acceptable proposal after 3 attempts: this exact experiment was "
                                             "already run")
        return locks[focus["dataset"]], "qwen2.5-coder:7b"

    monkeypatch.setattr(scientist, "propose", fake_propose)
    # the kept base has a guard record, as with the guard on: both builders must store it beside the lock
    monkeypatch.setitem(scientist._GUARDED, scientist.prereg.prereg_hash(locks["wine"]), OK)
    monkeypatch.setattr(controls, "why_not_clean", lambda config: "not clean" if config["dataset"] == "pc1" else None)
    monkeypatch.setattr(sandbox, "run_config", lambda config, folder, *a, **k: {
        "run_id": "trial", "status": sandbox.STATUS_OK if config["dataset"] == "wine" else "crash",
        "reason": None if config["dataset"] == "wine" else "boom", "seconds": 2.0})
    monkeypatch.setattr(mixer, "_log", lambda path, message: None)


def test_the_foci_builder_gives_the_same_pool_as_mixer_build_pool(tmp_path, monkeypatch):
    fake_world(monkeypatch)
    monkeypatch.setattr(mixer, "focus_grid", lambda *args: FOCI)
    by_mixer = mixer.build_pool(None, None, None, tmp_path / "mixer.json", log_path=tmp_path / "log")
    by_cli = cli.build_pool_on_foci(None, None, None, tmp_path / "cli.json", FOCI, log_path=tmp_path / "log")
    assert by_cli == by_mixer
    assert (tmp_path / "cli.json").read_bytes() == (tmp_path / "mixer.json").read_bytes()
    assert len(by_cli["bases"]) == 1 and len(by_cli["dropped"]) == 3  # rejected, not clean, trial crash
    assert by_cli["bases"][0]["guard"] == OK


def test_the_foci_builder_refuses_like_mixer_when_a_base_repeats_the_avoid_pool(tmp_path, monkeypatch):
    fake_world(monkeypatch)
    monkeypatch.setattr(mixer, "focus_grid", lambda *args: FOCI)
    wine = {**knn_lock(3), "dataset": "wine", "metric": "accuracy"}
    avoid = {"bases": [pool_base(wine)]}
    with pytest.raises(mixer.MixerError, match="repeats a base"):
        mixer.build_pool(None, None, None, tmp_path / "mixer.json", log_path=tmp_path / "log", avoid_pool=avoid)
    with pytest.raises(mixer.MixerError, match="repeats a base"):
        cli.build_pool_on_foci(None, None, None, tmp_path / "cli.json", FOCI, avoid_pool=avoid)
    assert not (tmp_path / "mixer.json").exists() and not (tmp_path / "cli.json").exists()


class ExactScientist:
    def resolve(self, role):
        return "ollama", "qwen2.5-coder:7b", 0.2

    def release(self):
        pass


def test_build_pool_round_3_asks_exactly_the_round_3_foci(tmp_path, monkeypatch, capsys):
    asked = []
    monkeypatch.setattr(llm, "LLM", ExactScientist)
    monkeypatch.setattr(cli.ledger, "Ledger", lambda: None)
    monkeypatch.setattr(cli.sealed, "SealedTable", lambda: None)
    monkeypatch.setattr(mixer, "build_pool", lambda *a, **k: (_ for _ in ()).throw(AssertionError("whole grid")))
    monkeypatch.setattr(cli, "build_pool_on_foci", lambda client, led, table, out, foci, avoid_pool=None:
                        asked.append((cells(foci), avoid_pool)) or {"bases": [], "dropped": []})
    args = argparse.Namespace(out=str(tmp_path / "pool-3-r3.json"), avoid=None, round=3)
    assert cli.cmd_build_pool(args) == 0
    assert asked == [(ROUND_3, None)] and "Round 3: 9 foci" in capsys.readouterr().out


def test_the_parser_takes_round_3_or_4_only(monkeypatch):
    seen = {}
    monkeypatch.setattr(cli, "cmd_build_pool", lambda args: seen.setdefault("round", args.round) and 0)
    assert cli.main(["build-pool", "--out", "x.json", "--round", "4"]) == 0 and seen["round"] == 4
    with pytest.raises(SystemExit):
        cli.main(["build-pool", "--out", "x.json", "--round", "2"])


# ---- the merge ----------------------------------------------------------------------------------------------------

OK = guard(baseline_guard.OK, baseline_guard.G6)


def wine_base(k, **changes):
    entry = pool_base(knn_lock(k), OK)
    return {**entry, **changes}


@pytest.fixture
def files(tmp_path):
    """Pool 1 and 2 (earlier), pool 3 with two bases, and a round-3 file with two new bases."""
    return {"p1": write_pool(tmp_path / "pool.json", [wine_base(1)]),
            "p2": write_pool(tmp_path / "pool-2.json", [wine_base(2)]),
            "p3": write_pool(tmp_path / "pool-3.json", [wine_base(3), wine_base(4)]),
            "r3": write_pool(tmp_path / "pool-3-r3.json", [wine_base(5), wine_base(6)]),
            "out": str(tmp_path / "pool-3m.json")}


def merge_args(files, *pools):
    return argparse.Namespace(out=files["out"], pools=[files[p] for p in pools], earlier=[files["p1"], files["p2"]])


def test_the_merge_copies_every_base_unchanged_in_order_and_never_edits_a_source(files, monkeypatch, capsys):
    monkeypatch.setattr(cli, "MIN_POOL_BASES", 4)
    before = {name: open(files[name], "rb").read() for name in ("p3", "r3")}
    assert cli.cmd_merge_pools(merge_args(files, "p3", "r3")) == 0
    merged = json.loads(open(files["out"], encoding="utf-8").read())
    expected = json.loads(before["p3"])["bases"] + json.loads(before["r3"])["bases"]
    assert merged["bases"] == expected
    assert {name: open(files[name], "rb").read() for name in ("p3", "r3")} == before
    assert [s["sha256"] for s in merged["sources"]] == [hashlib.sha256(before[n]).hexdigest() for n in ("p3", "r3")]
    assert [s["bases"] for s in merged["sources"]] == [2, 2]
    assert "17 check: PASSED: 4 bases" in capsys.readouterr().out


def test_more_than_the_minimum_all_go_in(files, monkeypatch):
    monkeypatch.setattr(cli, "MIN_POOL_BASES", 3)  # 4 usable bases, minimum 3: all 4 are kept, none chosen
    assert cli.cmd_merge_pools(merge_args(files, "p3", "r3")) == 0
    assert len(json.loads(open(files["out"], encoding="utf-8").read())["bases"]) == 4


def test_the_minimum_is_17():
    assert cli.MIN_POOL_BASES == 17


def test_below_17_nothing_is_written_and_round_4_is_named(files, capsys):
    assert cli.cmd_merge_pools(merge_args(files, "p3", "r3")) == 1
    printed = capsys.readouterr().out
    assert "17 check: FAILED: 4 bases" in printed and "build round 4" in printed
    assert not Path(files["out"]).exists()


def test_below_17_with_round_4_in_the_sources_says_stop(files, tmp_path, capsys):
    files["r4"] = write_pool(tmp_path / "pool-3-r4.json", [wine_base(8)])
    assert cli.cmd_merge_pools(merge_args(files, "p3", "r3", "r4")) == 1
    assert "stop and report" in capsys.readouterr().out


@pytest.mark.parametrize("bad, expected", [
    ("within", "same experiment as"),            # the same key twice inside one file
    ("across", "same experiment as"),            # a round-3 base repeats a pool-3 base
    ("earlier", "same experiment as a base of"),  # a key of pool 1 or pool 2
    ("g3", "human-queue guard result (rule G3)"),
    ("g7", "human-queue guard result (rule G7)"),
    ("no_guard", "no guard record of version 1"),
    ("old_guard", "no guard record of version 1"),
    ("tag", "not 'qwen2.5-coder:7b'"),
])
def test_each_refusal_writes_nothing(files, tmp_path, monkeypatch, capsys, bad, expected):
    monkeypatch.setattr(cli, "MIN_POOL_BASES", 1)
    extra = {"within": [wine_base(5), wine_base(9), wine_base(9)],
             "across": [wine_base(5), wine_base(3)],
             "earlier": [wine_base(5), wine_base(2)],
             "g3": [wine_base(5), wine_base(9, guard=guard(baseline_guard.HUMAN_QUEUE, baseline_guard.G3))],
             "g7": [wine_base(5), wine_base(9, guard=guard(baseline_guard.HUMAN_QUEUE, baseline_guard.G7))],
             "no_guard": [wine_base(5), {k: v for k, v in wine_base(9).items() if k != "guard"}],
             "old_guard": [wine_base(5), wine_base(9, guard={**OK, "guard_version": "0"})],
             "tag": [wine_base(5), wine_base(9, model="qwen3:4b")]}[bad]
    files["r3"] = write_pool(tmp_path / "pool-3-r3.json", extra)
    assert cli.cmd_merge_pools(merge_args(files, "p3", "r3")) == 1
    printed = capsys.readouterr().out
    assert expected in printed and "Merge refused" in printed
    assert not Path(files["out"]).exists()


def test_the_merge_refuses_an_existing_output(files, monkeypatch):
    monkeypatch.setattr(cli, "MIN_POOL_BASES", 1)
    open(files["out"], "w").write("{}")
    assert cli.cmd_merge_pools(merge_args(files, "p3", "r3")) == 2
    assert open(files["out"]).read() == "{}"


def test_calibrate_still_refuses_a_merged_pool_with_a_human_queue_base():
    """The merge refuses such a base; calibrate's own check (amendment 1 item 6) also holds for a merged file."""
    merged = {"bases": [wine_base(3), wine_base(9, guard=guard(baseline_guard.HUMAN_QUEUE, baseline_guard.G3))],
              "dropped": [], "sources": []}
    assert len(cli.human_queue_bases(merged)) == 1
