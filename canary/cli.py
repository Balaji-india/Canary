"""Command line for Canary. Run with `python -m canary.cli <command>`."""
from __future__ import annotations

import argparse
import functools
import hashlib
import importlib.metadata
import json
import platform
import random
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import yaml

from canary import (codegen, config, controls, datasets, ledger, llm, mixer, padding, prereg, sandbox, scientist,
                    sealed, skeptic, trust)
from canary.saboteur import classes as bug_classes
from canary.saboteur import impact, transforms

REQUIRED_PACKAGES = ["numpy", "pandas", "scipy", "scikit-learn", "pyyaml", "python-dotenv",
                     "sentence-transformers", "matplotlib", "streamlit", "pytest", "ollama"]
MIN_FREE_DISK_GB = 5


def _line(ok: bool, label: str, detail: str = "") -> bool:
    print(f"[{'OK' if ok else 'FAIL'}] {label}{': ' + detail if detail else ''}")
    return ok


def check_python() -> bool:
    ok = sys.version_info >= (3, 11)
    in_venv = sys.prefix != sys.base_prefix
    return _line(ok and in_venv, "Python", f"{platform.python_version()}, "
                 f"{'in venv' if in_venv else 'NOT in the venv (run .venv\\Scripts\\activate)'}")


def check_packages() -> bool:
    missing = []
    for pkg in REQUIRED_PACKAGES:
        try:
            importlib.metadata.version(pkg)
        except importlib.metadata.PackageNotFoundError:
            missing.append(pkg)
    return _line(not missing, "Packages", f"missing {missing}" if missing else f"{len(REQUIRED_PACKAGES)} installed")


def check_git() -> bool:
    if not shutil.which("git"):
        return _line(False, "Git", "not found")
    out = subprocess.run(["git", "rev-parse", "--is-inside-work-tree"], cwd=config.ROOT,
                         capture_output=True, text=True, timeout=10)
    return _line(out.returncode == 0, "Git", "repository OK" if out.returncode == 0 else "not a repository")


def check_disk() -> bool:
    free = shutil.disk_usage(config.ROOT).free / 1024**3
    return _line(free >= MIN_FREE_DISK_GB, "Disk", f"{free:.1f} GB free")


def installed_ollama_models() -> set[str]:
    import ollama

    return {m.model for m in ollama.Client(timeout=10).list().models}


def check_cloud_roles(cfg: dict) -> bool:
    """One line per cloud role: provider, model, and whether its key is present. Never prints the key, never calls.

    A missing key is a note, not a failure: Canary runs without any cloud role.
    """
    ok = True
    for role in config.cloud_roles(cfg):
        if "use_role" in cfg["roles"][role]:
            continue
        settings = cfg["roles"][role]
        entry = cfg["providers"][settings["provider"]]
        if settings["model"] not in entry["models"]:
            ok = _line(False, f"Cloud {role}", f"{settings['model']} is not on {settings['provider']}'s allow-list")
            continue
        key = "key present" if llm.read_key(entry["key_env"]) else \
            f"key missing (add {entry['key_env']} to .env; needed only for the ceiling check)"
        _line(True, f"Cloud {role}", f"{settings['provider']} {settings['model']}, {key}, not called")
    return ok


def check_models() -> bool:
    cfg = config.load_yaml("models.yaml")
    if cfg["provider"] != "ollama":
        return _line(False, "Models", f"provider '{cfg['provider']}' is not supported yet")
    cloud_ok = check_cloud_roles(cfg)
    try:
        installed = installed_ollama_models()
    except Exception as exc:  # the client raises several types when the server is down
        return _line(False, "Ollama", f"server not reachable ({exc}). Start the Ollama app.")
    _line(True, "Ollama", f"server running, {len(installed)} models installed")

    ok = cloud_ok
    clashes = config.family_clashes(cfg)
    if clashes:
        ok = _line(False, "Model families", f"same family as the Scientist: {clashes}")
    for choice in config.resolve_roles(cfg, installed):
        if choice.model is None:
            ok = _line(False, f"Model {choice.role}",
                       f"run: ollama pull {choice.preferred}  (or the fallback: ollama pull {choice.fallback})")
        else:
            note = f" (fallback; preferred {choice.preferred} is not installed)" if choice.used_fallback else ""
            _line(True, f"Model {choice.role}", choice.model + note)
    return ok


def check_datasets() -> bool:
    cfg = config.load_yaml("datasets.yaml")
    ok = True
    for entry in cfg["sklearn"] + cfg["openml"]:
        try:
            frame = datasets.load_dataset(entry["name"])
            problem = datasets.check_frame(frame, entry["classes"])
        except FileNotFoundError:
            problem = "not cached (run: python -m canary.cli cache-datasets)"
        if problem:
            ok = _line(False, f"Dataset {entry['name']}", problem)
        else:
            _line(True, f"Dataset {entry['name']}", f"{len(frame)} rows, {entry['classes']} classes")
    return ok


def cmd_doctor(_args: argparse.Namespace) -> int:
    checks = [check_python, check_packages, check_git, check_disk, check_models, check_datasets]
    # Run every check, so one failure does not hide the others.
    results = [check() for check in checks]
    print("\nDoctor: all OK" if all(results) else "\nDoctor: problems found (see FAIL lines)")
    return 0 if all(results) else 1


def cmd_cache_datasets(_args: argparse.Namespace) -> int:
    report = datasets.cache_openml()
    for name, status in report:
        print(f"{name}: {status}")
    return 1 if any(status.startswith("FAILED") for _, status in report) else 0


