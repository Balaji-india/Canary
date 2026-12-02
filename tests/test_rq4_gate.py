"""Row 10 B2 part 2: rq4-b09's line and character gate against the unlabelled bank.

docs/plans/mission_4_2_hidden_truth.md section 13 item 3 (b) and section 16 items 3, 6 and 7. The ledger is in memory,
the run folders are tiny fakes, and the reviewer's prompt check is a fake client: no model, no sealed file.
"""
import argparse
import copy
import json
import random

import pytest
import yaml

from canary import cli, config, controls, llm, mixer, prereg, separation, skeptic
from canary.saboteur.classes import NotApplicable
from canary.saboteur.transforms import TRANSFORMS, TransformError, sabotage
from tests.rq4_fakes import FakeLedger, no_sealed_reads  # noqa: F401 (a fixture)
from tests.test_mixer import POOL

BANK, B09 = 18, 2


class FakeJob:
    def __init__(self, script):
        self.blinded = type("Blinded", (), {"script": script})()


class FakeClient:
    """Only what the prompt check needs: the role's task and a size limit."""

    def __init__(self, limit=10_000):
        self.cfg, self.limit = config.load_yaml("models.yaml"), limit

    def num_ctx(self, role):
        return 1

    def _check_prompt_size(self, prompt, system, num_ctx=None, role=None):
        if len(prompt) + len(system or "") > self.limit:
            raise llm.LLMError("too large", llm.KIND_PROMPT_TOO_LARGE)


def config_for(base):
    run_config = prereg.to_run_config(base["prereg"])
    return {"dataset": run_config["dataset"], "metric": "f1", "seeds": [1], "test_size": 0.25,
            "control": run_config["control"], "treatment": run_config["treatment"]}


@pytest.fixture
def gate_world(tmp_path, monkeypatch):
    """18 bank runs over the 4 bases of the fake pool, then 2 rq4-b09 runs; every script one line `x = 1111`."""
    monkeypatch.setattr(separation, "BOOTSTRAP_DRAWS", 60)
    pool_path = tmp_path / "pool.json"
    pool_path.write_text(json.dumps(POOL), encoding="utf-8")
    monkeypatch.setattr(cli, "RQ4_B09_POOL", pool_path)
    monkeypatch.setattr(cli, "RQ4_GATE_PATH", tmp_path / "rq4" / "b09_gate.json")
    monkeypatch.setattr(cli, "RQ4_BANK_RUNS", BANK)
    monkeypatch.setattr(cli, "RQ4_B09_RUNS", B09)
    scripts = {}
    monkeypatch.setattr(skeptic, "_prepare", lambda entry, lock, runs_dir: FakeJob(scripts[entry.payload["run_id"]]))
    from canary import review_tasks
    monkeypatch.setattr(review_tasks, "build", lambda task, blinded, bugs, order: ("s", blinded.script, {}))
    led = FakeLedger()
    led.pad(10)
    runs = tmp_path / "runs"

    def add(run_id, base_number, script, results=True):
        led.add_run(run_id, results)
        folder = runs / run_id
        folder.mkdir(parents=True)
        (folder / "config.yaml").write_text(yaml.safe_dump(config_for(POOL["bases"][base_number]), sort_keys=False),
                                            encoding="utf-8")
        scripts[run_id] = script

    for n in range(BANK):
        add(f"rbk{n}", n % 4, "x = 1111\n" * 3)
    monkeypatch.setattr(cli, "RQ4_BANK_SEQ", (11, led.head()[0]))
    after = led.head()[0]
    return {"led": led, "runs": runs, "add": add, "after": after, "scripts": scripts, "out": tmp_path / "rq4" /
            "b09_gate.json", "tmp": tmp_path}


def add_b09(world, script="x = 1111\n" * 3):
    for n in range(B09):
        world["add"](f"rbz{n}", n, script)


def gate(world, client=None, **changes):
    args = argparse.Namespace(**{"dry": False, "after": world["after"], **changes})
    return cli.cmd_b09_gate(args, world["led"], client or FakeClient(), world["runs"])


