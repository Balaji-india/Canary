"""Row 10 B2 part 3: the sentinel's pass label and per-call limit, and `open-epoch`.

docs/plans/mission_4_2_hidden_truth.md section 13 items 7 and 8, section 16 items 1 and 9. A fake ledger and fake
reviewer: no model, no cloud call, no sealed file.
"""
import argparse
import json

import pytest

from canary import cli, ledger, llm, mixer, skeptic
from tests.rq4_fakes import FakeLedger, no_sealed_reads  # noqa: F401 (a fixture)

SAMPLE = {f"run-{n:02d}" for n in range(20)}


class FakeClient:
    cfg = {"roles": {}}

    def release(self):
        pass


@pytest.fixture
def sentinel(tmp_path, monkeypatch):
    """20 audited runs, a reviewer that answers (or fails on the runs listed in `fail`) and the 2026-11-12 file."""
    led = FakeLedger()
    for run_id in sorted(SAMPLE):
        led.append(f"h-{run_id}", ledger.AUDITED, {"run_id": run_id, "role": "skeptic_d", "audit": {}})
    monkeypatch.setattr(cli, "repeat_sample", lambda table, led, batch, n, seed: set(SAMPLE))
    monkeypatch.setattr(mixer, "reviewer_roles", lambda cfg, reviewer, led, sample: ["skeptic_d"])
    asked, fail = [], set()

    def fake_rescore(client, led, role, run_ids, runs_dir, done, on_record, epoch=None):
        for run_id in sorted(set(run_ids) - done):
            asked.append(run_id)
            if run_id in fail:
                on_record({"role": role, "run_id": run_id, "outcome": "call_failed", "retry": True})
                break
            on_record({"role": role, "run_id": run_id, "outcome": "matched"})

    monkeypatch.setattr(skeptic, "rescore", fake_rescore)
    old = tmp_path / "ceiling-ext.repeat.jsonl"
    old.write_text('{"role": "skeptic_d", "run_id": "run-00", "outcome": "matched"}\n', encoding="utf-8")
    return {"led": led, "asked": asked, "fail": fail, "dir": tmp_path, "old": old}


def sentinel_call(world, pass_label, limit=None):
    return cli.repeat_pass(FakeClient(), world["led"], None, "ceiling-ext", "skeptic_d", 20, 1112, world["dir"],
                           pass_label=pass_label, limit=limit)


def records(world, pass_label):
    return mixer.read_rescores("ceiling-ext", world["dir"], cli.sentinel_kind(pass_label))


def test_a_pass_has_its_own_file_and_label_and_never_touches_the_old_repeat_file(sentinel, monkeypatch):
    before = sentinel["old"].read_bytes()
    kinds = []
    real = mixer.read_rescores
    monkeypatch.setattr(mixer, "read_rescores", lambda batch, directory, kind="": kinds.append(kind) or
                        real(batch, directory, kind))
    sentinel_call(sentinel, "opening")
    assert kinds == ["sentinel-opening"] and sentinel["old"].read_bytes() == before
    found = records(sentinel, "opening")
    assert len(found) == 20 and {r["pass"] for r in found} == {"opening"}  # run-00 counted, though the old file has it
    assert (sentinel["dir"] / "ceiling-ext.sentinel-opening.jsonl").exists()


def test_the_limit_asks_at_most_n_runs_per_call_in_sorted_order(sentinel):
    sentinel_call(sentinel, "opening", limit=10)
    assert sentinel["asked"] == sorted(SAMPLE)[:10]
    sentinel_call(sentinel, "opening", limit=10)
    assert sentinel["asked"] == sorted(SAMPLE)
    sentinel_call(sentinel, "opening", limit=10)
    assert len(sentinel["asked"]) == 20 and len(records(sentinel, "opening")) == 20  # nothing asked twice


def test_a_failed_call_is_not_stored_and_is_asked_again(sentinel):
    sentinel["fail"].add("run-03")
    counts = sentinel_call(sentinel, "opening", limit=10)
    assert counts["skeptic_d"] == {"matched": 3, "call_failed": 1} and len(records(sentinel, "opening")) == 3
    sentinel["fail"].clear()
    sentinel_call(sentinel, "opening", limit=10)
    assert sentinel["asked"][4:] == sorted(SAMPLE)[3:13] and len(records(sentinel, "opening")) == 13


def test_the_closing_pass_does_not_count_opening_records_as_done(sentinel):
    sentinel_call(sentinel, "opening")
    sentinel_call(sentinel, "closing", limit=20)
    assert len(records(sentinel, "closing")) == 20 and {r["pass"] for r in records(sentinel, "closing")} == {"closing"}


def rescore_args(**changes):
    args = dict(batch="ceiling-ext", reviewer="skeptic_d", sample=20, seed=1112, fresh=False, pass_label="opening",
                limit=10)
    return argparse.Namespace(**{**args, **changes})


