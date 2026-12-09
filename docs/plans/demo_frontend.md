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

## Amendment 2 (9 Dec 2026)

Visual redesign 'Canary in the coal mine' for the 15 Dec review. Direction asked for by Balaji on 9 Dec 2026 (colours
matching Canary, animations on every page entrance and click, 3D); palette, motion and layout proposed by Claude
(chat) on 9 Dec 2026; accepted by Balaji on 9 Dec 2026.

**Scope.** Presentation only. Earlier sections are not rewritten; where this amendment differs on presentation, it
replaces them. It changes no data, safety or honesty rule: the allowlist, `HIDDEN_KEYS`, read-only, no writes, no
model call, offline, sources with every number, the labels and "pooled beside the worst class" stay as they are.
Part 0 (read-only checks and this text) was done on 9 Dec 2026; the build (Parts 1-5) starts only after Balaji's go.
The points still open at the go are in item 12.

### 1. Design tokens

- **Colours.** Anthracite `#1A1D24` (page background), Seam `#262A33` (cards, boxes), Canary `#F7D23E` (brand,
  primary buttons, links, main chart series), Ochre `#C99A1E` (borders, shadow side of the bird), Lamp glow `#FFE9A8`
  (glows only), Chalk `#F4EFE1` (body text), Slate `#9AA0AC` (captions, muted), Safe air `#6FCF97` (passed,
  verified), Firedamp `#F2685B` (limits, cautions), Bluebell `#8FB8F0` (synthetic, illustration, not data). Text on
  Canary buttons is Anthracite.
- **Fixed colour meaning everywhere:** green = passed or verified, coral = limit or caution, blue = synthetic or
  illustration, yellow = brand or action. Colour never carries meaning alone: every coloured box or pill also has its
  word.
- **Background:** Anthracite with very low-contrast diagonal rock-strata bands (CSS gradients). Text contrast stays at
  least 4.5:1.
- **Type** (local Windows fonts only, no downloads): headings "Bahnschrift", "Segoe UI", sans-serif (semibold); body
  "Segoe UI", sans-serif; hashes and code only "Cascadia Mono", Consolas, monospace. Sentence case everywhere; no
  all-caps or tracked-out labels; no arrows appended to link text; prose lines about 75 characters at most. Tables
  stay at body size (Part 3a, P8).
- **Shape:** radius 14px for cards, 999px for buttons and pills, 10px for boxes. Shadows dark and soft
  (rgba(0,0,0,.45)), with a faint Lamp glow on hover only.

### 2. The one bold element: the Home hero (CSS 3D and inline SVG only)

A mine-shaft scene in perspective: 3-4 rock-strata layers at different `translateZ` depths, a miner's lamp with a
slow breathing Lamp-glow radial gradient, and an original geometric canary perched on the lamp bracket (a plump body
in profile from circles and ellipses in Canary and Ochre, a short cone beak, a small dark eye, a tail wedge). It is
Claude's own design and must not resemble any brand logo, in particular no flying-bird silhouette. The scene turns a
few degrees on the Y axis and back (about a 12 s loop) and floats gently. The title and a one-line story sit beside
the scene, left aligned, as native Streamlit text (never inside the SVG). The story wording is chosen at the go
(item 12, G4). No WebGL, no three.js, no model files, no new library. Every other element stays quieter.

### 3. Motion (CSS only; `transform` and `opacity` only; no JavaScript)

1. Page entrance, every page: a soft Lamp-glow sweep across the page header (about 500 ms), then the main content
   rises in one short staggered cascade (about 40 ms apart, about 600 ms in total at most).
2. Buttons press in (scale .97, translateY 1px) with a Canary glow ring on `:active`, and a visible `:focus-visible`
   ring.
3. Cards lift and tilt in 3D on hover (perspective, rotateX about 3 degrees, translateY -3px).
4. Sidebar page links: a Canary marker slides in on hover and stays on the current page (`aria-current="page"`).
5. Expanders open with a smooth reveal (none is on a page today; the rule is for any later one).
6. Sliders: a Canary thumb with a glow while dragged (`[data-dragging]` on the thumb in 1.66.1).
7. Home: the seven steps of the loop as cards on a mine-cart track in perspective (a `rotateX` plane), with a small
   lamp light travelling from step 1 to step 7 (about an 8 s loop). On narrow widths the track becomes two rows (4 + 3).
