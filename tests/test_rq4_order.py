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
    led.pad(4)
    led.add_run("older")  # two runs of other batches before the bank (seq 7 and 10), with ran entries
    led.add_run("another-batch")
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
    after = order_world["after"]  # z0's ran entry is at N+3, z1's at N+6: the closed range is [N+1, N+6]
    assert order["ranges"] == {"rq4-bank-1": {"ledger_seq": list(cli.RQ4_BANK_SEQ), "ran": 18},
                               "rq4-b09": {"after_ledger_length": after, "ledger_seq": [after + 1, after + 6], "ran": 2}}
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
    """Section 17 item 6: a late ran entry no longer refuses (see the closed-range tests); a ledger whose closed
    range no longer holds the recorded runs still does."""
    write_order(order_world)
    entries = order_world["led"]._entries
    z1 = next(i for i, e in enumerate(entries) if e.payload.get("run_id") == "z1")
    entries[z1] = ledger.Entry(entries[z1].seq, "h-z1", ledger.PROPOSED, {}, "t", "p", "h")  # z1's ran entry gone
    args = argparse.Namespace(order=str(cli.RQ4_ORDER_PATH), role="skeptic_d", once_more=False)
    assert cli.cmd_reaudit_order(args, led=order_world["led"]) == 2
    assert "1 ran entries follow" in capsys.readouterr().out
    order_world["led"].add_run("late")  # now 2 ran entries follow N again, but the second is not z1
    assert cli.cmd_reaudit_order(args, led=order_world["led"]) == 2
    assert "differs from the one rebuilt from the ledger" in capsys.readouterr().out and not order_world["calls"]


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


# ---- section 17 (amendment 3, correction 4): orphan folders, a count other than 40, the closed range -------------

def orphan(world, name, seeds):
    """A run folder with no ran entry: what a slot killed between its run and its ran entry leaves behind."""
    write_seeds(world["runs"], name, seeds)


def test_review_order_leaves_out_an_orphan_with_an_rq4_b09_runs_seeds(order_world, capsys, no_sealed_reads):
    """Section 17 item 2: the orphan of an interrupted slot (the resume ran it again with the same seeds) does not drop
    rq4-b09; the recheck prints the two counts and no run ID."""
    orphan(order_world, "a1b2c3-orphan", [701, 801])  # z1's seed list
    assert write_order(order_world) == 0
    out = capsys.readouterr().out
    assert "Post-build collision recheck: 0 match(es) with 2 other config.yaml files with a ran entry" in out
    assert "1 folder(s), 1 of them with an rq4-b09 run's seed list" in out
    assert json.loads(cli.RQ4_ORDER_PATH.read_text(encoding="utf-8"))["batches"]["rq4-b09"] == "included"
    out = out.replace(str(cli.RQ4_ORDER_PATH), "<order file>")  # the temp path may hold any digits (pytest-701)
    for run_id in ("orphan", "a1b2c3", "z0", "z1", "k00", "another-batch", "701"):
        assert run_id not in out  # counts only


def test_review_order_still_drops_on_a_real_run_with_an_rq4_b09_runs_seeds(order_world, capsys):
    """Section 16 item 4 unchanged for a run with a ran entry ("another-batch" has one, before the bank)."""
    write_seeds(order_world["runs"], "another-batch", [701, 801])
    assert write_order(order_world) == 2 and "finds 1 match" in capsys.readouterr().out
    assert write_order(order_world, excluded=True) == 0
    assert json.loads(cli.RQ4_ORDER_PATH.read_text(encoding="utf-8"))["batches"]["rq4-b09"] == B09_EXCLUDED_TEXT


B09_EXCLUDED_TEXT = "excluded (amendment 3 item 3)"


@pytest.fixture
def forty_world(order_world, monkeypatch):
    """rq4-b09 at its real size, 40: the fixture's 2 runs after N and `extra` more (37 gives 39, 39 gives 41). The
    bank stays at 18: an excluded order is the bank's alone, so the 9 : 1 rule is not used."""
    monkeypatch.setattr(cli, "RQ4_B09_RUNS", 40)
    cli.RQ4_GATE_PATH.unlink()  # no gate file: the b09-gate refuses a count other than 40, so none would exist

    def add(extra):
        for n in range(extra):
            order_world["led"].add_run(f"zz{n:02d}")
        return order_world["led"].entries(ledger.RAN)[-1].seq
    return {**order_world, "add": add}


