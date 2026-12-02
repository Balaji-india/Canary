"""Row 10 B2 part 1: `calibrate --variants` (the rq4-b09 planner) and the seed collision check.

docs/plans/mission_4_2_hidden_truth.md section 13 items 2 and 3 (a), section 14 item 1, section 16 items 4 and 6.
The planner runs for real on the fake pool of tests/test_mixer.py; nothing runs an experiment or a model.
"""
import argparse
import copy
import hashlib
import json
import random

import pytest
import yaml

from canary import cli, mixer, padding, prereg, sealed
from canary.saboteur.transforms import TRANSFORMS
from tests.rq4_fakes import FakeLedger, no_sealed_reads  # noqa: F401 (a fixture)
from tests.test_mixer import POOL

CELLS = [("B06", "subtle"), ("B09", "obvious"), ("B09", "subtle")]


@pytest.fixture(scope="module")
def planned():
    return cli.plan_variants("rq4-b09", cli.RQ4_B09_VARIANTS, POOL, 1123, "skeptic_d")


def fixed_pool():
    """POOL with fixed seeds: lock() draws fresh seeds, and they reach the plan's bases and its length target."""
    pool = copy.deepcopy(POOL)
    for number, base in enumerate(pool["bases"]):
        base["prereg"]["seeds"] = [11 + number, 222 + number, 3333 + number]
    return pool


def test_parse_variants_reads_the_composition_and_refuses_bad_text():
    assert cli.parse_variants("B06:subtle=10,B09:obvious=15, B09:subtle=15") == cli.RQ4_B09_VARIANTS
    for bad in ("B11:subtle=1", "B06:subtle=0", "B06:subtle=x", "B06:subtle=1,B06:subtle=2", "B06=3"):
        with pytest.raises(ValueError):
            cli.parse_variants(bad)


def test_the_same_seed_gives_the_same_plan_and_another_seed_another(planned):
    again = cli.plan_variants("rq4-b09", cli.RQ4_B09_VARIANTS, POOL, 1123, "skeptic_d")
    assert again["slots"] == planned["slots"]
    assert cli.plan_variants("rq4-b09", cli.RQ4_B09_VARIANTS, POOL, 1122, "skeptic_d")["slots"] != planned["slots"]
    cells = [(s["bug_id"], s["tier"]) for s in planned["slots"]]
    assert {c: cells.count(c) for c in set(cells)} == cli.RQ4_B09_VARIANTS
    assert [s["slot"] for s in planned["slots"]] == list(range(40))
    assert all(s["run_type"] == sealed.CANARY_MEASURE and "decoy" not in s for s in planned["slots"])
    assert planned["variants_only"] and planned["split"] == {sealed.CANARY_MEASURE: 40, sealed.CONTROL: 0,
                                                             sealed.SHAM: 0}


def test_the_slot_order_is_not_grouped_by_variant(planned):
    cells = [(s["bug_id"], s["tier"]) for s in planned["slots"]]
    changes = sum(a != b for a, b in zip(cells, cells[1:]))
    assert changes > len(CELLS) - 1  # grouped by variant would change exactly twice
    assert len(set(cells[:10])) > 1 and len(set(cells[-10:])) > 1  # B06 subtle does not fill a block


def test_the_planner_equals_a_hand_run_of_plan_batchs_steps(planned):
    """One generator, in plan_batch's order: each cell's usable bases shuffled once, rotated per slot, then the slot
    shuffle, then numbering (correction 1 item 1; canary/mixer.py:164, 178-195)."""
    rng = random.Random(1123)
    slots = []
    for bug, tier in CELLS:  # sorted(TRANSFORMS) order of the three cells
        usable = [i for i, base in enumerate(POOL["bases"]) if mixer._usable(sealed.CANARY_MEASURE, bug, tier, base)]
        rng.shuffle(usable)
        for k in range(cli.RQ4_B09_VARIANTS[(bug, tier)]):
            slots.append({"run_type": sealed.CANARY_MEASURE, "bug_id": bug, "tier": tier,
                          "candidates": [usable[(k + o) % len(usable)] for o in range(len(usable))]})
    rng.shuffle(slots)
    for number, slot in enumerate(slots):
        slot["slot"] = number
    assert planned["slots"] == slots
    assert [c for c in sorted(TRANSFORMS) if c in cli.RQ4_B09_VARIANTS] == CELLS