8. Page 2: when "Verify chain now" shows OK, a short row of chain links lights up in Safe air one after another, once.
9. Home "What works" cards flip in slightly (rotateX from -12 degrees) during the entrance cascade.
10. `@media (prefers-reduced-motion: reduce)`: every animation and transition off; everything shown static.
11. If the entrance replays on a widget interaction (slider move, button click), it is limited to the page header, so
    interacting never makes the page jump.

### 4. Rules for the frontend during this redesign (from the 9 Dec brief)

1. No new data or data file; no change to `app/loader.py` `ALLOWLIST` or `HIDDEN_KEYS`; no file read in `app/` except
   through the loader. Anything that would need a new file or key stops the work for a question.
2. No hand-typed result numbers: every number on screen comes from the loader as today. Home shows no result number.
3. Nothing writes: no ledger write, no anchor, nothing changed under `data/`, no model, cloud or Ollama call. Both DB
   mtimes are checked at the start and end of every part and must match to the second.
4. No pip install or upgrade, no npm, no new package, no downloaded file. Nothing external: no http or https URL
   except 127.0.0.1, no web font, no `@import`, no CDN, no remote image, no `<script>`, no `javascript:`, no `on*=`
   event attribute, no `components.html`. Loader data and page text never go into raw HTML: numbers, takeaways and
   labels are native elements, styled through CSS on their containers.
5. `.streamlit/config.toml`: every existing key and value is kept; only `[theme]` keys the installed Streamlit
   supports may be added (the existing `base` value: item 12, G1). `app/guard.py` is not changed; it checks only
   `browser.gatherUsageStats`, `server.address`, `server.headless` and `server.showEmailPrompt`, so it accepts
   `[theme]` keys.
6. Page files, page names and page order stay as they are; no `st.navigation` restructure.
7. Every honesty label stays word for word where it appears today (item 8).
8. Browser checks only on 127.0.0.1:8501 with the Playwright browser if it is already available; afterwards the server
   is stopped, the browser closed, any `.playwright-mcp/` folder deleted and port 8501 confirmed free.

### 5. The one-file rule for CSS and SVG (`app/ui.py`)

Custom CSS and static inline SVG live in one file only, `app/ui.py`, as module-level string constants. Found in
Part 0 by reading the installed Streamlit 1.66.1 (package code and frontend bundle):

- `st.html` exists. A body that holds only `<style>` tags (and comments) goes to the event container and takes no
  space (`elements/html.py`, `_html_only_style_tags`). A string with `<` is never treated as a file path. Its
  DOMPurify setting is `USE_PROFILES: {html: true}, FORCE_BODY: true`: `<style>` is kept, SVG is removed. So the CSS
  goes in with `st.html`.
- `st.markdown(..., unsafe_allow_html=True)` adds `rehype-raw` and no sanitizer, so inline SVG (with CSS animation
  from the injected stylesheet) renders. The SVG constants have no blank line and no indented line, so Markdown never
  cuts them into paragraphs or code blocks. Static, no-SVG pieces (the chain links of page 2) use `st.html`.
- `st.container(key=...)` adds the CSS class `st-key-<key>` (characters other than letters, digits, `_` and `-`
  become `-`). `st.container(border=...)`, `st.metric(border=...)`, `st.page_link` and `st.expander` exist.
- Selectors used: `stApp`, `stHeader`, `stMain`, `stMainBlockContainer`, `stVerticalBlock`, `stHorizontalBlock`,
  `stColumn`, `stElementContainer`, `stHeading`, `stMarkdownContainer`, `stCaptionContainer`, `stMetric`,
  `stMetricLabel`, `stMetricValue`, `stSidebar`, `stSidebarNav`, `stSidebarNavLink` (with `aria-current="page"` on
  the current page), `stButton` and `stBaseButton-secondary` / `stBaseButton-primary`, `stExpander`,
  `stExpanderDetails`, `stSlider` (thumb `[data-dragging]`), `stAlert`, `stAlertContainer`, `stAlertContentInfo`,
  `stAlertContentWarning`, `stAlertContentSuccess`, `stAlertContentError`, `stImage`, `stPageLink`, `stHtml`, and the
  `.st-key-<key>` classes.