@pytest.mark.parametrize("count", [39, 41])
def test_excluded_accepts_a_count_other_than_40_as_the_reason_and_records_the_range(forty_world, capsys,
                                                                                    no_sealed_reads, count):
    """Section 17 items 3 and 5: no gate file needed, the count printed, the range [N+1, last] recorded."""
    last = forty_world["add"](count - 2)
    assert write_order(forty_world, excluded=True) == 0
    out = capsys.readouterr().out
    assert f"rq4-b09: {count} ran entries follow ledger length {forty_world['after']}, not 40" in out
    assert "collision check needs exactly 40 and is not run" in out
    order = json.loads(cli.RQ4_ORDER_PATH.read_text(encoding="utf-8"))
    assert order["ranges"]["rq4-b09"] == {"after_ledger_length": forty_world["after"],
                                          "ledger_seq": [forty_world["after"] + 1, last], "ran": count}
    assert order["batches"]["rq4-b09"] == B09_EXCLUDED_TEXT
    assert [p["run_id"] for p in order["positions"]] == [f"k{n:02d}" for n in range(BANK)]
    assert f"ledger seq {forty_world['after'] + 1}-{last}, {count} ran entries" in out
    assert not cli.RQ4_GATE_PATH.exists()


@pytest.mark.parametrize("count", [39, 41])
def test_included_still_refuses_a_count_other_than_40(forty_world, capsys, count):
    forty_world["add"](count - 2)
    write_gate(cli.RQ4_GATE_PATH, True, forty_world["after"])
    assert write_order(forty_world) == 2
    out = capsys.readouterr().out
    assert f"{count} ran entries follow ledger length {forty_world['after']}, not exactly 40" in out
    assert "--b09-excluded (section 17 item 3)" in out and not cli.RQ4_ORDER_PATH.exists()


@pytest.mark.parametrize("count", [39, 41])
def test_the_seed_collision_check_still_refuses_a_count_other_than_40(forty_world, capsys, count):
    """Section 17 item 7: the B3 commands keep "exactly 40 after N" (b09-gate: tests/test_rq4_gate.py)."""
    forty_world["add"](count - 2)
    args = argparse.Namespace(dry=False, after=forty_world["after"])
    assert cli.cmd_seed_collision(args, forty_world["led"], forty_world["runs"]) == 2
    assert f"{count} ran entries follow" in capsys.readouterr().out


def test_excluded_with_no_ran_entry_after_n_is_refused(order_world, capsys):
    """No last ran entry, so no range to record: refused (a STOP note in the correction-4 build printout)."""
    after = order_world["led"].head()[0]  # a later N: nothing follows it
    args = argparse.Namespace(write=True, after=after, b09_excluded=True)
    assert cli.cmd_review_order(args, order_world["led"], order_world["runs"]) == 2
    assert "no ran entry follows" in capsys.readouterr().out and not cli.RQ4_ORDER_PATH.exists()


def test_excluded_at_40_still_needs_a_named_drop(forty_world, capsys):
    """With exactly 40 the count is no reason: the gate or the collision check must name the drop, as before."""
    forty_world["add"](38)
    for n in range(38):
        write_seeds(forty_world["runs"], f"zz{n:02d}", [900 + n, 950 + n])
    assert write_order(forty_world, excluded=True) == 2
    assert "--b09-excluded needs a drop the plan names" in capsys.readouterr().out
    assert not cli.RQ4_ORDER_PATH.exists()


@pytest.mark.parametrize("excluded", [False, True])
def test_a_ran_entry_written_after_last_does_not_stop_the_walk(order_world, capsys, no_sealed_reads, excluded):
    """Section 17 item 6: row 15's runs in the review week come after the closed range and change nothing."""
    if excluded:
        write_gate(cli.RQ4_GATE_PATH, False, order_world["after"])
    assert write_order(order_world, excluded=excluded) == 0
    raw = cli.RQ4_ORDER_PATH.read_bytes()
    order_world["led"].add_run("row15-a")
    order_world["led"].add_run("row15-b")
    assert walk(order_world) == 0
    assert asked(order_world) == ([f"k{n:02d}" for n in range(BANK)] if excluded else expected_sequence())
    assert cli.RQ4_ORDER_PATH.read_bytes() == raw