def cmd_run_config(args: argparse.Namespace) -> int:
    try:
        experiment = yaml.safe_load(Path(args.path).read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        print(f"Cannot read {args.path}: {exc}")
        return 2
    record = sandbox.run_config(experiment, timeout_s=args.timeout)
    run_dir = sandbox.RUNS_DIR / record["run_id"]
    print(f"Run {record['run_id']}: {record['status']}" + (f" ({record['reason']})" if record["reason"] else ""))
    print(f"Folder: {run_dir}")
    if record["status"] == sandbox.STATUS_OK:
        results = json.loads((run_dir / sandbox.RESULTS_NAME).read_text(encoding="utf-8"))
        for arm in ("control", "treatment"):
            print(f"{arm} {results['metric']}: mean {statistics.fmean(results[arm]):.4f} over "
                  f"{len(results[arm])} seeds")
    elif record["stderr_tail"].strip():
        print("Last error line: " + record["stderr_tail"].strip().splitlines()[-1])
    failed, total = sandbox.crash_rate()
    print(f"Failed runs so far: {failed} of {total} executed")
    return 0 if record["status"] == sandbox.STATUS_OK else 1


SMOKE_PROMPT = 'What is 2 + 3? Reply as JSON with "answer" (the number) and "word" (that number spelled in English).'
SMOKE_SCHEMA = {"type": "object", "required": ["answer", "word"], "additionalProperties": False,
                "properties": {"answer": {"type": "integer"}, "word": {"type": "string"}}}


def cmd_llm_smoke(_args: argparse.Namespace) -> int:
    """Prove each role returns schema-valid JSON from the real model, then that a repeat comes from the cache."""
    client = llm.LLM()
    cloud = set(config.cloud_roles(client.cfg))
    roles = [role for role, cfg in client.cfg["roles"].items() if "use_role" not in cfg and role not in cloud]
    if cloud:  # a routine check must never spend a daily quota
        print(f"Skipping cloud roles (use cloud-smoke --role R): {', '.join(sorted(cloud))}")
    ok = True
    for label, refresh in (("live", True), ("repeat", False)):
        queue = llm.ModelQueue(client)
        for role in roles:
            queue.add(role, SMOKE_PROMPT, SMOKE_SCHEMA, refresh=refresh)
        for result in queue.run():
            if result.error:
                ok = _line(False, f"{label} {result.role}", result.error)
            else:
                source = "cache" if result.cached else f"{result.attempts} attempt(s)"
                _line(True, f"{label} {result.role}", f"{result.model}, {result.seconds:.1f} s, {source}: "
                      f"{json.dumps(result.data)}")
    client.release()
    print("\nllm-smoke: all OK" if ok else "\nllm-smoke: problems found (see FAIL lines)")
    return 0 if ok else 1


SMOKE_RUN = "1875ec26"  # an old real run that is in no batch (outline section 2): never a batch run


SMOKE_LABEL = "smoke"


def _smoke_requests(client: llm.LLM, role: str, runs_dir: Path = sandbox.RUNS_DIR,
                    led: ledger.Ledger | None = None) -> list[tuple[str, str, str | None, dict]]:
    """(label, prompt, system, schema) for the toy prompt and the role's own review prompt on the smoke run.

    Only the task the role will run is sent (the ceiling check's 2-cell design uses the baseline prompt only).
    """
    from canary import review_tasks

    blinded = skeptic.blinded_run(led or ledger.Ledger(), SMOKE_RUN, runs_dir)
    bugs = config.load_yaml("bug_classes.yaml")
    requests = [("toy", SMOKE_PROMPT, None, SMOKE_SCHEMA)]
    task = skeptic.task_of(client.cfg, role)
    system, prompt, schema = review_tasks.build(task, blinded, bugs)
    requests.append((f"review {task}", prompt, system, schema))
    return requests


def cmd_cloud_smoke(args: argparse.Namespace, runs_dir: Path = sandbox.RUNS_DIR, led: ledger.Ledger | None = None) -> int:
    """The live check of a cloud role before any batch (outline section 2). `--dry` sends nothing and needs no key.

    Live, it sends the toy prompt, the role's review prompt of old run 1875ec26, then that one again with the cache
    bypassed: 3 calls. Sending a blinded run needs the student's OK, so the live form also needs `--send`.
    """
    client = llm.LLM()
    if args.role not in client.cfg["roles"] or client.cloud_entry(args.role) is None:
        print(f"{args.role} is not a cloud role. Cloud roles: {', '.join(config.cloud_roles(client.cfg))}")
        return 2
    entry = client.cloud_entry(args.role)
    provider, model, temperature = client.resolve(args.role)
    options = client.options(args.role)
    requests = _smoke_requests(client, args.role, runs_dir, led)
    if args.dry:
        print(f"Dry run: nothing is sent and no key is read. POST {entry['base_url'].rstrip('/')}/chat/completions "
              f"({provider}, {model}).")
        for label, prompt, system, schema in requests:
            body = llm.build_request(entry, model, prompt, system, schema, temperature, client.settings["seed"], options)
            print(f"\n--- {label}: prompt SHA-256 {hashlib.sha256(prompt.encode('utf-8')).hexdigest()}, wire schema "
                  f"SHA-256 {llm._sha256_json(llm.wire_schema(schema))}")
            print(json.dumps(body, indent=1))
        return 0
    if not args.send:
        print("This sends a blinded run to the cloud and spends daily quota. It needs the student's OK: add --send "
              "(or use --dry to see the requests without sending).")
        return 2
    ok, replies = True, {}
    review = requests[1][0]
    for label, prompt, system, schema in requests + [("repeat", *requests[1][1:])]:
        try:
            # "smoke" is a label, never an epoch: nothing is read from or written to the cache and no audit is
            # stored, and every review path refuses it (amendment 2 item 13, point 4).
            result = client.call(args.role, prompt, schema, system=system, refresh=True, cache_write=False,
                                 epoch=SMOKE_LABEL)
            replies[label] = result.data
            log = _last_call_record()
            _line(True, label, f"{result.seconds:.1f} s, {result.attempts} attempt(s), parse_reply OK; server model "
                  f"{log.get('server_model')}, tokens {log.get('prompt_tokens')}+{log.get('completion_tokens')} "
                  f"(reasoning {log.get('reasoning_tokens')}), finish {log.get('finish_reason')}")
        except llm.LLMError as exc:
            ok = _line(False, label, f"{exc.kind}: {exc}")
            if exc.kind in llm.STOP_KINDS:
                break
    if review in replies and "repeat" in replies:
        same = replies[review] == replies["repeat"]
        print(f"Repeat equals first: {same}" + ("" if same else " (write 'temperature 0 not verifiable' in the lock)"))
    print(f"\ncloud-smoke: {'all OK' if ok else 'problems found (see FAIL lines)'}. Every attempt is in "
          f"{llm.CALL_LOG_PATH}.")
    return 0 if ok else 1


def _last_call_record() -> dict:
    path = llm.CALL_LOG_PATH
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    return json.loads(lines[-1]) if lines else {}


def cmd_science(args: argparse.Namespace) -> int:
    """Propose, lock, run and judge N hypotheses. Stops at the first model failure; finished entries stay."""
    client = llm.LLM()
    led = ledger.Ledger()
    table = sealed.SealedTable()
    scientist.seal_unsealed_runs_as_real(led, table)
    code = 0
    for number in range(1, args.hypotheses + 1):
        try:
            locked, model = scientist.propose(client, args.question, led, table)
        except (llm.LLMError, scientist.ProposalRejected) as exc:
            print(f"Hypothesis {number}: no proposal. {exc}")
            code = 1
            break
        outcome = scientist.run_locked(locked, model, led, table)
        verdict = outcome.verdict
        print(f"Hypothesis {number}: {outcome.hypothesis}")
        print(f"  Locked {outcome.prereg_sha256[:16]}, run {outcome.run_id}: {outcome.run_status}")
        if verdict["ci_low"] is None:
            print(f"  Verdict: {verdict['outcome']} ({verdict.get('reason', 'too few seeds')})")
        else:
            print(f"  Verdict: {verdict['outcome']} (effect {verdict['mean_effect']:+.4f}, "
                  f"CI [{verdict['ci_low']:+.4f}, {verdict['ci_high']:+.4f}], min {verdict['min_effect']})")
    code = max(code, _run_audits(client, led))
    client.release()
    return code


# Batches no LLM may ever review (student, 2026-11-13 and 2026-11-15; docs/plans/tripwire_test.md, section 4):
# `reaudit` and `rescore` refuse them by name, and `audit` leaves them out with every other no-audit batch.
NEVER_LLM_REVIEWED = frozenset({"tripwire-test-1"})


def no_audit_run_ids(plans_dir: Path | None = None) -> tuple[set[str], list[str]]:
    """(run IDs, batch names) of the batches `audit` must leave out: every batch planned with `--no-audit` (its stored
    plan says `"no_audit": true`; such a batch is reviewed only by an explicit `reaudit`) and NEVER_LLM_REVIEWED.

    Why: `audit` reviews every run still waiting for the default role, and a no-audit batch's runs all wait for it, so
    one bare `audit` would have had a local model review all 360 runs of `tripwire-test-1` (found 2026-11-19). Reads the
    stored batch plans and the sealed table (only to list a batch's run IDs), never from the reviewer's code path."""
    plans_dir = plans_dir or sealed.PLANS_DIR
    if not sealed.SEALED_DB_PATH.exists():  # opening a SealedTable would create the file
        return set(), []
    batches = set(NEVER_LLM_REVIEWED)
    for path in plans_dir.glob("*.json"):
        if path.name.endswith(".length_check.json"):
            continue
        plan = json.loads(path.read_text(encoding="utf-8"))
        if plan.get("no_audit"):
            batches.add(plan.get("batch", path.stem))
    table = sealed.SealedTable(sealed.SEALED_DB_PATH)
    runs = {t.run_id for t in table.all() if t.details.get("batch") in batches}
    return runs, sorted(batches)


def _run_audits(client: llm.LLM, led: ledger.Ledger) -> int:
    """Review every run still waiting and print the outcome, leaving out no-audit batches (`no_audit_run_ids`).
    Returns 1 if any could not be reviewed."""
    left_out, batches = no_audit_run_ids()
    run_ids = None
    if left_out:
        run_ids = {e.payload["run_id"] for e in led.entries(ledger.RAN) if "run_id" in e.payload} - left_out
        print(f"Left out: the runs of no-audit batches ({', '.join(batches)}); only an explicit reaudit reviews them.")
    report = skeptic.audit_pending(client, led, run_ids=run_ids)
    for item in report.audited:
        audit = item.get("decision") or item["audit"]  # the code's verdict, whatever the review task
        label = audit["verdict"] + (f" {audit['bug_class']}" if audit["bug_class"] else "")
        source = "cache" if item["cached"] else f"{item['attempts']} attempt(s)"
        print(f"Audit {item['hypothesis_id'][:8]} by {item['model']} ({source}): {label}, "
              f"confidence {item['audit'].get('confidence')}")
        print(f"  Evidence: {audit['evidence']}")
    for item in report.no_results:
        print(f"Graveyard {item['hypothesis_id'][:8]}: {item['cause']}")
    for error in report.errors:
        print(f"[FAIL] {error}")
    print(f"Audits: {len(report.audited)} stored, {len(report.no_results)} without results, "
          f"{len(report.errors)} failed")
    return 1 if report.errors else 0


def cmd_audit(_args: argparse.Namespace) -> int:
    client = llm.LLM()
    code = _run_audits(client, ledger.Ledger())
    client.release()
    return code


def cmd_sabotage_check(args: argparse.Namespace) -> int:
    """Run every bug variant on real data and show its impact: how far it moves the numbers from its clean twin.

    Runs go to a temporary folder: these are checks of the Saboteur, not experiments, so they must stay out of the
    crash rate and the ledger.
    """
    experiment = yaml.safe_load(Path(args.path).read_text(encoding="utf-8"))
    print(f"{experiment['dataset']}, {experiment['control']['model']}, {experiment['metric']}")
    print(f"{'variant':<12} {'status':<14} {'d_control':>10} {'d_treat':>8} {'d_effect':>9}  class")
    failures, records = 0, []
    with tempfile.TemporaryDirectory() as folder:
        for bug_id, tier in sorted(transforms.TRANSFORMS):
            label = f"{bug_id} {tier}"
            reason = bug_classes.why_not_applicable(bug_id, tier, experiment)
            if reason:
                print(f"{label:<12} skipped: {reason}")
                continue
            try:
                record = impact.run_canary(experiment, bug_id, tier, Path(folder))
            except bug_classes.NotApplicable as exc:
                print(f"{label:<12} skipped: {exc}")
                continue
            records.append(record.to_dict())
            found = record.impact
            if found is None:
                failures += 1
                print(f"{label:<12} {record.status:<14} {record.reason}")
                continue
            print(f"{label:<12} {'ok':<14} {found['control']:>+10.4f} {found['treatment']:>+8.4f} "
                  f"{found['effect']:>+9.4f}  {impact.impact_class(found)}")
    if args.json:
        Path(args.json).write_text(json.dumps(records, indent=1), encoding="utf-8")
    print(f"sabotage-check: {'all ran' if not failures else f'{failures} FAILED'}")
    return 1 if failures else 0


def cmd_controls_check(args: argparse.Namespace) -> int:
    """Run a control, a sham and a canary through the sealed path on real data, and test what each promises."""
    experiment = yaml.safe_load(Path(args.path).read_text(encoding="utf-8"))
    reason = controls.why_not_clean(experiment)
    if reason:
        print(f"Not usable as a clean base: {reason}")
        return 1
    results = [_line(ok, label, detail) for label, ok, detail in controls.check_config(experiment, random.Random())]
    print(f"\ncontrols-check: {'all OK' if all(results) else 'problems found (see FAIL lines)'}")
    return 0 if all(results) else 1


def _posterior_row(label: str, p: trust.Posterior) -> str:
    low, high = p.interval()
    return f"  {label:<20} {p.successes:>4} of {p.n:<4} Beta({p.alpha}, {p.beta})  mean {p.mean:.3f}  90% [{low:.3f}, {high:.3f}]"


def _print_trust(summary: trust.TrustSummary, excluded: dict[str, int]) -> None:
    low, high = summary.overall_recall_interval
    tested = len(summary.per_class) - len(summary.untested)
    print("Recall per class (a catch is any flag, on canary-measure runs only):")
    for bug_id, posterior in summary.per_class.items():
        print(_posterior_row(bug_id, posterior) + ("  UNTESTED: prior only" if posterior.n == 0 else ""))
    print(f"Overall recall: mean {summary.overall_recall_mean:.3f}, 90% [{low:.3f}, {high:.3f}], "
          f"tested {tested} of {len(summary.per_class)} classes")
    if summary.untested:
        print(f"  Untested classes count at their prior, so this figure is not fully measured: {', '.join(summary.untested)}")
    print(f"Worst tested class: {summary.worst_class or 'none tested yet'}")
    print("Recall by impact:")
    for group, posterior in summary.by_impact.items():
        print(_posterior_row(group, posterior))
    print("Recall by tier:")
    for tier, posterior in summary.by_tier.items():
        print(_posterior_row(tier, posterior))
    print("Flagged and named the right class:")
    print(_posterior_row("named right", summary.named_right))
    print("Specificity (a success is a pass on a clean run):")
    print(_posterior_row("controls", summary.control_specificity))
    print(_posterior_row("shams", summary.sham_specificity))
    print(_posterior_row("combined", summary.specificity))
    print("Audits left out of recall and specificity: " + ", ".join(f"{k} {v}" for k, v in excluded.items()))


# Fixed made-up outcomes for `trust --demo`: (bug, tier, harmful?, caught, missed). B03-B10 stay untested on purpose.
DEMO_CANARIES = [("B01", "obvious", True, 8, 2), ("B02", "subtle", False, 3, 7)]
DEMO_CLEAN = [(sealed.CONTROL, 9, 1), (sealed.SHAM, 7, 3)]  # (type, passed, flagged)


def _fill_demo(table: sealed.SealedTable, led: ledger.Ledger) -> None:
    """Write the synthetic outcomes through the real tables, so the demo exercises the same join as real data."""
    count = 0

    def add(run_type: str, flagged: bool, bug: str | None = None, tier: str | None = None, details: dict | None = None):
        nonlocal count
        count += 1
        hypothesis, run_id = f"demo-h{count}", f"demo-r{count}"
        table.seal(run_id, run_type, bug, tier, details=details)
        for status in (ledger.PROPOSED, ledger.PREREGISTERED, ledger.RAN):
            led.append(hypothesis, status, {})
        audit = {"verdict": "flag" if flagged else "pass", "bug_class": bug or "B01" if flagged else None}
        led.append(hypothesis, ledger.AUDITED, {"run_id": run_id, "role": trust.DEFAULT_ROLE, "audit": audit})

    for bug, tier, harmful, caught, missed in DEMO_CANARIES:
        details = {"impact": {"size": 0.1 if harmful else 0.0, "threshold": 0.005, "comparable": True}}
        for flagged in [True] * caught + [False] * missed:
            add(sealed.CANARY_MEASURE, flagged, bug, tier, details)
    for run_type, passed, flagged_count in DEMO_CLEAN:
        for flagged in [False] * passed + [True] * flagged_count:
            add(run_type, flagged)


def cmd_trust(args: argparse.Namespace) -> int:
    """Print the reviewer's measured trust. Reads the sealed table, so this is never called from the reviewer's path."""
    bug_ids = sorted(config.load_yaml("bug_classes.yaml"))
    draws = config.load_yaml("campaign.yaml")["monte_carlo_draws"]
    if args.demo:
        print("SYNTHETIC DEMO: made-up outcomes, not a measurement of any reviewer.\n")
        with tempfile.TemporaryDirectory() as folder:
            table = sealed.SealedTable(Path(folder) / "sealed.db")
            led = ledger.Ledger(Path(folder) / "ledger.db")
            _fill_demo(table, led)
            observations, excluded = trust.collect_observations(table, led, args.role)
        _print_trust(trust.summarize(observations, bug_ids, draws), excluded)
        return 0
    if not sealed.SEALED_DB_PATH.exists():  # checked first, because opening a SealedTable would create the file
        print("No sealed table yet, so there is nothing to measure. Mission 2.4 (`calibrate`) creates it.")
        return 0
    table, led = sealed.SealedTable(), ledger.Ledger()
    observations, excluded = trust.collect_observations(table, led, args.role, args.batch)
    scope = f"batch {args.batch}" if args.batch else "all batches"
    print(f"Reviewer role {args.role}, {scope}: {len(observations)} audited runs with a sealed type.\n")
    _print_trust(trust.summarize(observations, bug_ids, draws), excluded)
    failures = trust.collect_failures(table, led, args.role, args.batch)
    print("Failed audits and crashed runs, which count in no figure above:")
    for run_type, row in sorted(failures["by_type"].items()):
        print(f"  {run_type:<15} {row['sealed']} sealed, {row['audited']} audited ({row['failed_then_recovered']} after a failure), "
              f"{row['never_reviewed_failed']} failed and unreviewed, {row['not_reached']} not reached, {row['crashed']} crashed, "
              f"kinds {row['failure_kinds'] or 'none'}")
    # A tripwire record exists even for a run that crashed or timed out (fail closed: it flags), so such a run IS in the
    # figures above for a tripwire role, although the table lists it as crashed. Say so instead of hiding it.
    status = {e.payload["run_id"]: e.payload.get("run_status") for e in led.entries(ledger.RAN) if "run_id" in e.payload}
    opinions = {e.payload["run_id"] for e in led.entries(ledger.AUDITED) if e.payload.get("role") == args.role}
    batch_runs = {o.run_id for o in observations}
    crashed_with_opinion = sorted(r for r in opinions & batch_runs if status.get(r) not in (None, "ok"))
    if crashed_with_opinion:
        print(f"  Note: {len(crashed_with_opinion)} crashed or timed-out run(s) listed above as crashed hold an opinion "
              f"from {args.role} and ARE counted in the figures above: {', '.join(crashed_with_opinion[:5])}")
    return 0


def run_without_audit(client: llm.LLM, plan: dict, led: ledger.Ledger, table: sealed.SealedTable,
                      runs_dir: Path = sandbox.RUNS_DIR, twin_dir: Path = controls.TWINS_DIR,
                      plans_dir: Path = sealed.PLANS_DIR, log_path: Path | None = None) -> dict:
    """Run every unfinished slot of a batch and its length gate, and review nothing (`calibrate --no-audit`).

    Why: the ceiling check's extension batch is reviewed later by a cloud role (`reaudit`), in daily sessions, so no
    local model may audit it first. This is `mixer.run_batch` without its last step (mixer.py is frozen, so the steps
    are composed here from its public functions). Safe to call again: finished slots are skipped.
    """
    log_path = log_path or runs_dir / "campaign.log"
    batch = plan["batch"]
    finished = mixer.finished_slots(batch, led, table)
    waiting = [s for s in plan["slots"] if s["slot"] not in finished]
    timings = plans_dir / f"{batch}.timing.jsonl"
    timings.parent.mkdir(parents=True, exist_ok=True)
    mixer._log(log_path, f"batch {batch}: {len(plan['slots'])} slots, {len(waiting)} to run (no audit)")
    skipped = 0
    for number, slot in enumerate(waiting, 1):
        started = time.perf_counter()
        ran = mixer.execute_slot(slot, plan, led, table, runs_dir, twin_dir)
        seconds = time.perf_counter() - started
        skipped += not ran
        with timings.open("a", encoding="utf-8") as handle:  # names the type, so it stays beside the plan, off the log
            handle.write(json.dumps({"stage": "run", "slot": slot["slot"], "run_type": slot["run_type"],
                                     "bug_id": slot["bug_id"], "tier": slot["tier"], "ran": ran,
                                     "seconds": round(seconds, 2)}) + "\n")
        mixer._log(log_path, f"batch {batch}: run {number}/{len(waiting)} {'done' if ran else 'SKIPPED, no base fits'} "
                             f"in {seconds:.1f} s")
    check = None
    if plan.get("variants_only"):
        # Amendment 3 item 2: with no clean run the labelled gate would fail closed, so it is skipped and said so.
        mixer._log(log_path, f"batch {batch}: labelled length gate skipped (variants-only plan: no clean run, so it "
                             f"would fail closed); its gate is the unlabelled one of amendment 3 item 3 (b)")
    elif plan.get("length_match"):
        check = mixer.batch_length_check(client, led, table, batch, plan.get("role", skeptic.DEFAULT_ROLE), runs_dir)
        (plans_dir / f"{batch}.length_check.json").write_text(json.dumps(check, indent=1), encoding="utf-8")
        mixer._log(log_path, f"batch {batch}: length gate {'passed' if check['passes'] else 'FAILED'} "
                             f"({mixer.gate_text(check)})")
    mixer._log(log_path, f"batch {batch}: runs finished, nothing audited (--no-audit)")
    return {"ran": len(waiting) - skipped, "skipped": skipped, "length_check": check}


def human_queue_bases(pool: dict) -> list[str]:
    """The pool's bases whose baseline-guard record sends them to the human queue (G3 or G7), as short labels.

    Amendment 1 item 6 of docs/plans/mission_4_2_hidden_truth.md: such a base never enters a calibration batch. A G3
    clone labelled clean has a control weaker than the library default, which is what B09 plants; a G7 base's arms
    are the same once defaults are filled in. Bases without a guard record (pools built before the guard) pass.
    """
    from canary import baseline_guard

    labels = []
    for number, base in enumerate(pool.get("bases", []), 1):
        guard = base.get("guard") or {}
        if guard.get("outcome") == baseline_guard.HUMAN_QUEUE or guard.get("rule") in (baseline_guard.G3,
                                                                                         baseline_guard.G7):
            focus = base.get("focus") or {}
            labels.append(f"base {number} ({focus.get('dataset')} / {focus.get('metric')} / {focus.get('model')}, "
                          f"rule {guard.get('rule')})")
    return labels


def cmd_calibrate(args: argparse.Namespace) -> int:
    """Run a batch of canaries, controls and shams only, then have the Skeptic review them. Safe to resume."""
    settings = config.load_yaml("campaign.yaml")["calibrate"]
    path = mixer.plan_path(args.batch)
    # The rq4-b09 refusals come before anything is opened or written (no client, ledger, sealed table or backfill).
    variants = getattr(args, "variants", None)
    if variants:
        problems = variants_problems(args, path)
        if problems:
            for problem in problems:
                print(f"[REFUSED] {problem}")
            print("Nothing planned or written.")
            return 2
    elif args.batch == RQ4_B09_BATCH and not args.resume:
        print(f"Refused: {RQ4_B09_BATCH} is planned only with --variants (amendment 3 item 2).")
        return 2
    client, led, table = llm.LLM(), ledger.Ledger(), sealed.SealedTable()
    scientist.seal_unsealed_runs_as_real(led, table)
    if variants:
        return calibrate_variants(args, client, led, table, path)
    if args.resume:
        if not path.exists():
            print(f"Batch {args.batch} has no plan to resume.")
            return 2
        plan = json.loads(path.read_text(encoding="utf-8"))
    else:
        if args.runs is None:
            print("Give --runs N, or --resume to continue a batch.")
            return 2
        if path.exists():
            print(f"Batch {args.batch} already exists. Use --resume, or another batch name.")
            return 2
        pool_path = Path(args.pool) if args.pool else mixer.POOL_PATH
        if args.pool and not pool_path.exists():
            print(f"No pool at {pool_path}. Build it first: python -m canary.cli build-pool --out {args.pool}")
            return 2
        if args.role not in client.cfg["roles"]:
            print(f"Unknown role {args.role}. Roles: {', '.join(client.cfg['roles'])}")
            return 2
        pool = (json.loads(pool_path.read_text(encoding="utf-8")) if pool_path.exists()
                else mixer.build_pool(client, led, table))
        queued = human_queue_bases(pool)
        if queued:
            print(f"Pool {pool_path} refused: {len(queued)} base(s) with a human-queue guard result (G3 or G7) never "
                  f"enter a calibration batch: {'; '.join(queued)}. Stop and paste this; a filtered copy is made under "
                  f"amendment 1 item 6 of docs/plans/mission_4_2_hidden_truth.md.")
            return 2
        try:
            plan = mixer.plan_batch(args.batch, args.runs, pool, settings["seed"] if args.seed is None else args.seed,
                                    role=args.role)
        except mixer.MixerError as exc:
            print(f"Cannot plan this batch: {exc}")
            return 1
        plan["pool"] = str(pool_path)
        if args.no_audit:
            plan["no_audit"] = True  # kept in the plan, so a --resume never audits this batch by accident
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(plan, indent=1), encoding="utf-8")
    if args.no_audit or plan.get("no_audit"):
        if args.no_audit != bool(plan.get("no_audit")):
            print(f"Batch {args.batch} was planned {'without' if plan.get('no_audit') else 'with'} audits; resume it "
                  f"the same way ({'with' if plan.get('no_audit') else 'without'} --no-audit).")
            return 2
        if plan.get("variants_only"):
            print(f"Ledger length now: {_ledger_length(led)} (a resume: the length before the build is the one "
                  f"printed when the batch was planned).")
        outcome = run_without_audit(client, plan, led, table)
        check = outcome["length_check"]
        print(f"Batch {args.batch}: {outcome['ran']} runs done, {outcome['skipped']} skipped, nothing audited.")
        if check is not None:
            print(f"Length gate {'PASSED' if check['passes'] else 'FAILED'}: {mixer.gate_text(check)}.")
            if not check["passes"]:
                return 1
        if plan.get("variants_only"):
            print("Labelled length gate skipped (variants-only plan). Next (section 16 item 4, amendment 3 item 3 "
                  "(b)): python -m canary.cli b09-gate --after <the length printed before the build>, then "
                  "python -m canary.cli seed-collision --after <the same length>.")
            return 0
        print(f"Review it later with: python -m canary.cli reaudit --batch {args.batch} --role <role>")
        return 0
    report = mixer.run_batch(client, plan, led, table)
    if report.stopped:
        print(f"Stopped: {report.stopped} Fix that, then run: python -m canary.cli calibrate --batch {args.batch} --resume")
        return 1
    print(f"Batch {args.batch} finished. Results: python -m eval.rq1 --batch {args.batch}")
    return 0


