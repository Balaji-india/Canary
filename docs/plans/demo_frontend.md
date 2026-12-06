# Demo frontend for the 2026-12-15 judging: design and decisions

**Credit.** Proposed by the Claude Code design session on 2026-12-05 (read-only; printout
`demo_design_printout.txt`, kept outside the repo). Checked by Claude in chat. Accepted by Balaji on 2026-12-05 with
open-question answers 1-6 and changes C1-C9 (section 10).

**Status.** Design accepted; Part 1 of 3 is being built. This file is not in any lock list: not in
`cloud_ceiling_check.md` section 3, not in `tripwire_test.md` sections 3-4, and not in the RQ4 lock list
(`mission_4_2_hidden_truth.md` section 13 item 11). No lock hashes a glob or the working copy as a whole. Like every
`docs/plans/*.md`, it is `-text` (LF bytes).

## 1. Goal and hard rules

A local, offline Streamlit frontend. It shows only finished and already-analysed Canary work, for a 5-7 minute
walk-through on 2026-12-14/15.

1. Read-only. It reads only the result files, plan and doc text, and the ledger for a chain verify. It never writes
   the ledger or any DB, never anchors, never calls a model (Ollama or cloud), and never runs calibrate, science, a
   build, a review or a batch.
2. Nothing blind, ever. It never touches `rq4-bank-1` (sealed rows, sealed plan, per-run truth, results, Skeptic
   output, tripwire records), `data/sealed_plans/`, `data/sealed.db`, `data/runs/`, `rq4-b09`, or any open arm or
   unfinished batch.
3. An **allowlist** of exact files, not a denylist. Every page reads only through `app/loader.py`.
4. Free and offline. No hosting, no accounts, no telemetry.
5. Tests are mocked and fast, built on `tmp_path` fixtures. `pytest -q` median of 3 stays under 28 s, and no
   existing test is moved, deleted or weakened.

## 2. Inventory: what may be shown (from PROGRESS.md, plan text and paths only)

| File | Made by | Shown |
|---|---|---|
| `eval/results/rq1_skeptic_a.json`, `eval/figures/rq1_recall.png`, `rq1_specificity.png` | M2.4 `eval.rq1` (87457b3) | aggregates only; never `records` |
| `eval/results/rq1_comparison.json` | reviewer study (fda9f21) | Skeptic B beside A |
| `eval/results/ceiling/arm_L.json` | `eval.ceiling --arm L`, locked, once (fe6df7b) | SOLVABLE, T1-T3 with intervals |
| `eval/results/ceiling/arm_L_breakdown.json` | `eval.ceiling_breakdown` (fe6df7b) | per-class recall, labelled exploratory |
| `eval/results/tripwires/test_tripwire-test-1.json` | `eval.tripwires_test`, locked, once (b28e722) | bars, per class; never run-ID lists |
| `eval/results/padding_v2/dry_proof.json` | `eval.padding_proof` (b1c50cd) | decoy size features |
| `eval/results/decisive_share.json` | row 5 `eval.decisive_share` (35c20d7) | D with interval, G10 |
| `eval/results/drift/power.json` | row 6 `eval.drift_power` (e71e049) | `status` and `reproduction` booleans only (decision 4) |
| `eval/results/rq4/power.json` | B1 `eval.rq4_power bank` (0c4dd4c), simulation | page 7 rates (C7); page 8 at most 4 numbers (decision 5) |
| `config/bug_classes.yaml` | M2.1 | the 10 classes x 2 tiers (decision 3) |
| `docs/plans/mission_4_2_hidden_truth.md` | plan text | page 8 headings and words; no numbers from any blind batch |
| `ledger_anchor.json`, `data/canary.db` | the ledger | read-only verify; contents of seq 1-12 only |

Never allowlisted: `eval/results/rq4/{review_order,b09_gate,rq4,once_more,run_ids,lock_manifest}.json`,
`eval/figures/rq4_*`, and anything under `data/` except `data/canary.db`.

Not shown, because no result file exists (no hand-typed numbers): the saboteur effect sizes, the `controls-check`
output, and the row-8 identity parity results (words only).

