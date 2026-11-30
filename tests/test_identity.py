"""Mission 4.3 step 4: reviewer identity in canary/llm.py (docs/plans/mission_4_3_drift.md, amendment 2).

Every cache key carries the model identity (the Ollama digest, or the caller's epoch for a cloud role); a reply from
another identity, or a cloud call without an epoch, raises kind `identity` and stores nothing. Keys are checked
against hashes computed by hand from the JSON text. Nothing here reaches a model or the network: fake providers and a
fake transport only.
"""
import copy
import hashlib
import json
import sqlite3
from contextlib import closing

import pytest

from canary import ledger, llm, skeptic
from canary.ledger import Ledger
from tests.test_cloud import CFG as CLOUD_BASE, KEY, SCHEMA, FakeClock, FakeTransport
from tests.test_llm import CFG as LOCAL_CFG, BrokenOllamaClient, FakeOllamaClient, FakeProvider
from tests.test_skeptic import PASS_REPLY, add_ran_run

CLOUD_CFG = copy.deepcopy(CLOUD_BASE)
CLOUD_CFG["providers"]["cloudy"] = dict(CLOUD_CFG["providers"]["cloudy"], context_tokens=131072,
                                        max_calls_per_day=20)


@pytest.fixture(autouse=True)
def key(monkeypatch):
    monkeypatch.setenv("TEST_CLOUD_KEY", KEY)


def body(content='{"n": 1}', server_model="vendor/model-x-2026", response_id="resp-1", fingerprint="fp_1"):
    data = {"id": response_id, "choices": [{"message": {"role": "assistant", "content": content},
                                            "finish_reason": "stop"}], "usage": {}}
    if server_model is not None:
        data["model"] = server_model
    if fingerprint is not None:
        data["system_fingerprint"] = fingerprint
    return 200, {}, json.dumps(data).encode()


def cloud(tmp_path, answers=()):
    clock = FakeClock()
    transport = FakeTransport(answers)
    provider = llm.OpenAIStyleProvider(CLOUD_CFG["llm"], dict(CLOUD_CFG["providers"]["cloudy"]), "cloudy", transport,
                                       clock, clock.sleep, tmp_path / "calls.jsonl")
    local = FakeProvider([PASS_REPLY] * 10)
    client = llm.LLM(copy.deepcopy(CLOUD_CFG), {"cloudy": provider, "fake": local}, tmp_path / "cache.db")
    return client, transport


def local(tmp_path, provider=None):
    provider = provider or FakeProvider()
    return llm.LLM(LOCAL_CFG, {"fake": provider}, tmp_path / "cache.db"), provider


def rows(path):
    with closing(sqlite3.connect(path)) as db:
        return db.execute("SELECT key, model, reply FROM llm_cache ORDER BY key").fetchall()


def by_hand(parts) -> str:
    return hashlib.sha256(json.dumps(parts, sort_keys=True).encode("utf-8")).hexdigest()


# ---- the key ---------------------------------------------------------------------------------------------------------

def test_the_new_key_is_the_legacy_text_plus_the_identity_part_computed_by_hand():
    digest = {"ollama_digest": "sha256:d1"}
    assert llm.Cache.key("m", "p", "s", SCHEMA, 0.0, None, digest) == \
        by_hand(["m", "p", "s", SCHEMA, 0.0, {"identity": {"ollama_digest": "sha256:d1"}}])
    endpoint = {"provider": "a", "base_url": "u", "options": {}}
    assert llm.Cache.key("m", "p", "s", SCHEMA, 0.0, endpoint, {"epoch": "skeptic_d-e1"}) == \
        by_hand(["m", "p", "s", SCHEMA, 0.0, endpoint, {"identity": {"epoch": "skeptic_d-e1"}}])