# ---- Mission 4.2 row 10 (B2): rq4-b09, its gates and the RQ4 review order ------------------------------------------
# docs/plans/mission_4_2_hidden_truth.md sections 13-16. Rule (amendment 3 item 1): none of this reads
# data/sealed_plans/* or data/sealed.db. `calibrate --variants` writes its plan through calibrate's existing path, as
# every batch does. Batch membership comes from ledger ranges (amendment 3 item 3 (b), section 16 item 6).

RQ4_BANK_BATCH = "rq4-bank-1"
RQ4_B09_BATCH = "rq4-b09"
RQ4_BATCHES = (RQ4_BANK_BATCH, RQ4_B09_BATCH)
RQ4_B09_SEED = 1123  # amendment 3 item 2: not the bank's 1122, whose slots would get the same clone seeds and padding
RQ4_B09_POOL = config.DATA_DIR / "calibration" / "pool-3m.json"
RQ4_B09_ROLE = "skeptic_d"
RQ4_B09_VARIANTS = {("B06", "subtle"): 10, ("B09", "obvious"): 15, ("B09", "subtle"): 15}
RQ4_B09_TARGET = {"lines": 112, "chars": 6155}  # amendment 3 item 3 (a): the bank's own target
RQ4_BANK_SEQ = (3593, 4672)  # the bank's ran entries lie in this ledger range (amendment 3 item 3 (b))
RQ4_BANK_RUNS = 360
RQ4_B09_RUNS = 40
RQ4_RESULTS_DIR = config.ROOT / "eval" / "results" / "rq4"


class Rq4Refusal(RuntimeError):
    """An RQ4 command refuses: a count, a file or an argument is not what the plan fixes. Messages carry counts only."""


def _ledger_length(led: ledger.Ledger) -> int:
    entries = led.entries()
    return entries[-1].seq if entries else 0


def parse_variants(text: str) -> dict[tuple[str, str], int]:
    """`B06:subtle=10,B09:obvious=15` as {(bug, tier): count}. An unknown variant, a variant given twice or a count that
    is not a positive whole number raises ValueError."""
    cells: dict[tuple[str, str], int] = {}
    for part in text.split(","):
        name, _, count = part.strip().partition("=")
        bug, _, tier = name.partition(":")
        key = (bug.strip(), tier.strip())
        if key not in transforms.TRANSFORMS:
            raise ValueError(f"unknown variant {name.strip()!r} (write it as B06:subtle=10)")
        if key in cells:
            raise ValueError(f"{name.strip()} is given twice")
        if not count.strip().isdigit() or int(count) < 1:
            raise ValueError(f"{name.strip()}: the count must be a positive whole number")
        cells[key] = int(count)
    return cells


def plan_variants(batch: str, variants: dict[tuple[str, str], int], pool: dict, seed: int, role: str) -> dict:
    """The variants-only planner (amendment 3 item 2; correction 1 item 1): canary slots of the given variants only.

    `mixer.plan_batch` plans every variant and mixer.py is frozen, so its steps are repeated here for canary cells,
    with ONE generator, random.Random(seed), used in plan_batch's order: each cell's usable bases (exactly those
    `mixer._usable` accepts) shuffled once at the cell's first slot, in plan_batch's variant order (sorted TRANSFORMS),
    then rotated one place per slot (mixer.py:178-192); then the slot shuffle (mixer.py:193); then the numbering
    (:194-195). Without the slot shuffle one variant could fill the first or last stretch of the review order. There
    is no clean slot, so no decoy is drawn (decoy_assignment has its own generator and is not called). The target is
    the batch target of all the pool's bases, as plan_batch computes it, so a slot's padder is `mixer._padder`'s.
    """
    rng = random.Random(seed)
    bases = pool["bases"]
    order = [v for v in sorted(transforms.TRANSFORMS) if v in variants]
    wanted = [(sealed.CANARY_MEASURE, bug, tier) for bug, tier in order for _ in range(variants[(bug, tier)])]
    usable_cache: dict[tuple, list[int]] = {}
    turn: dict[tuple, int] = {}
    slots = []
    for run_type, bug, tier in wanted:
        key = (run_type, bug, tier, None)
        if key not in usable_cache:
            usable_cache[key] = [i for i, base in enumerate(bases) if mixer._usable(run_type, bug, tier, base)]
            if not usable_cache[key]:
                raise mixer.MixerError(f"no base in the pool fits {run_type} {bug} {tier}")
            rng.shuffle(usable_cache[key])
        usable = usable_cache[key]
        start = turn.get(key, 0)
        turn[key] = start + 1
        slots.append({"run_type": run_type, "bug_id": bug, "tier": tier,
                      "candidates": [usable[(start + offset) % len(usable)] for offset in range(len(usable))]})
    rng.shuffle(slots)
    for number, slot in enumerate(slots):
        slot["slot"] = number
    plan = {"batch": batch, "seed": seed, "runs": len(slots),
            "split": {sealed.CANARY_MEASURE: len(slots), sealed.CONTROL: 0, sealed.SHAM: 0}, "bases": bases,
            "slots": slots, "length_match": True, "role": role, "decoys": True,  # as plan_batch's default (inert here)
            "variants_only": True, "variants": [[bug, tier, variants[(bug, tier)]] for bug, tier in order]}
    target = padding.batch_target([prereg.to_run_config(b["prereg"]) for b in bases])
    plan["length_target"] = {"lines": target.lines, "chars": target.chars}
    return plan


def rq4_b09_plan() -> dict:
    """rq4-b09's plan in memory, exactly as `calibrate --variants` builds it; refuses a human-queue base (amendment 1
    item 6) and a target other than the bank's 112 lines and 6155 characters (amendment 3 item 3 (a))."""
    pool = json.loads(RQ4_B09_POOL.read_text(encoding="utf-8"))
    queued = human_queue_bases(pool)
    if queued:
        raise Rq4Refusal(f"{len(queued)} base(s) of the pool have a human-queue guard result (amendment 1 item 6)")
    plan = plan_variants(RQ4_B09_BATCH, RQ4_B09_VARIANTS, pool, RQ4_B09_SEED, RQ4_B09_ROLE)
    if plan["length_target"] != RQ4_B09_TARGET:
        raise Rq4Refusal(f"the pool's length target is {plan['length_target']['lines']} lines and "
                         f"{plan['length_target']['chars']} characters, not the bank's {RQ4_B09_TARGET['lines']} and "
                         f"{RQ4_B09_TARGET['chars']} (amendment 3 item 3 (a))")
    plan["no_audit"] = True
    return plan


# ---- the seed collision check (amendment 3 item 2; section 16 item 4) ----

def seeds_of_config_text(text: str) -> tuple[int, ...]:
    """The `seeds` list of a run's config.yaml, read from its text without parsing any other field.

    codegen.prepare_run writes the file with yaml.safe_dump(sort_keys=False): a top-level line `seeds:` followed by
    one `- <int>` line per seed. Anything else raises ValueError (fail closed): no YAML parser runs, so no other field
    (metric or control.params can carry a planted bug) is ever read into a value.
    """
    lines = text.splitlines()
    starts = [i for i, line in enumerate(lines) if line.rstrip() == "seeds:"]
    if len(starts) != 1:
        raise ValueError("no single top-level seeds block")
    seeds = []
    for line in lines[starts[0] + 1:]:
        if not line.startswith("- "):
            break
        value = line[2:].strip()
        if not value.isdigit():
            raise ValueError("a seed is not a whole number")
        seeds.append(int(value))
    if not seeds:
        raise ValueError("an empty seeds block")
    return tuple(seeds)


def run_seed_lists(runs_dir: Path, skip: frozenset[str] = frozenset()) -> tuple[set[tuple[int, ...]], int]:
    """(seed lists, files read) of every `<runs_dir>/*/config.yaml` except the run folders named in `skip`."""
    lists, files = set(), 0
    for path in sorted(runs_dir.glob(f"*/{codegen.CONFIG_NAME}")):
        if path.parent.name in skip:
            continue
        lists.add(seeds_of_config_text(path.read_text(encoding="utf-8")))
        files += 1
    return lists, files


def planned_seed_lists(plan: dict) -> list[tuple[int, ...]]:
    """Every seed list the build could use: each slot's every candidate attempt, drawn as mixer._run_slot draws it
    (random.Random(f"{seed}:{slot}:{attempt}") into controls.clone_config, whose first draw is the seeds)."""
    lists = []
    for slot in plan["slots"]:
        for attempt, index in enumerate(slot["candidates"]):
            rng = random.Random(f"{plan['seed']}:{slot['slot']}:{attempt}")
            clone = controls.clone_config(prereg.to_run_config(plan["bases"][index]["prereg"]), rng)
            lists.append(tuple(clone["seeds"]))
    return lists


def rq4_bank_entries(led: ledger.Ledger, seq: tuple[int, int] = RQ4_BANK_SEQ,
                     expected: int = RQ4_BANK_RUNS) -> list[ledger.Entry]:
    """The bank's ran entries, in ledger order: those at seq[0]..seq[1]; refused unless exactly `expected`."""
    found = [e for e in led.entries(ledger.RAN) if seq[0] <= e.seq <= seq[1]]
    if len(found) != expected:
        raise Rq4Refusal(f"{len(found)} ran entries at ledger seq {seq[0]}-{seq[1]}, not exactly {expected}")
    return found


def ran_after(led: ledger.Ledger, after: int, bank_last: int = RQ4_BANK_SEQ[1]) -> list[ledger.Entry]:
    """Every ran entry after ledger length `after`, in ledger order (no count check); refused if N lies inside the
    bank's range."""
    if after < bank_last:
        raise Rq4Refusal(f"--after {after} lies inside the bank's ledger range (it ends at {bank_last})")
    return [e for e in led.entries(ledger.RAN) if e.seq > after]


def rq4_b09_entries(led: ledger.Ledger, after: int, expected: int = RQ4_B09_RUNS,
                    bank_last: int = RQ4_BANK_SEQ[1]) -> list[ledger.Entry]:
    """rq4-b09's ran entries, in ledger order: those after ledger length `after` (printed before its build);
    refused unless exactly `expected` (section 16 item 6). Open-ended on purpose: the B3 commands that use it run
    before any other ran entry may be written (section 17 item 7). Later checks use the closed range instead
    (`rq4_b09_closed`, section 17 item 6)."""
    found = ran_after(led, after, bank_last)
    if len(found) != expected:
        raise Rq4Refusal(f"{len(found)} ran entries follow ledger length {after}, not exactly {expected}")
    return found


def rq4_b09_closed(led: ledger.Ledger, after: int, count: int, bank_last: int = RQ4_BANK_SEQ[1]) -> list[ledger.Entry]:
    """rq4-b09's closed range rebuilt from the ledger (section 17 item 6): the first `count` ran entries after N, so
    its last seq is the seq of the count-th one. Ran entries written after that (later work in the review week) are
    not part of it and do not matter. Refused if fewer than `count` follow N."""
    found = ran_after(led, after, bank_last)
    if len(found) < count:
        raise Rq4Refusal(f"{len(found)} ran entries follow ledger length {after}, fewer than the recorded {count}")
    return found[:count]


def b09_seed_lists(led: ledger.Ledger, after: int, runs_dir: Path) -> tuple[list[tuple[int, ...]], frozenset[str]]:
    """(seed lists of rq4-b09's 40 run configs, their run IDs): the runs are the 40 ran entries after ledger length
    `after` (section 16 item 6); only the seeds block of each config.yaml is read."""
    ids = [e.payload["run_id"] for e in rq4_b09_entries(led, after, RQ4_B09_RUNS, RQ4_BANK_SEQ[1])]
    lists = [seeds_of_config_text((runs_dir / r / codegen.CONFIG_NAME).read_text(encoding="utf-8")) for r in ids]
    return lists, frozenset(ids)


def post_build_comparison(led: ledger.Ledger, after: int, runs_dir: Path) -> dict:
    """The post-build collision check, read-only (section 16 item 4, as section 17 item 2 and section 18 item 2
    change it).

    rq4-b09's 40 run configs against every other run folder under `runs_dir` that has a `ran` entry in the ledger.
    Why the others are left out: a folder without a `ran` entry is not a run of any batch. The usual one is the
    folder of a slot killed after its run started and before its `ran` entry; the resume runs that slot again with
    the same seeds, so comparing against it would drop rq4-b09 for a run that never existed. Such folders are still
    read so they can be counted: how many, and how many carry an rq4-b09 run's seed list. One whose config.yaml is
    missing, empty or not in codegen's form (what `seeds_of_config_text` refuses: a kill inside codegen's single
    write, or before it) is counted as "left out, unreadable" and not compared (section 18 item 2). A folder WITH a
    `ran` entry whose config.yaml is missing or not readable still refuses the whole check (fail closed), as do
    rq4-b09's own 40 configs. Counts only. The pre-build check (`run_seed_lists`) is unchanged.
    Returns {lists, others, files, matches, orphans, orphan_matches, unreadable}. Refuses (Rq4Refusal, OSError,
    ValueError)."""
    lists, skip = b09_seed_lists(led, after, runs_dir)
    ran = {e.payload.get("run_id") for e in led.entries(ledger.RAN)}
    others, files, orphans, unreadable = set(), 0, [], 0
    for folder in sorted(path for path in runs_dir.iterdir() if path.is_dir()):
        if folder.name in skip:
            continue
        path = folder / codegen.CONFIG_NAME
        if folder.name in ran:  # a run: a missing or unreadable config.yaml refuses (OSError, ValueError)
            others.add(seeds_of_config_text(path.read_text(encoding="utf-8")))
            files += 1
            continue
        try:
            orphans.append(seeds_of_config_text(path.read_text(encoding="utf-8")))
        except (OSError, ValueError):  # UnicodeDecodeError is a ValueError
            unreadable += 1
    mine = set(lists)
    return {"lists": lists, "others": others, "files": files, "matches": sum(seeds in others for seeds in lists),
            "orphans": len(orphans), "orphan_matches": sum(seeds in mine for seeds in orphans),
            "unreadable": unreadable}


def orphans_text(comparison: dict) -> str:
    """Section 17 item 2's two counts and, beside them, section 18 item 2's unreadable count, as one line."""
    return (f"Left out (no ran entry in the ledger, so not a run of any batch; section 17 item 2): "
            f"{comparison['orphans']} folder(s), {comparison['orphan_matches']} of them with an {RQ4_B09_BATCH} run's "
            f"seed list (no drop for these); left out, unreadable (config.yaml missing, empty or not in codegen's "
            f"form; section 18 item 2): {comparison['unreadable']} folder(s), not compared.")