Every number on screen carries a caption `source: <file> -> <key>`, and a test checks that it equals that key.

## 3. Ledger (read-only)

- `canary/ledger.py` `Ledger()` and `Ledger.verify()` open the database read-write, and `canary.cli ledger verify`
  also hashes every run's `results.json`, the bank's included. So the frontend uses neither.
- `app/loader.py` runs the same loop over `sqlite3.connect(<Path.as_uri()>?mode=ro, uri=True)`. `as_uri()` is
  needed because the repo path contains a space. The loop uses `canary.ledger._entry_hash` and `GENESIS_HASH`, then
  the same anchor check against `ledger_anchor.json`. It never builds a `Ledger()`, never calls `write_anchor`, and
  never passes `runs_dir`. A test proves it returns the same problems as `Ledger.verify()` on temporary ledgers.
- Fail closed: if a `-journal` or `-wal` file sits beside the database, or the read-only open fails, the result is
  not OK.
- **Shown (C1):** verify OK/FAILED, entry count, anchor entry and match, head hash (12 characters). No counts per
  status.
- **Contents:** seq 1-12 only (Missions 1.4/1.5, 2026-10-31). Entry 4673 (`epoch:tripwire_v1`) is counted, never
  opened (decision 6). Seq 3593-5033 (the `rq4-bank-1` runs, its epoch and tripwire records) are never displayed.

## 4. Safe live commands for window 2 (they write nothing)

Run with `.venv\Scripts\python.exe -B -m ...`:

- `canary.drift --demo`
- `canary.ledger check`
- `eval.ceiling_lock --check`. It loads the sealed rows into memory and prints counts only.
- `eval.tripwires_test --check`
- `eval.tripwires_test --git-check`

Not live:

- `canary.cli ledger verify`: hashes the bank's run files.
- `canary.cli ledger show`: lists the bank's rows.
- `trust --demo` and `baseline_guard`: both write temporary files.
- Anything that calls Ollama or writes.

## 5. Technology

Streamlit **1.66.1 as installed** (in `requirements.lock`), with no upgrade (decision 1, C2). Network paths in the
installed package, and how each is switched off:

1. Browser usage statistics (`static/static/js/index.*.js`, MetricsManager, `data.streamlit.io/metrics.json`): off
   with `[browser] gatherUsageStats = false`.
2. External IP lookup (`net_util.py` lines 24-25, 102; called from `web/bootstrap.py` line 326 and
   `web/server/server_util.py` line 88): skipped when `server.address` is set to a loopback address. Open the app at
   http://127.0.0.1:8501.
3. Internal IP probe (`net_util.get_internal_ip`, a UDP socket to 8.8.8.8): skipped by the same setting.
4. Email prompt and send (`runtime/credentials.py` lines 69-110, 335): off with `server.headless = true` and
   `showEmailPrompt = false`.
5. Unused paths: static-app mode (`static.json`), remote script URLs, URL config files, map tiles and Google Fonts.

There is no PyPI version check in 1.66.1.

`app/guard.py` checks the effective options (a pure function on a dict) and the page refuses to render if
telemetry is on, the address is not loopback, or headless is off. The fallback, if Streamlit fails on the day, is a
static HTML page built from the same view functions.

## 6. Pages (demo order)

1. **Home.** The honest loop in words and a diagram; a status strip in words only.
2. **Lab notebook.** Entries 1-12 as a timeline, plus a live "Verify chain now" button (C1 fields only).
3. **RQ1.** Skeptic A flags 180 of 180, specificity 0 of 80, Youden J with its interval; the figures; Skeptic B
   beside it.
4. **Bugs and controls.** The catalog (10 classes x 2 tiers) and the decoy size-feature proof.
5. **Ceiling.** SOLVABLE with T1-T3 and their intervals; per-class recall with Jeffreys intervals (exploratory).
6. **Tripwires.** Locked test PASSED, chain recall and specificity against their bars, per class, B09 not covered.
   The LLM's B06/B09 sit beside them, labelled "different batches (ceiling arm L and tripwire-test-1), not a paired
   comparison", each with its own k of n (C6).
