"""Mission 4.3 step 5: calibration epochs (docs/plans/mission_4_3_drift.md section 2, amendment 2 items 6-13).

Each declared identity field alone opens a new epoch; a model change is refused, never a quiet new epoch; a new
cloud epoch is recorded after its first valid reply and before that reply's audit; `trust` filtered by epoch never
returns two epochs and leaves out pre-epoch runs; "smoke" is never an epoch on any review path. Fakes only.
"""
import argparse  # noqa: F401
import copy
import hashlib
import json

import pytest

from canary import cli, ledger, llm, prereg, scientist, sealed, skeptic, trust
from canary import tripwire_ledger as tl
from canary.ledger import Ledger
from tests.test_identity import body, cloud, key, local, runs_in  # noqa: F401  (key: autouse fixture, a fake cloud key)
from tests.test_llm import CFG as LOCAL_CFG, FakeProvider
from tests.test_skeptic import FLAG_REPLY, PASS_REPLY, add_ran_run

LLM_IDENTITY = {"kind": "llm", "provider": "groq", "model": "m", "temperature": 0.0, "task": "baseline",
                "review_text_sha256": "a" * 64, "wire_schema_sha256": "b" * 64, "options": {"reasoning_effort": "low"},
                "schema_mode": "json_schema"}
TRIPWIRE_IDENTITY = {"kind": "tripwire", "version": "v1", "python": "3.12.10",
                     "libraries": {"numpy": "1", "scikit-learn": "2", "pandas": "3"}}


# ---- epoch IDs ---------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("value, ok", [("skeptic_d-e1", True), ("skeptic_d-e12", True), ("smoke", False),
                                       ("skeptic_d-e0", False), ("skeptic_d-e01", False), ("skeptic_d-e", False),
                                       ("skeptic_d-e1x", False), ("skeptic_d_checklist-e1", False),
                                       ("skeptic_d-e١", False), (None, False), ("", False)])
def test_only_role_e_n_is_an_epoch_of_the_role(value, ok):
    assert ledger.is_epoch_of("skeptic_d", value) is ok


# ---- opening epochs ----------------------------------------------------------------------------------------------