def cmd_seed_collision(args: argparse.Namespace, led: ledger.Ledger | None = None, runs_dir: Path | None = None) -> int:
    """No rq4-b09 seed list may equal a seed list of another run (amendment 3 item 2; section 16 item 4). Counts only.

    `--dry` (before the build): every planned slot and every fallback attempt of the in-memory plan; a match means stop
    before the build, nothing built or written. `--after N` (after it): rq4-b09's 40 run configs against every other
    data/runs/*/config.yaml with a `ran` entry (section 17 item 2: a folder without one is left out and counted; one
    of those that cannot be read is counted as "left out, unreadable", section 18 item 2); a match means rq4-b09 is dropped as a whole (kinds C and D use the bank-only fallback). `--after N` still needs
    exactly 40 `ran` entries after N (section 17 item 7).
    Reads only the seeds block of each config.yaml; never the sealed plans or the sealed table.
    """
    runs_dir = runs_dir or sandbox.RUNS_DIR
    if args.dry == (args.after is not None):
        print("Give --dry (before the build) or --after N (after it, N = the ledger length printed before the build).")
        return 2
    comparison = None
    try:
        if args.dry:
            lists = planned_seed_lists(rq4_b09_plan())
            label = "planned seed lists (every slot, every attempt)"
            others, files = run_seed_lists(runs_dir)
            matches = sum(seeds in others for seeds in lists)
        else:
            comparison = post_build_comparison(led or ledger.Ledger(), args.after, runs_dir)
            lists, others, files, matches = (comparison["lists"], comparison["others"], comparison["files"],
                                             comparison["matches"])
            label = f"{RQ4_B09_BATCH} run configs"
    except (Rq4Refusal, mixer.MixerError) as exc:
        print(f"Refused: {exc}. Nothing checked.")
        return 2
    except (OSError, ValueError):
        print("Refused: a config.yaml is missing, unreadable or has no seeds block in the expected form. Nothing checked.")
        return 2
    when = "Pre-build" if args.dry else "Post-build"
    print(f"{when} seed collision check: {len(lists)} {label} against {len(others)} distinct seed lists in {files} "
          f"other config.yaml files{'' if args.dry else ' with a ran entry'}: {matches} match(es).")
    if comparison is not None:
        print(orphans_text(comparison))
    if not matches:
        print(f"{when} seed collision check: PASSED.")
        return 0
    if args.dry:
        print("FAILED: stop before the build; nothing is built or written (section 16 item 4, as a dry fail).")
    else:
        print(f"FAILED: {RQ4_B09_BATCH} is dropped as a whole; kinds C and D use the section 13 item 4 bank-only "
              f"fallback (section 16 item 4). Next: python -m canary.cli review-order --write --after {args.after} "
              f"--b09-excluded")
    return 1


# ---- the unlabelled line and character gate (amendment 3 item 3 (b); section 16 items 3, 6 and 7) ----

GATE_FEATURES = ("line_count", "char_count")  # gating: padding reached the target on every run
INFO_FEATURES = ("statement_count", "helper_chars")  # information only: they depend on the variant mix by design
RQ4_GATE_PATH = RQ4_RESULTS_DIR / "b09_gate.json"


def pool_base_index(pool: dict) -> dict[tuple[str, str], int]:
    """(dataset, treatment model) -> the pool base's index. The pair must be unique on the pool's bases (it is on
    pool-3m.json's 18), or the base of a run could not be found without the sealed table: refused otherwise."""
    index: dict[tuple[str, str], int] = {}
    for number, base in enumerate(pool["bases"]):
        run_config = prereg.to_run_config(base["prereg"])
        key = (run_config["dataset"], run_config["treatment"]["model"])
        if key in index:
            raise Rq4Refusal("two pool bases share a dataset and treatment model, so a run's base is not unique")
        index[key] = number
    return index


def run_base(run_dir: Path, base_index: dict[tuple[str, str], int]) -> str:
    """A run's base label `pool:<index>` from its config.yaml: only `dataset` and `treatment.model` are used (no bug
    changes either: tests/test_rq4_gate.py checks all 20 variants). No match, or no config: refused."""
    run_config = yaml.safe_load((run_dir / codegen.CONFIG_NAME).read_text(encoding="utf-8"))
    key = (run_config.get("dataset"), (run_config.get("treatment") or {}).get("model"))
    if key not in base_index:
        raise Rq4Refusal("a run's dataset and treatment model match no base of pool-3m.json")
    return f"pool:{base_index[key]}"


def gate_rows(entries: list[ledger.Entry], locks: dict[str, dict], runs_dir: Path, base_index: dict,
              b09: bool) -> tuple[list[dict], list[skeptic.AuditJob], int]:
    """(rows, blinded jobs, runs left out) for runs already made. The blinded script is the one the reviewer will
    read (`skeptic._prepare` checks every file against the ledger's hashes first). A run without results has no
    script to review: it is left out and counted (section 16 item 7). Rows carry the batch only, never a run type."""
    rows, jobs, left_out = [], [], 0
    for entry in entries:
        if not entry.payload.get("results_sha256"):
            left_out += 1
            continue
        job = skeptic._prepare(entry, locks[entry.hypothesis_id], runs_dir)
        script = job.blinded.script
        rows.append({"base": run_base(runs_dir / entry.payload["run_id"], base_index), "b09": b09,
                     **padding.shape(script), "helper_chars": padding.helper_chars(script)})
        jobs.append(job)
    return rows, jobs, left_out


def gate_summary(rows: list[dict]) -> dict:
    """AUC of each size feature, rq4-b09 against the bank, with the bank's own rule (canary/separation.py:157, 164):
    a gating feature passes when its base-level 90% interval contains 0.5. Aggregate numbers only."""
    from canary import separation

    b09 = {i for i, row in enumerate(rows) if row["b09"]}
    base_of = {i: row["base"] for i, row in enumerate(rows)}
    features = {}
    for name in GATE_FEATURES + INFO_FEATURES:
        values = {i: row.get(name) for i, row in enumerate(rows)}
        summary = separation.auc_summary(values, b09, base_of)
        interval = summary["interval_90_base"]
        features[name] = {"gating": name in GATE_FEATURES, "auc": summary["value"],
                          "interval_90_base": interval, "interval_90_run": summary["interval_90"],
                          "contains_half": bool(interval and interval[0] <= 0.5 <= interval[1]),
                          "scored_b09": summary["scored_buggy"], "scored_bank": summary["scored_clean"],
                          "missing": sum(v is None for v in values.values()), "bases": summary["bases"]}
    return {"features": features, "passes": bool(b09) and len(b09) < len(rows)
            and all(features[name]["contains_half"] for name in GATE_FEATURES)}


def prompts_too_large(client: llm.LLM, jobs: list[skeptic.AuditJob], role: str) -> tuple[int, int]:
    """(prompts too large, largest prompt in characters) for `role`. A prompt counts as too large if the call's own
    check refuses it (`llm.LLM.call` passes the role, so a cloud role's context) or the labelled gate's check does
    (mixer.batch_length_check, without the role): the stricter of the two, failing closed."""
    from canary import review_tasks

    task, bugs = skeptic.task_of(client.cfg, role), config.load_yaml("bug_classes.yaml")
    too_large, largest = 0, 0
    for job in jobs:
        system, prompt, _ = review_tasks.build(task, job.blinded, bugs, None)
        largest = max(largest, len(prompt) + len(system or ""))
        try:
            client._check_prompt_size(prompt, system, client.num_ctx(role), role)
            client._check_prompt_size(prompt, system, client.num_ctx(role))
        except llm.LLMError:
            too_large += 1
    return too_large, largest


def _feature_line(name: str, feature: dict) -> str:
    interval = feature["interval_90_base"]
    shown = f"[{interval[0]:.3f}, {interval[1]:.3f}]" if interval else "none"
    auc = "none" if feature["auc"] is None else f"{feature['auc']:.3f}"
    verdict = ("contains 0.5" if feature["contains_half"] else "WITHOUT 0.5") if feature["gating"] else "information only"
    return (f"  {name:<16} AUC {auc}, base-level 90% {shown}: {verdict} ({feature['scored_b09']} rq4-b09 and "
            f"{feature['scored_bank']} bank runs scored, {feature['missing']} without a value, {feature['bases']} bases)")


def cmd_b09_gate(args: argparse.Namespace, led: ledger.Ledger | None = None, client: llm.LLM | None = None,
                 runs_dir: Path | None = None) -> int:
    """The line and character gate of rq4-b09 against the unlabelled bank (amendment 3 item 3 (b); section 16).

    Groups are labelled by batch only: the bank is the ran entries at ledger seq 3593-4672 (exactly 360), rq4-b09 the
    ran entries after `--after N` (exactly 40). A run's base is its dataset and treatment model from config.yaml.
    Gating: line_count and char_count by the bank's rule, and (after the build) 0 prompts too large for skeptic_d;
    statement_count and helper_chars are printed for information only. `--dry` checks the in-memory plan's scripts as
    they would be written, prints only and writes nothing; `--after N` checks the real runs and writes
    eval/results/rq4/b09_gate.json once (refused if it exists), aggregate only. Never opens the sealed plans or table.
    """
    runs_dir = runs_dir or sandbox.RUNS_DIR
    if args.dry == (args.after is not None):
        print("Give --dry (before the build) or --after N (after it, N = the ledger length printed before the build).")
        return 2
    out_path = RQ4_GATE_PATH
    if not args.dry and out_path.exists():
        print(f"Refused: {out_path.name} exists; the post-build gate is written once (section 16 item 3).")
        return 2
    led = led or ledger.Ledger()
    try:
        pool = json.loads(RQ4_B09_POOL.read_text(encoding="utf-8"))
        base_index = pool_base_index(pool)
        locks = {e.hypothesis_id: e.payload for e in led.entries(ledger.PREREGISTERED)}
        bank = rq4_bank_entries(led, RQ4_BANK_SEQ, RQ4_BANK_RUNS)
        bank_rows, bank_jobs, bank_left = gate_rows(bank, locks, runs_dir, base_index, b09=False)
        if args.dry:
            plan = rq4_b09_plan()
            b09_rows = [{"base": r["base"], "b09": True, "line_count": r["line_count"], "char_count": r["char_count"],
                         "statement_count": r["statement_count"], "helper_chars": r["helper_chars"]}
                        for r in mixer.dry_rows(plan)]
            b09_ran, b09_left, b09_jobs = len(plan["slots"]), len(plan["slots"]) - len(b09_rows), []
        else:
            b09 = rq4_b09_entries(led, args.after, RQ4_B09_RUNS, RQ4_BANK_SEQ[1])
            b09_rows, b09_jobs, b09_left = gate_rows(b09, locks, runs_dir, base_index, b09=True)
            b09_ran = len(b09)
    except (Rq4Refusal, mixer.MixerError) as exc:
        print(f"Refused: {exc}. Nothing checked{'' if args.dry else ' or written'}.")
        return 2
    except (OSError, ValueError, KeyError, SyntaxError, yaml.YAMLError) as exc:
        print(f"Refused: a run's files could not be read or do not match the ledger ({type(exc).__name__}). Nothing "
              f"checked{'' if args.dry else ' or written'}.")
        return 2
    summary = gate_summary(bank_rows + b09_rows)
    mode = "dry (in-memory plan, nothing written)" if args.dry else "post-build"
    print(f"rq4-b09 gate, {mode}: {len(b09_rows)} of {b09_ran} rq4-b09 runs and {len(bank_rows)} of {len(bank)} bank "
          f"runs measured; left out without results or without a fitting base: {b09_left} rq4-b09, {bank_left} bank.")
    for name, feature in summary["features"].items():
        print(_feature_line(name, feature))
    # Dry: a slot with no base that fits would leave the build short of 40, so it fails closed. After the build a run
    # without results is left out and counted (section 16 item 7); the 40-run count was already checked.
    passes = summary["passes"] and (b09_left == 0 or not args.dry)
    result = None
    if not args.dry:
        too_large, largest = prompts_too_large(client or llm.LLM(), bank_jobs + b09_jobs, RQ4_B09_ROLE)
        passes = passes and too_large == 0
        print(f"  prompts for {RQ4_B09_ROLE}: {too_large} too large of {len(bank_jobs) + len(b09_jobs)} "
              f"(largest {largest} characters)")
        result = {"gate": "rq4-b09 against the unlabelled bank (amendment 3 item 3 (b); section 16 items 3, 6, 7)",
                  "rule": "line_count and char_count: the base-level 90% AUC interval contains 0.5; 0 prompts too "
                          "large; statement_count and helper_chars information only",
                  "ledger": {"bank_seq": list(RQ4_BANK_SEQ), "after": args.after},
                  "groups": {RQ4_BANK_BATCH: {"ran": len(bank), "measured": len(bank_rows),
                                              "left_out_without_results": bank_left},
                             RQ4_B09_BATCH: {"ran": b09_ran, "measured": len(b09_rows),
                                             "left_out_without_results": b09_left}},
                  "features": summary["features"], "role": RQ4_B09_ROLE, "prompts_too_large": too_large,
                  "largest_prompt_chars": largest, "passes": passes,
                  "outcome": "passed" if passes else "failed: rq4-b09 is dropped as a whole (amendment 3 item 3)"}
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes((json.dumps(result, indent=1) + "\n").encode("utf-8"))
        print(f"Written once: {out_path}")
    if passes:
        print(f"rq4-b09 gate ({mode}): PASSED.")
        return 0
    if args.dry:
        print("rq4-b09 gate (dry): FAILED. Stop before any build: nothing is built or written; no new seed, variant "
              "mix, pool or rule without a new amendment (amendment 3 item 3).")
    else:
        print(f"rq4-b09 gate (post-build): FAILED. rq4-b09 is dropped as a whole: its runs stay in the ledger, are "
              f"never deleted or reviewed, and are listed as excluded; kinds C and D use the bank-only fallback "
              f"(amendment 3 items 3 and 4). Next: python -m canary.cli review-order --write --after {args.after} "
              f"--b09-excluded")
    return 1


def calibrate_variants(args: argparse.Namespace, client: llm.LLM, led: ledger.Ledger, table: sealed.SealedTable,
                       path: Path) -> int:
    """`calibrate --variants`: plan and build rq4-b09, and nothing else (amendment 3 item 2; sections 14 and 16).

    Every argument the plan fixes is checked before anything is planned or written: the batch name, the composition,
    seed 1123, pool-3m.json, role skeptic_d and --no-audit (`variants_problems`; `cmd_calibrate` checks them before it
    opens anything). Then the dry gate (amendment 3 item 3 (b): "a dry check on the in-memory plan ..., then the
    build"; a dry fail stops before any build), then the human-queue refusal and the 112 / 6155 target
    (rq4_b09_plan), then the pre-build seed collision check. Only then is the plan written, the ledger length printed
    (section 16 item 6: the gate, the post-build collision check and review-order take it as --after N) and the slots
    run through `run_without_audit`, which skips the labelled gate for a variants-only plan.
    """
    problems = variants_problems(args, path)
    for problem in problems:
        print(f"[REFUSED] {problem}")
    if problems:
        print("Nothing planned or written.")
        return 2
    print("Dry gate before the build (amendment 3 item 3 (b)):")
    dry = cmd_b09_gate(argparse.Namespace(dry=True, after=None), led, client, sandbox.RUNS_DIR)
    if dry != 0:
        print("Nothing planned or written: the build waits for a dry gate that passes (amendment 3 item 3 (b)).")
        return dry
    try:
        plan = rq4_b09_plan()
        planned = planned_seed_lists(plan)
        others, files = run_seed_lists(sandbox.RUNS_DIR)
    except (Rq4Refusal, mixer.MixerError) as exc:
        print(f"Refused: {exc}. Nothing planned or written.")
        return 2
    except (OSError, ValueError):
        print("Refused: a config.yaml is missing, unreadable or has no seeds block in the expected form. Nothing planned "
              "or written.")
        return 2
    matches = sum(seeds in others for seeds in planned)
    print(f"Pre-build seed collision check: {len(planned)} planned seed lists against {len(others)} distinct seed lists "
          f"in {files} config.yaml files: {matches} match(es).")
    if matches:
        print("FAILED: stop before the build; nothing is built or written (section 16 item 4).")
        return 1
    plan["pool"] = str(args.pool)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(plan, indent=1), encoding="utf-8")
    print(f"Ledger length before the build: {_ledger_length(led)} (record it in PROGRESS.md; the gate, the post-build "
          f"collision check and review-order take it as --after N)")
    outcome = run_without_audit(client, plan, led, table)
    print(f"Batch {args.batch}: {outcome['ran']} runs done, {outcome['skipped']} skipped, nothing audited. Labelled "
          f"length gate skipped (variants-only plan). Next: python -m canary.cli b09-gate --after <N>, then "
          f"python -m canary.cli seed-collision --after <N>.")
    return 0


