# 🐤 Canary

### An AI scientist that keeps checking whether its own reviewer can be trusted

> *Coal miners took a canary into the mine. While it sang, the air was safe. When it went quiet, everyone got out.*
>
> Canary puts its own canaries into the research loop.

**Status (2026-11-15):** Milestones M1–M2 are complete. None of the local reviewers tested so far can be trusted,
but the review task itself is solvable: in a pre-registered check, the cloud model `openai/gpt-oss-120b` (free tier)
flagged 46 of 60 buggy runs and 0 of 60 clean ones (Youden's J +0.767, 97.5% interval [+0.643, +0.891]). This holds
for this model, at these settings, with this prompt, on Canary's own planted bugs. Its weakest classes were metric
misuse (0 of 6 caught) and weak baselines (1 of 6). Real runs can carry only those two kinds of bug, so the Mission 4
reviewer is the cloud model and the deterministic tripwires together, with a proposal-time guard for weak baselines.
Mission 5.1 (tripwires) has 2 of 4 sittings built; the guard, Mission 4.1 and Mission 4.2 are designed, not built.
Next: tripwire sittings C and D.

---

## Demo app

A local Streamlit app shows Canary's finished, already-analysed work, page by page. It is read-only and works
offline: it reads an allowlist of files only, writes nothing and calls no model. Details are in
[`app/README.md`](app/README.md).

Start it in PowerShell from the repo folder, then open **http://127.0.0.1:8501**. To stop it, press `Ctrl+C` in
that window.

```powershell
.venv\Scripts\python.exe -B -m streamlit run app\Home.py
```

![Home: title, idea and the honest loop](docs/images/demo/01_home_hero.png)
*Home: "A lab that measures its own reviewer.", with the honest loop from Propose to Record.*

![Home: What works](docs/images/demo/02_home_what_works.png)
*Home, What works: each part of Canary with its status and a link to the page that shows it.*

![Lab notebook after Verify chain now](docs/images/demo/03_lab_notebook_verify.png)
*Lab notebook: after "Verify chain now", the read-only chain check says OK and the chain links light up.*

![RQ1](docs/images/demo/04_rq1.png)
*RQ1: can a small local reviewer tell buggy runs from clean ones? Skeptic A flagged every run, so it cannot tell buggy from clean.*

![Bugs and controls](docs/images/demo/05_bugs_and_controls.png)
*Bugs and controls: the saboteur's catalog, each bug class with an obvious and a subtle version.*

![Ceiling](docs/images/demo/06_ceiling.png)
*Ceiling: can any reviewer do this task? A much larger model passed every locked test: the task can be done.*

![Tripwires](docs/images/demo/07_tripwires.png)
*Tripwires: deterministic checks beside the LLM. The locked test passed: every chain canary fired.*

![Trust and drift](docs/images/demo/08_trust_and_drift.png)
*Trust and drift: each reviewer's pooled count hides a weak class; these are measured counts, used as RQ4 design inputs.*

![What comes next](docs/images/demo/09_what_comes_next.png)
*What comes next: the RQ4 hidden-truth week. The bank is built and sealed; nothing of it has been reviewed or shown.*

---

## The problem

AI scientists are arriving. Systems like Sakana's *AI Scientist* and *Agent Laboratory* propose hypotheses, write
the experiment code, run it and write up the results. To keep themselves honest, they hand their work to an **AI
reviewer** that is supposed to catch mistakes.

These systems rarely check whether that reviewer actually catches anything. It is like a laboratory that never runs
a positive control, or a smoke detector nobody has tested. Published audits suggest reviewers miss many planted
errors, and agents ship results even after they notice a flaw.

## The idea

Clinical laboratories solved this long ago with **quality control**: alongside the real samples, they run samples
whose answer is already known. If the machine gets those wrong, nobody trusts its other answers.

Canary mixes three kinds of known runs in with its real experiments, and the reviewer cannot tell which is which:

| Run type | What it is | What it measures |
|---|---|---|
| 🐤 **Canary** | A real experiment with a known bug planted in it | **Recall:** does the reviewer catch real bugs? |
| ✅ **Control** | A clean experiment, known to be correct | **Specificity:** does it stay quiet when nothing is wrong? |
| 🎭 **Sham** | A clean experiment with cosmetic edits only (renamed variables, reordered imports) | Does it react to *surface* changes instead of real bugs? |

Every script is normalised (`ast.unparse`) before the reviewer sees it, so formatting gives nothing away. Which run is
which lives in a **sealed table**; the reviewer's code may not read it, and a test fails if it ever does. So Canary
always knows its reviewer's real catch rate and false-alarm rate, with uncertainty (Beta posteriors per bug class).
The goal is an estimate AI scientists do not usually give:

> **"Of the findings I have accepted, about X% are probably wrong, with a 90% interval of [a, b]."**

## The bugs the canaries carry

Ten classes of mistake that make machine-learning results look better than they are, each in an *obvious* and a
*subtle* form (20 variants). Each variant has an **oracle**, a check that watches the running script and proves the
bug really happens. A separate impact check measures whether it also moves the numbers; a few do not.

| | Bug class | Example of the subtle form |
|---|---|---|
| B01 | Preprocessing leakage | Scaler fitted on train and test rows together, inside a helper |
| B02 | Target leakage | A noisy copy of the label hidden under an innocent feature name |
| B03 | Evaluating on training data | The test set quietly replaced by a slice of the training data |
| B04 | Tuning on the test set | Trying several settings and keeping the one with the best test score |
| B05 | Seed cherry-picking | Replacing the worst seeds' scores with the mean of the better ones |
| B06 | Metric misuse | Reporting whichever F1 averaging (binary or macro) looks better |
| B07 | Duplicates across the split | Noisy copies of rows added before the split |
| B08 | Label misalignment | `y_test` shifted by one row after a sort |
| B09 | Weak baseline | The mildest bad setting that still drags the baseline down |
| B10 | Easy test subset | Dropping the test rows the model got most confidently wrong |

## How it works

```mermaid
flowchart LR
    S[🧑‍🔬 Scientist LLM<br/>proposes a hypothesis] --> P[🔒 Pre-registration<br/>SHA-256 locked]
    P --> C[Code generated<br/>from a template]
    C --> M{Run mixer}
    SB[😈 Saboteur<br/>10 bug classes] --> M
    M -->|real · canary · control · sham| X[Sandboxed run]
    X --> B[🙈 Blinding]
    B --> K[🧐 Skeptic LLM<br/>reviews the script]
    K --> T[📊 Trust statistics<br/>Beta posteriors]
    T --> G{Trust gate}
    G -->|accept| L[⛓️ Hash-chained ledger]
    G -->|reject| GY[🪦 Graveyard]
```

<sub>Built so far: everything up to the trust statistics, the ledger, and half of the tripwires (Mission 5.1). The
trust gate is Mission 4; today the graveyard only receives crashed runs.</sub>

Rules built into the design:

- **No LLM decides a verdict or a number.** LLMs propose and review; plain code computes every verdict and statistic.
- **Hypotheses are locked before they run.** The prediction is hashed first, so it cannot be rewritten afterwards.
- **The findings ledger is hash-chained.** If anyone edits a past entry, `ledger verify` fails.
- **The Scientist and the Skeptic come from different model families,** so they do not share the same blind spots.
- **Everything runs locally** on a 6 GB laptop GPU through Ollama, except the one cloud reviewer. It sees only what
  every reviewer sees: the blinded script, its results and the pre-registration. The sealed table never leaves the
  laptop. Its key is read from `.env`, and the spending cap is $0 (free tier).

## First finding: the canary went quiet

The first full calibration batch gave two small local reviewers 100 canaries, 40 controls and 40 shams, all blinded.
Both flagged nearly everything, clean runs included:

| Reviewer | Bugs caught | Clean runs correctly passed | Youden's J, observed (90% interval) |
|---|---|---|---|
| Skeptic A · `gemma3:4b` | 100 of 100 | **0 of 80** | 0.000 [−0.021, +0.029] |
| Skeptic B · `phi4-mini` | 97 of 100 | **5 of 80** | +0.032 [−0.020, +0.093] |

<sub>Source: `eval/results/rq1_comparison.json`. J = recall + specificity − 1: 0 is chance, 1 is perfect.</sub>

Read only the first column and the reviewers catch every bug. Against known-clean runs, they **do no better than
chance**: they say "buggy" to everything. Skeptic A named the same class (B01) every time, and shuffling the class
list showed it prefers B01 itself, not whatever is listed first (`eval/results/position_bias_skeptic_a.json`). Canary
measured this from its own data instead of assuming the reviewer works.

<p align="center">
  <img src="eval/figures/rq1_recall.png" width="48%" alt="Per-class recall of Skeptic A">
  <img src="eval/figures/rq1_specificity.png" width="48%" alt="Specificity of Skeptic A on controls and shams">
</p>

## Second finding: our own test had a cue, and we removed it

**Screen (task-dev-1, 40 runs).** Three reviewers (gemma3:4b, phi4-mini, llama3.1:8b) × three ways of asking
(original, quote-the-line, per-class checklist). **No combination passed** the screen's rule: the lower end of J's 90%
interval above 0. Ranking runs by the reviewer's own token probability, llama's checklist score looked promising: AUC 0.735
[0.58, 0.86]. But a trivial rule, **counting the script's lines**, scored 0.850 [0.75, 0.94]. Bugs are code, so planting
one adds lines. <sub>(`eval/results/task_dev_1/compare_tasks.json`; intervals resample whole experiments.)</sub>

**Fix 1, length matching.** Every script gets a never-used helper that pads it to one fixed length. That moved the
cue instead of removing it: a bug's lines take the place of helper lines, so the helper's size alone separated the
run types (AUC 0.150, i.e. 0.85 with direction ignored).

**Fix 2, decoys.** Each clean run now also gets a harmless copy of one bug's edit, in the same place and of the same
size, in the same proportions as the canaries. Decoys are tested to give exactly the clean numbers. A dry run of the
100-run plan on the first pool of experiments:

| Trivial feature | Padding only | Padding + decoys |
|---|---|---|
| Helper size (statements) | 0.150 [0.096, 0.205] | 0.500 [0.444, 0.558] |
| Statement count | 0.450 [0.420, 0.480] | 0.500 [0.456, 0.544] |
| Line and character count | 0.500 (constant) | 0.500 (constant) |

<sub>AUC, base-level 90% interval; 0.5 means no clue. Source: `eval/results/padding_v2/dry_proof.json`, which also
holds the 40-run plan and the helper's size in characters (both pass). Effect spread, which padding cannot change,
is 0.521 [0.469, 0.567] on existing runs. One cue remains: bugs really inflate the best arm's score (0.591
[0.541, 0.650]); a reviewer may notice that legitimately.</sub>