def test_same_identity_same_key_and_any_identity_change_a_different_key():
    key = lambda identity: llm.Cache.key("m", "p", "s", SCHEMA, 0.0, None, identity)  # noqa: E731
    assert key({"ollama_digest": "sha256:d1"}) == key({"ollama_digest": "sha256:d1"})
    keys = {key({"ollama_digest": "sha256:d1"}), key({"ollama_digest": "sha256:d2"}), key({"epoch": "skeptic_d-e1"}),
            key({"epoch": "skeptic_d-e2"}), llm.legacy_cache_key("m", "p", "s", SCHEMA, 0.0)}
    assert len(keys) == 5  # no identity shares a key with another, nor with any key stored before amendment 2


@pytest.mark.parametrize("identity", [None, {}, {"epoch": None}, {"epoch": ""}, {"ollama_digest": None}])
def test_a_key_without_an_identity_cannot_be_made(identity):
    with pytest.raises(ValueError, match="identity"):
        llm.Cache.key("m", "p", "s", SCHEMA, 0.0, None, identity)


def test_the_legacy_key_is_never_used_for_a_lookup(tmp_path):
    client, provider = local(tmp_path)
    old = llm.legacy_cache_key("ska:1", "p", None, SCHEMA, 0.0)
    client.cache.put(old, "ska:1", '{"n": 7}')  # a row stored before amendment 2
    result = client.call("skeptic_a", "p", SCHEMA)
    assert not result.cached and result.data == {"n": 1} and len(provider.calls) == 1
    assert (old, "ska:1", '{"n": 7}') in rows(tmp_path / "cache.db")  # the old row is still there, unchanged


# ---- local roles: the digest -----------------------------------------------------------------------------------------

def test_a_changed_digest_is_a_cache_miss_and_the_same_digest_a_hit(tmp_path):
    client, provider = local(tmp_path)
    client.call("skeptic_a", "p", SCHEMA)
    again, _ = local(tmp_path, provider)  # a new session, same digest
    assert again.call("skeptic_a", "p", SCHEMA).cached and len(provider.calls) == 1
    provider.digests["ska:1"] = "sha256:re-pulled"
    pulled, _ = local(tmp_path, provider)
    result = pulled.call("skeptic_a", "p", SCHEMA)
    assert not result.cached and len(provider.calls) == 2 and result.model_identity == "sha256:re-pulled"


def test_the_digest_is_read_at_session_start_and_checked_after_each_fresh_reply(tmp_path):
    client, provider = local(tmp_path)
    for prompt in ("a", "b", "c"):
        client.call("skeptic_a", prompt, SCHEMA)
    assert provider.digest_reads == 1 + 3  # once at start, once after each of the 3 fresh replies (item 13, point 1)
    client.call("skeptic_a", "a", SCHEMA)  # a cache hit asks no model, so there is no reply to check
    assert provider.digest_reads == 4


def test_a_tag_re_pulled_while_the_model_answered_refuses_the_reply(tmp_path):
    class RePulled(FakeProvider):
        def generate(self, *args, **kwargs):
            self.digests["ska:1"] = "sha256:new-weights"
            return super().generate(*args, **kwargs)

    client, provider = local(tmp_path, RePulled())
    with pytest.raises(llm.LLMError) as caught:
        client.call("skeptic_a", "p", SCHEMA)
    assert caught.value.kind == llm.KIND_IDENTITY and len(provider.calls) == 1  # asked once, not retried
    assert rows(tmp_path / "cache.db") == []  # the reply is not cached
    line = json.loads((tmp_path / "drift" / "identity.jsonl").read_text(encoding="utf-8").splitlines()[-1])
    assert (line["expected"], line["seen"]) == ("sha256:fake-ska:1", "sha256:new-weights")