def variants_problems(args: argparse.Namespace, path: Path) -> list[str]:
    """Why `calibrate --variants` is refused, from its arguments and the plan file's existence only (nothing opened)."""
    problems, variants = [], None
    try:
        variants = parse_variants(args.variants)
    except ValueError as exc:
        problems.append(f"--variants: {exc}")
    if args.batch != RQ4_B09_BATCH:
        problems.append(f"--variants is only for batch {RQ4_B09_BATCH}; another variants-only batch needs its own amendment")
    if args.resume:
        problems.append("--variants plans a new batch; resume with --resume --no-audit and without --variants")
    if variants is not None and variants != RQ4_B09_VARIANTS:
        problems.append("the composition must be B06:subtle=10,B09:obvious=15,B09:subtle=15 (amendment 3 item 2)")
    if args.seed != RQ4_B09_SEED:
        problems.append(f"--seed must be {RQ4_B09_SEED} (amendment 3 item 2)")
    if not args.pool or Path(args.pool).resolve() != RQ4_B09_POOL.resolve():
        problems.append("--pool must be data/calibration/pool-3m.json (amendment 3 item 2)")
    if args.role != RQ4_B09_ROLE:
        problems.append(f"--role must be {RQ4_B09_ROLE} (amendment 3 item 2)")
    if not args.no_audit:
        problems.append("--no-audit is required (amendment 3 item 2)")
    if args.runs not in (None, sum(RQ4_B09_VARIANTS.values())):
        problems.append(f"--runs, if given, must be {sum(RQ4_B09_VARIANTS.values())}")
    if path.exists():
        problems.append(f"batch {args.batch} already exists; resume it with --resume --no-audit")
    return problems


# The only model a pool may be built with (amendment 1 item 2 of docs/plans/mission_4_2_hidden_truth.md): a fallback
# Scientist would make pool 3's bases, and every clone of them, come from another model than the real runs'.
POOL_SCIENTIST_MODEL = "qwen2.5-coder:7b"


def merged_avoid_pool(paths: list[str] | None) -> dict | None:
    """The bases of every `--avoid` file as one pool, or None without any (amendment 1 item 1).

    `mixer.build_pool` takes one avoid pool; merging here keeps mixer.py unchanged. The merged list is what the
    Scientist's prompt shows, what its duplicate filter refuses, and what the final repeat check compares with, so a
    base of any of the files is refused.
    """
    if not paths:
        return None
    return {"bases": [base for path in paths for base in json.loads(Path(path).read_text(encoding="utf-8"))["bases"]]}


def scientist_model_problem(client: llm.LLM) -> str | None:
    """Why a pool may not be built with this client's Scientist, or None if it resolves to exactly the pool model."""
    try:
        _, model, _ = client.resolve("scientist")
    except llm.LLMError as exc:
        return f"the Scientist's model could not be resolved: {exc}"
    if model != POOL_SCIENTIST_MODEL:
        return (f"the Scientist resolves to {model!r}, not {POOL_SCIENTIST_MODEL!r}. A pool is built only with "
                f"{POOL_SCIENTIST_MODEL} (no fallback); check `ollama list`, and never pull or update it")
    return None


# Mission 4.2 amendment 2: pool 3 kept 10 of 18 bases on the two-round grid, so new cells come from further rounds of
# the same fixed grid rule, round 3 first and round 4 only as the pre-listed fallback. Real campaigns stay on two
# rounds (item 8): `calibrate.grid_rounds` in config/campaign.yaml is not changed.
EXTRA_POOL_ROUNDS = (3, 4)
MIN_POOL_BASES = 17  # section 2a: at least 17 bases, or stop and report


def grid_round_foci(round_number: int) -> list[dict]:
    """The foci of one round of `mixer.focus_grid`, chosen by its fixed rule (no result is looked at).

    Round r is indices (r - 1) * D to r * D - 1 of the grid built with r rounds, D the number of datasets: dataset
    i mod D, metric i mod k over the dataset's allowed metrics, model i mod 7 over the sorted models. The balance
    ratios are computed as `mixer.build_pool` computes them, so a round's cells are exactly the grid's.
    """
    catalog = config.load_yaml("datasets.yaml")
    names = catalog["sklearn"] + catalog["openml"]
    balance = {}
    for dataset in names:
        counts = mixer.class_counts(dataset["name"])
        balance[dataset["name"]] = max(counts) / min(counts)
    grid = mixer.focus_grid(names, sorted(codegen.MODELS), round_number, balance)
    return grid[(round_number - 1) * len(names):]


def build_pool_on_foci(client: llm.LLM, led: ledger.Ledger, table: sealed.SealedTable, path: Path, foci: list[dict],
                       log_path: Path | None = None, avoid_pool: dict | None = None) -> dict:
    """`mixer.build_pool`'s steps on an exact list of foci (amendment 2 item 2).

    mixer.py may not change, and its builder computes its own grid, so the loop is repeated here step for step: ask
    the Scientist per focus (the avoid list in its prompt and its duplicate filter), drop a proposal that is not
    clean or whose trial run fails, keep the guard's record beside the lock, and refuse the whole pool before writing
    it if a kept base repeats a base of the avoid list. tests/test_pool_rounds.py shows that both builders give the
    same pool for the same foci.
    """
    log_path = log_path or sandbox.RUNS_DIR / "campaign.log"
    avoid = [b["prereg"] for b in avoid_pool["bases"]] if avoid_pool else None
    settings = config.load_yaml("campaign.yaml")["calibrate"]
    bases, dropped = [], []
    with tempfile.TemporaryDirectory() as folder:
        for number, focus in enumerate(foci, 1):
            label = f"{focus['dataset']} / {focus['metric']} / {focus['model']}"
            try:
                locked, model = scientist.propose(client, settings["question"], led, table, focus, avoid)
            except (scientist.ProposalRejected, llm.LLMError) as exc:
                dropped.append({"focus": focus, "reason": str(exc)})
                mixer._log(log_path, f"pool {number}/{len(foci)} dropped {label}: {exc}")
                continue
            run_config = prereg.to_run_config(locked)
            reason = controls.why_not_clean(run_config)
            record = None if reason else sandbox.run_config(run_config, Path(folder))
            if reason or record["status"] != sandbox.STATUS_OK:
                reason = reason or f"trial run {record['status']}: {record['reason']}"
                dropped.append({"focus": focus, "reason": reason})
                mixer._log(log_path, f"pool {number}/{len(foci)} dropped {label}: {reason}")
                continue
            entry = {"focus": focus, "prereg": locked, "model": model, "trial_seconds": record["seconds"]}
            guard = scientist.guard_record_of(locked)
            if guard is not None:
                entry["guard"] = guard
            bases.append(entry)
            mixer._log(log_path, f"pool {number}/{len(foci)} kept {label} ({record['seconds']:.0f} s trial)")
    pool = {"bases": bases, "dropped": dropped}
    if avoid_pool and mixer.pool_keys(pool) & mixer.pool_keys(avoid_pool):
        raise mixer.MixerError("the new pool repeats a base of the pool it had to avoid")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(pool, indent=1), encoding="utf-8")
    return pool


def cmd_build_pool(args: argparse.Namespace) -> int:
    """Ask the Scientist for a new pool of bases over the fixed grid, avoiding every earlier pool's bases.

    With `--round 3` (or 4) only that round's foci of the grid are asked (Mission 4.2 amendment 2).
    """
    out = Path(args.out)
    if out.exists():
        print(f"{out} already exists. A pool is written once; choose another file name.")
        return 2
    avoid_files = list(args.avoid or [])
    avoid = merged_avoid_pool(avoid_files)
    client = llm.LLM()
    problem = scientist_model_problem(client)
    if problem:
        print(f"Pool refused before asking anything: {problem}.")
        return 2
    led, table = ledger.Ledger(), sealed.SealedTable()
    round_number = getattr(args, "round", None)
    try:
        if round_number is None:
            pool = mixer.build_pool(client, led, table, out, avoid_pool=avoid)
        else:
            foci = grid_round_foci(round_number)
            print(f"Round {round_number}: {len(foci)} foci of the fixed grid.")
            pool = build_pool_on_foci(client, led, table, out, foci, avoid_pool=avoid)
    except mixer.MixerError as exc:
        print(f"Pool refused: {exc}")
        return 1
    finally:
        client.release()
    shared = [f"{len(mixer.pool_keys(pool) & mixer.pool_keys(merged_avoid_pool([f])))} shared with {f}"
              for f in avoid_files] or ["0 shared with no earlier pool"]
    print(f"Pool written to {out}: {len(pool['bases'])} bases kept, {len(pool['dropped'])} dropped, "
          f"{', '.join(shared)}.")
    return 0


def _file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def merge_problems(sources: list[tuple[str, dict]], earlier: list[tuple[str, dict]]) -> list[str]:
    """Why these pool files may not be merged (amendment 2 item 3); empty means they may.

    Refused: an experiment key twice in the merged list (within a file or across files); a key of an earlier pool;
    a human-queue base (G3 or G7, amendment 1 item 6); a base without a version-1 guard record; a base whose
    Scientist tag is not exactly the pool model.
    """
    from canary import baseline_guard

    problems, first_seen, earlier_keys = [], {}, {}
    for path, pool in earlier:
        for key in mixer.pool_keys(pool):
            earlier_keys.setdefault(key, path)
    for path, pool in sources:
        for number, base in enumerate(pool.get("bases", []), 1):
            focus = base.get("focus") or {}
            label = f"{path} base {number} ({focus.get('dataset')} / {focus.get('metric')} / {focus.get('model')})"
            key = scientist._experiment_key(base["prereg"])
            if key in first_seen:
                problems.append(f"{label}: same experiment as {first_seen[key]}")
            else:
                first_seen[key] = label
            if key in earlier_keys:
                problems.append(f"{label}: same experiment as a base of {earlier_keys[key]}")
            guard = base.get("guard") or {}
            if guard.get("outcome") == baseline_guard.HUMAN_QUEUE or guard.get("rule") in (baseline_guard.G3,
                                                                                             baseline_guard.G7):
                problems.append(f"{label}: human-queue guard result (rule {guard.get('rule')})")
            if guard.get("guard_version") != baseline_guard.GUARD_VERSION:
                problems.append(f"{label}: no guard record of version {baseline_guard.GUARD_VERSION}")
            if base.get("model") != POOL_SCIENTIST_MODEL:
                problems.append(f"{label}: Scientist tag {base.get('model')!r}, not {POOL_SCIENTIST_MODEL!r}")
    return problems


def cmd_merge_pools(args: argparse.Namespace) -> int:
    """Merge pool files into one new pool (Mission 4.2 amendment 2 items 3, 4 and 11). The sources are never edited.

    Every base of every source is copied unchanged, in order (none chosen by hand). Nothing is written if a refusal of
    `merge_problems` applies, or if the merged pool has fewer than MIN_POOL_BASES bases (the 17 check).
    """
    from canary import baseline_guard

    out = Path(args.out)
    if out.exists():
        print(f"{out} already exists. A pool is written once; choose another file name.")
        return 2
    paths = [Path(p) for p in args.pools]
    sources = [(str(p), json.loads(p.read_text(encoding="utf-8"))) for p in paths]
    earlier = [(str(p), json.loads(Path(p).read_text(encoding="utf-8"))) for p in args.earlier]
    problems = merge_problems(sources, earlier)
    for problem in problems:
        print(f"[REFUSED] {problem}")
    if problems:
        print(f"Merge refused: {len(problems)} problem(s) above; nothing written. Stop and paste this.")
        return 1
    bases = [base for _, pool in sources for base in pool["bases"]]
    counts = ", ".join(f"{len(pool['bases'])} from {path}" for path, pool in sources)
    if len(bases) < MIN_POOL_BASES:
        fallback = ("round 4 is in the sources already: stop and report (amendment 2 item 6)"
                    if any("r4" in Path(path).name for path, _ in sources)
                    else "build round 4, then merge pool 3, round 3 and round 4 (amendment 2 item 5)")
        print(f"17 check: FAILED: {len(bases)} bases ({counts}), fewer than {MIN_POOL_BASES}. "
              f"Nothing written; {fallback}.")
        return 1
    merged = {"bases": bases,
              "dropped": [{**d, "source": path} for path, pool in sources for d in pool.get("dropped", [])],
              "sources": [{"path": path, "sha256": _file_sha256(p), "bases": len(pool["bases"]),
                           "dropped": len(pool.get("dropped", []))} for (path, pool), p in zip(sources, paths)],
              "earlier": [{"path": path, "sha256": _file_sha256(Path(path))} for path, _ in earlier]}
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(merged, indent=1), encoding="utf-8")
    print(f"17 check: PASSED: {len(bases)} bases ({counts}), at least {MIN_POOL_BASES}.")
    print(f"Merged pool written to {out}: 0 shared experiment keys within it or with {', '.join(args.earlier)}; "
          f"no human-queue base; every base guard v{baseline_guard.GUARD_VERSION} and {POOL_SCIENTIST_MODEL}.")
    return 0


def cmd_length_check(args: argparse.Namespace) -> int:
    """The length gate. --dry plans a batch from a pool and checks its scripts without running anything."""
    if args.dry:
        if not (args.pool and args.runs and args.seed is not None):
            print("--dry needs --pool, --runs and --seed (the same ones calibrate will use).")
            return 2
        pool = json.loads(Path(args.pool).read_text(encoding="utf-8"))
        check = mixer.dry_length_check(mixer.plan_batch("dry-check", args.runs, pool, args.seed))
        extra = f"largest blinded script {check['largest_script_chars']} characters"
    else:
        if not args.batch:
            print("Give --batch B (runs already made), or --dry with --pool, --runs and --seed.")
            return 2
        client, led, table = llm.LLM(), ledger.Ledger(), sealed.SealedTable()
        plan = json.loads(mixer.plan_path(args.batch).read_text(encoding="utf-8"))
        check = mixer.batch_length_check(client, led, table, args.batch, plan.get("role", skeptic.DEFAULT_ROLE))
        extra = f"largest prompt {check['largest_prompt_chars']} characters, {check['prompts_too_large']} too large"
    print(f"Length gate {'PASSED' if check['passes'] else 'FAILED'}: {mixer.gate_text(check)}; {extra}.")
    print(f"{check['runs']} runs, {check['buggy']} canaries. Rule: {check['rule']}.")
    return 0 if check["passes"] else 1


# ---- the RQ4 review order and its walk (Mission 4.2 correction 1 items 1-5; section 16 items 2, 5-8) ----

RQ4_ORDER_PATH = RQ4_RESULTS_DIR / "review_order.json"
RQ4_ONCE_MORE_PATH = RQ4_RESULTS_DIR / "once_more.json"
B09_EXCLUDED = "excluded (amendment 3 item 3)"
ANSWERED, FAILED_ONCE, FAILED_TWICE, NOT_ASKED, CRASHED = "answered", "failed once", "failed twice", "not asked", "crashed"


def _json_bytes(data: dict) -> bytes:
    """LF bytes, as eval/ceiling_lock.manifest_bytes writes a locked file."""
    return (json.dumps(data, indent=1) + "\n").encode("utf-8")