def test_an_excluded_range_ignores_later_entries(order_world, capsys):
    """Excluded with 3 after N (another ran entry during the build): the range is closed at 3; a later entry does not
    matter."""
    order_world["led"].add_run("late")
    assert write_order(order_world) == 2  # included: 3 follow N, refused
    assert write_order(order_world, excluded=True) == 0  # 3 follow N, not 2: a reason for the drop
    order = json.loads(cli.RQ4_ORDER_PATH.read_text(encoding="utf-8"))
    assert order["ranges"]["rq4-b09"]["ran"] == 3
    order_world["led"].add_run("later")
    assert walk(order_world) == 0 and asked(order_world) == [f"k{n:02d}" for n in range(BANK)]


def retamper(world, change, excluded=False):
    if excluded:
        write_gate(cli.RQ4_GATE_PATH, False, world["after"])
    assert write_order(world, excluded=excluded) == 0
    order = json.loads(cli.RQ4_ORDER_PATH.read_text(encoding="utf-8"))
    change(order["ranges"]["rq4-b09"])
    cli.RQ4_ORDER_PATH.write_bytes(cli._json_bytes(order))


def move(index, by):
    return lambda r: r["ledger_seq"].__setitem__(index, r["ledger_seq"][index] + by)


@pytest.mark.parametrize("excluded, change, words", [
    (False, move(1, 3), "differs from the one rebuilt"),
    (False, move(1, -3), "differs from the one rebuilt"),
    (False, move(0, 1), "differs from the one rebuilt"),
    (False, lambda r: r.pop("ledger_seq"), "differs from the one rebuilt"),
    (False, lambda r: r.update(ran=3), "count is not 2"),
    (True, move(1, 3), "differs from the one rebuilt"),
    (True, lambda r: r.update(ran=3), "differs from the one rebuilt"),
    (True, lambda r: r.update(ran=0), "count is not a positive whole number"),
    (True, lambda r: r.update(ran=True), "count is not a positive whole number")])
def test_a_tampered_last_or_count_is_refused(order_world, capsys, monkeypatch, no_sealed_reads, excluded, change,
                                             words):
    """The recorded last is never trusted (section 17 item 6): a late ran entry exists, so a last moved onto it, or a
    count that takes it in, would cover a real ran entry; each is rebuilt from the ledger and refused."""
    retamper(order_world, change, excluded)
    late = order_world["led"].add_run("late")
    assert late.seq == order_world["after"] + 9  # the tampered last N+6+3 lands on its ran entry
    monkeypatch.setattr(llm, "LLM", lambda *a, **k: pytest.fail("made a client"))
    args = argparse.Namespace(order=str(cli.RQ4_ORDER_PATH), role="skeptic_d", once_more=False)
    assert cli.cmd_reaudit_order(args, led=order_world["led"]) == 2
    assert words in capsys.readouterr().out and not order_world["calls"]


def test_the_bank_range_is_still_exactly_its_count_at_its_seqs(order_world, capsys):
    """Section 17 item 6: the bank's closed range is unchanged (exactly bank_runs ran entries at its seqs)."""
    write_order(order_world)
    entries = order_world["led"]._entries
    k05 = next(i for i, e in enumerate(entries) if e.payload.get("run_id") == "k05")
    entries[k05] = ledger.Entry(entries[k05].seq, "h-k05", ledger.PROPOSED, {}, "t", "p", "h")
    args = argparse.Namespace(order=str(cli.RQ4_ORDER_PATH), role="skeptic_d", once_more=False)
    assert cli.cmd_reaudit_order(args, led=order_world["led"]) == 2
    assert f"17 ran entries at ledger seq {cli.RQ4_BANK_SEQ[0]}-{cli.RQ4_BANK_SEQ[1]}, not exactly 18" in \
        capsys.readouterr().out


def test_the_real_ranges_are_360_at_3593_4672_and_40():
    assert (cli.RQ4_BANK_SEQ, cli.RQ4_BANK_RUNS, cli.RQ4_B09_RUNS) == ((3593, 4672), 360, 40)


# ---- section 18 (amendment 3, correction 5): no ran entry after N; an unreadable orphan ----------------------------

def no_runs_args(after, excluded=True, flag=True):
    return argparse.Namespace(write=True, after=after, b09_excluded=excluded, no_b09_runs=flag)


@pytest.fixture
def empty_world(order_world):
    """N = the ledger's length after rq4-b09's two runs: no ran entry follows it (the build wrote no run). No gate
    file: the gate needs exactly 40 runs, so none would exist."""
    cli.RQ4_GATE_PATH.unlink()
    return {**order_world, "after": order_world["led"].head()[0]}


