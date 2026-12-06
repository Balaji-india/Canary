# Canary demo frontend (read-only, offline)

A local Streamlit app for the one-to-one judging. It shows only finished, already-analysed work, writes nothing, and
calls no model. Design and decisions: `docs/plans/demo_frontend.md` (with amendment 1).

## Pages

1. **Home**: the idea and the honest loop, in words.
2. **Lab notebook**: ledger entries 1-12 as a timeline, and a live, read-only "Verify chain now" button.
3. **RQ1**: Skeptic A and Skeptic B on the same batch, with the stored RQ1 figures.
4. **Bugs and controls**: the bug catalog and the decoy size-feature proof.
5. **Ceiling**: ceiling arm L, its locked tests T1-T3, and the exploratory breakdown.
6. **Tripwires**: the locked tripwire test, and the LLM beside it (different batches).
7. **Trust and drift**: the RQ4 design-input counts per class, the decisive share, the drift checks with a synthetic
   demo, and a Rogan-Gladen illustration.
8. **What comes next**: the RQ4 hidden-truth week in plain words.

## Start and stop

Start it in PowerShell, from the repo folder:

```powershell
.venv\Scripts\python.exe -B -m streamlit run app\Home.py
```

Then open **http://127.0.0.1:8501** (not `localhost`, not the network URL).

To stop it, press `Ctrl+C` in that window and close the browser tab. Then check that nothing is still listening:

```powershell
Get-NetTCPConnection -LocalPort 8501 -State Listen -ErrorAction SilentlyContinue
```

No output means it is stopped.

`.streamlit/config.toml` sets the safety options: no usage statistics, `127.0.0.1` only, headless, no email prompt,
no file watcher. Every page checks those options again (`app/guard.py`). If one is overridden, for example by an
environment variable or a command-line flag, the page refuses to render and says which option is wrong. So start
the app only with the command above.

## The allowlist rule

- Every page reads through `app/loader.py` only. The loader reads an **allowlist of exact files** (`ALLOWLIST`),
  never a folder and never a path from a page. It drops per-run lists (`HIDDEN_KEYS`) before any page sees a file.
- The ledger (`data/canary.db`) is opened only read-only (a `mode=ro` URI). Pages show the contents of entries
  1-12 only. The verify reads every entry to hash it, but shows only OK/FAILED, the entry count, the anchor entry and
  match, and the head hash (12 characters).
- Never shown and never read: anything of `rq4-bank-1` or `rq4-b09`, `data/sealed.db`, `data/sealed_plans/`,
  `data/runs/`.
- Adding a file to the allowlist is a design change. Write the reason in `docs/plans/demo_frontend.md` first.
- Every number on screen comes from a file key: the short file name sits under the number, the full key is in its
  hover help, and the Sources table at the bottom of the page lists it. Labels say what a number is: "exploratory",
  "different batches", "rate used as a design input", "synthetic demo, not data", "design simulation, no data",
  "illustration, your inputs".

## Offline check (Wi-Fi off)

1. Turn Wi-Fi off and unplug any network cable.
2. Start the app with the command above and open http://127.0.0.1:8501.
3. Open the browser's developer tools (F12), go to the Network tab and tick "Preserve log".
4. Visit all 8 pages and press "Verify chain now" on page 2. Every page must render, with no error box.
5. In the Network tab, every request must go to `127.0.0.1:8501`. There must be no failed request to any other host.
   When a page is opened by its own address, Streamlit first asks for `<page>/_stcore/health` and
   `<page>/_stcore/host-config` and gets a 404 from 127.0.0.1. That was seen in testing on 6 Dec and is harmless:
   the page still renders.
6. Stop the app and run the `Get-NetTCPConnection` check above.

## Safe live demo commands (a second PowerShell window, repo folder)

These commands write nothing:

```powershell
.venv\Scripts\python.exe -B -m canary.drift --demo
.venv\Scripts\python.exe -B -m canary.ledger check
.venv\Scripts\python.exe -B -m eval.ceiling_lock --check
.venv\Scripts\python.exe -B -m eval.tripwires_test --check
```

- `canary.drift --demo` fires R1, R2 and R3 once each on synthetic records. No ledger, no model, no sealed table.
- `canary.ledger check` checks the hash chain and the anchor.
- `eval.ceiling_lock --check` and `eval.tripwires_test --check` are the two lock checks. The ceiling check loads the
  sealed rows into memory and prints counts only.
- `eval.tripwires_test --git-check` (line endings of the frozen files) is safe too.

## Never run these live

- `canary.cli ledger verify`: it opens the database read-write and also hashes every run's `results.json`, the
  blind bank's included. Page 2's button uses a separate read-only check.
- `canary.cli ledger show`: it lists the bank's rows.
- `canary.cli trust --demo` (and `baseline_guard`): both write temporary files.
- Anything that calls Ollama or a cloud model, or that writes: `calibrate`, `science`, `audit`, `reaudit`, `rescore`,
  `tripwires record`, and any anchor.

## Tests

```powershell
.venv\Scripts\python.exe -B -m pytest -q tests/test_app_loader.py tests/test_app_views.py tests/test_app_pages.py tests/test_app_notebook.py tests/test_app_trust_next.py
.venv\Scripts\python.exe -B -m pytest -q -m slow tests/test_app_pages.py tests/test_app_notebook.py tests/test_app_trust_next.py tests/test_app_loader.py
```

The tests build a made-up repository in a temporary folder, so they never read the real `data/` folder. The slow
tests run each page in Streamlit's `AppTest`.