def build_review_order(led: ledger.Ledger, after: int, b09_excluded: bool, bank_seq: tuple[int, int] = RQ4_BANK_SEQ,
                       bank_runs: int = RQ4_BANK_RUNS, b09_runs: int = RQ4_B09_RUNS, b09_count: int | None = None,
                       no_b09_runs: bool = False) -> dict:
    """The fixed review order (correction 1 item 2), built from the two ledger ranges only: each batch in its own
    order (its ran entries in ledger order, which is its shuffled slot order), then block k = bank positions
    9k..9k+8 followed by rq4-b09 position k. Run IDs and batch names only: no run type, class, tier or decoy.
    With `b09_excluded` (section 16 item 2) the order is the bank's alone, and rq4-b09's runs are still counted.

    rq4-b09's range is closed (section 17 item 5): `ranges.rq4-b09.ledger_seq` = [N+1, last] and its ran count.
    `b09_count` None is the writer (section 17 items 3 and 7): included, exactly `b09_runs` ran entries must follow N;
    excluded, every ran entry after N is taken (at least one, so a last seq exists). `b09_count` given is a later
    check (section 17 item 6): the range is rebuilt as the first `b09_count` ran entries after N, so a recorded last
    seq is never used, only compared with this one.

    No ran entry after N (section 18 item 1): excluded without `no_b09_runs` is refused (there is no last seq; N is
    first checked by hand); with `no_b09_runs` the range is {after_ledger_length N, ledger_seq null, ran 0} and the
    order is bank-only. `no_b09_runs` is refused without `b09_excluded` or when a ran entry follows N. A later check
    with `b09_count` 0 rebuilds the same null range (ran entries written after N later do not matter)."""
    if no_b09_runs and (not b09_excluded or b09_count is not None):
        raise Rq4Refusal("--no-b09-runs is accepted only together with --b09-excluded (section 18 item 1)")
    bank = [e.payload["run_id"] for e in rq4_bank_entries(led, bank_seq, bank_runs)]
    if b09_count is not None:
        found = rq4_b09_closed(led, after, b09_count, bank_seq[1])
    elif b09_excluded:
        found = ran_after(led, after, bank_seq[1])
        if not found and not no_b09_runs:
            raise Rq4Refusal(f"no ran entry follows ledger length {after}, so rq4-b09 has no range to record "
                             f"(section 17 item 5 needs a last ran entry). First check N read-only against PROGRESS.md "
                             f"and campaign.log (section 17 item 1); if N is right and the build wrote no run, "
                             f"rq4-b09 is dropped with --b09-excluded --no-b09-runs (section 18 item 1)")
        if found and no_b09_runs:
            raise Rq4Refusal(f"--no-b09-runs is accepted only when no ran entry follows N, and {len(found)} ran "
                             f"entries follow ledger length {after} (section 18 item 1)")
    else:
        found = rq4_b09_entries(led, after, b09_runs, bank_seq[1])
    if not b09_excluded and len(found) != b09_runs:
        raise Rq4Refusal(f"{len(found)} rq4-b09 runs, not exactly {b09_runs}, although rq4-b09 is included")
    b09 = [e.payload["run_id"] for e in found]
    b09_range = {"after_ledger_length": after, "ledger_seq": [after + 1, found[-1].seq] if found else None,
                 "ran": len(found)}  # null only with 0 ran entries (section 18 item 1)
    if b09_excluded:
        sequence, rule = [(run_id, RQ4_BANK_BATCH) for run_id in bank], "the bank's own order (rq4-b09 excluded)"
    else:
        if bank_runs % b09_runs:
            raise Rq4Refusal(f"{bank_runs} bank runs do not split into {b09_runs} equal blocks")
        ratio = bank_runs // b09_runs
        sequence = []
        for k in range(b09_runs):
            sequence += [(run_id, RQ4_BANK_BATCH) for run_id in bank[ratio * k:ratio * (k + 1)]]
            sequence.append((b09[k], RQ4_B09_BATCH))
        rule = f"block k = bank positions {ratio}k..{ratio}k+{ratio - 1}, then rq4-b09 position k ({ratio} : 1)"
    return {"what": "RQ4 review order (Mission 4.2 correction 1 item 2; section 16): run IDs and batch names only",
            "rule": rule,
            "ranges": {RQ4_BANK_BATCH: {"ledger_seq": list(bank_seq), "ran": len(bank)}, RQ4_B09_BATCH: b09_range},
            "batches": {RQ4_BANK_BATCH: "included", RQ4_B09_BATCH: B09_EXCLUDED if b09_excluded else "included"},
            "positions": [{"position": n, "run_id": run_id, "batch": batch}
                          for n, (run_id, batch) in enumerate(sequence)]}


def recorded_gate(after: int) -> bool | None:
    """The post-build gate's outcome from eval/results/rq4/b09_gate.json (aggregate only): True passed, False failed,
    None if the file does not exist. A file for another --after N, or without a true/false `passes`: refused."""
    path = RQ4_GATE_PATH
    if not path.exists():
        return None
    result = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(result, dict) or not isinstance(result.get("passes"), bool):
        raise Rq4Refusal(f"{path.name} has no true/false 'passes'")
    if (result.get("ledger") or {}).get("after") != after:
        raise Rq4Refusal(f"{path.name} was written for another --after N")
    return result["passes"]


def cmd_review_order(args: argparse.Namespace, led: ledger.Ledger | None = None, runs_dir: Path | None = None) -> int:
    """`review-order --write --after N [--b09-excluded [--no-b09-runs]]`: write eval/results/rq4/review_order.json
    once (correction 1
    item 3; section 16 items 2 and 6). Reads only the ledger ranges; refuses a bank count other than 360, an rq4-b09
    count other than 40 unless `--b09-excluded` (section 17 item 3), and an existing file (it is never rewritten).
    Prints counts and ledger seqs only.

    Fail closed on the drop rules (amendment 3 item 3; section 16 item 4; section 17 item 3): rq4-b09 is included
    only if exactly 40 ran entries follow N, b09_gate.json (for the same N) says the post-build gate passed AND the
    post-build collision check, run again here read-only, finds no match; `--b09-excluded` is accepted only if the
    gate failed, the check finds a match, or a count other than 40 follows N (then no gate file is needed and the
    collision check, which needs exactly 40, is not run) ("any other change needs [an amendment]"). The collision
    check writes no file, so it is recomputed, not read. rq4-b09's range is closed here (section 17 item 5).
    With no ran entry after N the writer refuses unless `--no-b09-runs` is also given (section 18 item 1): then the
    range is {after_ledger_length N, ledger_seq null, ran 0} and the order is bank-only."""
    no_b09_runs = getattr(args, "no_b09_runs", False)  # argparse always sets it; older callers may not
    if not args.write or args.after is None:
        print("Give --write and --after N (N = the ledger length printed before rq4-b09's build).")
        return 2
    if no_b09_runs and not args.b09_excluded:
        print("Refused: --no-b09-runs is accepted only together with --b09-excluded (section 18 item 1). "
              "Nothing written.")
        return 2
    path = RQ4_ORDER_PATH
    if path.exists():
        print(f"Refused: {path.name} exists; it is written once and never rewritten.")
        return 2
    led, runs_dir = led or ledger.Ledger(), runs_dir or sandbox.RUNS_DIR
    comparison = None
    try:
        order = build_review_order(led, args.after, args.b09_excluded, RQ4_BANK_SEQ, RQ4_BANK_RUNS, RQ4_B09_RUNS,
                                   no_b09_runs=no_b09_runs)
        count = order["ranges"][RQ4_B09_BATCH]["ran"]
        gate = recorded_gate(args.after)
        if count == RQ4_B09_RUNS:
            comparison = post_build_comparison(led, args.after, runs_dir)
    except Rq4Refusal as exc:
        hint = (f" If the build cannot reach exactly {RQ4_B09_RUNS}, {RQ4_B09_BATCH} is dropped: --b09-excluded "
                f"(section 17 item 3)." if not args.b09_excluded and "ran entries follow" in str(exc) else "")
        print(f"Refused: {exc}. Nothing written.{hint}")
        return 2
    except (OSError, ValueError):
        print("Refused: b09_gate.json or a config.yaml could not be read in the expected form. Nothing written.")
        return 2
    gate_text = {True: "passed", False: "failed", None: "has no b09_gate.json"}[gate]
    if comparison is None and not count:  # --b09-excluded --no-b09-runs (section 18 item 1)
        print(f"{RQ4_B09_BATCH}: 0 ran entries follow ledger length {args.after}: the build wrote no run, so "
              f"{RQ4_B09_BATCH} is dropped and the order is bank-only (section 18 item 1); the post-build collision "
              f"check needs exactly {RQ4_B09_RUNS} and is not run.")
        matches = 0
    elif comparison is None:  # only with --b09-excluded: the writer refuses another count when rq4-b09 is included
        print(f"{RQ4_B09_BATCH}: {count} ran entries follow ledger length {args.after}, not {RQ4_B09_RUNS}: a reason "
              f"for the drop (section 17 item 3); the post-build collision check needs exactly {RQ4_B09_RUNS} and is "
              f"not run.")
        matches = 0
    else:
        matches = comparison["matches"]
        print(f"Post-build collision recheck: {matches} match(es) with {comparison['files']} other config.yaml files "
              f"with a ran entry.")
        print(orphans_text(comparison))
    if args.b09_excluded and comparison is not None and gate is not False and not matches:
        print(f"Refused: --b09-excluded needs a drop the plan names: the post-build gate failed, the post-build "
              f"collision check finds a match, or a count other than {RQ4_B09_RUNS} follows N (amendment 3 item 3; "
              f"section 16 item 4; section 17 item 3). Here the gate {gate_text}, the check finds 0 matches and "
              f"{count} ran entries follow N. Nothing written.")
        return 2
    if not args.b09_excluded and (gate is not True or matches):
        print(f"Refused: {RQ4_B09_BATCH} is included only after the post-build gate passed (b09_gate.json) and the "
              f"post-build collision check finds no match (amendment 3 item 3; section 16 items 3-4). Here the gate "
              f"{gate_text} and the check finds {matches} match(es). If {RQ4_B09_BATCH} was dropped: --b09-excluded. "
              f"Nothing written.")
        return 2
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(_json_bytes(order))
    counts = {b: sum(p["batch"] == b for p in order["positions"]) for b in RQ4_BATCHES}
    closed = order["ranges"][RQ4_B09_BATCH]
    range_text = (f"ledger seq {closed['ledger_seq'][0]}-{closed['ledger_seq'][1]}, {closed['ran']} ran entries "
                  f"(section 17 item 5)" if closed["ledger_seq"] else
                  f"no ran entry after ledger length {args.after}: ledger_seq null, 0 ran entries (section 18 item 1)")
    print(f"Written once: {path} ({len(order['positions'])} positions: {counts[RQ4_BANK_BATCH]} {RQ4_BANK_BATCH}, "
          f"{counts[RQ4_B09_BATCH]} {RQ4_B09_BATCH}; {RQ4_B09_BATCH} {order['batches'][RQ4_B09_BATCH]}). "
          f"{RQ4_B09_BATCH}'s range is closed: {range_text}.")
    return 0


def load_review_order(path: Path, led: ledger.Ledger, bank_seq: tuple[int, int] = RQ4_BANK_SEQ,
                      bank_runs: int = RQ4_BANK_RUNS, b09_runs: int = RQ4_B09_RUNS) -> dict:
    """The review order, checked against the ledger: its batches are the two RQ4 batches (never one no LLM may
    review), and its bytes equal the order rebuilt from the two closed ledger ranges with the 9 : 1 rule (section 17
    item 6): exactly `bank_runs` ran entries in the bank's range, and rq4-b09's recorded count (`b09_runs` when
    included) as the first that many ran entries after N. The recorded last seq is never trusted: it is rebuilt from
    the ledger and refused if it differs. Ran entries after it (later work in the review week) do not matter.
    A recorded count of 0 (section 18 item 1) is accepted only when rq4-b09 is excluded, `ledger_seq` is null and no
    rq4-b09 position is in the order. Refused otherwise."""
    raw = path.read_bytes()
    order = json.loads(raw)
    batches = {p["batch"] for p in order["positions"]}
    if batches & NEVER_LLM_REVIEWED:
        raise Rq4Refusal("the order names a batch no LLM may review")
    if not batches <= set(RQ4_BATCHES):
        raise Rq4Refusal("the order names a batch other than rq4-bank-1 and rq4-b09")
    recorded = order["ranges"][RQ4_B09_BATCH]
    after, count, excluded = recorded["after_ledger_length"], recorded["ran"], order["batches"][RQ4_B09_BATCH] == B09_EXCLUDED
    if not isinstance(count, int) or isinstance(count, bool) or count < 0 or (not excluded and count != b09_runs):
        raise Rq4Refusal(f"the recorded rq4-b09 count is not {b09_runs if not excluded else 'a positive whole number'}")
    if count == 0 and ("ledger_seq" not in recorded or recorded["ledger_seq"] is not None):
        raise Rq4Refusal("the recorded rq4-b09 count is not a positive whole number, and 0 needs ledger_seq null "
                         "(section 18 item 1)")
    if count == 0 and RQ4_B09_BATCH in batches:
        raise Rq4Refusal("the order has rq4-b09 positions although its recorded count is 0 (section 18 item 1)")
    rebuilt = build_review_order(led, after, excluded, bank_seq, bank_runs, b09_runs, b09_count=count)
    last = rebuilt["ranges"][RQ4_B09_BATCH]["ledger_seq"]
    if recorded.get("ledger_seq") != last:
        raise Rq4Refusal(f"the recorded rq4-b09 range {recorded.get('ledger_seq')} differs from the one rebuilt from "
                         f"the ledger {last} (section 17 item 6)")
    if _json_bytes(rebuilt) != raw:
        raise Rq4Refusal(f"{path.name} differs from the order rebuilt from the ledger ranges")
    return order


def order_status(led: ledger.Ledger, role: str, run_ids: list[str]) -> tuple[dict[str, str], dict[str, int]]:
    """Each run's state for `role` with the ceiling lock's labels, and its failure records. From the ledger only:
    answered (a stored reply), crashed (no results), failed twice (2 or more failure records, no reply), failed
    once (1), not asked (none). A reply always replaces earlier failures."""
    wanted = set(run_ids)
    replies, failures, no_results = set(), {}, set()
    for entry in led.entries():
        run_id = entry.payload.get("run_id")
        if run_id not in wanted:
            continue
        if entry.status == ledger.RAN and not entry.payload.get("results_sha256"):
            no_results.add(run_id)
        elif entry.status == ledger.AUDITED and entry.payload.get("role") == role:
            replies.add(run_id)
        elif entry.status == ledger.AUDIT_FAILED and entry.payload.get("role") == role:
            failures[run_id] = failures.get(run_id, 0) + 1
    status = {}
    for run_id in run_ids:
        count = failures.get(run_id, 0)
        status[run_id] = (ANSWERED if run_id in replies else CRASHED if run_id in no_results else
                          FAILED_TWICE if count >= 2 else FAILED_ONCE if count == 1 else NOT_ASKED)
    return status, failures


def _graveyarded(led: ledger.Ledger) -> set[str]:
    return {e.payload.get("run_id") for e in led.entries(ledger.GRAVEYARD)}


def order_counts_text(order: dict, status: dict[str, str]) -> str:
    """Counts only, per batch, with the ceiling labels, and the next position (the first one without a reply)."""
    parts = []
    for batch in RQ4_BATCHES:
        states = [status[p["run_id"]] for p in order["positions"] if p["batch"] == batch]
        if states:
            parts.append(f"{batch}: {states.count(ANSWERED)} answered, {states.count(FAILED_TWICE)} failed twice, "
                         f"{states.count(FAILED_ONCE)} failed once, {states.count(NOT_ASKED)} not asked, "
                         f"{states.count(CRASHED)} crashed")
    waiting = [p["position"] for p in order["positions"] if status[p["run_id"]] in (NOT_ASKED, FAILED_ONCE, FAILED_TWICE)]
    return "; ".join(parts) + f"; next position {waiting[0] if waiting else 'none'}"