def test_no_ran_entry_after_n_without_the_flag_is_still_refused_with_a_hint(empty_world, capsys, no_sealed_reads):
    assert cli.cmd_review_order(no_runs_args(empty_world["after"], flag=False), empty_world["led"],
                                empty_world["runs"]) == 2
    out = capsys.readouterr().out
    assert "no ran entry follows ledger length" in out and "--b09-excluded --no-b09-runs" in out
    assert "check N read-only against PROGRESS.md and campaign.log" in out and not cli.RQ4_ORDER_PATH.exists()


def test_both_flags_write_the_bank_only_order_with_a_null_range(empty_world, capsys, no_sealed_reads):
    after = empty_world["after"]
    assert cli.cmd_review_order(no_runs_args(after), empty_world["led"], empty_world["runs"]) == 0
    raw = cli.RQ4_ORDER_PATH.read_bytes()
    order = json.loads(raw)
    assert order["ranges"]["rq4-b09"] == {"after_ledger_length": after, "ledger_seq": None, "ran": 0}
    assert b'"ledger_seq": null' in raw and b"\r" not in raw
    assert order["batches"] == {"rq4-bank-1": "included", "rq4-b09": B09_EXCLUDED_TEXT}
    assert [p["run_id"] for p in order["positions"]] == [f"k{n:02d}" for n in range(BANK)]
    out = capsys.readouterr().out
    assert f"rq4-b09: 0 ran entries follow ledger length {after}: the build wrote no run" in out
    assert "ledger_seq null, 0 ran entries (section 18 item 1)" in out
    assert cli.cmd_review_order(no_runs_args(after), empty_world["led"], empty_world["runs"]) == 2  # written once
    assert cli.RQ4_ORDER_PATH.read_bytes() == raw


@pytest.mark.parametrize("follow", [1, 2])
def test_the_flag_is_refused_when_a_ran_entry_follows_n(order_world, capsys, no_sealed_reads, follow):
    cli.RQ4_GATE_PATH.unlink()
    ran = [e.seq for e in order_world["led"].entries(ledger.RAN)]
    after = order_world["after"] if follow == 2 else ran[-2]  # 2 follow (z0, z1), or 1 (z1)
    assert cli.cmd_review_order(no_runs_args(after), order_world["led"], order_world["runs"]) == 2
    out = capsys.readouterr().out
    assert f"--no-b09-runs is accepted only when no ran entry follows N, and {follow} ran entries follow" in out
    assert "Nothing written" in out and not cli.RQ4_ORDER_PATH.exists()


def test_the_flag_is_refused_without_b09_excluded(empty_world, monkeypatch, capsys, no_sealed_reads):
    """Refused before the ledger is opened, through the real argument parser as well."""
    args = no_runs_args(empty_world["after"], excluded=False)
    assert cli.cmd_review_order(args, empty_world["led"], empty_world["runs"]) == 2
    monkeypatch.setattr(ledger, "Ledger", lambda *a, **k: pytest.fail("opened the ledger"))
    assert cli.main(["review-order", "--write", "--after", str(empty_world["after"]), "--no-b09-runs"]) == 2
    out = capsys.readouterr().out
    assert out.count("--no-b09-runs is accepted only together with --b09-excluded") == 2
    assert not cli.RQ4_ORDER_PATH.exists()
    with pytest.raises(cli.Rq4Refusal, match="only together with --b09-excluded"):
        cli.build_review_order(empty_world["led"], empty_world["after"], False, cli.RQ4_BANK_SEQ, BANK, B09,
                               no_b09_runs=True)


def test_the_null_range_file_is_walked_bank_only_and_a_later_ran_entry_does_not_stop_it(empty_world, capsys,
                                                                                         monkeypatch, no_sealed_reads):
    assert cli.cmd_review_order(no_runs_args(empty_world["after"]), empty_world["led"], empty_world["runs"]) == 0
    raw = cli.RQ4_ORDER_PATH.read_bytes()
    empty_world["led"].add_run("row15-a")  # written after N later (the review week): not part of the range
    monkeypatch.setattr(ledger, "Ledger", lambda *a, **k: empty_world["led"])
    monkeypatch.setattr(llm, "LLM", lambda *a, **k: object())  # the fake reaudit never uses it
    args = argparse.Namespace(batch=None, order=str(cli.RQ4_ORDER_PATH), role="skeptic_d", position_sample=False,
                              seed=0, once_more=False)
    assert cli.cmd_reaudit(args) == 0
    assert asked(empty_world) == [f"k{n:02d}" for n in range(BANK)]
    assert [batch for batch, _ in empty_world["calls"]] == ["rq4-bank-1"]
    assert cli.RQ4_ORDER_PATH.read_bytes() == raw


