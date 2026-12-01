"""Row 10 B2 part 4: `review-order --write`, `reaudit --order` with `--once-more`, and the `--batch` refusal.

docs/plans/mission_4_2_hidden_truth.md section 14 items 1-3 and 5, section 16 items 2 and 5-8. A fake ledger of 18 bank
runs and 2 rq4-b09 runs (the 9 : 1 rule at small size). The reviewer is a fake `mixer.reaudit` that serves runs as the
real one does (skeptic._waiting, ledger order) and stores replies or failures as scripted: no model, no sealed file.
"""
import argparse
import json

import pytest

from canary import cli, ledger, llm, mixer, skeptic
from tests.rq4_fakes import FakeLedger, no_sealed_reads  # noqa: F401 (a fixture)

BANK, B09 = 18, 2


@pytest.fixture
def order_world(tmp_path, monkeypatch):
    led = FakeLedger()
    led.pad(10)
    for n in range(BANK):
        led.add_run(f"k{n:02d}")
    monkeypatch.setattr(cli, "RQ4_BANK_SEQ", (11, led.head()[0]))
    after = led.head()[0]
    for n in range(B09):
        led.add_run(f"z{n}")
    monkeypatch.setattr(cli, "RQ4_BANK_RUNS", BANK)
    monkeypatch.setattr(cli, "RQ4_B09_RUNS", B09)
    monkeypatch.setattr(cli, "RQ4_ORDER_PATH", tmp_path / "rq4" / "review_order.json")
    monkeypatch.setattr(cli, "RQ4_ONCE_MORE_PATH", tmp_path / "rq4" / "once_more.json")
    monkeypatch.setattr(cli, "RQ4_GATE_PATH", tmp_path / "rq4" / "b09_gate.json")
    runs = tmp_path / "runs"  # the seeds blocks the post-build collision check reads again in review-order
    for n, run_id in enumerate([f"z{n}" for n in range(B09)] + ["k00", "older"]):
        write_seeds(runs, run_id, [700 + n, 800 + n])
    write_gate(tmp_path / "rq4" / "b09_gate.json", True, after)
    script: dict[str, list[str]] = {}
    calls: list[tuple[str, list[str]]] = []

    def fake_reaudit(client, led_, table, batch, role, run_ids=None, class_order=None, runs_dir=None, log_path=None):
        """Serves waiting runs in ledger order. Outcomes: ok, server (a streak failure), other (another failure),
        limit (a stop kind: nothing stored, the call ends). Like audit_pending it stops itself after a chunk of 5
        that ends with 3 or more server failures in a row."""
        assert table is None and run_ids is not None
        calls.append((batch, []))
        report, streak, done = skeptic.AuditReport(), 0, 0
        for entry, _ in skeptic._waiting(led_, role):
            run_id = entry.payload["run_id"]
            if run_id not in run_ids:
                continue
            if not entry.payload.get("results_sha256"):
                led_.append(entry.hypothesis_id, ledger.GRAVEYARD, {"run_id": run_id, "cause": "run failed"})
                continue
            outcome = script[run_id].pop(0) if script.get(run_id) else "ok"
            if outcome == "limit":
                report.stopped = "daily limit"
                return report
            calls[-1][1].append(run_id)
            if outcome == "ok":
                led_.append(entry.hypothesis_id, ledger.AUDITED, {"run_id": run_id, "role": role, "audit": {}})
                streak = 0
            else:
                kind = llm.KIND_TIMEOUT_OR_SERVER if outcome == "server" else "invalid_output"
                led_.append(entry.hypothesis_id, ledger.AUDIT_FAILED, {"run_id": run_id, "role": role, "kind": kind})
                streak = streak + 1 if outcome == "server" else 0
            done += 1
            if done % skeptic.DEFAULT_CHUNK == 0 and streak >= 3:
                report.stopped = f"{streak} server failures in a row"
                return report
        if streak >= 3:
            report.stopped = f"{streak} server failures in a row"
        return report

    monkeypatch.setattr(mixer, "reaudit", fake_reaudit)
    monkeypatch.setattr(mixer, "_log", lambda path, message: print(message))
    return {"led": led, "after": after, "script": script, "calls": calls, "tmp": tmp_path, "runs": runs}