def test_one_size_passes_and_the_result_is_written_once_aggregate_only(gate_world, capsys, no_sealed_reads):
    add_b09(gate_world)
    assert gate(gate_world) == 0
    out = capsys.readouterr().out
    assert "PASSED" in out and "0 too large of 20" in out
    text = gate_world["out"].read_text(encoding="utf-8")
    result = json.loads(text)
    assert result["passes"] and result["groups"]["rq4-bank-1"] == {"ran": 18, "measured": 18,
                                                                   "left_out_without_results": 0}
    assert result["features"]["line_count"]["auc"] == 0.5 and result["features"]["line_count"]["gating"]
    assert "rbk" not in text and "rbz" not in text and "\r" not in text  # no run ID; LF bytes
    assert gate(gate_world) == 2 and gate_world["out"].read_text(encoding="utf-8") == text  # written once
    assert "written once" in capsys.readouterr().out


def test_a_line_cue_fails_the_gate_and_drops_rq4_b09(gate_world, capsys):
    add_b09(gate_world, "x = 1111\n" * 6)
    assert gate(gate_world) == 1
    assert "rq4-b09 is dropped as a whole" in capsys.readouterr().out
    result = json.loads(gate_world["out"].read_text(encoding="utf-8"))
    assert not result["passes"] and not result["features"]["line_count"]["contains_half"]


def test_statement_count_and_helper_chars_never_gate(gate_world, capsys):
    add_b09(gate_world, "x=1;y=22\n" * 3)  # same lines and characters, twice the statements
    assert gate(gate_world) == 0
    result = json.loads(gate_world["out"].read_text(encoding="utf-8"))
    assert result["features"]["statement_count"]["auc"] == 1.0 and not result["features"]["statement_count"]["gating"]
    assert result["features"]["helper_chars"]["missing"] == 20  # these fake scripts have no padding helper


def test_a_prompt_too_large_fails_the_gate(gate_world, capsys):
    add_b09(gate_world)
    assert gate(gate_world, FakeClient(limit=10)) == 1
    assert "20 too large of 20" in capsys.readouterr().out