def add_b09_position(order):
    order["positions"].append({"position": len(order["positions"]), "run_id": "row15-a", "batch": "rq4-b09"})


def cover_the_late_run(order):
    """A non-null ledger_seq that covers the late ran entry (row15-a), with ran still 0."""
    after = order["ranges"]["rq4-b09"]["after_ledger_length"]
    order["ranges"]["rq4-b09"]["ledger_seq"] = [after + 1, after + 3]


@pytest.mark.parametrize("change, words", [
    (lambda o: o["ranges"]["rq4-b09"].update(ran=1), "differs from the one rebuilt"),
    (cover_the_late_run, "0 needs ledger_seq null"),
    (lambda o: o["ranges"]["rq4-b09"].pop("ledger_seq"), "0 needs ledger_seq null"),
    (add_b09_position, "has rq4-b09 positions although its recorded count is 0"),
    (lambda o: o["batches"].update({"rq4-b09": "included"}), "count is not 2")])
def test_a_tampered_null_range_file_is_refused(empty_world, capsys, monkeypatch, no_sealed_reads, change, words):
    """Section 18 item 1: every later check requires ran 0, ledger_seq null and no rq4-b09 position. A ran entry exists
    after N here (row15-a, seq N+3), so a count of 1 or a range over it would cover a real run: refused."""
    assert cli.cmd_review_order(no_runs_args(empty_world["after"]), empty_world["led"], empty_world["runs"]) == 0
    assert empty_world["led"].add_run("row15-a").seq == empty_world["after"] + 3
    order = json.loads(cli.RQ4_ORDER_PATH.read_text(encoding="utf-8"))
    change(order)
    cli.RQ4_ORDER_PATH.write_bytes(cli._json_bytes(order))
    monkeypatch.setattr(llm, "LLM", lambda *a, **k: pytest.fail("made a client"))
    args = argparse.Namespace(order=str(cli.RQ4_ORDER_PATH), role="skeptic_d", once_more=False)
    assert cli.cmd_reaudit_order(args, led=empty_world["led"]) == 2
    assert words in capsys.readouterr().out and not empty_world["calls"]


def test_review_orders_recheck_counts_unreadable_orphans_and_goes_on(order_world, capsys, no_sealed_reads):
    """Section 18 item 2 in review-order's collision recheck: an empty and a cut-off orphan config are counted, not
    compared, and the order is written (rq4-b09 included). Counts only."""
    (order_world["runs"] / "e5a1-orphan").mkdir()
    (order_world["runs"] / "e5a1-orphan" / "config.yaml").write_text("", encoding="utf-8")
    (order_world["runs"] / "c7d2-orphan").mkdir()
    (order_world["runs"] / "c7d2-orphan" / "config.yaml").write_text("dataset: wine\nseeds:\n- ", encoding="utf-8")
    assert write_order(order_world) == 0
    out = capsys.readouterr().out
    assert "Post-build collision recheck: 0 match(es) with 2 other config.yaml files with a ran entry" in out
    assert "0 folder(s), 0 of them" in out and "section 18 item 2): 2 folder(s), not compared" in out
    assert json.loads(cli.RQ4_ORDER_PATH.read_text(encoding="utf-8"))["batches"]["rq4-b09"] == "included"
    out = out.replace(str(cli.RQ4_ORDER_PATH), "<order file>")  # the temp path is not a run ID
    for value in ("orphan", "e5a1", "c7d2", "z0", "k00", "another-batch"):
        assert value not in out  # counts only


def test_review_orders_recheck_still_refuses_a_run_with_a_cut_off_config(order_world, capsys, no_sealed_reads):
    """The folder "older" has a ran entry: its cut-off config.yaml refuses the recheck, and nothing is written."""
    (order_world["runs"] / "older" / "config.yaml").write_text("dataset: wine\nseeds:\n- ", encoding="utf-8")
    write_gate(cli.RQ4_GATE_PATH, False, order_world["after"])  # excluded is refused for the same reason
    assert write_order(order_world) == 2
    assert write_order(order_world, excluded=True) == 2
    out = capsys.readouterr().out
    assert out.count("a config.yaml could not be read in the expected form. Nothing written.") == 2
    assert not cli.RQ4_ORDER_PATH.exists()