def write_seeds(runs, run_id, seeds):
    """A config.yaml whose seeds block is written as codegen writes it (only that block is read here)."""
    (runs / run_id).mkdir(parents=True, exist_ok=True)
    (runs / run_id / "config.yaml").write_text("dataset: wine\nseeds:\n" + "".join(f"- {s}\n" for s in seeds) +
                                               "test_size: 0.25\n", encoding="utf-8")


def write_gate(path, passes, after):
    """b09_gate.json as cmd_b09_gate writes it, reduced to what review-order reads."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(cli._json_bytes({"ledger": {"bank_seq": [11, 0], "after": after}, "passes": passes}))


def expected_sequence():
    bank, b09 = [f"k{n:02d}" for n in range(BANK)], [f"z{n}" for n in range(B09)]
    return bank[:9] + [b09[0]] + bank[9:] + [b09[1]]


def write_order(world, excluded=False):
    args = argparse.Namespace(write=True, after=world["after"], b09_excluded=excluded)
    return cli.cmd_review_order(args, world["led"], world["runs"])


def walk(world, once_more=False):
    order = cli.load_review_order(cli.RQ4_ORDER_PATH, world["led"], cli.RQ4_BANK_SEQ, BANK, B09)
    return cli.walk_order(object(), world["led"], order, "skeptic_d", once_more, cli.RQ4_ONCE_MORE_PATH,
                          world["tmp"], world["tmp"] / "log")


def asked(world):
    return [run_id for _, runs in world["calls"] for run_id in runs]


def fail(world, run_id, times, kind="invalid_output"):
    for _ in range(times):
        world["led"].append(f"h-{run_id}", ledger.AUDIT_FAILED, {"run_id": run_id, "role": "skeptic_d", "kind": kind})


# ---- the writer ----------------------------------------------------------------------------------------------------

def test_the_writer_matches_a_hand_built_sequence_and_never_rewrites(order_world, capsys, no_sealed_reads):
    assert write_order(order_world) == 0
    raw = cli.RQ4_ORDER_PATH.read_bytes()
    order = json.loads(raw)
    assert [p["run_id"] for p in order["positions"]] == expected_sequence()
    assert [p["position"] for p in order["positions"]] == list(range(20))
    assert [p["batch"] for p in order["positions"]] == ["rq4-bank-1"] * 9 + ["rq4-b09"] + ["rq4-bank-1"] * 9 + ["rq4-b09"]
    assert order["ranges"] == {"rq4-bank-1": {"ledger_seq": list(cli.RQ4_BANK_SEQ), "ran": 18},
                               "rq4-b09": {"after_ledger_length": order_world["after"], "ran": 2}}
    assert b"\r" not in raw and set(order["positions"][0]) == {"position", "run_id", "batch"}  # no run type
    assert write_order(order_world) == 2 and cli.RQ4_ORDER_PATH.read_bytes() == raw  # never rewritten
    assert "written once" in capsys.readouterr().out


def test_the_writer_refuses_wrong_counts(order_world, monkeypatch, capsys):
    order_world["led"].add_run("late")  # 3 runs follow N
    assert write_order(order_world) == 2 and not cli.RQ4_ORDER_PATH.exists()
    monkeypatch.setattr(cli, "RQ4_BANK_RUNS", BANK - 1)
    assert write_order({**order_world, "after": order_world["after"]}) == 2
    assert "Refused" in capsys.readouterr().out and not cli.RQ4_ORDER_PATH.exists()


def test_the_bank_only_case(order_world):
    write_gate(cli.RQ4_GATE_PATH, False, order_world["after"])  # dropped: the post-build gate failed
    assert write_order(order_world, excluded=True) == 0
    order = json.loads(cli.RQ4_ORDER_PATH.read_text(encoding="utf-8"))
    assert [p["run_id"] for p in order["positions"]] == [f"k{n:02d}" for n in range(BANK)]
    assert order["batches"]["rq4-b09"] == "excluded (amendment 3 item 3)" and order["ranges"]["rq4-b09"]["ran"] == 2
    assert walk(order_world) == 0 and asked(order_world) == [f"k{n:02d}" for n in range(BANK)]


# ---- the walk -------------------------------------------------------------------------------------------------------

def test_the_calls_follow_the_sequence_although_the_ledger_has_the_bank_first(order_world, no_sealed_reads, capsys):
    write_order(order_world)
    assert walk(order_world) == 0
    assert asked(order_world) == expected_sequence()
    assert [(b, len(r)) for b, r in order_world["calls"]] == [("rq4-bank-1", 9), ("rq4-b09", 1), ("rq4-bank-1", 9),
                                                              ("rq4-b09", 1)]
    out = capsys.readouterr().out
    assert "rq4-bank-1: 18 answered, 0 failed twice, 0 failed once, 0 not asked, 0 crashed" in out
    assert "next position none" in out and "k0" not in out.split("reaudit --order")[1]  # counts only


def test_after_a_daily_limit_stop_mid_block_the_next_command_continues_at_the_next_position(order_world, capsys):
    write_order(order_world)
    order_world["script"]["k04"] = ["limit"]
    assert walk(order_world) == 1
    assert asked(order_world) == expected_sequence()[:4] and "next position 4" in capsys.readouterr().out
    assert walk(order_world) == 0
    assert asked(order_world) == expected_sequence()  # nothing asked twice, k04 first


def test_runs_with_one_and_two_failure_records_are_both_asked_again_by_the_next_command(order_world):
    write_order(order_world)
    fail(order_world, "k01", 1)
    fail(order_world, "k02", 2)
    assert walk(order_world) == 0
    assert asked(order_world)[:3] == ["k00", "k01", "k02"] and len(asked(order_world)) == 20


def test_server_failures_across_a_stretch_boundary_stop_at_3_in_a_row(order_world, capsys):
    write_order(order_world)
    order_world["script"].update({"k07": ["server"], "k08": ["server"], "z0": ["server"]})
    assert walk(order_world) == 1
    assert asked(order_world) == expected_sequence()[:10]  # k09 never asked
    assert "3 server failures in a row (counted across stretches)" in capsys.readouterr().out


def test_a_crashed_run_goes_to_the_graveyard_once_and_is_labelled_crashed(order_world, capsys):
    order_world["led"]._entries[-1] = ledger.Entry(  # z1's ran entry: no results
        order_world["led"]._entries[-1].seq, "h-z1", ledger.RAN, {"run_id": "z1", "results_sha256": None}, "t", "p", "h")
    write_order(order_world)
    assert walk(order_world) == 0
    assert len(order_world["led"].entries(ledger.GRAVEYARD)) == 1 and "z1" not in asked(order_world)
    assert "rq4-b09: 1 answered, 0 failed twice, 0 failed once, 0 not asked, 1 crashed" in capsys.readouterr().out


def test_a_plain_walk_with_nothing_not_asked_asks_nothing(order_world, capsys):
    write_order(order_world)
    order_world["script"]["k03"] = ["other"]
    assert walk(order_world) == 0
    assert walk(order_world) == 2 and "--once-more" in capsys.readouterr().out
    order_world["calls"].clear()
    order_world["led"].append("h-k03", ledger.AUDITED, {"run_id": "k03", "role": "skeptic_d", "audit": {}})
    assert walk(order_world) == 2 and "nothing is asked again" in capsys.readouterr().out and not order_world["calls"]


# ---- the once-more pass -------------------------------------------------------------------------------------------

def test_once_more_is_refused_while_a_position_is_not_asked(order_world, capsys):
    write_order(order_world)
    assert walk(order_world, once_more=True) == 2 and "not asked yet" in capsys.readouterr().out
    assert not cli.RQ4_ONCE_MORE_PATH.exists()


def test_the_once_more_pass_asks_each_listed_run_once_across_a_stop_then_nothing(order_world, capsys):
    write_order(order_world)
    order_world["script"].update({"k01": ["other"], "k02": ["other", "other"], "z0": ["other"]})
    walk(order_world)  # every position asked once: k01, k02 and z0 failed once
    fail(order_world, "z0", 1)  # z0 now failed twice, so rq4-b09 has no "failed once" run
    fail(order_world, "k05", 1)  # a failure record after a reply: the reply stands
    status, _ = cli.order_status(order_world["led"], "skeptic_d", expected_sequence())
    assert (status["k01"], status["k02"], status["k05"], status["z0"]) == ("failed once", "failed once",
                                                                           "answered", "failed twice")
    order_world["calls"].clear()
    order_world["script"].update({"k01": ["ok"], "k02": ["limit"]})
    assert walk(order_world, once_more=True) == 1  # a daily-limit stop after k01
    listed = json.loads(cli.RQ4_ONCE_MORE_PATH.read_text(encoding="utf-8"))
    assert listed["batches"] == ["rq4-bank-1"]  # rq4-b09 has no "failed once" run, so it takes no part
    assert [(r["run_id"], r["failures_at_start"]) for r in listed["runs"]] == [("k01", 1), ("k02", 1)]
    assert asked(order_world) == ["k01"]
    written = cli.RQ4_ONCE_MORE_PATH.read_bytes()
    order_world["script"]["k02"] = ["other"]
    assert walk(order_world, once_more=True) == 0
    assert asked(order_world) == ["k01", "k02"]  # k01 is not asked twice; z0 is never asked
    assert cli.RQ4_ONCE_MORE_PATH.read_bytes() == written  # written once
    assert walk(order_world, once_more=True) == 0 and asked(order_world) == ["k01", "k02"]
    assert "nothing is asked again" in capsys.readouterr().out
    assert walk(order_world) == 2 and "only --once-more continues it" in capsys.readouterr().out


# ---- refusals ------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("batch", ["rq4-bank-1", "rq4-b09"])
@pytest.mark.parametrize("with_file", [False, True])
def test_reaudit_batch_is_refused_for_both_rq4_batches(order_world, monkeypatch, capsys, batch, with_file):
    if with_file:
        write_order(order_world)
    monkeypatch.setattr(llm, "LLM", lambda *a, **k: pytest.fail("opened a client"))
    args = argparse.Namespace(batch=batch, order=None, once_more=False, role="skeptic_d", position_sample=False, seed=0)
    assert cli.cmd_reaudit(args) == 2 and "--order" in capsys.readouterr().out


def tampered(world, change):
    write_order(world)
    order = json.loads(cli.RQ4_ORDER_PATH.read_text(encoding="utf-8"))
    change(order)
    cli.RQ4_ORDER_PATH.write_bytes(cli._json_bytes(order))


def swap(order):
    order["positions"][0]["run_id"], order["positions"][1]["run_id"] = (order["positions"][1]["run_id"],
                                                                        order["positions"][0]["run_id"])


@pytest.mark.parametrize("change, words", [
    (swap, "differs from the order rebuilt"),
    (lambda o: o["positions"][9].update(batch="tripwire-test-1"), "no LLM may review"),
    (lambda o: o["positions"][9].update(batch="ceiling-ext"), "other than rq4-bank-1"),
    (lambda o: o["batches"].update({"rq4-b09": "excluded (amendment 3 item 3)"}), "differs from the order rebuilt")])
def test_a_file_that_differs_from_the_ledger_is_refused(order_world, change, words, monkeypatch, capsys):
    tampered(order_world, change)
    args = argparse.Namespace(order=str(cli.RQ4_ORDER_PATH), role="skeptic_d", once_more=False)
    monkeypatch.setattr(llm, "LLM", lambda *a, **k: pytest.fail("opened a client"))
    assert cli.cmd_reaudit_order(args, led=order_world["led"]) == 2 and words in capsys.readouterr().out
    assert not order_world["calls"]


def test_a_ledger_that_no_longer_matches_the_counts_is_refused(order_world, capsys):
    write_order(order_world)
    order_world["led"].add_run("late")
    args = argparse.Namespace(order=str(cli.RQ4_ORDER_PATH), role="skeptic_d", once_more=False)
    assert cli.cmd_reaudit_order(args, led=order_world["led"]) == 2 and "3 ran entries follow" in capsys.readouterr().out


@pytest.mark.parametrize("gate, collide, excluded, code, words", [
    (None, False, False, 2, "has no b09_gate.json"),  # included without a gate file
    (False, False, False, 2, "the gate failed"),  # included after a failed gate
    (True, True, False, 2, "finds 1 match"),  # included although the collision check finds a match
    (True, False, True, 2, "--b09-excluded needs a drop the plan names"),  # excluded with no reason
    (None, False, True, 2, "--b09-excluded needs a drop the plan names"),
    (True, False, False, 0, "rq4-b09 included"),
    (False, False, True, 0, "rq4-b09 excluded"),  # the gate failed
    (True, True, True, 0, "rq4-b09 excluded"),  # the post-build collision check found a match
    (None, True, True, 0, "rq4-b09 excluded")])
def test_the_writer_follows_the_two_drop_rules(order_world, capsys, no_sealed_reads, gate, collide, excluded, code,
                                               words):
    """Section 13 item 3 and section 16 items 3-4: included only after a passed gate and no collision; excluded only
    after a failed gate or a collision. A refusal writes nothing."""
    cli.RQ4_GATE_PATH.unlink()
    if gate is not None:
        write_gate(cli.RQ4_GATE_PATH, gate, order_world["after"])
    if collide:
        write_seeds(order_world["runs"], "another-batch", [701, 801])  # z1's seed list
    assert write_order(order_world, excluded=excluded) == code
    assert words in capsys.readouterr().out
    assert cli.RQ4_ORDER_PATH.exists() == (code == 0)


def test_the_writer_refuses_a_gate_file_for_another_n_or_without_passes(order_world, capsys):
    write_gate(cli.RQ4_GATE_PATH, True, order_world["after"] - 1)
    assert write_order(order_world) == 2 and "another --after N" in capsys.readouterr().out
    cli.RQ4_GATE_PATH.write_bytes(cli._json_bytes({"ledger": {"after": order_world["after"]}, "passes": "yes"}))
    assert write_order(order_world) == 2 and "no true/false 'passes'" in capsys.readouterr().out
    assert not cli.RQ4_ORDER_PATH.exists()


def test_reaudit_order_refuses_before_a_client_is_made(order_world, monkeypatch, capsys, no_sealed_reads):
    """Unknown role, --position-sample, and the walk's own refusals: nothing asked and no client made."""
    write_order(order_world)
    monkeypatch.setattr(llm, "LLM", lambda *a, **k: pytest.fail("made a client"))
    base = dict(batch=None, order=str(cli.RQ4_ORDER_PATH), role="skeptic_d", once_more=False, position_sample=False,
                seed=0)
    assert cli.cmd_reaudit_order(argparse.Namespace(**{**base, "role": "nobody"}), led=order_world["led"]) == 2
    assert cli.cmd_reaudit_order(argparse.Namespace(**{**base, "position_sample": True}), led=order_world["led"]) == 2
    assert cli.cmd_reaudit_order(argparse.Namespace(**{**base, "once_more": True}), led=order_world["led"]) == 2
    out = capsys.readouterr().out
    assert "Unknown role nobody" in out and "--position-sample belongs to --batch" in out and "not asked yet" in out
    assert not order_world["calls"] and not cli.RQ4_ONCE_MORE_PATH.exists()


