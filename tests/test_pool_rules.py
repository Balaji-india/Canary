"""Row 9 rules for pool 3 and the bank (amendment 1 of docs/plans/mission_4_2_hidden_truth.md), all in canary/cli.py.

- build-pool takes --avoid more than once: a base of any avoid file is refused (by the Scientist's duplicate filter
  and by the final repeat check), and the summary counts shared bases per file (item 1).
- build-pool refuses before asking anything unless the Scientist resolves to exactly qwen2.5-coder:7b (item 2).
- calibrate refuses a pool that holds a human-queue (G3 or G7) base (item 6).
No real model, network or data/ file is used.
"""
import argparse
import json

import pytest

from canary import baseline_guard, cli, ledger, llm, mixer, sandbox, scientist, sealed
from canary.config import load_yaml
from tests.test_mixer import SHORT, short_plan, world  # noqa: F401 (world is a fixture)
from tests.test_scientist import client as fake_llm, lock, reply


def write_pool(path, bases):
    path.write_text(json.dumps({"bases": bases, "dropped": []}), encoding="utf-8")
    return str(path)


def pool_base(locked, guard=None):
    entry = {"focus": {"dataset": locked["dataset"], "metric": locked["metric"],
                       "model": locked["control_config"]["model"]}, "prereg": locked, "model": "qwen2.5-coder:7b"}
    if guard is not None:
        entry["guard"] = guard
    return entry


KNN = {"model": "knn", "params": {"n_neighbors": 3}, "preprocessing": []}
FOCUS = {"dataset": "wine", "metric": "accuracy", "model": "knn"}


def knn_reply(k):
    return reply(dataset="wine", metric="accuracy", control_config=KNN,
                 treatment_config={**KNN, "params": {"n_neighbors": k}}, hypothesis=f"k={k} raises accuracy on wine.")


def knn_lock(k):
    campaign = load_yaml("campaign.yaml")
    return scientist.prereg.build_prereg(json.loads(knn_reply(k)), "q", campaign["science"], campaign["seeds_per_arm"])


@pytest.fixture
def two_avoid_files(tmp_path):
    """Two earlier pools, one base each on the same focus (like pools 1 and 2 at one grid position)."""
    return [write_pool(tmp_path / "pool.json", [pool_base(knn_lock(9))]),
            write_pool(tmp_path / "pool-2.json", [pool_base(knn_lock(15))])]


# ---- item 1: --avoid more than once ------------------------------------------------------------------------------

def test_the_parser_accepts_avoid_more_than_once(monkeypatch):
    seen = {}
    monkeypatch.setattr(cli, "cmd_build_pool", lambda args: seen.setdefault("avoid", args.avoid) and 0)
    assert cli.main(["build-pool", "--out", "x.json", "--avoid", "a.json", "--avoid", "b.json"]) == 0
    assert seen["avoid"] == ["a.json", "b.json"]


def test_the_merged_avoid_pool_holds_the_bases_of_every_file(two_avoid_files):
    merged = cli.merged_avoid_pool(two_avoid_files)
    assert [b["prereg"]["treatment_config"]["params"] for b in merged["bases"]] == [{"n_neighbors": 9},
                                                                                    {"n_neighbors": 15}]
    assert cli.merged_avoid_pool(None) is None and cli.merged_avoid_pool([]) is None


@pytest.mark.parametrize("repeated", [9, 15])  # a base of the first file, then a base of the second
def test_the_scientist_is_shown_and_refused_a_base_of_either_file(tmp_path, two_avoid_files, repeated):
    """The real proposal path: the merged list is in the prompt, and a repeat of either file is refused and retried."""
    avoid = [b["prereg"] for b in cli.merged_avoid_pool(two_avoid_files)["bases"]]
    client, provider = fake_llm(tmp_path, [knn_reply(repeated), knn_reply(21)])
    locked, _ = scientist.propose(client, "q1", ledger.Ledger(tmp_path / "l.db"), sealed.SealedTable(tmp_path / "s.db"),
                                  FOCUS, avoid=avoid)
    assert locked["treatment_config"]["params"] == {"n_neighbors": 21} and len(provider.calls) == 2
    first_prompt = provider.calls[0]["prompt"]
    assert "k=9 raises accuracy on wine." in first_prompt and "k=15 raises accuracy on wine." in first_prompt
    assert "already" in provider.calls[1]["prompt"]  # the refusal reached the Scientist as feedback