def test_an_unreadable_model_list_is_an_identity_refusal_with_a_trace_and_no_audit(tmp_path):
    class Down(FakeProvider):
        def installed_models(self):
            raise llm.LLMError("Ollama server not reachable: refused")

    client, provider = local(tmp_path, Down())
    with pytest.raises(llm.LLMError) as caught:
        client.call("skeptic_a", "p", SCHEMA)
    assert caught.value.kind == llm.KIND_IDENTITY and provider.calls == []
    line = json.loads((tmp_path / "drift" / "identity.jsonl").read_text(encoding="utf-8").splitlines()[-1])
    assert line["role"] == "skeptic_a" and line["why"].startswith("model list unreadable") and "time" in line
    led = Ledger(tmp_path / "ledger.db")
    runs = runs_in(led, tmp_path, 2)
    report = skeptic.audit_pending(llm.LLM(LOCAL_CFG, {"fake": Down()}, tmp_path / "c2.db"), led, runs)
    assert led.entries(ledger.AUDITED) == [] and led.entries(ledger.AUDIT_FAILED) == [] and "identity" in report.stopped


def test_a_cloud_cache_hit_reports_the_epochs_server_model(tmp_path):
    client, transport = cloud(tmp_path, [body()])
    client.call("skeptic_d", "p", SCHEMA, epoch="skeptic_d-e1")
    hit = client.call("skeptic_d", "p", SCHEMA, epoch="skeptic_d-e1", expect_model="vendor/model-x-2026")
    assert hit.cached and hit.model_identity == "vendor/model-x-2026" and len(transport.requests) == 1
    assert rows(tmp_path / "cache.db")[0][1] == "vendor/model-x"  # the cache table holds what it always held


def test_a_local_digest_other_than_the_epochs_is_refused_before_the_model_is_asked(tmp_path):
    client, provider = local(tmp_path)
    with pytest.raises(llm.LLMError) as caught:
        client.call("skeptic_a", "p", SCHEMA, epoch="skeptic_a-e1", expect_model="sha256:old")
    assert caught.value.kind == llm.KIND_IDENTITY and provider.calls == [] and rows(tmp_path / "cache.db") == []
    assert client.call("skeptic_a", "p", SCHEMA, expect_model="sha256:fake-ska:1").model_identity == "sha256:fake-ska:1"


def test_a_provider_without_digests_is_refused(tmp_path):
    class NoDigest(FakeProvider):
        model_digest = None

    client, provider = local(tmp_path, NoDigest())
    with pytest.raises(llm.LLMError) as caught:
        client.call("skeptic_a", "p", SCHEMA)
    assert caught.value.kind == llm.KIND_IDENTITY and provider.calls == []


@pytest.mark.slow  # 0.33-0.52 s (2026-11-30 durations); keeps the default run under 28 s
def test_ollama_digest_from_the_model_list_and_unreachable_fails_closed(monkeypatch):
    monkeypatch.setattr("ollama.Client", FakeOllamaClient)
    assert llm.OllamaProvider(LOCAL_CFG["llm"]).model_digest("sci:1") == "sha256:abc"
    with pytest.raises(llm.LLMError) as missing:
        llm.OllamaProvider(LOCAL_CFG["llm"]).model_digest("ska:1")
    assert missing.value.kind == llm.KIND_IDENTITY
    monkeypatch.setattr("ollama.Client", BrokenOllamaClient)
    with pytest.raises(llm.LLMError) as down:
        llm.OllamaProvider(LOCAL_CFG["llm"]).model_digest("sci:1")
    assert down.value.kind == llm.KIND_IDENTITY


# ---- cloud roles: the epoch and the server model ---------------------------------------------------------------------

def test_a_cloud_call_without_an_epoch_is_refused_before_anything_is_looked_up_or_sent(tmp_path):
    client, transport = cloud(tmp_path)
    for epoch in (None, ""):
        with pytest.raises(llm.LLMError) as caught:
            client.call("skeptic_d", "p", SCHEMA, epoch=epoch)
        assert caught.value.kind == llm.KIND_IDENTITY
    assert transport.requests == [] and rows(tmp_path / "cache.db") == []
    assert not (tmp_path / "calls.jsonl").exists()  # not even an attempt was logged: nothing was sent