def test_reaudit_order_and_the_once_more_pass_open_no_sealed_file(order_world, monkeypatch, no_sealed_reads):
    """The spy covers the command path (cmd_reaudit -> cmd_reaudit_order -> walk), the plain walk and --once-more."""
    write_order(order_world)
    order_world["script"]["k03"] = ["other"]
    monkeypatch.setattr(ledger, "Ledger", lambda *a, **k: order_world["led"])
    made = []
    monkeypatch.setattr(llm, "LLM", lambda *a, **k: made.append(1) or object())  # the fake reaudit never uses it
    base = dict(batch=None, order=str(cli.RQ4_ORDER_PATH), role="skeptic_d", position_sample=False, seed=0)
    assert cli.cmd_reaudit(argparse.Namespace(**base, once_more=False)) == 0
    assert cli.cmd_reaudit(argparse.Namespace(**base, once_more=True)) == 0
    assert asked(order_world) == expected_sequence() + ["k03"] and cli.RQ4_ONCE_MORE_PATH.exists()
    assert made == [1, 1]  # one client per command run, made at its first ask


def test_reaudit_needs_exactly_one_of_batch_and_order(capsys):
    args = argparse.Namespace(batch=None, order=None, once_more=False, role="skeptic_d")
    assert cli.cmd_reaudit(args) == 2
    args = argparse.Namespace(batch="x", order="y", once_more=False, role="skeptic_d")
    assert cli.cmd_reaudit(args) == 2