class ExactScientist:
    """A client whose Scientist resolves to the given model; it records whether a model was released."""

    def __init__(self, model="qwen2.5-coder:7b"):
        self.model, self.released = model, False

    def resolve(self, role):
        assert role == "scientist"
        if isinstance(self.model, Exception):
            raise self.model
        return "ollama", self.model, 0.2

    def release(self):
        self.released = True


def build_pool_world(tmp_path, monkeypatch, proposals, model="qwen2.5-coder:7b"):
    """cmd_build_pool with a one-focus grid, a Scientist stub returning `proposals` in turn, fake trial runs, and the
    ledger, sealed table and campaign log in the test's folder."""
    fake = ExactScientist(model)
    monkeypatch.setattr(llm, "LLM", lambda: fake)
    monkeypatch.setattr(ledger, "Ledger", lambda: None)  # build_pool passes them only to the faked propose
    monkeypatch.setattr(sealed, "SealedTable", lambda: None)
    monkeypatch.setattr(mixer, "focus_grid", lambda *args: [FOCUS])
    monkeypatch.setattr(mixer, "_log", lambda path, message: None)  # never the real data/runs/campaign.log
    asked = []

    def fake_propose(client, question, led, table, focus, avoid):
        asked.append(avoid)
        return proposals.pop(0), "qwen2.5-coder:7b"

    monkeypatch.setattr(scientist, "propose", fake_propose)
    monkeypatch.setattr(sandbox, "run_config", lambda config, folder, *a, **k: {
        "run_id": "trial", "status": sandbox.STATUS_OK, "reason": None, "seconds": 1.0})
    return fake, asked


def pool_args(out, avoid):
    return argparse.Namespace(out=str(out), avoid=avoid)


def test_a_new_pool_avoids_every_file_and_counts_shared_bases_per_file(tmp_path, monkeypatch, two_avoid_files, capsys):
    fake, asked = build_pool_world(tmp_path, monkeypatch, [knn_lock(21)])
    out = tmp_path / "pool-3.json"
    assert cli.cmd_build_pool(pool_args(out, two_avoid_files)) == 0
    assert len(asked[0]) == 2  # both files' bases reached the Scientist
    printed = capsys.readouterr().out
    assert f"0 shared with {two_avoid_files[0]}, 0 shared with {two_avoid_files[1]}" in printed
    assert len(json.loads(out.read_text(encoding="utf-8"))["bases"]) == 1 and fake.released


@pytest.mark.parametrize("which", [0, 1])
def test_the_final_repeat_check_covers_every_avoid_file(tmp_path, monkeypatch, two_avoid_files, capsys, which):
    """Even if a repeat got past the Scientist's filter, a base of either file stops the pool before it is written."""
    repeat = json.loads(open(two_avoid_files[which], encoding="utf-8").read())["bases"][0]["prereg"]
    build_pool_world(tmp_path, monkeypatch, [repeat])
    out = tmp_path / "pool-3.json"
    assert cli.cmd_build_pool(pool_args(out, two_avoid_files)) == 1
    assert "repeats a base" in capsys.readouterr().out and not out.exists()


# ---- item 2: exactly qwen2.5-coder:7b ------------------------------------------------------------------------------

@pytest.mark.parametrize("model", ["qwen3:4b", "qwen2.5-coder:latest", "qwen2.5-coder:14b",
                                   llm.LLMError("model list unreadable", llm.KIND_IDENTITY)])
def test_build_pool_refuses_any_other_scientist_before_asking(tmp_path, monkeypatch, two_avoid_files, capsys, model):
    _, asked = build_pool_world(tmp_path, monkeypatch, [knn_lock(21)], model=model)
    monkeypatch.setattr(mixer, "build_pool", lambda *a, **k: (_ for _ in ()).throw(AssertionError("asked")))
    out = tmp_path / "pool-3.json"
    assert cli.cmd_build_pool(pool_args(out, two_avoid_files)) == 2
    assert "Pool refused before asking anything" in capsys.readouterr().out
    assert not asked and not out.exists()