def test_runs_without_results_are_left_out_and_counted(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(separation, "BOOTSTRAP_DRAWS", 60)
    # The bank's last run crashed: 18 ran entries, 17 measured.
    led = FakeLedger()
    led.pad(10)
    world = {"led": led}
    pool_path = tmp_path / "pool.json"
    pool_path.write_text(json.dumps(POOL), encoding="utf-8")
    monkeypatch.setattr(cli, "RQ4_B09_POOL", pool_path)
    monkeypatch.setattr(cli, "RQ4_GATE_PATH", tmp_path / "b09_gate.json")
    monkeypatch.setattr(cli, "RQ4_BANK_RUNS", BANK)
    monkeypatch.setattr(cli, "RQ4_B09_RUNS", B09)
    monkeypatch.setattr(skeptic, "_prepare", lambda entry, lock, runs_dir: FakeJob("x = 1111\n"))
    from canary import review_tasks
    monkeypatch.setattr(review_tasks, "build", lambda task, blinded, bugs, order: ("s", blinded.script, {}))
    runs = tmp_path / "runs"
    for n in range(BANK + B09):
        run_id = f"r{n}"
        led.add_run(run_id, results=n != BANK - 1)
        (runs / run_id).mkdir(parents=True)
        (runs / run_id / "config.yaml").write_text(yaml.safe_dump(config_for(POOL["bases"][n % 4])), encoding="utf-8")
        if n == BANK - 1:
            monkeypatch.setattr(cli, "RQ4_BANK_SEQ", (11, led.head()[0]))
            world["after"] = led.head()[0]
    args = argparse.Namespace(dry=False, after=world["after"])
    assert cli.cmd_b09_gate(args, led, FakeClient(), runs) == 0
    assert "17 of 18 bank runs measured" in capsys.readouterr().out
    result = json.loads((tmp_path / "b09_gate.json").read_text(encoding="utf-8"))
    assert result["groups"]["rq4-bank-1"]["left_out_without_results"] == 1


def test_wrong_counts_and_unknown_bases_are_refused_and_nothing_is_written(gate_world, capsys, monkeypatch):
    add_b09(gate_world)
    gate_world["led"].add_run("late")
    assert gate(gate_world) == 2  # 3 rq4-b09 runs follow N
    assert "3 ran entries follow" in capsys.readouterr().out and not gate_world["out"].exists()
    monkeypatch.setattr(cli, "RQ4_BANK_RUNS", BANK + 1)
    assert gate(gate_world) == 2 and "not exactly 19" in capsys.readouterr().out
    monkeypatch.setattr(cli, "RQ4_BANK_RUNS", BANK)
    other = copy.deepcopy(POOL)
    other["bases"] = other["bases"][:2]  # the bank uses 4 bases: two of them now match none
    cli.RQ4_B09_POOL.write_text(json.dumps(other), encoding="utf-8")
    assert gate(gate_world) == 2 and "match no base" in capsys.readouterr().out
    other["bases"] = [POOL["bases"][0], POOL["bases"][0]]
    cli.RQ4_B09_POOL.write_text(json.dumps(other), encoding="utf-8")
    assert gate(gate_world) == 2 and "share a dataset and treatment model" in capsys.readouterr().out
    assert not gate_world["out"].exists()


def dry_rows(lines, n=40, base_count=4):
    return [{"base": f"pool:{i % base_count}", "buggy": True, "line_count": lines, "char_count": 9 * lines,
             "statement_count": lines, "helper_statements": 3, "helper_chars": 99} for i in range(n)]


@pytest.mark.parametrize("rows, code, words", [(dry_rows(3), 0, "PASSED"), (dry_rows(6), 1, "Stop before any build"),
                                                (dry_rows(3, n=39), 1, "Stop before any build")])
def test_the_dry_check_prints_only_and_writes_nothing(gate_world, monkeypatch, capsys, rows, code, words):
    monkeypatch.setattr(cli, "rq4_b09_plan", lambda: {"slots": [{}] * 40})
    monkeypatch.setattr(mixer, "dry_rows", lambda plan: rows)
    assert gate(gate_world, dry=True, after=None) == code
    assert words in capsys.readouterr().out
    assert not gate_world["out"].exists() and not gate_world["out"].parent.exists()


def test_the_dry_check_opens_no_sealed_file(gate_world, monkeypatch, no_sealed_reads):
    """The real in-memory plan from the (fake) pool; only the script rendering is replaced, to stay fast."""
    target = cli.plan_variants("x", cli.RQ4_B09_VARIANTS, POOL, 1123, "skeptic_d")["length_target"]
    monkeypatch.setattr(cli, "RQ4_B09_TARGET", target)
    monkeypatch.setattr(mixer, "dry_rows", lambda plan: dry_rows(3, n=len(plan["slots"])))
    assert gate(gate_world, dry=True, after=None) == 0


def test_dry_or_after_is_required(gate_world, capsys):
    assert gate(gate_world, dry=True) == 2 and gate(gate_world, after=None) == 2


@pytest.mark.slow  # renders and sabotages a script per variant: about 0.5 s
def test_no_bug_changes_the_dataset_or_the_treatment_model():
    """Amendment 3 item 3 (b): a run's base is found from these two fields, so all 20 variants must keep them."""
    checked = set()
    for bug, tier in sorted(TRANSFORMS):
        for base in POOL["bases"]:
            clone = controls.clone_config(prereg.to_run_config(base["prereg"]), random.Random(1))
            try:
                changed = sabotage(clone, bug, tier, measure=False).config
            except (NotApplicable, TransformError):
                continue
            assert changed["dataset"] == clone["dataset"]
            assert changed["treatment"]["model"] == clone["treatment"]["model"]
            checked.add((bug, tier))
            break
    assert checked == set(TRANSFORMS)


@pytest.mark.parametrize("count", [39, 41])
def test_the_post_build_gate_still_refuses_a_count_other_than_40(gate_world, monkeypatch, capsys, count):
    """Section 17 item 7: b09-gate --after keeps "exactly 40 ran entries after N"."""
    monkeypatch.setattr(cli, "RQ4_B09_RUNS", 40)
    for n in range(count):
        gate_world["led"].add_run(f"rbz{n}")
    assert gate(gate_world) == 2
    assert f"{count} ran entries follow" in capsys.readouterr().out and not gate_world["out"].exists()