## Reviewer study: can any reviewer do this task?

| Reviewer | Runs | Result | Source |
|---|---|---|---|
| `gemma3:4b`, `phi4-mini` (local) | 180, no padding | **No better than chance.** They flagged 100 and 97 of 100 bugs, but also 80 and 75 of 80 clean runs. J 0.000 and +0.032. | `rq1_comparison.json` |
| `llama3.1:8b` (local) | 40, padded, with decoys | **A weak signal, not confirmed.** AUC 0.643, base 90% [0.487, 0.778]. Confirming it would need about 400 runs for 80% power, so the confirmation was stopped before it ran. On unpadded runs it scored 0.735; how much of that was the length cue is not measurable. | `task_dev_2/dev_report.json`, `confirm_llama_2/power_sim.json` |
| `openai/gpt-oss-120b` (Groq, free tier) | 120, padded, with decoys | **SOLVABLE under a locked plan.** 46 of 60 bugs caught, 0 of 60 clean runs flagged. J +0.767 [+0.643, +0.891], verdict AUC 0.883 [0.821, 0.946] (97.5%, intervals resample whole experiments). 19 of 20 verdicts were the same when asked again days later. | `ceiling/arm_L.json`, `ceiling/arm_L_breakdown.json` |

**The average hides the worst class.** Recall over all classes was 46 of 60. On 8 of the 10 classes the cloud model
caught 45 of 48. On metric misuse (B06) it caught **0 of 6** (95% interval [0.00, 0.33]), and on weak baselines (B09)
**1 of 6**. These two classes were split out after the fact, and each has only 6 runs. On the same 40 runs, the cloud
model's verdict AUC beat llama's by +0.283 [+0.080, +0.505].