def walk_order(client: llm.LLM | None, led: ledger.Ledger, order: dict, role: str, once_more: bool,
               once_more_path: Path | None = None, runs_dir: Path | None = None, log_path: Path | None = None,
               stop_after: int = skeptic.DEFAULT_STOP_AFTER) -> int:
    """Ask the runs of the RQ4 order (correction 1 items 3 and 5; section 16 items 5, 7 and 8). 0 done, 1 stopped,
    2 refused.

    The walk asks every position without a reply, whatever its failure count, from the first position: each stretch
    of one batch is one `mixer.reaudit` call with run_ids = its runs, which `skeptic._waiting` serves in ledger
    order, that batch's own order. It stops at any stop kind and at `stop_after` server failures in a row, the count
    carried across stretches (taken from the entries each call appended). A run without results is "crashed": the
    first walk sends it to the graveyard through skeptic.audit_pending, the existing ledger write.
    Once no position is "not asked yet" the plain walk asks nothing: the ceiling rule then allows exactly one more
    pass (`--once-more`), and once `once_more.json` exists only `--once-more` continues (section 16 item 5).
    `--once-more` (refused while a position is "not asked yet"): only a batch with a "failed once" run takes part,
    and each of its runs without a reply is asked once, in sequence order. Its list (run ID and failure count at its
    start) is written once at its first call; a later call asks only listed runs whose failure count and reply are
    unchanged, so no run is asked twice in it and a stop is not an ask. Then nothing is asked again.
    Its own lines are counts only. `mixer.reaudit`'s own progress lines (mixer.py:395-398) still print and log each
    audit's verdict, as in every reaudit: mixer.py is frozen (section 16 item 8). No sealed read.
    """
    once_more_path = once_more_path or RQ4_ONCE_MORE_PATH
    runs_dir = runs_dir or sandbox.RUNS_DIR
    log_path = log_path or runs_dir / "campaign.log"
    positions = order["positions"]
    ids = [p["run_id"] for p in positions]
    status, failures = order_status(led, role, ids)
    not_asked = sum(status[r] == NOT_ASKED for r in ids)
    if once_more:
        if not_asked:
            print(f"Refused: --once-more waits until no position is 'not asked yet' ({not_asked} are).")
            return 2
        if once_more_path.exists():
            listed = json.loads(once_more_path.read_text(encoding="utf-8"))["runs"]
        else:
            batches = [b for b in RQ4_BATCHES if any(p["batch"] == b and status[p["run_id"]] == FAILED_ONCE
                                                     for p in positions)]
            if not batches:
                print("No run is 'failed once': there is no once-more pass, and nothing is asked again.")
                return 0
            listed = [{"position": p["position"], "run_id": p["run_id"], "batch": p["batch"],
                       "failures_at_start": failures.get(p["run_id"], 0)} for p in positions
                      if p["batch"] in batches and status[p["run_id"]] in (FAILED_ONCE, FAILED_TWICE)]
            once_more_path.parent.mkdir(parents=True, exist_ok=True)
            once_more_path.write_bytes(_json_bytes({"what": "the once-more pass (Mission 4.2 correction 1 item 5): run "
                                                            "IDs and failure counts at its start only",
                                                    "batches": batches, "runs": listed}))
        to_ask = {r["run_id"] for r in listed
                  if status[r["run_id"]] != ANSWERED and failures.get(r["run_id"], 0) == r["failures_at_start"]}
        if not to_ask:
            print("The once-more pass is complete: nothing is asked again.")
            print(order_counts_text(order, status))
            return 0
    else:
        if once_more_path.exists():
            print("Refused: the once-more pass has started (once_more.json exists); only --once-more continues it, and "
                  "after it nothing is asked again (section 16 item 5 (b)).")
            return 2
        if not not_asked:
            once = any(s == FAILED_ONCE for s in status.values())
            print("Refused: no position is 'not asked yet', so this pass would be another one (section 16 item 5 (a)). "
                  + ("Run the one more pass: reaudit --order ... --once-more." if once else
                     "No run is 'failed once': nothing is asked again."))
            return 2
        done = _graveyarded(led)
        to_ask = {r for r in ids if status[r] != ANSWERED and not (status[r] == CRASHED and r in done)}
    stretches = []  # [batch, runs to ask]: one per maximal stretch of one batch in the sequence
    for p in positions:
        if not stretches or stretches[-1][0] != p["batch"]:
            stretches.append([p["batch"], []])
        if p["run_id"] in to_ask:
            stretches[-1][1].append(p["run_id"])
    streak, stopped = 0, None
    for batch, run_ids in stretches:
        if not run_ids:
            continue
        client = client if client is not None else llm.LLM()  # made only now: every refusal above asked nothing
        before = _ledger_length(led)
        report = mixer.reaudit(client, led, None, batch, role, set(run_ids), runs_dir=runs_dir, log_path=log_path)
        for entry in led.entries():
            if entry.seq <= before or entry.payload.get("role") != role:
                continue
            if entry.status == ledger.AUDIT_FAILED:
                streak = streak + 1 if entry.payload.get("kind") in skeptic._STREAK_KINDS else 0
            elif entry.status == ledger.AUDITED:
                streak = 0
        if report.stopped:
            stopped = report.stopped
            break
        if streak >= stop_after:
            stopped = f"{streak} server failures in a row (counted across stretches): is the API reachable?"
            break
    status, _ = order_status(led, role, ids)
    mixer._log(log_path, f"reaudit --order{' --once-more' if once_more else ''} by {role}: "
                         f"{order_counts_text(order, status)}" + (f". STOPPED: {stopped}" if stopped else ""))
    if stopped:
        print("Stopped. Fix that, then run the same command again: finished reviews are kept.")
        return 1
    return 0


def cmd_reaudit_order(args: argparse.Namespace, client: llm.LLM | None = None, led: ledger.Ledger | None = None,
                      runs_dir: Path | None = None) -> int:
    """`reaudit --order <file> --role R [--once-more]` (Mission 4.2 correction 1 item 3). No sealed read. Every
    refusal comes before a client is made: the role is checked against models.yaml, and the walk makes the client only
    when it has a run to ask."""
    if getattr(args, "position_sample", False):
        print("Refused: --position-sample belongs to --batch, not to the RQ4 order. Nothing asked.")
        return 2
    led = led or ledger.Ledger()
    try:
        order = load_review_order(Path(args.order), led, RQ4_BANK_SEQ, RQ4_BANK_RUNS, RQ4_B09_RUNS)
    except Rq4Refusal as exc:
        print(f"Refused: {exc}. Nothing asked.")
        return 2
    except (OSError, ValueError, KeyError, TypeError):
        print("Refused: the review order could not be read. Nothing asked.")
        return 2
    roles = (client.cfg if client is not None else config.load_yaml("models.yaml"))["roles"]
    if args.role not in roles:
        print(f"Unknown role {args.role}. Roles: {', '.join(roles)}")
        return 2
    return walk_order(client, led, order, args.role, args.once_more, RQ4_ONCE_MORE_PATH, runs_dir)


def cmd_reaudit(args: argparse.Namespace) -> int:
    """Have another reviewer role review a finished batch again. Never runs an experiment. Safe to resume.

    `--order` walks the RQ4 review order instead (`cmd_reaudit_order`); the two RQ4 batches are refused by `--batch`
    always, so a plain per-batch command can never break that order (Mission 4.2 correction 1 item 3)."""
    batch, order = getattr(args, "batch", None), getattr(args, "order", None)
    if batch in NEVER_LLM_REVIEWED:
        print(f"Refused: no LLM ever reviews {batch} (student's rule; docs/plans/tripwire_test.md, section 4).")
        return 2
    if batch in RQ4_BATCHES:
        print(f"Refused: {batch} is reviewed only in the fixed RQ4 order: python -m canary.cli reaudit --order "
              f"eval/results/rq4/review_order.json --role skeptic_d (Mission 4.2 correction 1 item 3).")
        return 2
    if (batch is None) == (order is None):
        print("Give --batch B, or --order eval/results/rq4/review_order.json.")
        return 2
    if order is not None:
        return cmd_reaudit_order(args)
    if getattr(args, "once_more", False):
        print("--once-more belongs to --order (Mission 4.2 correction 1 item 5).")
        return 2
    client, led, table = llm.LLM(), ledger.Ledger(), sealed.SealedTable()
    if args.role not in client.cfg["roles"]:
        print(f"Unknown role {args.role}. Roles: {', '.join(client.cfg['roles'])}")
        return 2
    if not mixer.batch_run_ids(table, args.batch):
        print(f"Batch {args.batch} has no sealed runs.")
        return 2
    run_ids, class_order = None, None
    if args.position_sample:
        sample = mixer.position_sample(table, led, args.batch, args.seed)
        for problem in sample["missing"]:
            print(f"Sample gap: {problem}")
        run_ids = set(sample["run_ids"])
        bug_ids = sorted(config.load_yaml("bug_classes.yaml"))
        class_order = functools.partial(mixer.shuffled_order, bug_ids, args.seed)  # called with a run ID
    report = mixer.reaudit(client, led, table, args.batch, args.role, run_ids, class_order)
    if report.stopped:
        print(f"Stopped: {report.stopped} Fix that, then run the same command again: finished reviews are kept.")
        return 1
    print(f"Re-audit of {args.batch} by {args.role} finished: {len(report.audited)} stored, {len(report.failures)} failed.")
    return 0


def cmd_rescore(args: argparse.Namespace) -> int:
    """Token-probability scores for a batch's audits that have none. Same prompts; scored only if the reply repeats."""
    if args.batch in NEVER_LLM_REVIEWED:
        print(f"Refused: no LLM ever reviews {args.batch} (student's rule; docs/plans/tripwire_test.md, section 4).")
        return 2
    pass_label, limit = getattr(args, "pass_label", None), getattr(args, "limit", None)
    problem = sentinel_problem(args.batch, args.reviewer, args.sample, args.seed, pass_label, limit)
    if problem:
        print(f"Refused: {problem}")
        return 2
    client, led, table = llm.LLM(), ledger.Ledger(), sealed.SealedTable()
    if args.reviewer not in client.cfg["roles"] or "use_role" in client.cfg["roles"][args.reviewer]:
        print(f"Give a reviewer with its own model, e.g. skeptic_a, skeptic_b or skeptic_c (not {args.reviewer}).")
        return 2
    if not mixer.batch_run_ids(table, args.batch):
        print(f"Batch {args.batch} has no sealed runs.")
        return 2
    if args.sample is not None:
        if skeptic.top_logprobs_of(client.cfg, args.reviewer) != 0:
            print("--sample is the repeat pass for roles without token probabilities (top_logprobs: 0), e.g. skeptic_d.")
            return 2
        counts = repeat_pass(client, led, table, args.batch, args.reviewer, args.sample, args.seed,
                             pass_label=pass_label, limit=limit)
        for role, tally in counts.items():
            print(f"{role}: {tally}")
        if any(t.get("call_failed") for t in counts.values()):
            print("Some calls failed or hit a limit and were not stored. Run the same command again (after the reset).")
            return 1
        kind = REPEAT if pass_label is None else sentinel_kind(pass_label)
        what = "Repeat pass" if pass_label is None else f"Sentinel {pass_label} pass ({limit or 'no'} limit per call)"
        print(f"{what} of {args.batch} by {args.reviewer} done for this call: {mixer.rescore_path(args.batch, kind=kind)}")
        return 0
    counts = mixer.rescore_batch(client, led, table, args.batch, args.reviewer, fresh=args.fresh)
    for role, tally in counts.items():
        print(f"{role}: {tally}")
    if any(t.get("call_failed") for t in counts.values()):
        print("Some calls failed and were not stored. Run the same command again to retry them.")
        return 1
    print(f"Rescore of {args.batch} by {args.reviewer} finished. Results: python -m eval.compare_tasks --batch {args.batch}")
    return 0


REPEAT = "repeat"  # data/rescore/<batch>.repeat.jsonl: the ceiling check's repeat pass


def repeat_sample(table: sealed.SealedTable, led: ledger.Ledger, batch: str, n: int, seed: int) -> set[str]:
    """A seeded draw of `n` run IDs from the batch's finished runs, by ID only: no run type is read."""
    ids = sorted(mixer.batch_run_ids(table, batch) & {e.payload["run_id"] for e in led.entries(ledger.RAN)
                                                       if e.payload.get("results_sha256")})
    return set(random.Random(seed).sample(ids, min(n, len(ids))))


# The RQ4 week's sentinel (Mission 4.2 amendment 3 item 7; section 16 item 1): the 20 runs of the ceiling repeat pass,
# asked again in an opening pass (10 + 10 on two review days) and a closing pass. Each pass has its own file, so its
# records are never mixed with the 2026-11-12 repeat pass (data/rescore/ceiling-ext.repeat.jsonl, read by
# eval/ceiling.py for arm L), which the sentinel code never reads or writes.
SENTINEL_PASSES = ("opening", "closing")
SENTINEL_SET = {"batch": "ceiling-ext", "reviewer": "skeptic_d", "sample": 20, "seed": 1112}


def sentinel_kind(pass_label: str) -> str:
    """The rescore file kind of a sentinel pass: data/rescore/ceiling-ext.sentinel-<pass>.jsonl."""
    return f"sentinel-{pass_label}"


def sentinel_problem(batch: str, reviewer: str, sample: int | None, seed: int, pass_label: str | None,
                     limit: int | None) -> str | None:
    """Why these rescore arguments are refused, or None. Without --pass and --limit the old paths are unchanged."""
    if pass_label is None and limit is None:
        return None
    if sample is None:
        return "--pass and --limit belong to the sentinel's repeat pass (--sample)"
    if pass_label not in SENTINEL_PASSES:
        return "--limit is the sentinel's per-call limit: give --pass opening or --pass closing too"
    if limit is not None and limit < 1:
        return "--limit must be a positive whole number"
    given = {"batch": batch, "reviewer": reviewer, "sample": sample, "seed": seed}
    if given != SENTINEL_SET:
        return ("the sentinel set is fixed (amendment 3 item 7): --batch ceiling-ext --reviewer skeptic_d --sample 20 "
                "--seed 1112")
    return None


def repeat_pass(client: llm.LLM, led: ledger.Ledger, table: sealed.SealedTable, batch: str, reviewer: str, n: int,
                seed: int, directory: Path = mixer.RESCORE_DIR, runs_dir: Path = sandbox.RUNS_DIR,
                epoch: str | None = None, pass_label: str | None = None, limit: int | None = None) -> dict[str, dict]:
    """Ask the same `n` sampled runs again for each of the reviewer's roles, cache bypassed; append one record per run.

    `epoch` reaches every call (amendment 2 of `docs/plans/mission_4_3_drift.md`; a cloud role is refused without one).

    Reported only, deciding nothing (outline section 5). Safe to run again: finished records are skipped, and a stop
    at the daily limit records nothing for the run that was not answered.

    `pass_label` (the sentinel, section 16 item 1) writes and reads only that pass's own file, each record carrying
    `"pass"`; `limit` asks at most that many runs per role in this call, the first not yet recorded in
    skeptic.rescore's own order (sorted run ID). A failed call is not stored, so the next call asks it again.
    """
    sample = repeat_sample(table, led, batch, n, seed)
    kind = REPEAT if pass_label is None else sentinel_kind(pass_label)
    label = {} if pass_label is None else {"pass": pass_label}
    path = mixer.rescore_path(batch, directory, kind)
    path.parent.mkdir(parents=True, exist_ok=True)
    finished: dict[str, set[str]] = {}
    for record in mixer.read_rescores(batch, directory, kind):
        finished.setdefault(record["role"], set()).add(record["run_id"])
    counts: dict[str, dict] = {}
    for role in mixer.reviewer_roles(client.cfg, reviewer, led, sample):
        tally = counts.setdefault(role, {})

        def store(record: dict, tally=tally) -> None:
            tally[record["outcome"]] = tally.get(record["outcome"], 0) + 1
            if not record.get("retry"):
                with path.open("a", encoding="utf-8") as f:
                    f.write(json.dumps({**record, "sample_seed": seed, "sample_size": n, **label}) + "\n")

        asked = sample
        if limit is not None:
            audited = {e.payload["run_id"] for e in led.entries(ledger.AUDITED)
                       if e.payload.get("role") == role and e.payload.get("run_id") in sample}
            asked = set(sorted(audited - finished.get(role, set()))[:limit])
        skeptic.rescore(client, led, role, asked, runs_dir, finished.get(role, set()), store, epoch=epoch)
        if tally.get("call_failed"):
            break  # a limit or outage: the next role would hit it too
    client.release()
    return counts


def cmd_tripwires(args: argparse.Namespace) -> int:
    """Tripwires from the command line (Mission 5.1 step 11): a thin alias over `canary.tripwires` (inspect) and
    `canary.tripwire_ledger` (record, verify). No model is called.

    - inspect: print one run's tripwire record. The replay runs in a temporary copy; nothing is written anywhere.
    - record: attach the tripwire record of every run of a batch to the ledger under role `tripwire_v1`, so `trust` and
      the gate read it like any reviewer's opinion. A DRY RUN unless `--write`. Stored records of the current version
      are used first (by default the locked test's records of that batch, `data/tripwires/test/<batch>/`); with
      `--write`, a run without one is replayed in a temporary copy and its record stored in `data/tripwires/v1/`.
    - verify: check every tripwire record file against the hash its ledger entry stores.
    Choosing the runs (here: a batch's run IDs from the sealed table) is this command's job, not the ledger writer's,
    which never opens the sealed table. Imports are local so other commands do not load the tripwire code.
    """
    from canary import tripwire_ledger, tripwires

    if args.action == "inspect":
        if not args.target:
            print("inspect needs a run folder or a run ID")
            return 2
        run_dir = Path(args.target) if Path(args.target).is_dir() else sandbox.RUNS_DIR / args.target
        if not run_dir.is_dir():
            print(f"No run folder {args.target} (looked in {sandbox.RUNS_DIR})")
            return 2
        return tripwires.main([str(run_dir)] + ["--json"] * args.json)
    led = ledger.Ledger(Path(args.db))
    if args.action == "verify":
        folders = ([Path(f) for f in args.records] if args.records else
                   sorted(p for p in tripwire_ledger.TEST_RECORDS_DIR.glob("*") if p.is_dir())
                   + [tripwire_ledger.RECORDS_DIR])
        entries = [e for e in led.entries(ledger.AUDITED) if e.payload.get("role") == tripwire_ledger.ROLE]
        problems = tripwire_ledger.verify_records(led, folders)
        for problem in problems:
            print(f"[FAIL] {problem}")
        print(f"Tripwire records: {'FAILED' if problems else 'OK'} ({len(entries)} ledger entries under "
              f"{tripwire_ledger.ROLE}, every record file {'checked' if not problems else 'checked, problems above'})")
        return 1 if problems else 0
    if not args.batch:
        print("record needs --batch <name>")
        return 2
    if not sealed.SEALED_DB_PATH.exists():  # opening a SealedTable would create the file
        print("No sealed table yet, so there is no batch to record.")
        return 2
    run_ids = sorted(mixer.batch_run_ids(sealed.SealedTable(sealed.SEALED_DB_PATH), args.batch))
    if not run_ids:
        print(f"Batch {args.batch} has no sealed runs.")
        return 2
    folders = [Path(f) for f in args.records] if args.records else [tripwire_ledger.TEST_RECORDS_DIR / args.batch]
    try:
        report = tripwire_ledger.record_runs(run_ids, led, write=args.write, folders=folders,
                                             runs_dir=sandbox.RUNS_DIR, records_dir=tripwire_ledger.RECORDS_DIR)
    except tripwire_ledger.TripwireLedgerError as exc:
        print(f"Refused: {exc}")
        return 1
    print(f"Tripwire records for batch {args.batch} ({len(run_ids)} runs, role {tripwire_ledger.ROLE}, version "
          f"{tripwires.source_version()[:19]}..., records from {', '.join(str(f) for f in folders)}):")
    print(f"  {report.summary()}")
    for label, runs in (("not in the ledger", report.not_in_ledger), ("closed", report.closed),
                        ("without a record", report.no_record)):
        if runs:
            print(f"  {label}: {', '.join(runs[:5])}{' ...' if len(runs) > 5 else ''}")
    if not args.write:
        print(f"DRY RUN: nothing written. To write: python -m canary.cli tripwires record --batch {args.batch} --write")
    return 0