- `app/ui.py` reads no file and imports nothing: Streamlit is passed in as `st`, as in `app/charts.py`, so importing
  the views still imports no Streamlit. Pages reach it as `charts.ui` (charts imports it), so the tested import set of
  every page stays `streamlit`, `app.charts`, `app.guard` and its views module.
- Honesty boxes keep their Streamlit element type (`st.info` stays `st.info`, `st.warning` stays `st.warning`), so the
  label tests still find them; the colour comes from a keyed wrapper: `limit` (Firedamp), `synthetic` (Bluebell),
  `passed` (Safe air).

### 6. Status words (Home "What works")

"Shown live" (Canary pill), "Ran for real" (Chalk outline), "Locked test passed" (Safe air), "Measured" (Chalk
outline), "Synthetic demo only" (Bluebell), "Designed, not run yet" (Slate). The pill always shows its word; a short
legend explains the words.

### 7. What-works rows (Home; words only, no numbers; each with a page link to its evidence)

| # | Component | Status | Page | One line | Supported by (page text) |
|---|---|---|---|---|---|
| 1 | Scientist loop: propose, lock, run, record | Ran for real | 2 | Proposed, locked, ran and recorded its first experiments. | p2 takeaway: "The loop really ran: three hypotheses were proposed, locked by SHA-256 and run; ..." |
| 2 | Pre-registration locked by SHA-256 before running | Ran for real | 2 | Each plan is hashed before anything runs. | p2: "its pre-registration (locked by its SHA-256 before anything runs)" |
| 3 | Hash-chained ledger and anchor | Shown live | 2 | Press "Verify chain now": every hash is recomputed, read-only. | p2: "The check recomputes every hash from the database, read-only, each time you press the button." |
| 4 | Blinded reviewer measured on canaries, controls and shams (RQ1) | Measured | 3 | Shows whether the reviewer can tell buggy runs from clean ones. | p3 takeaway: "Skeptic A flagged every run: ... so it cannot tell buggy from clean ..." |
| 5 | Saboteur: bug classes, decoys, equal-length padding | Measured | 4 | Bugs in an obvious and a subtle tier; decoys and one script length remove the size cue. | p4 takeaway: "Ten bug classes, each with an obvious and a subtle version; decoys remove the size cue that the old design left."; p4: "every script is padded to one length" |
| 6 | Ceiling check: a much larger reviewer against locked tests | Locked test passed | 5 | A much larger model passed every locked test: the task can be done. | p5 takeaway: "openai/gpt-oss-120b can do the task: all three locked tests passed." |
| 7 | Tripwires: plain code checks | Locked test passed | 6 | Passed their locked test; B09 is not covered. | p6 takeaway: "The locked test passed: ..."; p6: "B09: not covered: no tripwire (plan section 5)" |
| 8 | Trust numbers: pooled beside the worst class, decisive share D | Measured | 7 | Catch counts per class, the pooled count always beside the worst class, and the decisive share D. | p7 takeaway: "These are measured counts, used as RQ4 design inputs."; p7: "A pooled count is never shown without the reviewer's worst class beside it." |
| 9 | Drift rules R1-R3 | Synthetic demo only | 7 | Shown on made-up records; not yet run on real reviews. | p7: "a synthetic demo, not data: made-up records in code"; p7 status: "design only (...)"; p8 step "Sentinel drift checks" (the review week) |
| 10 | RQ4 hidden-truth test (bank sealed) | Designed, not run yet | 8 | The bank is built and sealed; nothing of it has been reviewed or shown. | p8: "The bank of runs is built and sealed; nothing of it has been reviewed or shown." |

Row 5's "Measured" is the decoy size-feature proof; the catalog itself is a list. Row 8 shows counts, not Beta
posteriors.

### 8. Must-keep labels (page, exact text as rendered on 9 Dec 2026; file values in angle brackets)

- Home, "What this demo shows": "**Shown:** finished, already-analysed work only. Every number carries its source file
  and key." / "**Not shown:** the sealed hidden-truth bank for RQ4 and anything still blind. It stays sealed until its
  review." / "**Read-only:** this app reads an allowlist of files and verifies the ledger read-only. It writes nothing
  and calls no model."