def test_the_first_epoch_and_its_record(tmp_path):
    led = Ledger(tmp_path / "l.db")
    plan = ledger.current_epoch(led, "skeptic_d", LLM_IDENTITY)
    assert (plan.epoch, plan.n, plan.is_new, plan.reason, plan.previous) == ("skeptic_d-e1", 1, True, "first epoch", None)
    opened = ledger.open_epoch(led, plan, "vendor/model-x-2026")
    (record,) = ledger.epoch_records(led, "skeptic_d")
    text = json.dumps(LLM_IDENTITY, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    assert record["identity_sha256"] == hashlib.sha256(text.encode("utf-8")).hexdigest()  # computed here by hand
    assert (record["epoch"], record["model_identity"], record["regression_check"]) == \
        ("skeptic_d-e1", "vendor/model-x-2026", "not_needed")
    again = ledger.current_epoch(led, "skeptic_d", copy.deepcopy(LLM_IDENTITY))
    assert not again.is_new and again.epoch == "skeptic_d-e1" and again.model_identity == "vendor/model-x-2026"
    assert not opened.is_new and led.verify() == []
    assert led.entries()[0].hypothesis_id == "epoch:skeptic_d"


@pytest.mark.parametrize("field", sorted(LLM_IDENTITY))
def test_each_llm_identity_field_alone_opens_a_new_epoch(tmp_path, field):
    led = Ledger(tmp_path / "l.db")
    ledger.open_epoch(led, ledger.current_epoch(led, "skeptic_d", LLM_IDENTITY), "s1")
    changed = {**LLM_IDENTITY, field: "changed"}
    plan = ledger.current_epoch(led, "skeptic_d", changed)
    assert (plan.epoch, plan.is_new, plan.previous) == ("skeptic_d-e2", True, "skeptic_d-e1")
    assert plan.reason == {"changed": {field: [LLM_IDENTITY[field], "changed"]}} and plan.regression_check == "not_needed"
    ledger.open_epoch(led, plan, "s1")
    assert [r["epoch"] for r in ledger.epoch_records(led, "skeptic_d")] == ["skeptic_d-e1", "skeptic_d-e2"]


@pytest.mark.parametrize("field, value, pending", [("version", "v2", False), ("python", "3.13.0", True),
                                                   ("libraries", {"numpy": "9", "scikit-learn": "2", "pandas": "3"},
                                                    True)])
def test_each_tripwire_field_opens_a_new_epoch_and_a_library_change_is_pending(tmp_path, field, value, pending):
    led = Ledger(tmp_path / "l.db")
    ledger.open_epoch(led, ledger.current_epoch(led, "tripwire_v1", TRIPWIRE_IDENTITY), None)
    plan = ledger.current_epoch(led, "tripwire_v1", {**TRIPWIRE_IDENTITY, field: value})
    assert plan.epoch == "tripwire_v1-e2" and plan.regression_check == ("pending" if pending else "not_needed")
    ledger.open_epoch(led, plan, None)
    assert ledger.current_epoch(led, "tripwire_v1", {**TRIPWIRE_IDENTITY, field: value}).regression_check == \
        ("pending" if pending else "not_needed")  # stays pending until step 8's check records otherwise


def test_an_llm_epoch_needs_a_model_identity_and_is_recorded_once(tmp_path):
    led = Ledger(tmp_path / "l.db")
    plan = ledger.current_epoch(led, "skeptic_d", LLM_IDENTITY)
    for missing in (None, ""):
        with pytest.raises(ledger.LedgerError):
            ledger.open_epoch(led, plan, missing)
    opened = ledger.open_epoch(led, plan, "s1")
    for again in (plan, opened):
        with pytest.raises(ledger.LedgerError):
            ledger.open_epoch(led, again, "s1")
    assert len(ledger.epoch_records(led, "skeptic_d")) == 1


# ---- the review path ---------------------------------------------------------------------------------------------

def test_a_local_epoch_is_recorded_before_the_first_call_with_the_digest(tmp_path):
    led = Ledger(tmp_path / "ledger.db")
    runs = runs_in(led, tmp_path, 2)
    client, provider = local(tmp_path, FakeProvider([PASS_REPLY] * 2))
    skeptic.audit_pending(client, led, runs, role="skeptic_a")
    statuses = [e.status for e in led.entries()]
    first_audit = statuses.index(ledger.AUDITED)
    assert statuses.index(ledger.CALIBRATION_EPOCH) < first_audit
    (record,) = ledger.epoch_records(led, "skeptic_a")
    assert record["model_identity"] == "sha256:fake-ska:1" and record["identity"]["kind"] == "llm"
    assert {e.payload["epoch"] for e in led.entries(ledger.AUDITED)} == {"skeptic_a-e1"} and led.verify() == []


def test_a_digest_changed_between_sessions_is_refused_not_a_new_epoch(tmp_path):
    led = Ledger(tmp_path / "ledger.db")
    runs = runs_in(led, tmp_path, 2)
    provider = FakeProvider([PASS_REPLY] * 2)
    client, _ = local(tmp_path, provider)
    skeptic.audit_pending(client, led, runs, role="skeptic_a", run_ids={"r0"})
    provider.digests["ska:1"] = "sha256:re-pulled"
    later, _ = local(tmp_path, provider)
    report = skeptic.audit_pending(later, led, runs, role="skeptic_a")
    assert "identity" in report.stopped and len(provider.calls) == 1
    assert [r["epoch"] for r in ledger.epoch_records(led, "skeptic_a")] == ["skeptic_a-e1"]
    assert [e.payload["run_id"] for e in led.entries(ledger.AUDITED)] == ["r0"]


def test_a_changed_declared_field_opens_the_next_epoch_with_its_reason(tmp_path):
    led = Ledger(tmp_path / "ledger.db")
    runs = runs_in(led, tmp_path, 2)
    provider = FakeProvider([PASS_REPLY] * 2)
    client, _ = local(tmp_path, provider)
    skeptic.audit_pending(client, led, runs, role="skeptic_a", run_ids={"r0"})
    cfg = copy.deepcopy(LOCAL_CFG)
    cfg["roles"]["skeptic_a"]["temperature"] = 0.3
    skeptic.audit_pending(llm.LLM(cfg, {"fake": provider}, tmp_path / "cache.db"), led, runs, role="skeptic_a")
    records = ledger.epoch_records(led, "skeptic_a")
    assert [r["epoch"] for r in records] == ["skeptic_a-e1", "skeptic_a-e2"]
    assert records[1]["reason"] == {"changed": {"temperature": [0.0, 0.3]}}
    assert [e.payload["epoch"] for e in led.entries(ledger.AUDITED)] == ["skeptic_a-e1", "skeptic_a-e2"]


def test_a_new_cloud_epoch_is_recorded_after_its_first_valid_reply_and_before_its_audit(tmp_path):
    led = Ledger(tmp_path / "ledger.db")
    runs = runs_in(led, tmp_path, 4)
    # the first reply is invalid three times (a failed audit, no server model recorded), then valid replies
    answers = [body("not json")] * 3 + [body(PASS_REPLY)] * 3
    client, transport = cloud(tmp_path, answers)
    skeptic.audit_pending(client, led, runs, role="skeptic_d", chunk_size=5)
    statuses = [(e.status, e.payload.get("run_id")) for e in led.entries() if e.status in
                (ledger.AUDITED, ledger.AUDIT_FAILED, ledger.CALIBRATION_EPOCH)]
    assert statuses[0] == (ledger.AUDIT_FAILED, "r0")  # no epoch was recorded by a failed reply
    assert statuses[1] == (ledger.CALIBRATION_EPOCH, None) and statuses[2] == (ledger.AUDITED, "r1")
    (record,) = ledger.epoch_records(led, "skeptic_d")
    assert record["model_identity"] == "vendor/model-x-2026"
    sent = [json.loads(json.dumps(r["body"]))["messages"][-1]["content"] for r in transport.requests]
    assert len(sent) == 6  # r0 three attempts, r1 alone, then r2 and r3 in one chunk


def test_trust_filtered_by_epoch_never_returns_two_epochs_and_leaves_out_pre_epoch_runs(tmp_path):
    led = Ledger(tmp_path / "ledger.db")
    table = sealed.SealedTable(tmp_path / "sealed.db")
    creation = scientist.creation_fields()
    cases = [("r1", "e1", True), ("r2", "e2", True), ("r3", None, True), ("r4", "e1", False), ("r5", "e1", True)]
    for run_id, epoch, made_with_record in cases:
        h = f"h-{run_id}"
        led.append(h, ledger.PROPOSED, {"model": "sci:1"})
        led.append(h, ledger.PREREGISTERED, {"prereg": {}, "prereg_sha256": "x"})
        ran = {"run_id": run_id, "run_status": "ok", "reason": None, "results_sha256": "r", "script_sha256": "s",
               "verdict": {}}
        if made_with_record:
            ran["creation"] = creation
        led.append(h, ledger.RAN, ran)
        audit = {"run_id": run_id, "role": "skeptic_d", "audit": json.loads(PASS_REPLY if run_id != "r5" else FLAG_REPLY)}
        if epoch:
            audit["epoch"] = f"skeptic_d-{epoch}"
        led.append(h, ledger.AUDITED, audit)
        table.seal(run_id, sealed.CONTROL, details={"batch": "b"})
    everything, excluded_all = trust.collect_observations(table, led, "skeptic_d")
    assert len(everything) == 5 and set(excluded_all) == {"other_role", "repeat_audit", "unsealed", "canary_probe",
                                                         "real", "other_batch"}  # unchanged without an epoch
    one, excluded = trust.collect_observations(table, led, "skeptic_d", epoch="skeptic_d-e1")
    assert sorted(o.run_id for o in one) == ["r1", "r5"]
    assert (excluded["other_epoch"], excluded["pre_epoch_run"]) == (2, 1)
    two, _ = trust.collect_observations(table, led, "skeptic_d", epoch="skeptic_d-e2")
    assert [o.run_id for o in two] == ["r2"] and not {o.run_id for o in one} & {o.run_id for o in two}


def test_strata_compare_digests_where_both_have_one_otherwise_tags(tmp_path):
    creation = {"python": "3.12.10", "libraries": {}, "template_sha256": "t", "science_sha256": "s"}
    real = {"creation": creation, "scientist_tag": "sci:1", "scientist_digest": "d1"}
    clone = {"creation": creation, "scientist_tag": "sci:1", "scientist_digest": None}
    assert trust.same_stratum(real, clone) and trust.same_stratum(real, dict(real))
    assert not trust.same_stratum(real, {**real, "scientist_digest": "d2"})
    assert not trust.same_stratum(clone, {**clone, "scientist_tag": "sci:2"})
    assert not trust.same_stratum(real, {**real, "creation": {**creation, "science_sha256": "other"}})
    assert not trust.same_stratum(real, None) and not trust.same_stratum(None, None)
    led = Ledger(tmp_path / "l.db")
    led.append("h", ledger.PROPOSED, {"model": "sci:1", "scientist_digest": "d1"})
    led.append("h", ledger.PREREGISTERED, {"prereg": {}, "prereg_sha256": "x"})
    led.append("h", ledger.RAN, {"run_id": "r", "creation": creation})
    led.append("g", ledger.PROPOSED, {"model": "sci:1"})
    led.append("g", ledger.PREREGISTERED, {"prereg": {}, "prereg_sha256": "x"})
    led.append("g", ledger.RAN, {"run_id": "old"})
    assert trust.strata(led) == {"r": real, "old": None}  # a run with no creation block is pre-epoch


# ---- sentinel records and the smoke label ----------------------------------------------------------------------------

def audited_cloud_runs(tmp_path, n=2):
    led = Ledger(tmp_path / "ledger.db")
    runs = runs_in(led, tmp_path, n)
    client, transport = cloud(tmp_path, [body(PASS_REPLY)] * (n + 4))
    skeptic.audit_pending(client, led, runs, role="skeptic_d")
    return led, runs, client, transport


def test_a_sentinel_record_carries_the_reviewers_epoch_and_makes_no_run_part_of_one(tmp_path):
    led, runs, client, _ = audited_cloud_runs(tmp_path)
    before = [(e.status, e.hypothesis_id) for e in led.entries()]
    records = skeptic.rescore(client, led, "skeptic_d", {"r0", "r1"}, runs)
    assert [r["epoch"] for r in records] == ["skeptic_d-e1"] * 2
    assert [(e.status, e.hypothesis_id) for e in led.entries()] == before  # nothing written to the ledger


def test_smoke_is_never_accepted_as_an_epoch_by_any_review_path(tmp_path):
    led, runs, client, transport = audited_cloud_runs(tmp_path)
    add_ran_run(led, runs, "h9", "r9", script="x = 9\n")  # one run still waiting, so the pass would ask it
    sent, entries = len(transport.requests), len(led.entries())
    report = skeptic.audit_pending(client, led, runs, role="skeptic_d", epoch="smoke")
    assert "identity" in report.stopped
    seen = []
    assert skeptic.rescore(client, led, "skeptic_d", {"r0"}, runs, on_record=seen.append, epoch="smoke") == []
    assert seen and seen[0]["outcome"] == "call_failed" and seen[0]["kind"] == llm.KIND_IDENTITY
    table = sealed.SealedTable(tmp_path / "sealed.db")
    for run_id in ("r0", "r1"):
        table.seal(run_id, sealed.CONTROL, details={"batch": "b"})
    cli.repeat_pass(client, led, table, "b", "skeptic_d", 2, seed=5, directory=tmp_path / "rescore", runs_dir=runs,
                    epoch="smoke")
    assert len(transport.requests) == sent and len(led.entries()) == entries
    with pytest.raises(llm.LLMError) as caught:
        skeptic.review_epoch(led, client, "skeptic_d", cli.SMOKE_LABEL)
    assert caught.value.kind == llm.KIND_IDENTITY


# ---- tripwire records ------------------------------------------------------------------------------------------------

def test_the_tripwire_identity_is_the_version_and_the_review_time_versions(monkeypatch):
    identity = tl.tripwire_identity("v1")
    assert identity["kind"] == "tripwire" and identity["version"] == "v1"
    assert identity["libraries"] == scientist.creation_fields()["libraries"]
    assert identity["python"] == scientist.creation_fields()["python"]
    assert prereg.canonical_json(identity)  # JSON-safe, so its hash can be stored


def test_a_reply_cached_under_a_new_epochs_id_before_a_crash_is_not_used_to_record_it(tmp_path):
    """/challenge: the cache was written but the epoch record was not (a crash between). The next pass asks again."""
    led = Ledger(tmp_path / "ledger.db")
    runs = runs_in(led, tmp_path, 1)
    client, transport = cloud(tmp_path, [body(PASS_REPLY), body(PASS_REPLY)])
    job = skeptic._prepare(led.entries(ledger.RAN)[0], led.entries(ledger.PREREGISTERED)[0].payload, runs)
    from canary import config, review_tasks
    system, prompt, schema = review_tasks.build("baseline", job.blinded, config.load_yaml("bug_classes.yaml"))
    client.call("skeptic_d", prompt, schema, system=system, epoch="skeptic_d-e1")  # cached, no epoch record
    assert len(transport.requests) == 1 and ledger.epoch_records(led, "skeptic_d") == []
    skeptic.audit_pending(client, led, runs, role="skeptic_d")
    assert len(transport.requests) == 2  # asked again, not served from the cache
    (record,) = ledger.epoch_records(led, "skeptic_d")
    assert record["model_identity"] == "vendor/model-x-2026"
    assert led.entries(ledger.AUDITED)[0].payload["cached"] is False