7. **Trust and drift.**
   - Per-class rates from `rq4/power.json`, each labelled with the analysed batches it came from (C7).
   - Decisive share D with its interval.
   - Drift reproduction booleans and the synthetic `drift.demo_scenarios()` charts (decision 4).
   - A Rogan-Gladen widget labelled "illustration, your inputs" (C8).
8. **What comes next.** The RQ4 week in words with headings from the plan; at most 4 numbers from `rq4/power.json`,
   labelled "design simulation, no data" (decision 5).

Style: light theme, large type, every rate as "k of n" plus an interval, source captions, no animation.

## 7. Files

- One new folder, `app/`, holds:
  - `__init__.py`
  - `loader.py`, the only reader
  - `guard.py`
  - `Home.py`
  - `views.py` and `charts.py` (Part 2)
  - `pages/2_..._8_*.py` (Parts 2-3)
  - `README.md` (Part 3)
- Tests live outside it: `tests/app_fixtures.py` and `tests/test_app_*.py`.
- One config file: `.streamlit/config.toml` at the repo root (Streamlit reads `$CWD/.streamlit`).
- Start (PowerShell, from the repo folder), then open http://127.0.0.1:8501:
  `.venv\Scripts\python.exe -B -m streamlit run app\Home.py`.
- Allowed canary imports in `app/`:
  - `canary.ledger`, for `_entry_hash` and `GENESIS_HASH`
  - `canary.drift`, for `demo_scenarios` (Part 3)
- Forbidden:
  - `canary.llm`, `sealed`, `saboteur`, `trust`, `mixer`, `cli`, `skeptic`, `blinding`, `prompts`,
    `review_tasks`, `tripwires`
  - `dotenv`
  - direct `socket`, `requests`, `urllib`, `http` and `subprocess`
- **C3:** importing `canary.config`, `canary.prereg`, `canary.ledger` and `canary.drift` runs no `.env` load, no file
  open and no connection (checked 2026-12-05 from their module-level code: constants, paths, decorators, imports of
  stdlib, yaml, numpy and scipy). Even so, `app/loader.py` computes `ROOT` from its own `__file__` and does not
  import `canary.config` itself.
- Commit `app/` before B3, so the B5/B6 working-copy check never sees files appear mid-week.

## 8. Tests

**Fast tests:**

- H1 allowlist refusals and shape.
- H2 open spy.
- H3 sqlite spy (the only connect is a `?mode=ro` URI on the ledger).
- H4 no directory listing.
- H5 static import walk.
- H6 no socket.
- H7 read-only verify equals `Ledger.verify()`, with the DB bytes and mtime unchanged and no journal left.
- H8 contents limited to seq 1-12.
- H9 shown numbers equal their source keys (Parts 2-3).
- H10 Rogan-Gladen widget against hand values (Part 3).
- H11 guard pure function.
- H12 AppTest smoke of Home: title rendered, no `st.error`.
- C3: no `dotenv` import and no `.env` open.

**C4:** the spies import every module first, then patch, and assert on every path under the fixture root and the
repo root. Files inside the venv's site-packages are not checked.

**Slow tests:** AppTest of pages 2-8 and matplotlib rendering (marker chosen before building).

**Time budget:** the fast additions should add about 1-1.5 s; if the median reaches 28 s, the AppTest smoke moves
to slow first.

## 9. Build plan

Every part ends with:

- `pytest -q` (median of 3 under 28 s) and `pytest -m slow` with 0 failed
- both lock checks OK
- a commit under Balaji's name only
- a printout in the home folder

No ledger write, no model call, no pip.

- **Part 1.** Loader, read-only ledger verify, guard, Home, `.streamlit/config.toml`; tests H1-H8, H11, H12 and C3.
  Done when `python -B -c "from app import loader; print(loader.ledger_verify_ro())"` prints OK, 5033 entries,
  anchor match True, and both DB mtimes are unchanged.