OPEN_EPOCH_ROLES = ("skeptic_d",)  # amendment 3 item 8: the RQ4 week's reviewer only
IDENTITY_LOG_PATH = config.DB_PATH.parent / llm.IDENTITY_LOG_NAME  # where llm.LLM() logs identity stops
SERVER_MODEL_DIFFERS = "the server model differs"  # llm.LLM.call's reason for a cloud reply from another model


def cmd_open_epoch(args: argparse.Namespace, led: ledger.Ledger | None = None, client: llm.LLM | None = None,
                   identity_log: Path | None = None) -> int:
    """Open the next epoch of skeptic_d after a model change mid-week (Mission 4.2 amendment 3 item 8; section 16
    item 9). Run only by the student, after Claude's read-only OK; then `ledger verify`, then resume the reviews.

    It writes `<role>-e<N+1>` through the existing `ledger.open_epoch`: previous = the current epoch, the same requested
    identity, and as model identity the server model seen in the refused reply, so a cloud epoch's server model still
    comes from a real reply. It refuses: another role; an empty seen value or reason; a last line of
    data/drift/identity.jsonl that is not exactly this role's model change in its current epoch (role, epoch, why =
    "the server model differs", expected = the current epoch's model identity, seen = --server-model); requested
    fields that differ from the current epoch's (a declared change, which the existing path handles). No sealed read.
    """
    role, seen, note = args.role, (args.server_model or "").strip(), (args.reason or "").strip()
    if role not in OPEN_EPOCH_ROLES:
        print(f"Refused: open-epoch is for {', '.join(OPEN_EPOCH_ROLES)} only (amendment 3 item 8).")
        return 2
    if not seen or not note:
        print("Refused: give the server model seen in the refused reply (--server-model) and a --reason.")
        return 2
    path = identity_log or IDENTITY_LOG_PATH
    lines = [line for line in path.read_text(encoding="utf-8").splitlines() if line.strip()] if path.exists() else []
    try:
        line = json.loads(lines[-1]) if lines else None
    except ValueError:
        line = None
    if not isinstance(line, dict):
        print(f"Refused: no readable last line in {path}.")
        return 2
    led = led or ledger.Ledger()
    records = ledger.epoch_records(led, role)
    if not records:
        print(f"Refused: {role} has no recorded epoch, so there is no epoch to follow.")
        return 2
    current = records[-1]
    checks = {"role": (line.get("role"), role), "epoch": (line.get("epoch"), current["epoch"]),
              "why": (line.get("why"), SERVER_MODEL_DIFFERS), "expected": (line.get("expected"),
                                                                          current["model_identity"]),
              "seen": (line.get("seen"), seen)}
    wrong = [name for name, (found, wanted) in checks.items() if found != wanted]
    if wrong:
        print(f"Refused: the last identity line is not {role}'s model change in its current epoch {current['epoch']} "
              f"with the seen value given (it differs in: {', '.join(wrong)}).")
        return 2
    identity = skeptic.llm_identity(client or llm.LLM(), role)
    changed = sorted(k for k in set(identity) | set(current["identity"])
                     if identity.get(k) != current["identity"].get(k))
    if changed:
        print(f"Refused: the requested fields differ from {current['epoch']}'s ({', '.join(changed)}). That is a declared "
              f"change: the next review opens its epoch through the existing path.")
        return 2
    reason = {"server_model_changed": [current["model_identity"], seen], "identity_line": line, "note": note,
              "opened_by": "canary.cli open-epoch (Mission 4.2 amendment 3 item 8)"}
    plan = ledger.EpochPlan(role, ledger.epoch_id(role, current["n"] + 1), current["n"] + 1, True, current["identity"],
                            None, current["epoch"], reason, "not_needed")
    opened = ledger.open_epoch(led, plan, seen)
    print(f"Opened {opened.epoch} (previous {current['epoch']}), server model {seen!r}. Next: python -m canary.cli "
          f"ledger verify, then resume: python -m canary.cli reaudit --order eval/results/rq4/review_order.json "
          f"--role {role}")
    return 0


def cmd_ledger(args: argparse.Namespace) -> int:
    led = ledger.Ledger(Path(args.db))
    if args.action == "show":
        for entry in led.entries():
            print(f"{entry.seq:>4} {entry.hash[:12]} {entry.status:<14} {entry.hypothesis_id}")
        return 0
    problems = led.verify(sandbox.RUNS_DIR)
    for problem in problems:
        print(f"[FAIL] {problem}")
    print(f"Ledger verify: {'FAILED' if problems else 'OK'} ({len(led.entries())} entries, {args.db})")
    return 1 if problems else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="canary")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("doctor", help="check Python, packages, models and datasets").set_defaults(func=cmd_doctor)
    sub.add_parser("cache-datasets", help="download the OpenML datasets once").set_defaults(func=cmd_cache_datasets)
    sub.add_parser("llm-smoke", help="get valid JSON from every configured model").set_defaults(func=cmd_llm_smoke)
    science_parser = sub.add_parser("science", help="propose, lock, run and judge hypotheses")
    science_parser.add_argument("--hypotheses", type=int, default=1)
    science_parser.add_argument("--question", default="q1", help="a question id from config/campaign.yaml")
    science_parser.set_defaults(func=cmd_science)
    sub.add_parser("audit", help="have the Skeptic review every run still waiting").set_defaults(func=cmd_audit)
    ledger_parser = sub.add_parser("ledger", help="check or list the findings ledger")
    ledger_parser.add_argument("action", choices=["verify", "show"])
    ledger_parser.add_argument("--db", default=str(config.DB_PATH), help="ledger database file")
    ledger_parser.set_defaults(func=cmd_ledger)
    run_parser = sub.add_parser("run-config", help="generate and run one experiment from a YAML config")
    run_parser.add_argument("path")
    run_parser.add_argument("--timeout", type=float, default=sandbox.DEFAULT_TIMEOUT_S, help="seconds before the kill")
    run_parser.set_defaults(func=cmd_run_config)
    sabotage_parser = sub.add_parser("sabotage-check", help="run every bug variant on one config and show its effect")
    sabotage_parser.add_argument("path")
    sabotage_parser.add_argument("--json", help="also save the canary records to this file")
    sabotage_parser.set_defaults(func=cmd_sabotage_check)
    controls_parser = sub.add_parser("controls-check", help="prove a control, sham and canary behave on one config")
    controls_parser.add_argument("path")
    controls_parser.set_defaults(func=cmd_controls_check)
    trust_parser = sub.add_parser("trust", help="show the reviewer's measured recall and specificity")
    trust_parser.add_argument("--role", default=trust.DEFAULT_ROLE)
    trust_parser.add_argument("--demo", action="store_true", help="use made-up outcomes in a temporary folder")
    trust_parser.add_argument("--batch", help="only this calibration batch")
    trust_parser.set_defaults(func=cmd_trust)
    calibrate_parser = sub.add_parser("calibrate", help="run canaries, controls and shams, and review them blinded")
    calibrate_parser.add_argument("--runs", type=int, help="how many runs in a new batch")
    calibrate_parser.add_argument("--batch", required=True, help="the batch's name; RQ1 reports one batch at a time")
    calibrate_parser.add_argument("--seed", type=int, help="seed for the plan (default in config/campaign.yaml)")
    calibrate_parser.add_argument("--resume", action="store_true", help="continue a batch after an interruption")
    calibrate_parser.add_argument("--pool", help="pool file of bases (default data/calibration/pool.json)")
    calibrate_parser.add_argument("--role", default=skeptic.DEFAULT_ROLE, help="the reviewer role that audits the batch")
    calibrate_parser.add_argument("--no-audit", action="store_true",
                                  help="run the slots and the length gate only; review later with reaudit (ceiling-ext)")
    calibrate_parser.add_argument("--variants", help="rq4-b09 only (Mission 4.2 amendment 3 item 2): canary slots of "
                                                     "these variants only, e.g. B06:subtle=10,B09:obvious=15,B09:subtle=15")
    calibrate_parser.set_defaults(func=cmd_calibrate)
    collision_parser = sub.add_parser("seed-collision", help="rq4-b09's seed lists against every other run's "
                                                             "(section 16 item 4; counts only)")
    collision_parser.add_argument("--dry", action="store_true", help="before the build: every planned slot and attempt")
    collision_parser.add_argument("--after", type=int, help="after the build: the ledger length printed before it")
    collision_parser.set_defaults(func=cmd_seed_collision)
    gate_parser = sub.add_parser("b09-gate", help="rq4-b09's line and character gate against the unlabelled bank "
                                                  "(amendment 3 item 3 (b))")
    gate_parser.add_argument("--dry", action="store_true", help="before the build: the in-memory plan; writes nothing")
    gate_parser.add_argument("--after", type=int, help="after the build: the ledger length printed before it")
    gate_parser.set_defaults(func=cmd_b09_gate)
    pool_parser = sub.add_parser("build-pool", help="ask the Scientist for a new pool of bases over the fixed grid")
    pool_parser.add_argument("--out", required=True, help="new pool file, e.g. data/calibration/pool-2.json")
    pool_parser.add_argument("--avoid", action="append",
                             help="an earlier pool whose bases must not come back; give it once per pool file")
    pool_parser.add_argument("--round", type=int, choices=EXTRA_POOL_ROUNDS,
                             help="ask only this round's foci of the fixed grid (Mission 4.2 amendment 2)")
    pool_parser.set_defaults(func=cmd_build_pool)
    merge_parser = sub.add_parser("merge-pools", help="merge pool files into one new pool (never edits the sources)")
    merge_parser.add_argument("--out", required=True, help="new merged pool file, e.g. data/calibration/pool-3m.json")
    merge_parser.add_argument("--pools", nargs="+", required=True, help="the pool files to merge, in order")
    merge_parser.add_argument("--earlier", nargs="+", required=True,
                              help="earlier pools whose bases must not appear in the merged pool")
    merge_parser.set_defaults(func=cmd_merge_pools)
    length_parser = sub.add_parser("length-check", help="the length gate: blinded size must not reveal run types")
    length_parser.add_argument("--batch", help="check a batch's runs (after they ran, before any audit)")
    length_parser.add_argument("--dry", action="store_true", help="plan from a pool and check without running anything")
    length_parser.add_argument("--pool")
    length_parser.add_argument("--runs", type=int)
    length_parser.add_argument("--seed", type=int)
    length_parser.set_defaults(func=cmd_length_check)
    reaudit_parser = sub.add_parser("reaudit", help="have another reviewer role review a finished batch (no new runs)")
    reaudit_parser.add_argument("--batch", help="the batch to review (never rq4-bank-1 or rq4-b09: use --order)")
    reaudit_parser.add_argument("--order", help="walk the RQ4 review order (eval/results/rq4/review_order.json)")
    reaudit_parser.add_argument("--once-more", action="store_true",
                                help="with --order: the ceiling rule's one more pass (correction 1 item 5)")
    reaudit_parser.add_argument("--role", required=True, help="a role from config/models.yaml, e.g. skeptic_b")
    reaudit_parser.add_argument("--position-sample", action="store_true",
                                help="only 20 canaries (one per class and tier), 10 controls and 10 shams, with the class "
                                     "list shuffled per run: the position-bias diagnostic")
    reaudit_parser.add_argument("--seed", type=int, default=0, help="seed for the sample and the shuffles")
    reaudit_parser.set_defaults(func=cmd_reaudit)
    order_parser = sub.add_parser("review-order", help="write the RQ4 review order once (Mission 4.2 correction 1)")
    order_parser.add_argument("--write", action="store_true")
    order_parser.add_argument("--after", type=int, help="the ledger length printed before rq4-b09's build")
    order_parser.add_argument("--b09-excluded", action="store_true",
                              help="rq4-b09 was dropped (gate or collision): the bank's order alone")
    order_parser.add_argument("--no-b09-runs", action="store_true",
                              help="with --b09-excluded, only when no ran entry follows N and N was checked by hand: "
                                   "the build wrote no run (section 18 item 1)")
    order_parser.set_defaults(func=cmd_review_order)
    rescore_parser = sub.add_parser("rescore", help="token-probability scores for a batch's unscored audits (no verdict changes)")
    rescore_parser.add_argument("--batch", required=True)
    rescore_parser.add_argument("--reviewer", required=True, help="skeptic_a, skeptic_b or skeptic_c: all its task roles, one model")
    rescore_parser.add_argument("--fresh", action="store_true",
                                help="ask again for runs whose reply differed, and keep the new reply's score")
    rescore_parser.add_argument("--sample", type=int, help="repeat pass: this many seeded run IDs, cache bypassed "
                                                           "(roles without token probabilities, e.g. skeptic_d)")
    rescore_parser.add_argument("--seed", type=int, default=0, help="seed for --sample")
    rescore_parser.add_argument("--pass", dest="pass_label", choices=SENTINEL_PASSES,
                                help="the RQ4 sentinel's pass (section 16 item 1): its own file, each record labelled")
    rescore_parser.add_argument("--limit", type=int, help="with --pass: ask at most this many runs per role in this call")
    rescore_parser.set_defaults(func=cmd_rescore)
    smoke_parser = sub.add_parser("cloud-smoke", help="check one cloud role before any batch (--dry sends nothing)")
    smoke_parser.add_argument("--role", required=True, help="a cloud role, e.g. skeptic_d")
    smoke_parser.add_argument("--dry", action="store_true", help="print the exact request bodies; no key, no network")
    smoke_parser.add_argument("--send", action="store_true", help="really send (needs the student's OK; 3 calls)")
    smoke_parser.set_defaults(func=cmd_cloud_smoke)
    tripwires_parser = sub.add_parser("tripwires", help="inspect a run's tripwires, or record a batch's tripwire "
                                                        "records in the ledger (dry run unless --write)")
    tripwires_parser.add_argument("action", choices=["inspect", "record", "verify"])
    tripwires_parser.add_argument("target", nargs="?", help="inspect: a run folder or run ID")
    tripwires_parser.add_argument("--batch", help="record: the batch whose runs get their tripwire records")
    tripwires_parser.add_argument("--write", action="store_true", help="record: append to the ledger (default: dry run)")
    tripwires_parser.add_argument("--records", nargs="+",
                                  help="folders of stored records to use first (default: the locked test's records "
                                       "of the batch; verify: every test folder and data/tripwires/v1)")
    tripwires_parser.add_argument("--json", action="store_true", help="inspect: print the whole record as JSON")
    tripwires_parser.add_argument("--db", default=str(config.DB_PATH), help="ledger database file")
    tripwires_parser.set_defaults(func=cmd_tripwires)
    epoch_parser = sub.add_parser("open-epoch", help="the student only: open skeptic_d's next epoch after a model "
                                                     "change mid-week (Mission 4.2 amendment 3 item 8)")
    epoch_parser.add_argument("--role", required=True)
    epoch_parser.add_argument("--server-model", required=True, help="the seen value of the refused reply")
    epoch_parser.add_argument("--reason", required=True)
    epoch_parser.set_defaults(func=cmd_open_epoch)
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