def test_a_cloud_session_needs_no_ollama(tmp_path, monkeypatch):
    monkeypatch.setattr("ollama.Client", BrokenOllamaClient)  # amendment 2, item 7a: item 10 is for Ollama roles only
    client, transport = cloud(tmp_path, [body()])
    assert client.call("skeptic_d", "p", SCHEMA, epoch="skeptic_d-e1").data == {"n": 1}


def test_one_prompt_under_two_epochs_gives_two_keys(tmp_path):
    client, transport = cloud(tmp_path, [body(), body(response_id="resp-2")])
    assert not client.call("skeptic_d", "p", SCHEMA, epoch="skeptic_d-e1").cached
    assert client.call("skeptic_d", "p", SCHEMA, epoch="skeptic_d-e1").cached  # same epoch: served from the cache
    second = client.call("skeptic_d", "p", SCHEMA, epoch="skeptic_d-e2")
    assert not second.cached and len(transport.requests) == 2 and len(rows(tmp_path / "cache.db")) == 2


def test_the_result_and_the_call_log_carry_server_model_response_id_and_fingerprint(tmp_path):
    client, _ = cloud(tmp_path, [body(response_id="resp-9", fingerprint="fp_7")])
    result = client.call("skeptic_d", "p", SCHEMA, epoch="skeptic_d-e1")
    assert (result.epoch, result.model_identity, result.response_id, result.system_fingerprint) == \
        ("skeptic_d-e1", "vendor/model-x-2026", "resp-9", "fp_7")
    logged = json.loads((tmp_path / "calls.jsonl").read_text(encoding="utf-8").splitlines()[-1])
    assert (logged["server_model"], logged["response_id"], logged["system_fingerprint"]) == \
        ("vendor/model-x-2026", "resp-9", "fp_7")


def test_a_changed_fingerprint_is_carried_and_causes_nothing(tmp_path):
    client, _ = cloud(tmp_path, [body(fingerprint="fp_1"), body(fingerprint="fp_2")])
    first = client.call("skeptic_d", "a", SCHEMA, epoch="skeptic_d-e1", expect_model="vendor/model-x-2026")
    second = client.call("skeptic_d", "b", SCHEMA, epoch="skeptic_d-e1", expect_model="vendor/model-x-2026")
    assert (first.system_fingerprint, second.system_fingerprint) == ("fp_1", "fp_2") and second.data == {"n": 1}


@pytest.mark.parametrize("seen", ["vendor/model-x-2027", "vendor/model-x", "", None])
def test_a_server_model_that_differs_or_is_missing_stops_and_stores_nothing(tmp_path, seen):
    client, transport = cloud(tmp_path, [body(server_model=seen)])
    with pytest.raises(llm.LLMError) as caught:
        client.call("skeptic_d", "p", SCHEMA, epoch="skeptic_d-e1", expect_model="vendor/model-x-2026")
    assert caught.value.kind == llm.KIND_IDENTITY and caught.value.kind in llm.STOP_KINDS
    assert len(transport.requests) == 1  # not retried: the same request would meet the same model
    assert rows(tmp_path / "cache.db") == []  # the reply is not cached
    line = json.loads((tmp_path / "drift" / "identity.jsonl").read_text(encoding="utf-8").splitlines()[-1])
    assert (line["role"], line["epoch"], line["expected"], line["seen"]) == \
        ("skeptic_d", "skeptic_d-e1", "vendor/model-x-2026", seen)
    assert '"n"' not in json.dumps(line)  # no reply text in the identity log


def test_the_first_reply_of_a_new_cloud_epoch_needs_a_server_model(tmp_path):
    client, _ = cloud(tmp_path, [body(server_model=None), body()])
    with pytest.raises(llm.LLMError) as caught:
        client.call("skeptic_d", "p", SCHEMA, epoch="skeptic_d-e1")  # no expectation yet: present is enough
    assert caught.value.kind == llm.KIND_IDENTITY
    assert client.call("skeptic_d", "p", SCHEMA, epoch="skeptic_d-e1").model_identity == "vendor/model-x-2026"