- **Part 2.** `views.py`, `charts.py`, pages 3-6 (and the page-7 rate labels found under C7); H9; slow AppTests.
- **Part 3.** Pages 2, 7, 8; the README; an offline rehearsal with Wi-Fi off (only 127.0.0.1 requests); a 7-minute
  dry run.

## 10. Decisions (Balaji, 2026-12-05)

**Open questions:**

1. Streamlit 1.66.1 as installed, with no upgrade.
2. `.streamlit/config.toml` plus `app/guard.py`.
3. Show the bug catalog.
4. No provisional drift numbers: only the reproduction booleans and the synthetic demo.
5. At most 4 numbers from `rq4/power.json` on page 8, labelled "design simulation, no data".
6. Contents of seq 1-12 only; entry 4673 is counted, never opened.

**Changes:**

- **C1** Page 2 shows only verify OK/FAILED, entry count, anchor entry and match, and head hash (12 characters). No
  counts per status, because statuses of seq 3593-5033 could carry outcomes of the blind bank.
- **C2** No pip install or upgrade of any package until the RQ4 results are committed. Reason: a numpy, pandas or
  scikit-learn change alters `tripwire_ledger.tripwire_identity` (the regression check would turn pending
  mid-week) and `scientist.creation_fields`. Also recorded in PROGRESS.md Decisions.
- **C3** Read the import-time code of `canary.config`, `canary.ledger` and `canary.drift` before relying on them.
  If one loads `.env`, opens a file or opens a connection, do not import it. `ROOT` is computed in `app/loader.py`
  from `__file__`. A test checks that app code never imports `dotenv` and never opens `.env`.
- **C4** The spy tests import first, then patch, and assert on the fixture and repo roots. Site-packages are
  ignored.
- **C5** `app/guard.py` has a pure function on an options dict, and Home passes it the `st.get_option` values. The
  smoke test asserts that the title rendered and that no `st.error` appeared.
- **C6** Page 6 labels the LLM-vs-tripwire view as different batches and not a paired comparison, each with its
  own k of n.
- **C7** Page 7 labels where each `rq4/power.json` rate comes from, found from code and plan text. If any came from
  a batch that is not analysed: stop and report.
- **C8** The Rogan-Gladen widget computes only when Se + Sp > 1, clips to [0, 1], and is labelled "illustration,
  your inputs".
- **C9** This file.

## Amendment 1 (5 Dec 2026)

**Credit.** Proposed by Claude in chat after Balaji viewed the pages; accepted by Balaji on 5 Dec 2026. Earlier
sections are not rewritten; where this amendment differs, it replaces them.

1. **P1, sources display (replaces the caption rule of section 2, "Every number on screen carries a caption
   `source: <file> -> <key>`").** Under each number only the short file name; the full `<file> -> <key>` is the
   number's hover help; every page ends with a Sources table that lists each shown value's file and every key
   written out in full. The traceability tests are kept: H9 checks every shown number against its file and key, and
   on screen against the Sources table and the metric's help (adapted, not weakened).
2. **Takeaways built from file values.** Each page has one plain-words line under its title. Code builds it from
   file values: a claim ("every run", "all three", "passed") is written only when the values make it true,
   otherwise the plain counts; every number in it is a file key or a marked derived count listed in the Sources
   table. Wording given in a request is an example of intent: a claim no file value supports is not used.
3. **F1, page 6 takeaway.** "The locked test passed: every chain canary fired, and <bars.specificity.successes> of
   <bars.specificity.n> clean runs passed (the file counts a clean run that fired or could not be verified as not
   passed)." The bracket only when `headline.note` says how specificity is counted and the headline's specificity
   counts equal `bars.specificity`. No "false alarm" count, and no timeout on screen (no allowlisted file states it).
4. **F2, page 5 takeaway.** "<cells.skeptic_d.models[0]> can do the task: all three locked tests passed." The model
   is named from the file instead of "A much larger model".
5. **F3, page 3 figures.** The two stored RQ1 figures at the full content width, one under the other (no new
   numbers). This is the one exception to the fixed chart width of Part 3a.