- Page 5: subheader "Breakdown (exploratory)"; box "<status>. Not part of the locked test." (today: "exploratory: not
  pre-registered, small groups, decides nothing. Not part of the locked test."); table title "Canaries flagged per
  class (exploratory)".
- Page 6 takeaway: "The locked test passed: every chain canary fired, and <k> of <n> clean runs passed (the file counts
  a clean run that fired or could not be verified as not passed)."
- Page 6 limits: "**B09:** not covered: no tripwire (plan section 5); B09 canaries count as misses in the headline";
  "**Held-out shapes:** not measured (Mission 6.2)"; "**Rule L1:** L1 plants and detects the same thing: true by
  definition, not evidence"; "**Tripwire headline:** fired only; B06 obvious (the L1 rule) left out; specificity
  counts fired and unverifiable"; "**Chain classes:** every canary except B09 (both tiers) and B06 obvious".
- Page 6 box: "Read with care: **different batches (ceiling arm L and tripwire-test-1), not a paired comparison**.
  Each side has its own runs, its own k of n and its own interval."
- Page 7: "(a **rate used as a design input**)"; "A pooled count is never shown without the reviewer's worst class
  beside it."; in each reviewer's column the metric "<reviewer>: pooled over the classes" with "<reviewer>: worst
  class <class>" right under it; the rule L1 line "**tripwire_v1, class B06: rule L1's canaries are inside this
  count**"; the drift status "**Status:** design only (...); ... the measured part is PROVISIONAL, dev rates ...".
- Page 7 drift box: "The three charts below are a **synthetic demo, not data**: made-up records in code
  (canary.drift.demo_scenarios), each built so that exactly one rule fires once."; each chart caption starts
  "Synthetic demo, not data: ".
- Page 7 widget: box "**Illustration, your inputs.** <formula>. The sliders start at made-up illustration values, not
  results."; answer line "**Illustration, your inputs:** estimated share of buggy runs = <value>".
- Page 8: box "**Design simulation, no data.** These numbers set up the RQ4 analysis before any review; none comes from
  the sealed bank."; intro "The bank of runs is built and sealed; nothing of it has been reviewed or shown."

### 9. Presentation rules this amendment changes

1. Section 6, "Style: light theme, large type, every rate as "k of n" plus an interval, source captions, no
   animation": now the dark Canary theme of item 1 with the CSS-only motion of item 3. Large type, "k of n" with an
   interval and the sources of Amendment 1 are kept.
2. `app/charts.py` chart style (light background, one muted colour plus a blue accent, orange second series): now
   Anthracite or Seam background, the main series Canary, the others Slate or Bluebell, axes and gridlines readable on
   Anthracite. No data change.
3. The tests' "no raw HTML" rule (`unsafe_allow_html` and `st.html` banned on pages): pages keep the ban; raw HTML is
   allowed only in `app/ui.py`, from module-level constants only.
4. `.streamlit/config.toml` `[theme]`: from `base = "light"` to the dark Canary theme (only if G1 is answered yes).
5. Amendment 1 item 2 ("one plain-words line under its title"): the takeaway stays the first Markdown line of the
   page, now in a lit, Canary-edged box; a one-line question may sit between the title and the takeaway as a caption.
6. Home: the line "1 Propose → 2 Lock → ..." and the numbered list become seven step cards on the track, with the same
   names and texts.
7. Sources table (Amendment 1 item 1): it **stays visible** at the end of every page, not in a collapsed expander,
   restyled as a quiet card at body size. Reason: under each number only the short file name is shown, so this table
   is the only place where every key is written out in full on screen; collapsed, the full key would be reachable
   only by hovering.
8. Alert colours by meaning (item 5): page 5's exploratory box becomes a limit (Firedamp) while staying `st.info`;
   pages 7 and 8 synthetic and illustration boxes are Bluebell; page 6's box stays a caution (Firedamp).

### 10. Tests