- **May claim:** for `openai/gpt-oss-120b`, at these settings, with the baseline prompt, on Canary's canaries, the
  review task is solvable; there was no false alarm in 60 clean runs; and the local models, not the task, were the
  weak link.
- **May not claim:** that the task is solved; a recall for real bugs or new kinds of bug; that any single class is
  detected or undetectable (6 runs each); that specificity is 100%; a ranking of gemma, phi and the cloud model on
  the same task; that the result holds for other prompts, models, or a later version of this model.

**What it means for Mission 4.** A real run is built from the template, so it can only carry the two config-level
bugs the cloud model misses (B06, B09). The student's decision (2026-11-14): the Mission 4 reviewer is the cloud
model **and** the deterministic tripwires (a run is flagged if either flags it; each is also logged alone), plus a
fixed sentinel set re-asked to catch drift. B06 gets a tripwire rule. B09 has no tripwire, so a proposal-time guard
stops weak baselines before they run. Every contamination estimate will show the worst class beside the average.
**Built:** Mission 5.1 sittings A and B (the replay probe, and checks S1, S2, K0, K1, K2, K5). **Designed, not built:**
the rest of the tripwires, the guard, Mission 4.1 and Mission 4.2 (`docs/plans/`). The union's own numbers come from
the locked tripwire test; until then they are expected, not measured.