@pytest.mark.parametrize("change", [dict(sample=None), dict(pass_label=None), dict(seed=1113), dict(sample=19),
                                    dict(batch="task-dev-2"), dict(reviewer="skeptic_a"), dict(limit=0)])
def test_rescore_refuses_a_sentinel_outside_the_fixed_set_before_opening_anything(change, monkeypatch, capsys):
    monkeypatch.setattr(llm, "LLM", lambda *a, **k: pytest.fail("opened a client"))
    assert cli.cmd_rescore(rescore_args(**change)) == 2 and "Refused" in capsys.readouterr().out


def test_without_pass_or_limit_the_old_paths_are_unchanged():
    assert cli.sentinel_problem("ceiling-ext", "skeptic_d", 20, 1112, None, None) is None
    assert cli.sentinel_problem("task-dev-1", "skeptic_a", None, 0, None, None) is None


# ---- open-epoch ----------------------------------------------------------------------------------------------------

IDENTITY = {"kind": "llm", "provider": "groq", "model": "openai/gpt-oss-120b", "temperature": 0.0, "task": "baseline"}


@pytest.fixture
def epoch_world(tmp_path, monkeypatch):
    led = FakeLedger()
    first = ledger.EpochPlan("skeptic_d", "skeptic_d-e1", 1, True, IDENTITY, None, None, "first epoch", "not_needed")
    ledger.open_epoch(led, first, "server-a")
    monkeypatch.setattr(skeptic, "llm_identity", lambda client, role: dict(IDENTITY))
    log = tmp_path / "identity.jsonl"
    return {"led": led, "log": log}


def stop_line(world, **changes):
    line = {"time": "t", "role": "skeptic_d", "epoch": "skeptic_d-e1", "expected": "server-a", "seen": "server-b",
            "why": "the server model differs", **changes}
    with world["log"].open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(line, sort_keys=True) + "\n")


def open_epoch(world, **changes):
    args = argparse.Namespace(**{"role": "skeptic_d", "server_model": "server-b", "reason": "provider update",
                                 **changes})
    return cli.cmd_open_epoch(args, world["led"], object(), world["log"])


def test_open_epoch_records_the_next_epoch_with_the_seen_server_model(epoch_world, capsys, no_sealed_reads):
    stop_line(epoch_world)
    assert open_epoch(epoch_world) == 0
    second = ledger.epoch_records(epoch_world["led"], "skeptic_d")[-1]
    assert (second["epoch"], second["n"], second["previous"], second["model_identity"]) == ("skeptic_d-e2", 2,
                                                                                            "skeptic_d-e1", "server-b")
    assert second["identity"] == IDENTITY and second["reason"]["server_model_changed"] == ["server-a", "server-b"]
    assert second["reason"]["note"] == "provider update"
    plan = ledger.current_epoch(epoch_world["led"], "skeptic_d", IDENTITY)
    assert (plan.epoch, plan.is_new, plan.model_identity) == ("skeptic_d-e2", False, "server-b")  # reviews resume in e2
    assert open_epoch(epoch_world) == 2  # the same line again: it names e1, no longer the current epoch
    stop_line(epoch_world, epoch="skeptic_d-e2", expected="server-b", seen="server-c")
    assert open_epoch(epoch_world, server_model="server-c") == 0  # a later change: e3 the same way
    assert ledger.epoch_records(epoch_world["led"], "skeptic_d")[-1]["epoch"] == "skeptic_d-e3"


@pytest.mark.parametrize("line, args", [
    (dict(), dict(role="skeptic_a")), (dict(), dict(server_model="  ")), (dict(), dict(reason="")),
    (dict(role="skeptic_c"), dict()), (dict(epoch="skeptic_d-e2"), dict()),
    (dict(why="the reply names no server model"), dict()), (dict(expected="server-x"), dict()),
    (dict(seen=None), dict()), (dict(seen="server-c"), dict()), (None, dict())])
def test_open_epoch_refuses_everything_else_and_writes_nothing(epoch_world, line, args, capsys):
    if line is not None:
        stop_line(epoch_world, **line)
    assert open_epoch(epoch_world, **args) == 2 and "Refused" in capsys.readouterr().out
    assert len(ledger.epoch_records(epoch_world["led"], "skeptic_d")) == 1


def test_open_epoch_refuses_changed_requested_fields_and_a_role_without_an_epoch(epoch_world, monkeypatch, capsys):
    stop_line(epoch_world)
    monkeypatch.setattr(skeptic, "llm_identity", lambda client, role: {**IDENTITY, "task": "checklist"})
    assert open_epoch(epoch_world) == 2 and "declared change" in capsys.readouterr().out
    assert open_epoch({**epoch_world, "led": FakeLedger()}) == 2 and "no recorded epoch" in capsys.readouterr().out
