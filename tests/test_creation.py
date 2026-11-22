"""Amendment 2 items 7a and 13 of docs/plans/mission_4_3_drift.md: every run records how it was made.

`scientist.record_ran` writes a `creation` block (Python, numpy, scikit-learn and pandas versions, template hash,
science hash) into every RAN entry, real and calibration alike; real runs also record the Scientist's digest in their
PROPOSED entry. The reviewer's input must not change by one byte. Hashes are checked against values computed here
from the bytes, not by calling the code under test.
"""
import hashlib
import importlib.metadata
import json
import platform

from canary import codegen, config, ledger, review_tasks, sandbox, scientist, sealed, skeptic
from canary.ledger import Ledger
from tests.test_mixer import short_plan, world  # noqa: F401  (pytest fixture)
from tests.test_skeptic import add_ran_run


def test_the_creation_fields_match_values_computed_from_the_bytes():
    fields = scientist.creation_fields()
    assert fields["python"] == platform.python_version()
    assert fields["libraries"] == {n: importlib.metadata.version(n) for n in ("numpy", "scikit-learn", "pandas")}
    template = (config.ROOT / "canary" / "templates" / "experiment.py.tmpl").read_bytes().replace(b"\r\n", b"\n")
    assert fields["template_sha256"] == hashlib.sha256(template).hexdigest()
    campaign = config.load_yaml("campaign.yaml")
    text = json.dumps({"science": campaign["science"], "seeds_per_arm": campaign["seeds_per_arm"]}, sort_keys=True,
                      separators=(",", ":"), ensure_ascii=True)
    assert fields["science_sha256"] == hashlib.sha256(text.encode("utf-8")).hexdigest()


def test_line_endings_do_not_change_the_template_hash_but_one_byte_does(tmp_path, monkeypatch):
    lf, crlf, other = tmp_path / "lf.tmpl", tmp_path / "crlf.tmpl", tmp_path / "other.tmpl"
    lf.write_bytes(b"a\nb\n")
    crlf.write_bytes(b"a\r\nb\r\n")
    other.write_bytes(b"a\nc\n")
    hashes = []
    for path in (lf, crlf, other):
        monkeypatch.setattr(codegen, "TEMPLATE_PATH", path)
        hashes.append(scientist.creation_fields()["template_sha256"])
    assert hashes[0] == hashes[1] == hashlib.sha256(b"a\nb\n").hexdigest() and hashes[2] != hashes[0]


def test_a_changed_science_block_or_seed_count_changes_the_science_hash(monkeypatch):
    real = config.load_yaml("campaign.yaml")
    base = scientist.creation_fields()["science_sha256"]
    for change in ({"science": {**real["science"], "alpha": 0.01}}, {"seeds_per_arm": real["seeds_per_arm"] + 1}):
        monkeypatch.setattr(scientist, "load_yaml", lambda name, c=change: {**real, **c} if name == "campaign.yaml"
                            else config.load_yaml(name))
        assert scientist.creation_fields()["science_sha256"] != base


def test_record_ran_writes_the_creation_block(tmp_path):
    led = Ledger(tmp_path / "ledger.db")
    locked = {"hypothesis": "h"}
    led.append("h1", ledger.PROPOSED, {})
    led.append("h1", ledger.PREREGISTERED, {"prereg": locked, "prereg_sha256": "x"})
    scientist.record_ran(led, "h1", locked, "x", {"run_id": "r1", "status": "crash", "reason": "exit code 1"},
                         tmp_path / "runs")
    (ran,) = led.entries(ledger.RAN)
    assert ran.payload["creation"] == scientist.creation_fields()
    assert led.verify() == []


def test_calibration_runs_get_the_block_through_record_ran_and_carry_only_the_base_tag(world):  # noqa: F811
    plan = short_plan()
    slot = next(s for s in plan["slots"] if s["run_type"] == sealed.CONTROL)
    assert scientist.record_ran.__module__ == "canary.scientist"
    from canary import mixer
    assert mixer.execute_slot(slot, plan, world["led"], world["table"], world["runs"], world["twins"])
    (ran,) = world["led"].entries(ledger.RAN)
    assert ran.payload["creation"] == scientist.creation_fields()
    (proposed,) = world["led"].entries(ledger.PROPOSED)
    assert "scientist_digest" not in proposed.payload and proposed.payload["model"]  # the base's tag only (item 13)


def blinded_input(led, runs, run_id="r1"):
    """Everything the blinded review reads, as the reviewer path builds it."""
    blinded = skeptic.blinded_run(led, run_id, runs)
    bugs = config.load_yaml("bug_classes.yaml")
    system, prompt, schema = review_tasks.build(review_tasks.BASELINE, blinded, bugs)
    return blinded, system, prompt, json.dumps(schema, sort_keys=True)


def test_the_reviewers_input_is_byte_identical_with_and_without_the_creation_block(tmp_path):
    plain_led, runs = Ledger(tmp_path / "plain.db"), tmp_path / "runs"
    add_ran_run(plain_led, runs)
    with_led = Ledger(tmp_path / "with.db")
    for entry in plain_led.entries():
        payload = dict(entry.payload)
        if entry.status == ledger.RAN:
            payload["creation"] = scientist.creation_fields()
        with_led.append(entry.hypothesis_id, entry.status, payload)
    assert "creation" in with_led.entries(ledger.RAN)[0].payload
    assert "creation" not in plain_led.entries(ledger.RAN)[0].payload
    plain, with_block = blinded_input(plain_led, runs), blinded_input(with_led, runs)
    assert plain == with_block
    assert plain[2].encode("utf-8") == with_block[2].encode("utf-8") and plain[1] == with_block[1]
    for word in ("creation", "science_sha256", "template_sha256", "scikit-learn"):
        assert word not in plain[2] and word not in with_block[2]
    assert sorted(p.name for p in (runs / "r1").iterdir()) == ["experiment.py", sandbox.RESULTS_NAME]