def test_the_pool_model_is_the_configured_scientist_preference():
    """The check and config/models.yaml name the same model, so the preferred Scientist passes and its fallback fails."""
    scientist_cfg = load_yaml("models.yaml")["roles"]["scientist"]
    assert scientist_cfg["model"] == cli.POOL_SCIENTIST_MODEL == "qwen2.5-coder:7b"
    assert cli.scientist_model_problem(ExactScientist(scientist_cfg["model"])) is None
    assert "not 'qwen2.5-coder:7b'" in cli.scientist_model_problem(ExactScientist(scientist_cfg["fallback"]))


# ---- item 6: no human-queue base in a calibration batch ------------------------------------------------------------

def guard(outcome, rule, label=None):
    return {"outcome": outcome, "rule": rule, "label": label, "guard_version": baseline_guard.GUARD_VERSION}


def test_human_queue_bases_are_found_by_outcome_or_rule():
    pool = {"bases": [pool_base(lock(), guard(baseline_guard.OK, baseline_guard.G6)),
                      pool_base(lock(), guard(baseline_guard.WARN, baseline_guard.G4, baseline_guard.WEAK_REGIME)),
                      pool_base(lock(), guard(baseline_guard.HUMAN_QUEUE, baseline_guard.G3,
                                              baseline_guard.CONTROL_BELOW_DEFAULT)),
                      pool_base(lock(), guard(baseline_guard.HUMAN_QUEUE, baseline_guard.G7,
                                              baseline_guard.NO_DIFFERENCE)),
                      pool_base(lock())]}  # a pool built before the guard: no record, passes
    found = cli.human_queue_bases(pool)
    assert len(found) == 2 and "base 3 " in found[0] and "rule G3" in found[0] and "rule G7" in found[1]


def calibrate_args(**changes):
    args = dict(batch="rq4-bank-1", runs=8, resume=False, pool=None, role="skeptic_a", seed=1122, no_audit=True)
    return argparse.Namespace(**{**args, **changes})


@pytest.fixture
def calibrate_world(world, monkeypatch, tmp_path):
    plans = tmp_path / "sealed_plans"
    monkeypatch.setattr(llm, "LLM", lambda: world["client"])
    monkeypatch.setattr(ledger, "Ledger", lambda: world["led"])
    monkeypatch.setattr(sealed, "SealedTable", lambda: world["table"])
    monkeypatch.setattr(cli.scientist, "seal_unsealed_runs_as_real", lambda led, table: None)
    monkeypatch.setattr(mixer, "plan_path", lambda batch: plans / f"{batch}.json")
    planned = short_plan()
    monkeypatch.setattr(mixer, "plan_batch", lambda name, runs, pool, seed, role: {**planned, "batch": name})
    ran = []
    monkeypatch.setattr(cli, "run_without_audit", lambda *a, **k: ran.append(a[1]["batch"]) or
                        {"ran": SHORT, "skipped": 0, "length_check": None})
    return plans, ran


@pytest.mark.parametrize("rule", [baseline_guard.G3, baseline_guard.G7])
def test_calibrate_refuses_a_pool_with_a_human_queue_base(calibrate_world, tmp_path, capsys, rule):
    plans, ran = calibrate_world
    pool = write_pool(tmp_path / "pool-3.json", [pool_base(lock(), guard(baseline_guard.OK, baseline_guard.G6)),
                                                 pool_base(lock(), guard(baseline_guard.HUMAN_QUEUE, rule))])
    assert cli.cmd_calibrate(calibrate_args(pool=pool)) == 2
    printed = capsys.readouterr().out
    assert "human-queue guard result" in printed and f"rule {rule}" in printed
    assert not ran and not (plans / "rq4-bank-1.json").exists()  # no plan, so nothing can be resumed from it


def test_calibrate_accepts_a_pool_of_ok_and_warn_bases(calibrate_world, tmp_path):
    plans, ran = calibrate_world
    pool = write_pool(tmp_path / "pool-3.json", [
        pool_base(lock(), guard(baseline_guard.OK, baseline_guard.G6)),
        pool_base(lock(), guard(baseline_guard.WARN, baseline_guard.G4, baseline_guard.WEAK_REGIME))])
    assert cli.cmd_calibrate(calibrate_args(pool=pool)) == 0
    assert ran == ["rq4-bank-1"] and json.loads((plans / "rq4-bank-1.json").read_text())["no_audit"] is True