New tests, slow marker only, in `tests/test_frontend_polish.py`: (a) every `st.page_link` target on Home exists;
(b) `unsafe_allow_html` and `st.html` appear only in `app/ui.py`; its HTML and CSS constants hold no http or https URL
(except 127.0.0.1 or localhost), no `@import`, no `url(` except `data:`, no `<script`, no `javascript:`, no `on...=`
attribute, and no f-string or `.format` with loader data; no `.py` file in `app/` uses `components.html`; (c) every
must-keep label of item 8 is still in its page's rendered text (AppTest); (d) the CSS has a
`prefers-reduced-motion` block. The fast suite stays exactly 1607 passed and 1 skipped.

Existing tests expected to change, only for wording or layout changed on purpose:
- fast `tests/test_app_trust_next.py::test_page_eight_steps_rest_on_quoted_headings`: expects "B3, in your window",
  which the page 8 wording change replaces.
- slow `tests/test_app_pages.py::test_home_numbers_the_seven_steps_with_arrows_and_writes_them_at_body_size`: the
  arrow line becomes step cards; the check that keeps the steps numbered 1-7, in order, with the same names and with
  body-size text (not captions) is kept.
- fast `tests/test_app_loader.py::test_home_renders_its_title_and_no_error`: only its expected title string, and
  only if G3 is answered "Canary"; its no-error and opened-files checks are unchanged.

No test about the allowlist, hidden keys, no writes, sources, offline, pooled-with-worst or labels is changed.

### 11. Known limits

- The stored RQ1 figures (`eval/figures/rq1_*.png`) are light images; they are not re-drawn (no new files) and are
  shown inside a Seam card.
- Page 8's reader-addressed wording ("in your window", "after your go") becomes student-neutral; the label
  "illustration, your inputs" is a must-keep label and stays.

### 12. Open at the go (Balaji)

- **G1** `.streamlit/config.toml` already has `[theme]` with `base = "light"`. The dark theme changes that existing
  value: yes or no.
- **G2** The 1.66.1 docs give the font value as "sans-serif" (not "sans serif"); `headingFont` and `codeFont` take
  "sans-serif", "serif", "monospace", a `[[theme.fontFaces]]` family or a URL. Plan: `font = "sans-serif"`; set
  `headingFont` and `codeFont` to the local font lists only if the browser shows they work; the CSS in `app/ui.py`
  sets the type tokens either way.
- **G3** Home title: "Canary" (the H12 test's expected string changes) or keep "Canary: a lab that measures its own
  reviewer" (no test change).
- **G4** Hero story wording (rule 11 check): see the Part 0 printout; the example sentences claim more than what has
  run, so narrowed wording is proposed.
- **G5** Page 8 has a third reader-addressed phrase, "in short sessions in your own window": change it to "in the
  student's own window" too, or leave it.

**Answers** (each answered by Balaji, 9 Dec 2026, with the go):
- **G1** answered by Balaji, 9 Dec 2026: yes, `[theme] base` changes from "light" to "dark" (presentation only); every
  other existing key and value is kept.
- **G2** answered by Balaji, 9 Dec 2026: as planned, `font = "sans-serif"`; `headingFont` and `codeFont` only if the
  browser shows they work; the CSS in `app/ui.py` sets the type tokens either way. Browser check (Part 1, 9 Dec): the
  `headingFont` list is honoured (the computed h1 family starts "Bahnschrift, "Segoe UI", sans-serif"), so it is set;
  `codeFont` was not shown to work (no code element on the pages; an inserted one computed "monospace"), so it is
  left out.
- **G3** answered by Balaji, 9 Dec 2026: Home title "Canary"; only the expected title string of
  `tests/test_app_loader.py::test_home_renders_its_title_and_no_error` changes (its no-error and opened-files checks
  stay). Directly under the title, the first line of the story: "A lab that measures its own reviewer."
- **G4** answered by Balaji, 9 Dec 2026: the narrowed wording, exactly: "Canary is a small AI scientist that measures
  its own reviewer: it gives the reviewer known-buggy and known-clean runs, blinded, so it knows how well the reviewer
  catches bugs, and only code decides verdicts and numbers." and "The idea: like a canary in a coal mine, it should
  warn early when the checking goes wrong." Also in Home's existing intro only the words "always knows" become
  "measures" ("so it measures its reviewer's real catch rate and false-alarm rate").
- **G5** answered by Balaji, 9 Dec 2026: yes, "in short sessions in your own window" becomes "in short sessions in the
  student's own window".