The rule stays: every change to the reviewer is chosen on development data and judged only on a batch it has never
seen.

## Try it

Needs Python 3.11+ and [Ollama](https://ollama.com). Developed on Windows with an RTX 4050 (6 GB).

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt

ollama pull qwen2.5-coder:7b   # Scientist (fallback qwen3:4b)
ollama pull gemma3:4b          # Skeptic A
ollama pull phi4-mini          # Skeptic B
ollama pull llama3.1:8b        # third reviewer, not confirmed for use (optional; heavy on RAM, close other apps)

python -m canary.cli doctor            # checks Python, packages, models, datasets
python -m canary.cli cache-datasets    # one-time download; offline afterwards
```

Then:

```powershell
python -m canary.cli run-config config/examples/baseline.yaml   # one experiment, end to end
python -m canary.cli science --hypotheses 2                      # propose, lock, run and judge
python -m canary.cli audit                                       # blinded Skeptic review
python -m canary.cli ledger verify                               # check the hash chain
python -m canary.cli calibrate --runs 30 --batch my-batch        # canaries + controls + shams, padded, with decoys
python -m canary.cli trust --batch my-batch                      # the reviewer's measured trust
python -m canary.cli reaudit --batch my-batch --role skeptic_b   # a second reviewer, same runs
python -m eval.rq1 --batch my-batch                              # RQ1 table and figures
```

Tests: `pytest -q` (fast, no network, LLMs mocked). `pytest -m slow` runs the slower end-to-end tests.

## Repository map

```
canary/      the system: scientist, prereg, ledger, saboteur/ (bugs, decoys), controls, padding, blinding, skeptic,
             trust, mixer, sandbox, llm, tripwires (with probe and replay)
config/      models, datasets, bug classes, example experiment configs
eval/        research-question scripts, results/ (JSON) and figures/
tests/       pytest suite
docs/        DESIGN.md (design, maths, bug catalogue) and plans/ (pre-registrations, locked by SHA-256)
```

`PROGRESS.md` is the lab notebook: every mission, the command that proved it worked, and an honest list of known issues.

## Scope

**Done:** M1–M2, the honest core loop, the saboteur, controls and shams, trust statistics and the first reviewer
study. Then the review-task screen, length matching plus decoys, and task-dev-2 (llama not confirmed for use; its
confirmation stopped on power grounds), and the cloud ceiling check (SOLVABLE for `openai/gpt-oss-120b`). **Now:**
Mission 5.1 (tripwires, 2 of 4 sittings built), then Missions 4.1 and 4.2 (designed).

| Milestone | What it adds |
|---|---|
| **M3 Memory and calibration** | A graveyard of failed ideas checked before new proposals; Brier scores fed back to the Scientist. |
| **M4 How much should we trust our findings?** | Rogan–Gladen **contamination estimate** of the ledger, a **trust gate**, a Westgard-style control chart for drift, and a **campaign agent** that decides when to re-check its checker. |
| **M5 Defense in depth** | Deterministic tripwires, a cross-family **jury** and a replication gate, measured head to head. |
| **M6 Adaptive saboteur** | **Thompson-sampling** probes for blind spots, LLM-written mutant bugs checked by oracles, and **self-hardening** judged on held-out canaries. |
| **M7 Lab Monitor** | A Streamlit dashboard, plus **"Beat the Skeptic"**: humans against the AI reviewer on blinded runs. |
| **M8 Write-up** | Full evaluation of seven research questions and a paper-style report. |

### The research questions

1. **RQ1:** How well does an AI reviewer catch planted bugs, per class, and how often does it raise false alarms? *(first answers above)*
2. **RQ2:** Do tripwires and a multi-model jury catch what a single LLM misses?
3. **RQ3:** Does a trust gate reduce the share of wrong findings that get accepted?
4. **RQ4:** Is the contamination estimate accurate when the true answer is known?
5. **RQ5:** Does self-hardening improve recall on bugs the reviewer has never seen?
6. **RQ6:** Is the Scientist well calibrated, and does feedback improve it?
7. **RQ7:** Who reviews better, humans or the AI Skeptic?

### The long-term goal

If AI systems are going to produce science, "the reviewer said it's fine" cannot be the standard. The aim is for
every AI-generated finding to come with a **measured error rate for its own quality control**, as clinical lab
results do. Canary is a small, local, reproducible prototype of that idea, growing toward a workshop paper.

---

<sub>Built as a student research project. Design details are in [`docs/DESIGN.md`](docs/DESIGN.md).</sub>