def test_every_slot_has_exactly_the_bases_mixer_usable_accepts_in_rotation(planned):
    """Amendment 3 item 3 (a): built exactly like the bank."""
    for bug, tier in CELLS:
        usable = {i for i, base in enumerate(POOL["bases"]) if mixer._usable(sealed.CANARY_MEASURE, bug, tier, base)}
        lists = [s["candidates"] for s in planned["slots"] if (s["bug_id"], s["tier"]) == (bug, tier)]
        assert all(set(c) == usable and len(c) == len(usable) for c in lists)
        firsts = sorted(c[0] for c in lists)
        assert {firsts.count(i) for i in usable} <= {len(lists) // len(usable), -(-len(lists) // len(usable))}


def test_the_padder_is_mixers_with_the_plans_seed_and_target(planned):
    target = padding.batch_target([prereg.to_run_config(b["prereg"]) for b in POOL["bases"]])
    assert planned["length_match"] and planned["length_target"] == {"lines": target.lines, "chars": target.chars}
    slot = planned["slots"][7]
    padder = mixer._padder(planned, slot, 1)
    assert (padder.target.lines, padder.target.chars) == (target.lines, target.chars)
    assert padder.rng.random() == random.Random(f"1123:{slot['slot']}:1:pad").random()


def test_slots_run_through_execute_slot_unchanged_and_the_labelled_gate_is_skipped(planned, tmp_path, monkeypatch):
    seen = []
    monkeypatch.setattr(mixer, "execute_slot", lambda slot, plan, led, table, runs, twins: seen.append(
        (slot["slot"], plan is planned)) or True)
    monkeypatch.setattr(mixer, "batch_length_check", lambda *a, **k: pytest.fail("labelled gate ran"))
    table = type("T", (), {"all": lambda self: []})()
    log = tmp_path / "campaign.log"
    outcome = cli.run_without_audit(None, planned, FakeLedger(), table, tmp_path / "runs", tmp_path / "twins",
                                    tmp_path / "plans", log)
    assert seen == [(n, True) for n in range(40)] and outcome == {"ran": 40, "skipped": 0, "length_check": None}
    assert "labelled length gate skipped (variants-only plan" in log.read_text(encoding="utf-8")


def test_plan_batchs_default_output_stays_byte_identical():
    """Amendment 3 item 3 (a): mixer.plan_batch is not changed. Golden SHA-256 taken at row 10 B2 (2026-11-30)."""
    plan = mixer.plan_batch("b", 30, fixed_pool(), 1)
    digest = hashlib.sha256(json.dumps(plan, indent=1).encode("utf-8")).hexdigest()
    assert digest == "ebd5f1a9080b7c5b098d6b1044ce898f0f504913e425d102eedf34a5590c3d46"


@pytest.mark.slow  # reads data/calibration/pool-3m.json (18 bases): about 0.3 s
def test_the_real_pool_gives_the_banks_target_and_the_composition():
    plan = cli.rq4_b09_plan()
    assert plan["length_target"] == {"lines": 112, "chars": 6155} and plan["seed"] == 1123 and plan["no_audit"]
    cells = [(s["bug_id"], s["tier"]) for s in plan["slots"]]
    assert {c: cells.count(c) for c in set(cells)} == cli.RQ4_B09_VARIANTS and plan["role"] == "skeptic_d"


# ---- calibrate --variants --------------------------------------------------------------------------------------

def variants_args(**changes):
    args = dict(batch="rq4-b09", runs=None, resume=False, pool="pool.json", role="skeptic_d", seed=1123,
                no_audit=True, variants="B06:subtle=10,B09:obvious=15,B09:subtle=15")
    return argparse.Namespace(**{**args, **changes})


@pytest.fixture
def variants_world(tmp_path, monkeypatch):
    pool_path = tmp_path / "pool.json"
    pool_path.write_text(json.dumps(POOL), encoding="utf-8")
    monkeypatch.setattr(cli, "RQ4_B09_POOL", pool_path)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(cli.sandbox, "RUNS_DIR", tmp_path / "runs")
    (tmp_path / "runs").mkdir()
    return {"path": tmp_path / "plans" / "rq4-b09.json", "led": FakeLedger(), "tmp": tmp_path}


def calibrate(world, args):
    return cli.calibrate_variants(args, None, world["led"], None, world["path"])


@pytest.mark.parametrize("change", [dict(batch="other"), dict(seed=1122), dict(seed=None), dict(pool="other.json"),
                                    dict(role="skeptic_a"), dict(no_audit=False), dict(runs=41), dict(resume=True),
                                    dict(variants="B06:subtle=10,B09:obvious=15"), dict(variants="B06:subtle=x")])
def test_calibrate_variants_refuses_every_other_argument_and_writes_nothing(variants_world, change, capsys,
                                                                            monkeypatch):
    monkeypatch.setattr(cli, "rq4_b09_plan", lambda: pytest.fail("planned after a refusal"))
    assert calibrate(variants_world, variants_args(**change)) == 2
    assert "[REFUSED]" in capsys.readouterr().out and not variants_world["path"].exists()


def test_a_target_other_than_the_banks_is_refused_and_nothing_is_written(variants_world, capsys, monkeypatch):
    monkeypatch.setattr(cli, "cmd_b09_gate", lambda *a, **k: 0)  # the dry gate passes (its own tests: test_rq4_gate)
    monkeypatch.setattr(cli, "run_without_audit", lambda *a, **k: pytest.fail("built"))
    assert calibrate(variants_world, variants_args()) == 2  # the fake pool's target is not 112 / 6155
    assert "not the bank's 112 and 6155" in capsys.readouterr().out and not variants_world["path"].exists()


def test_calibrate_variants_prints_the_ledger_length_before_the_first_slot(variants_world, capsys, monkeypatch):
    monkeypatch.setattr(cli, "RQ4_B09_TARGET", cli.plan_variants("x", cli.RQ4_B09_VARIANTS, POOL, 1123,
                                                                 "skeptic_d")["length_target"])
    variants_world["led"].pad(7)
    order, dry = [], []
    monkeypatch.setattr(cli, "cmd_b09_gate", lambda args, led, client, runs: dry.append(args) or print("DRY GATE") or 0)
    monkeypatch.setattr(cli, "run_without_audit", lambda client, plan, led, table: order.append(
        capsys.readouterr().out) or {"ran": 40, "skipped": 0, "length_check": None})
    assert calibrate(variants_world, variants_args()) == 0
    assert "Pre-build seed collision check: " in order[0] and "Ledger length before the build: 7" in order[0]
    assert order[0].index("DRY GATE") < order[0].index("Pre-build seed collision check")  # dry gate, then the check
    assert [(a.dry, a.after) for a in dry] == [(True, None)]
    plan = json.loads(variants_world["path"].read_text(encoding="utf-8"))
    assert plan["variants_only"] and plan["no_audit"] and plan["seed"] == 1123 and plan["pool"] == "pool.json"


@pytest.mark.parametrize("code", [1, 2])
def test_a_dry_gate_that_does_not_pass_stops_the_build_and_nothing_is_written(variants_world, capsys, monkeypatch,
                                                                              code):
    """Amendment 3 item 3 (b): a dry check, then the build; a dry fail stops before any build (1 failed, 2 refused)."""
    monkeypatch.setattr(cli, "cmd_b09_gate", lambda *a, **k: code)
    monkeypatch.setattr(cli, "rq4_b09_plan", lambda: pytest.fail("planned after the dry gate"))
    monkeypatch.setattr(cli, "run_without_audit", lambda *a, **k: pytest.fail("built"))
    assert calibrate(variants_world, variants_args()) == code
    assert "the build waits for a dry gate that passes" in capsys.readouterr().out
    assert not variants_world["path"].exists()


@pytest.mark.parametrize("change", [dict(seed=1122), dict(role="skeptic_a"), dict(variants="B09:obvious=40"),
                                    dict(variants=None, runs=40)])
def test_cmd_calibrate_refuses_rq4_b09_before_opening_anything(change, monkeypatch, capsys, tmp_path):
    """No client, ledger, sealed table or backfill before an rq4-b09 refusal."""
    for module, name in ((cli.llm, "LLM"), (cli.ledger, "Ledger"), (cli.sealed, "SealedTable"),
                         (cli.scientist, "seal_unsealed_runs_as_real")):
        monkeypatch.setattr(module, name, lambda *a, **k: pytest.fail("opened before the refusal"))
    monkeypatch.setattr(cli.mixer, "plan_path", lambda batch: tmp_path / f"{batch}.json")
    assert cli.cmd_calibrate(variants_args(**change)) == 2
    assert "REFUSED" in capsys.readouterr().out.upper()


def test_the_pre_build_check_opens_no_sealed_file(planned, tmp_path, monkeypatch, no_sealed_reads):
    monkeypatch.setattr(cli, "rq4_b09_plan", lambda: planned)
    write_config(tmp_path, "old-1", [1, 2, 3])
    assert cli.cmd_seed_collision(collision_args(dry=True), runs_dir=tmp_path) == 0


def test_plain_calibrate_of_rq4_b09_is_refused_without_variants(monkeypatch, capsys):
    monkeypatch.setattr(cli.llm, "LLM", lambda: None)
    monkeypatch.setattr(cli.ledger, "Ledger", lambda: None)
    monkeypatch.setattr(cli.sealed, "SealedTable", lambda: None)
    monkeypatch.setattr(cli.scientist, "seal_unsealed_runs_as_real", lambda led, table: None)
    args = variants_args(variants=None, runs=40)
    assert cli.cmd_calibrate(args) == 2 and "planned only with --variants" in capsys.readouterr().out


# ---- the seed collision check -------------------------------------------------------------------------------------

def write_config(runs, run_id, seeds, dataset="wine"):
    config = {"dataset": dataset, "metric": "f1", "seeds": list(seeds), "test_size": 0.25,
              "control": {"model": "knn", "params": {"n_neighbors": 5}, "preprocessing": []},
              "treatment": {"model": "knn", "params": {"n_neighbors": 9}, "preprocessing": ["standard_scaler"]}}
    folder = runs / run_id
    folder.mkdir(parents=True)
    # Exactly as codegen.prepare_run writes it.
    (folder / "config.yaml").write_text(yaml.safe_dump(config, sort_keys=False), encoding="utf-8")


def test_seeds_are_read_from_the_text_codegen_writes(tmp_path):
    write_config(tmp_path, "a", [5, 123456, 88])
    assert cli.seeds_of_config_text((tmp_path / "a" / "config.yaml").read_text()) == (5, 123456, 88)
    for bad in ("dataset: x\n", "seeds:\n- 1\nseeds:\n- 2\n", "seeds: [1, 2]\n", "seeds:\n- x\n"):
        with pytest.raises(ValueError):
            cli.seeds_of_config_text(bad)


def collision_args(**changes):
    return argparse.Namespace(**{"dry": False, "after": None, **changes})


def test_the_pre_build_check_covers_every_fallback_attempt(planned, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cli, "rq4_b09_plan", lambda: planned)
    lists = cli.planned_seed_lists(planned)
    assert len(lists) == sum(len(s["candidates"]) for s in planned["slots"])
    write_config(tmp_path, "old-1", [1, 2, 3])
    assert cli.cmd_seed_collision(collision_args(dry=True), runs_dir=tmp_path) == 0
    slot = planned["slots"][3]  # its second attempt: only a fallback base would use it
    rng = random.Random(f"1123:{slot['slot']}:1")
    seeds = cli.controls.clone_config(prereg.to_run_config(planned["bases"][slot["candidates"][1]]["prereg"]),
                                      rng)["seeds"]
    write_config(tmp_path, "old-2", seeds)
    assert cli.cmd_seed_collision(collision_args(dry=True), runs_dir=tmp_path) == 1
    assert "stop before the build; nothing is built or written" in capsys.readouterr().out


def b09_world(tmp_path, after=4700):
    led = FakeLedger()
    led.pad(after - 6)
    led.add_run("older")  # runs of other batches before N, with ran entries (section 17 item 2 compares only those)
    led.add_run("older-2")
    for n in range(40):
        led.add_run(f"b09-{n}")
        write_config(tmp_path, f"b09-{n}", [900000 + n, 900100 + n])
    write_config(tmp_path, "older", [7, 8])
    return led


def test_the_post_build_check_excludes_rq4_b09s_own_configs_and_drops_on_a_match(tmp_path, capsys):
    led = b09_world(tmp_path)
    assert cli.cmd_seed_collision(collision_args(after=4700), led, tmp_path) == 0
    assert "40 rq4-b09 run configs against 1 distinct seed lists in 1 other config.yaml" in capsys.readouterr().out
    write_config(tmp_path, "older-2", [900005, 900105])
    assert cli.cmd_seed_collision(collision_args(after=4700), led, tmp_path) == 1
    assert "rq4-b09 is dropped as a whole" in capsys.readouterr().out


def test_the_post_build_check_refuses_unless_exactly_40_runs_follow_n(tmp_path, capsys):
    led = b09_world(tmp_path)
    first_ran = next(e.seq for e in led.entries(cli.ledger.RAN) if e.payload["run_id"] == "b09-0")
    assert cli.cmd_seed_collision(collision_args(after=first_ran), led, tmp_path) == 2  # 39 follow
    assert "39 ran entries follow" in capsys.readouterr().out
    assert cli.cmd_seed_collision(collision_args(after=4600), led, tmp_path) == 2  # inside the bank's range
    led.add_run("late")
    assert cli.cmd_seed_collision(collision_args(after=4700), led, tmp_path) == 2  # 41 follow
    assert "41 ran entries follow" in capsys.readouterr().out
    assert cli.cmd_seed_collision(collision_args(), led, tmp_path) == 2  # neither --dry nor --after


def test_the_collision_check_parses_no_yaml_and_prints_counts_only(tmp_path, capsys, monkeypatch, no_sealed_reads):
    led = b09_world(tmp_path)
    monkeypatch.setattr(yaml, "safe_load", lambda *a, **k: pytest.fail("a YAML parser read a config"))
    monkeypatch.setattr(yaml, "load", lambda *a, **k: pytest.fail("a YAML parser read a config"))
    assert cli.cmd_seed_collision(collision_args(after=4700), led, tmp_path) == 0
    out = capsys.readouterr().out
    for value in ("9000", "9001", "wine", "knn", "f1", "n_neighbors", "b09-"):
        assert value not in out  # no seed, no other field, no run ID


# ---- section 17 item 2: folders without a ran entry (post-build only) ----------------------------------------------

def test_an_orphan_with_an_rq4_b09_runs_seeds_does_not_drop_it(tmp_path, capsys, no_sealed_reads):
    """The folder of a slot killed before its ran entry; the resume ran the slot again with the same seeds."""
    led = b09_world(tmp_path)
    write_config(tmp_path, "5f0c-orphan", [900007, 900107])  # b09-7's seed list, no ran entry
    write_config(tmp_path, "other-orphan", [1, 2])
    assert cli.cmd_seed_collision(collision_args(after=4700), led, tmp_path) == 0
    out = capsys.readouterr().out
    assert "against 1 distinct seed lists in 1 other config.yaml files with a ran entry: 0 match(es)" in out
    assert "2 folder(s), 1 of them with an rq4-b09 run's seed list" in out and "PASSED" in out
    for value in ("orphan", "5f0c", "b09-", "older-2", "9000"):
        assert value not in out  # counts only


def test_a_run_with_a_ran_entry_and_an_rq4_b09_runs_seeds_still_drops_it(tmp_path, capsys):
    led = b09_world(tmp_path)
    write_config(tmp_path, "older-2", [900007, 900107])  # older-2 has a ran entry (before N)
    assert cli.cmd_seed_collision(collision_args(after=4700), led, tmp_path) == 1
    out = capsys.readouterr().out
    assert "1 match(es)" in out and "0 folder(s)" in out and "rq4-b09 is dropped as a whole" in out


def test_the_pre_build_check_still_compares_every_config(planned, tmp_path, monkeypatch, capsys):
    """Section 17 item 2 leaves the pre-build check unchanged: it opens no ledger and a folder with no ran entry
    still stops the build."""
    monkeypatch.setattr(cli, "rq4_b09_plan", lambda: planned)
    monkeypatch.setattr(cli.ledger, "Ledger", lambda *a, **k: pytest.fail("the pre-build check opened the ledger"))
    write_config(tmp_path, "orphan", cli.planned_seed_lists(planned)[0])
    assert cli.cmd_seed_collision(collision_args(dry=True), runs_dir=tmp_path) == 1
    assert "Left out" not in capsys.readouterr().out


# ---- section 18 item 2: a folder without a ran entry that cannot be read (post-build only) -------------------------

def cut_off_config(runs, run_id):
    """A config.yaml cut inside codegen's single write: the full text up to the first seed's dash."""
    write_config(runs, run_id, [123, 456])
    path = runs / run_id / "config.yaml"
    text = path.read_text(encoding="utf-8")
    path.write_text(text[:text.index("seeds:\n- ") + len("seeds:\n- ")], encoding="utf-8")
    with pytest.raises(ValueError):
        cli.seeds_of_config_text(path.read_text(encoding="utf-8"))


def empty_config(runs, run_id):
    (runs / run_id).mkdir(parents=True)
    (runs / run_id / "config.yaml").write_text("", encoding="utf-8")


def test_unreadable_orphans_are_counted_and_do_not_stop_the_check(tmp_path, capsys, no_sealed_reads):
    """Section 18 item 2: an orphan with an empty config.yaml and one with a cut-off config.yaml are counted as "left
    out, unreadable" beside section 17 item 2's two counts; the check goes on and passes. Counts only."""
    led = b09_world(tmp_path)
    empty_config(tmp_path, "e5a1-orphan")
    cut_off_config(tmp_path, "c7d2-orphan")
    write_config(tmp_path, "5f0c-orphan", [900007, 900107])  # a readable orphan, b09-7's seed list
    assert cli.cmd_seed_collision(collision_args(after=4700), led, tmp_path) == 0
    out = capsys.readouterr().out
    assert "against 1 distinct seed lists in 1 other config.yaml files with a ran entry: 0 match(es)" in out
    assert "1 folder(s), 1 of them with an rq4-b09 run's seed list" in out
    assert ("left out, unreadable (config.yaml missing, empty or not in codegen's form; section 18 item 2): "
            "2 folder(s), not compared") in out and "PASSED" in out
    for value in ("orphan", "e5a1", "c7d2", "5f0c", "b09-", "older-2", "123", "456"):
        assert value not in out  # no run ID, no folder name, no seed


def test_an_orphan_folder_without_a_config_is_counted_as_unreadable(tmp_path, capsys, no_sealed_reads):
    """A kill between codegen's mkdir and its config write leaves a folder with no config.yaml: it cannot be read, so
    it is counted as unreadable (section 18 item 2, read with its heading "cannot be read")."""
    led = b09_world(tmp_path)
    (tmp_path / "9b3e-orphan").mkdir()
    assert cli.cmd_seed_collision(collision_args(after=4700), led, tmp_path) == 0
    out = capsys.readouterr().out
    assert "0 folder(s), 0 of them" in out and "section 18 item 2): 1 folder(s), not compared" in out


@pytest.mark.parametrize("damage", ["cut", "empty", "missing"])
def test_a_folder_with_a_ran_entry_and_an_unreadable_config_still_refuses(tmp_path, capsys, no_sealed_reads, damage):
    """The folder "older-2" has a ran entry (before N): its config.yaml cut off, empty or missing still refuses the
    whole check."""
    led = b09_world(tmp_path)
    if damage == "cut":
        cut_off_config(tmp_path, "older-2")
    elif damage == "empty":
        empty_config(tmp_path, "older-2")
    else:
        (tmp_path / "older-2").mkdir()
    assert cli.cmd_seed_collision(collision_args(after=4700), led, tmp_path) == 2
    out = capsys.readouterr().out
    assert ("Refused: a config.yaml is missing, unreadable or has no seeds block in the expected form. Nothing "
            "checked.") in out and "older-2" not in out and "PASSED" not in out


def test_an_unreadable_config_of_rq4_b09s_own_runs_still_refuses(tmp_path, capsys, no_sealed_reads):
    led = b09_world(tmp_path)
    (tmp_path / "b09-3" / "config.yaml").write_text("", encoding="utf-8")
    assert cli.cmd_seed_collision(collision_args(after=4700), led, tmp_path) == 2
    assert "Refused: a config.yaml is missing" in capsys.readouterr().out


@pytest.mark.parametrize("damage", ["cut", "empty"])
def test_the_pre_build_check_still_refuses_an_unreadable_config(planned, tmp_path, monkeypatch, capsys, damage,
                                                                no_sealed_reads):
    """Section 18 item 2 leaves the pre-build check unchanged: an unreadable config.yaml in any folder still refuses
    it (fail closed), and it opens no ledger."""
    monkeypatch.setattr(cli, "rq4_b09_plan", lambda: planned)
    monkeypatch.setattr(cli.ledger, "Ledger", lambda *a, **k: pytest.fail("the pre-build check opened the ledger"))
    write_config(tmp_path, "old-1", [1, 2, 3])
    (cut_off_config if damage == "cut" else empty_config)(tmp_path, "orphan")
    assert cli.cmd_seed_collision(collision_args(dry=True), runs_dir=tmp_path) == 2
    out = capsys.readouterr().out
    assert "Refused: a config.yaml is missing" in out and "unreadable (" not in out and "Left out" not in out