def test_a_drift_call_writes_nothing_to_the_cache(tmp_path):
    client, transport = cloud(tmp_path, [body(), body(), body()])
    client.call("skeptic_d", "p", SCHEMA, epoch="skeptic_d-e1")
    before = rows(tmp_path / "cache.db")
    again = client.call("skeptic_d", "p", SCHEMA, epoch="skeptic_d-e1", refresh=True, cache_write=False)
    assert not again.cached and len(transport.requests) == 2 and rows(tmp_path / "cache.db") == before


# ---- the audit path ----------------------------------------------------------------------------------------------------

def runs_in(led, tmp_path, n):
    runs = tmp_path / "runs"
    for i in range(n):
        add_ran_run(led, runs, f"h{i}", f"r{i}", script=f"x = {i}\n")
    return runs


def test_an_identity_stop_in_a_review_pass_stores_no_audit_and_leaves_the_runs_waiting(tmp_path):
    led = Ledger(tmp_path / "ledger.db")
    runs = runs_in(led, tmp_path, 3)
    # The first reply opens skeptic_d-e1 with its server model; the second names another one.
    client, transport = cloud(tmp_path, [body(PASS_REPLY), body(PASS_REPLY, server_model="vendor/model-x-2027")])
    report = skeptic.audit_pending(client, led, runs, role="skeptic_d")
    (epoch,) = ledger.epoch_records(led, "skeptic_d")
    assert (epoch["epoch"], epoch["model_identity"]) == ("skeptic_d-e1", "vendor/model-x-2026")
    assert [e.payload["run_id"] for e in led.entries(ledger.AUDITED)] == ["r0"] and report.failures == []
    assert "identity" in report.stopped and led.entries(ledger.AUDIT_FAILED) == []
    assert len(transport.requests) == 2  # r2 was not asked: the queue asks nothing more of that model
    assert [e.payload["run_id"] for e, _ in skeptic._waiting(led, "skeptic_d")] == ["r1", "r2"]


@pytest.mark.parametrize("given", ["smoke", "skeptic_d-e2", "skeptic_a-e1", "skeptic_d-e0", ""])
def test_a_review_pass_given_anything_but_the_current_epoch_sends_and_stores_nothing(tmp_path, given):
    led = Ledger(tmp_path / "ledger.db")
    runs = runs_in(led, tmp_path, 2)
    client, transport = cloud(tmp_path)
    before = len(led.entries())
    report = skeptic.audit_pending(client, led, runs, role="skeptic_d", epoch=given)
    assert transport.requests == [] and len(led.entries()) == before and "identity" in report.stopped


def test_audits_carry_the_epoch_and_who_answered(tmp_path):
    led = Ledger(tmp_path / "ledger.db")
    runs = runs_in(led, tmp_path, 1)
    client, _ = cloud(tmp_path, [body(PASS_REPLY, response_id="resp-5", fingerprint="fp_3")])
    skeptic.audit_pending(client, led, runs, role="skeptic_d", epoch="skeptic_d-e1")
    payload = led.entries(ledger.AUDITED)[0].payload
    assert (payload["epoch"], payload["model_identity"], payload["response_id"], payload["system_fingerprint"]) ==         ("skeptic_d-e1", "vendor/model-x-2026", "resp-5", "fp_3")
    local_led = Ledger(tmp_path / "local.db")
    local_runs = runs_in(local_led, tmp_path / "l", 1)
    local_client, _ = local(tmp_path / "l", FakeProvider([PASS_REPLY]))
    skeptic.audit_pending(local_client, local_led, local_runs, role="skeptic_a")
    local_payload = local_led.entries(ledger.AUDITED)[0].payload
    assert (local_payload["epoch"], local_payload["model_identity"]) == ("skeptic_a-e1", "sha256:fake-ska:1")
