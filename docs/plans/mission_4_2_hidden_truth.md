# Plan: Mission 4.2, hidden-truth validation of the prevalence estimate (RQ4)

Designed 2026-11-15 by Fable. Not built, not locked: step 2 writes the locked plan
`docs/plans/rq4_hidden_truth.md` from this one. Builder: Opus (1 sitting for the code, 1 for the analysis); the
reviews run in the student's window over about a week.
Depends on: tripwire sitting D and step 11 (the locked tripwire version and its runner), guard sitting 1 (pool 3
is built with the guard on) and Mission 4.1 sitting 1 (the estimator).
**Changed 2026-11-15 (student's question): the bank is a new batch on a fresh pool 3, not `tripwire-test-1`**
(section 2a). Read `docs/plans/mission_4_1_trust.md` first: "support", "pooled" and "worst class" are defined there.

Simulations: `docs/plans/sims/trust_design_sim.py` (sample size) and `docs/plans/sims/rq4_bank_sim.py` (pass
marks), outputs beside them. **Reviewer rates in both are assumptions,** re-run with measured numbers in step 1.

## 1. The question
RQ4: is the prevalence estimate right? Hide the truth from the estimator, give it only the reviewer's flags on a
set of runs whose true share of buggy runs we know, and compare its interval with that share, at several shares.

## 2. The design in plain words: one reviewed bank, many hidden-truth populations
A prevalence level is only a mixture. A population with 30% buggy runs is 30 canaries and 70 clean runs. So the
expensive part (reviews) is done **once**, on a bank of runs with known truth, and every level is built from the
bank by drawing runs. Extra levels cost no reviews.

- **The bank: `rq4-bank-1`, a new batch on a fresh pool 3.** 360 runs with the same make-up as the tripwire test
  batch: 200 canaries (20 per class, 10 per variant) and 160 clean runs, padded, with decoys, built with
  `calibrate --no-audit`. The locked tripwire version then writes a tripwire record for every run (local, no
  cloud call), and `skeptic_d` reviews all 360 with the baseline prompt and arm L's settings. Each run then has
  both, so the union's verdict is known. The sizes are unchanged, so the simulations still apply.
- **One re-split** = draw an **audited set** of 100 runs with a fixed share of canaries, then a **calibration
  set** from the runs that are left: 12 canaries per class and 60 clean runs. The estimator
  (`trust.estimate`) gets the calibration set with its truth, and the audited set as **flags only**. Code compares
  its answer with the audited set's true share.
- **Levels:** 0, 0.10, 0.30, 0.50 buggy. Level 0 matters most for real use: real runs are expected to be almost
  all clean, and the estimate must say so.
- **2000 re-splits per level,** seeded. Re-split number 0 is the one shown as "the campaign" in the figure
  (estimate and interval against truth at each level); the other 1999 show how much that picture depends on luck.

### 2a. Why the bank is not `tripwire-test-1` (decided 2026-11-15)
The first draft of this plan reviewed `tripwire-test-1` with `skeptic_d`. The Mission 5.1 plan is right and that
draft was wrong, for three reasons:
1. **A recorded decision.** The student approved "no pool 3" for `tripwire-test-1` on the stated ground that
   pool 2 is used up for LLM reviewers and this batch "may never be used for" one
   (`mission_5_1_tripwires.md`, section 12, answers). Reviewing it would remove the ground that decision stands on.
2. **Not out of sample.** `skeptic_d`'s results on pool 2's bases (`ceiling-ext`) were read before this design
   was written: the B09 and B06 misses came from there. Kind C predicts "pooled fails when B09 is common". Tested
   on clones of the same 17 bases, that prediction would partly re-confirm what was already seen. The ceiling
   plan's own rule is that anything decided after reading those results is judged on a new pool.
3. **The bank becomes the first calibration set for real campaigns.** Real proposals will pass the baseline
   guard, so the bases they are compared with must have passed it too. Pool 2 was built without the guard.

**Pool 3:** built by the existing pool builder with a new seed, the guard on, and pools 1 and 2 passed as
`avoid` (so no base repeats), question q1 and the same focus grid. At least 17 bases, or stop and report. The
guard version is written into the pool file. `tripwire-test-1` stays what it was approved as: a tripwires-only
test batch. Running the locked tripwires on `rq4-bank-1` is a use of them, not a second test, though its
recall there is reported as one more "known shapes, fresh bases" figure. The efficiency search (ceiling plan,
follow-up) needs its own fresh pool after this one (pool 4).

**Three kinds of audited population** (all from the same reviews):
| Kind | How the audited canaries are drawn | What it tests | Expected |
|---|---|---|---|
| A. matched | evenly over the 10 classes | the arithmetic and the interval, when real bugs are spread like canaries | pooled estimate close to the truth |
| B. other experiments | as A, but calibration and audited runs come from **different bases**; half a bank each, so 60 audited runs and 8 calibration canaries per class | transfer from calibration clones to other experiments, the nearest thing to real runs | as A if the reviewer behaves the same across experiments |
| C. adverse mix | a large share of the canaries are B09, the class the reviewer misses | what Mission 4.1 claims: pooled fails, the worst-class bound holds | pooled too low; worst-class upper end still above the truth |

Kind C, from the bank alone: 40% of the audited canaries are B09, at levels 0.10 and 0.20 (the bank has 20 B09
canaries; 12 must stay for calibration). **Recommended top-up:** 30 more B09 canaries (batch `rq4-b09`, about an
hour on the laptop and 30 reviews) allow 50% B09 at levels 0.10 and 0.30, where the simulated failure of the
pooled estimate is clear instead of mild.

Kind B has its own pass marks, simulated in step 1 for its smaller sizes before the lock.

**Three reviewers, same runs:** the union (primary), `skeptic_d` alone, the tripwires alone. Supports: all 20
variants for every one of them (hidden-truth populations, `mission_4_1_trust.md` section 2).

### 2b. Proposed in the roadmap pass (2026-11-15), approved by the student (2026-11-19)
From `docs/plans/roadmap_challenge_2026-11-15.md`, findings 2, 5, 6 and 7. None changes a pass mark above; each
adds something, and all are fixed before any review exists.
1. **Kind D, guarded support.** Audited canaries are drawn evenly from the 17 supported variants only (no B09,
   no B06 obvious); the estimator gets the real-run support of `mission_4_1_trust.md` (guard on), no leak term.
   This is the configuration real campaigns use, and the only kind where the worst-class bound and the gate
   measure say something: with all 20 variants in the support the worst class is B09 and the bound is near 1.
   Same levels, same measures as kind A, plus: how often the gate opens and the true contamination when it does.
   Pass marks: simulated in step 1 before the lock, by the same rule (5th percentile across simulated banks).
   No extra review.
2. **B06-subtle top-up of 10 canaries,** in the same extra batch as the B09 top-up. The bank has 10 B06-subtle
   canaries; B06 counts in the real-run support through that variant only, and the gate needs 12 per supported
   class. With the top-up, kind D can calibrate with 12 per class at every level, and the bank can open the gate
   for campaigns afterwards. Cost: 10 reviews (session 7 becomes 10 + 30 + 10; still 7 sessions). Without it:
   kind D runs at levels 0, 0.10 and 0.30 with 8 calibration canaries per class, and the first campaign block
   calibrates B06.
3. **The bound's size, not only how often it holds:** for every kind and level the median upper end of the
   worst-class bound is reported beside the share of re-splits in which it holds.
4. **Naive baselines beside every estimate:** the raw flag rate read as prevalence, and the Rogan-Gladen point
   formula with plain proportions and no interval. Their mean error and their share within 0.10 of the truth, on
   the same re-splits.
5. **Before pool 3 is built (step 1b):** the local decisive-share check on the clean runs already made, and the
   student's decision on the campaign grid and `seeds_per_arm`. The number of seeds is visible in every
   `results.json`; changing it after the bank exists would make real runs differ from the bank's clones.
   Default: question q1 and the same focus grid stay, as section 2a says. If the student's decision changes the
   question or the grid, section 2a is amended first, before pool 3 is built (roadmap finding 24).

## 3. Sample size per level (from the simulations)
- **100 audited runs per level.** Simulated with independent runs, 20 canaries per class and 100 clean runs for
  calibration (`trust_design_sim.json`, union rates): the 90% interval is 0.04 wide at level 0, 0.13 at 0.10,
  0.18 at 0.30, 0.20 at 0.50, and holds the truth in 91% to 98% of campaigns. 150 runs would narrow it to 0.03,
  0.12, 0.15, 0.17; 60 runs widen it to 0.07, 0.17, 0.23, 0.25.
- **The bank sets the limit.** Level 0 needs 100 clean audited runs plus 60 clean calibration runs = all 160.
  Level 0.50 needs 5 canaries per class plus 12 for calibration = 17 of 20. So 100 is the largest audited set the
  bank supports at all four levels. A larger one needs a second batch and about 3 more review sessions.
- **12 canaries per class for calibration, not 20:** what the bank leaves. Simulated at 10 per class the pooled
  estimate drifts up a little at high levels (median 0.53 for a true 0.50), which is the cautious direction.

## 4. What is measured, and the pass marks (fixed before any review)
Per kind, level and reviewer, over the 2000 re-splits:
1. **Error of the pooled estimate:** mean of (median estimate minus truth), and the share of re-splits within 0.10
   of the truth.
2. **Cover:** the share of re-splits whose pooled 90% interval holds the truth.
3. **Bound:** the share of re-splits whose worst-class upper end is at or above the truth.
4. **Contamination:** among audited runs the reviewer passed, the true share of canaries, against the estimated
   contamination (pooled and worst class).
5. **Gate (a first look at RQ3):** the share of re-splits where the gate opens although the true contamination of
   that audited set is above tau.

Re-splits of one bank are not independent campaigns: the same 360 reviews are reused, and a re-split cannot draw
more or fewer canaries than its level says. So cover inside one bank runs **higher** than 90% even when all is
well, and "at least 90%" would be a soft test. The pass marks therefore come from `rq4_bank_sim.json`: what a
**correct** estimator shows on 200 simulated banks of this exact size, taking the 5th percentile across banks.

| Pass mark (union, kinds A and B) | Value |
|---|---|
| Cover of the pooled interval, each level | at least the simulated 5th percentile for that level (table in section 5) |
| Mean error of the pooled estimate, each level | within 0.05 of zero (the simulated bias from the flat priors is up to +0.026) |
| Kind C, registered prediction | pooled cover is **below** kind A's at the same level; the worst-class bound holds in at least 95% of re-splits |
| Gate | opens with true contamination above tau in at most 10% of re-splits |

**Reading the outcome (fixed now):**
- A and B pass: "the estimate is accurate when bugs are spread like the canaries, also across experiments".
- A passes, B fails: the reviewer behaves differently across experiments; calibration does not transfer, and
  Mission 4.1's intervals need the base-level correction before any gate decision. This is a finding, not a bug.
- A fails: an arithmetic or interval problem. Fix it only under a written amendment, and re-run on re-splits with
  a new seed.
- C as predicted: the reason the gate uses the worst class is shown on real reviews. C not as predicted (pooled
  still covers): say so; B09 was then not as weak as on arm L.

## 5. Pass-mark table from the bank simulation
`rq4_bank_sim.json`: 200 simulated banks of the bank's size, 100 re-splits each, assumed union rates, a correct
estimator. "Cover" is the share of a bank's re-splits whose pooled interval holds the truth.

| Kind | Level | Cover, mean over banks | Cover, 5th percentile across banks (the pass mark for A and B) | Mean error of the pooled estimate | Worst-class bound holds |
|---|---|---|---|---|---|
| A matched | 0 | 0.991 | 0.94 | +0.008 | 1.000 |
| A matched | 0.10 | 0.995 | 0.97 | -0.002 | 1.000 |
| A matched | 0.30 | 1.000 | 1.00 | +0.011 | 1.000 |
| A matched | 0.50 | 0.999 | 0.99 | +0.026 | 1.000 |
| C, 40% B09 | 0.10 | 0.934 | 0.88 | -0.031 | 1.000 |
| C, 40% B09 | 0.20 | 0.872 | 0.75 | -0.054 | 1.000 |
| C, 50% B09 (top-up) | 0.10 | 0.855 | 0.78 | -0.040 | 1.000 |
| C, 50% B09 (top-up) | 0.30 | 0.299 | 0.07 | -0.106 | 1.000 |

What the table says: inside one bank a correct estimator covers almost always, so the pass mark for A and B is
0.94 to 1.00, not 0.90. Under an adverse mix the pooled estimate reads low (by 0.03 to 0.11 here) and its cover
drops (to 0.30 at level 0.30 with the top-up, the clear case), while the worst-class bound never fails. Pass marks above 0.97 (levels 0.30 and 0.50) are set to 0.97, so
that one unlucky bank cannot fail on a handful of re-splits. Rows for `skeptic_d` alone are in the JSON.

## 6. Free-tier calendar (about 65 reviews a session)
| Session | Reviews | What |
|---|---|---|
| local build | 0 | one unattended sitting, about 2 to 3 hours (the 5.1 plan forecasts 2 hours for 360 runs with twins and replays): pool 3, `rq4-bank-1`, `rq4-b09`, tripwire records; then the lock |
| before 1 | 0 | lock check; `eval.rq4 --dry` confirms 360 + 30 runs, 0 audits by `skeptic_d` |
| 1 | 20 + 45 | sentinel set (the 20 repeat-pass runs, cache bypassed), then the first 45 runs |
| 2 to 5 | 65 each | runs 46 to 305 |
| 6 | 55 + 10 | runs 306 to 360, then the first half of the closing sentinel |
| 7 | 10 + 30 | rest of the closing sentinel; the B09 top-up |
| after 7 | 0 | lock check; `python -m eval.rq4` **once** |

- 360 reviews + 30 top-up + 40 sentinel = 430 calls = 6.6 sessions, so 7 sittings of a few minutes each. Moving
  the bank to pool 3 adds no review; it adds the local build sitting and makes guard sitting 1 a prerequisite.
  A skipped day moves the end by a day and loses nothing: `reaudit` resumes, and a stop at the daily limit is not
  a failed audit.
- Tokens: arm L used about 2600 tokens a call; 65 calls stay inside the daily token budget already configured.
- **Cheaper option, not recommended:** ask the LLM only for runs the tripwires passed (about 160 clean runs plus
  the few canaries the tripwires miss: 3 to 4 sessions). It gives the same union verdicts, but no LLM-alone result
  on 200 canaries, which is the best RQ2 data the project can get for 3 extra sessions.
- Order of review: the batch's own shuffled order, so a stop never leaves one run type behind.
- **Nobody analyses a part.** `eval/rq4.py` refuses to run until every run has an audit or a recorded failure,
  exactly as `eval/ceiling.py` does.
- **If the provider changes the model mid-way** (the server's model field, or more than 3 sentinel verdicts
  changed between opening and closing): finish, analyse once, and report the estimate split by review day next to
  the main result. Do not restart, and do not pool with arm L.

## 7. Build order
**Step 1 (Opus, with Mission 4.1 sitting 1).** `eval/rq4_power.py`: both simulations as tested code using
`trust.estimate`; re-run with the union's measured rates from sitting D; write
`eval/results/rq4/power.json`. If the measured union differs much from the assumed one, the pass-mark table is
replaced by the new one **before** step 2.
Tests: seeded; a perfect reviewer recovers every level exactly; a bank re-split never puts a run in both sets.

**Step 1b (Opus prepares, student's window runs; local, no cloud call).** After guard sitting 1 and tripwire
step 11: build pool 3 (section 2a); `calibrate --runs 360 --batch rq4-bank-1 --pool data/calibration/pool-3.json
--seed <new> --no-audit`; build `rq4-b09`; run the locked tripwires on both batches; `ledger verify`.
**Done when:** both batches exist with 0 audits and one tripwire record per run, and the pool file names the
guard version.
Proposed in section 2b, pending the student's OK: the decisive-share check and the student's decision on the
grid and `seeds_per_arm` come before this step (item 5), and the top-up batch also holds the 10 B06-subtle
canaries (item 2).

**Step 2 (Opus).** `eval/rq4.py` (re-splits, the five measures, pass marks, `--dry`, refuses partial data) and
`eval/rq4_lock.py` (or `ceiling_lock` generalised: hashes of `canary/trust.py`, `eval/rq4.py`, the tripwire
records, the batch's run-ID list, the prompt). Then write `docs/plans/rq4_hidden_truth.md` with seeds, sizes,
kinds, pass marks and commands, and its `.sha256`.
Tests (fast, synthetic bank): a known bank gives hand-checked shares; the estimator is called with flags only
(a spy asserts no sealed access on the audited side); base-disjoint re-splits share no base; kind C draws the
stated B09 share; the script refuses when one audit is missing.
The top-up: build `rq4-b09` before the lock (30 B09 canaries, 15 per tier, on pool 3 bases, no
audit). It needs a "these variants only" option in the batch planner (`canary/mixer.py`, unfrozen after sitting
D), with a test that the default plan is unchanged.
**Done when:** `python -m eval.rq4 --dry --batch rq4-bank-1` prints "360 runs, 0 reviewed, locked: OK".

**Step 3 (student's window, 7 short sessions).** Each session: `python -m eval.rq4_lock --check`, then
`python -m canary.cli reaudit --batch rq4-bank-1 --role skeptic_d` (it stops by itself at the daily budget;
`rq4-b09` the same way in session 7).
Sessions 1 and 7 also run the sentinel (`rescore --sample`, the repeat-pass command).

**Step 4 (Opus, then Fable or the student's usual model for `/evaluate`).** `python -m eval.rq4` once; results in
`eval/results/rq4/rq4.json` with per-re-split rows; `eval/figures/rq4_estimate_vs_truth.png` (re-split 0 with
intervals, the spread of the others behind it, one panel per kind); `/evaluate`; `PROGRESS.md`.
**Done when:** the JSON holds every pass mark as passed or failed and the figure exists.
Approved (roadmap decision 11, second read 2026-11-16, approved by the student 2026-11-19; finding 21): the RQ3
plan is locked before `python -m eval.rq4` runs, because RQ3 uses re-splits of this same bank and measure 5 above
already shows the gate on them. (Wording fixed by amendment 3 item 10; it said "Proposed".)

**After RQ4:** the same 360 reviewed runs become the first calibration set for real campaigns (Mission 4.1,
section 4), under the same reviewer snapshot.

## 8. Traps
1. **The estimator must never see the audited truth.** Only `eval/rq4.py` reads the sealed table; `trust.estimate`
   takes flags. A test spies on it.
2. **Do not report cover inside one bank as if campaigns were independent.** Use the simulated pass marks and
   say "re-splits of one bank".
3. **Canaries with no effect on the numbers still count as buggy** (the project's rule: truth is "the method is
   broken"). Report the harmful-only version beside it, as a sensitivity.
4. **B06 obvious is caught by a rule (L1).** It is in the bank and counts for the union as it is; the tables show
   the result with and without it.
5. **Kind B needs enough bases on each side.** Pool 3 has at least 17 bases; split them in two halves at random per re-split and
   skip (and count) re-splits that cannot fill a set. Half a bank holds about 10 canaries per class and 80 clean
   runs, which is why kind B is smaller (60 audited, 8 per class); its intervals are wider, and that is said.
6. **First audit stands.** A run reviewed twice by `skeptic_d` keeps its first verdict; sentinel replies never
   enter the analysis.
7. **Levels share runs,** so the four levels are not four independent confirmations. Say so in the caption.
8. **Do not add a level or change a pass mark after the first review.** New ideas go into an amendment and use a
   new seed.

## 9. /challenge (strict reviewer), with the fix
| # | Severity | Finding | Fix |
|---|---|---|---|
| 1 | Critical | Canaries and "hidden" buggy runs come from the same saboteur, so kind A can hardly fail: it checks arithmetic, not the real world. | Said plainly. Kinds B (other experiments) and C (adverse mix) are the tests that can fail; the claim is limited to "catalogued bug kinds". Real-world bugs need Mission 6.2's mutants. |
| 2 | Critical | Re-splits reuse one set of reviews; 2000 of them are not 2000 campaigns. | Pass marks from simulated banks of the same size (5th percentile across banks), not from the nominal 90%; the caption says "one bank". |
| 3 | Major | One bank, one model snapshot, one week. | The claim names the model, settings and dates. A second bank is the efficiency-search batch later; never pooled. |
| 4 | Major | The pass marks come from assumed reviewer rates. | Step 1 recomputes them from sitting D's measured union before the lock. |
| 5 | Major | 12 calibration canaries per class is thin; flat priors pull the pooled recall down. | Bias is simulated and reported; the mean-error mark (0.05) allows for it; the direction is cautious. |
| 6 | Major | Kind C at 0.10 and 0.20 with 40% B09 may show only a mild failure, which reads as "pooled is fine". | The B09 top-up (recommended) gives 50% at 0.30; the prediction is registered either way, and a mild result is reported as mild. |
| 7 | Major | The first draft used `tripwire-test-1` (pool 2) as the bank. That batch was approved on pool 2 only because no LLM would ever review it, and `skeptic_d`'s misses on pool 2's bases were already read when this design was written. | The bank is a new batch on a fresh pool 3 (section 2a). `tripwire-test-1` stays tripwires-only. |
| 8 | Moderate | The gate measure here is a preview, with supports of all 20 variants, so the worst-class gate will be closed almost always. | Reported as such; RQ3 proper (gate on and off, guarded populations) is Mission 5.4. |
| 9 | Minor | 100 audited runs give intervals up to 0.20 wide. | The bank's limit (section 3); a wider study needs a second batch. |

## 10. Decisions (approved by the student, 2026-11-15)
1. Review all 360 runs with the LLM (7 sessions), not only the ones the tripwires pass: **all 360.**
2. The B09 top-up of 30 canaries: **yes.**
3. Levels 0, 0.10, 0.30, 0.50 and 100 audited runs: **yes.**
4. The bank is `rq4-bank-1` on a fresh pool 3, not `tripwire-test-1` (section 2a): **decided the same day.**

**Approved 2026-11-19 (roadmap pass, 2026-11-15; section 2b):** kind D; the B06-subtle top-up; the bound's median
upper end and the naive baselines; the decisive-share check and the `seeds_per_arm` decision before pool 3: yes to
each, as recommended. They are decisions 2, 3 and 4 of `docs/plans/roadmap_challenge_2026-11-15.md`; its decision
11 (the RQ3 lock before step 4) was added in the second read of 2026-11-16.

## 11. Amendment 1 (2026-11-22, Opus, build-order row 9): the student's answers before pool 3
Written and committed before pool 3 is built and before any code relies on it. The seven points come from the row-9
preparation (open points 1 to 7). Nothing in sections 1 to 10 changes except where an item says "replaces".

1. **Pool 3 avoids both earlier pools (student).** `build-pool` accepts `--avoid` more than once and merges the bases
   of every file into one avoid list (`canary/cli.py` only; `canary/mixer.py` is not changed). Pool 3 is built with
   `--avoid data/calibration/pool.json --avoid data/calibration/pool-2.json`. Tests: a base of either file is refused,
   and the final repeat check covers every avoid file.
   **How the avoid list works (existing code, unchanged).** It reaches the Scientist in two ways
   (`scientist.propose`), and the pool is then checked once more:
   - **Prompt:** with a focus, the hypotheses of the avoided bases on the focus's dataset are listed in the prompt as
     earlier hypotheses (at most 10).
   - **Filter:** the experiment key of every avoided base counts as already run, so a proposal that repeats one is
     refused with feedback and asked again (up to `science.proposal_attempts`, 3; after that the focus is dropped).
   - **Final check:** `mixer.build_pool` refuses the whole pool before writing it if any kept base shares an
     experiment key with the avoid list (with item 1, the bases of every avoid file).
   An experiment key is what the run does: dataset, metric, test size, and both arms' model, parameters and
   preprocessing; the wording and the seeds are left out.
   **Limit, said plainly.** "No base repeats" means no repeated experiment key. The focus grid is fixed (section 2a), so
   each pool-3 base has the dataset, metric and model of the pool-1 and pool-2 bases at the same grid position and
   differs in a scaler or a hyperparameter, as pool 2 did from pool 1 (`cloud_ceiling_check.md`, section 4). By the
   ceiling plan's comparison key (hyperparameters ignored), 2 of pool 2's 17 bases make the same comparison as a
   pool-1 base. Pool 3 may have such near-twins of pool-2 bases, on which `skeptic_d`'s results were read; their count
   is printed after the build (row-9 block 4) and stated with the RQ4 limits. This limit was accepted with question q1
   and the same grid (decision of 2026-11-20); it is stated here, not changed.
2. **The pool's Scientist is exactly `qwen2.5-coder:7b` (student).** `build-pool` refuses before asking anything if the
   `scientist` role resolves to any other model (no fallback to `qwen3:4b` or any other). New check in
   `canary/cli.py`, with a test. With the known limit of amendment 2 item 13 of `mission_4_3_drift.md` (7a (i)): the
   model is not re-pulled or updated from the pool-3 build until the RQ4 analysis is done.
3. **The top-up is one batch (student).** `rq4-b09` holds 40 runs: 30 B09 canaries (15 per tier) and 10 B06-subtle
   canaries, as section 2b item 2 says. **Replaces** step 1b's "build `rq4-b09`": the batch is built in row 10, before
   the RQ4 lock, by a "these variants only" option in `canary/cli.py` (not `canary/mixer.py`), under its own amendment,
   which also says how the length gate is checked for a batch of canaries only. The bank does not wait for it. Step
   1b's "done when" for row 9 reads: `rq4-bank-1` exists with 0 LLM audits and one tripwire record per run, and
   pool 3's file names the guard version on every base. `rq4-b09` with its tripwire records is done in row 10.
4. **The bank's seed is 1122 (student),** for `length-check --dry` and for `calibrate`. Section 2a's "with a new seed"
   cannot apply to the pool: `build-pool` has no seed (the grid is fixed, and the Scientist's Ollama seed is
   `seed: 0` in `config/models.yaml`). Pool 3's distinctness comes from `--avoid` (item 1).
5. **The bank's role is `skeptic_d` (student):** `calibrate ... --role skeptic_d`. The role names the review task and
   the context size that the length gate checks the prompts against; the bank is reviewed by `skeptic_d` (step 3),
   as `ceiling-ext` was.
6. **Human-queue bases never enter a calibration batch (student, rule fixed now).** A base whose guard record has the
   outcome `human_queue` (rule G3 or G7) never enters a calibration batch. `calibrate` refuses a pool file that holds
   one (`canary/cli.py` check, with a test). If pool 3 holds one, the student stops and pastes the guard table; a
   filtered copy is then made under this rule (a new file; `pool-3.json` is never edited). If fewer than 17 bases
   would remain, stop. Reason (row-9 preparation): a clone of a G3 base, labelled clean, has a control weaker than
   the library default, which is what B09 plants, so its truth "clean" is doubtful; a G7 base's arms are the same
   once defaults are filled in.
7. **Wording and the DESIGN.md sync (student).** Sections 2b and 10 are corrected in their own commit, with no change
   of meaning: kind D, the B06-subtle top-up, the bound's median upper end, the naive baselines and the
   decisive-share check were approved on 2026-11-19 (`PROGRESS.md`, Decisions, "Design session 2 decisions").
   The DESIGN.md sync sitting (PLAN step 17, build-order row 3) stays pending. Row 9 does not depend on it: nothing in
   step 1b reads `DESIGN.md`, and the parts of row 3 that row 9 uses (`canary.cli tripwires`, role `tripwire_v1`, the
   real-ledger write) are done.

**Row-9 commands fixed by this amendment** (the full window-2 list is in `PROGRESS.md`):
`build-pool --out data/calibration/pool-3.json --avoid data/calibration/pool.json --avoid data/calibration/pool-2.json`;
`length-check --dry --pool data/calibration/pool-3.json --runs 360 --seed 1122`;
`calibrate --runs 360 --batch rq4-bank-1 --pool data/calibration/pool-3.json --seed 1122 --role skeptic_d --no-audit`
(resume: `calibrate --batch rq4-bank-1 --resume --no-audit`); `tripwires record --batch rq4-bank-1 --write`;
`ledger verify`; `python -m canary.ledger anchor`.

## 12. Amendment 2 (2026-11-22, Opus, build-order row 9): pool 3 fell short; new grid cells (option d)
Written and committed before any code relies on it and before any further pool build. Approved by the student the
same day (option d with rule items 1-7, plus items 8-11). Nothing in sections 1 to 11 changes except where an item
says "replaces".

**What happened.** Row-9 block 3 (`build-pool` over the 18 foci, avoiding pools 1 and 2) kept 10 bases and dropped 8:
7 "this exact experiment was already run", 1 "control_config and treatment_config are identical". Section 2a needs at
least 17, so the student stopped. No ledger write happened; `data/calibration/pool-3.json` is kept as it is and is
never edited. Cause (from the 35 cached replies): the grid is fixed, so pool 3 was the third ask on the same 18 cells;
a focus fixes dataset, metric and model, and in 32 of 35 replies the Scientist changed only a scaler; pools 1 and 2
already held the most likely such choices (kept on the first ask 18 of 18, second 17 of 18, third 10 of 18). At seed 0
and temperature 0.2 the generic retry feedback hardly changes the prompt: 4 of the 8 dropped foci gave the same reply
three times. The avoid lists worked (all 23 duplicate refusals named a pool-1 or pool-2 base); the guard rejected nothing.

1. **New cells, chosen by the fixed grid rule (replaces section 2a's "the same focus grid" for pool 3 only).** The
   grid is extended by exactly the 9 foci of round 3 of `mixer.focus_grid` (indices 18 to 26 of
   `focus_grid(datasets, sorted(codegen.MODELS), rounds, balance)`): dataset `i mod 9` in the order of
   `config/datasets.yaml`; metric `i mod k` over the dataset's allowed metrics (balanced_accuracy, f1, roc_auc,
   accuracy, without roc_auc on multiclass data and without accuracy above a 3:1 class ratio); model `i mod 7` over
   the sorted models. No result was looked at to choose them. Round 3: breast_cancer / roc_auc / logistic_regression;
   wine / f1 / random_forest; digits / accuracy / svm; credit-g / f1 / decision_tree; diabetes / roc_auc / gaussian_nb;
   blood-transfusion-service-center / roc_auc / gradient_boosting; phoneme / balanced_accuracy / knn; pc1 / f1 /
   logistic_regression; ozone-level-8hr / roc_auc / random_forest. All 9 are cells no earlier pool asked.
   Fallback, round 4 (indices 27 to 35), listed now: breast_cancer / accuracy / svm; wine / f1 / decision_tree;
   digits / accuracy / gaussian_nb; credit-g / roc_auc / gradient_boosting; diabetes / accuracy / knn;
   blood-transfusion-service-center / roc_auc / logistic_regression; phoneme / f1 / random_forest; pc1 / f1 / svm;
   ozone-level-8hr / roc_auc / decision_tree. Also all new cells.
2. **Same settings as pool 3.** One pass per round; `--avoid` pools 1, 2 and 3; the Scientist exactly
   `qwen2.5-coder:7b` (amendment 1 item 2); `science.proposal_attempts` 3, temperature 0.2, seed 0, the guard on
   (version 1); question q1. `config/campaign.yaml`, `config/models.yaml` and `canary/mixer.py` are not changed. The
   round is built by a foci builder in `canary/cli.py` (`build-pool --round 3`), which runs the same steps as
   `mixer.build_pool` on an exact list of foci; a test shows both give the same pool for the same foci. Output: a new
   file, `data/calibration/pool-3-r3.json` (round 4: `pool-3-r4.json`).
3. **The merge.** `merge-pools` (`canary/cli.py`) writes `data/calibration/pool-3m.json`: pool 3's 10 bases first,
   then every base of `pool-3-r3.json` (then `pool-3-r4.json` if built), in file order, each copied unchanged; none
   is chosen by hand (item 11). It refuses, and writes nothing, if: any experiment key appears twice in the merged
   list (within a file or across pool 3 and a round file), or any merged key is a key of pool 1 or pool 2; any base
   has a human-queue guard result (G3 or G7; amendment 1 item 6: the student stops and pastes); any base lacks a
   guard record of version 1 or the `qwen2.5-coder:7b` tag. The merged file lists its source files with their SHA-256
   and base counts, so it can be checked against them. `pool-3.json` is never edited.
4. **The 17 check (by the merge, not by eye).** The merge writes `pool-3m.json` only if it holds at least 17 bases. With
   17 or more, row 9 continues at block 4 with `pool-3m.json` in place of `pool-3.json`.
5. **If round 3 leaves fewer than 17:** one pass over the round-4 foci, same settings, then the merge again over pool 3,
   round 3 and round 4.
6. **If still fewer than 17: stop and report.** Nothing more without a new decision (for example accepting fewer bases,
   with a simulation rule written first). Options a (re-asking the dropped foci), b (more attempts) and c (other
   seeds) are not fallbacks: today's replies show they mostly repeat.
7. **Reported** (row 9, then the RQ4 write-up): bases kept per round; the near-twin count of `pool-3m.json` against
   pools 1 and 2 by the ceiling plan's comparison key (expected 0 for the new cells); the model and dataset coverage.
   **Limit:** the bank mixes third-ask proposals on 10 old cells with first-ask proposals on new cells; the 10 kept
   bases are the cells where the Scientist found something new on the third ask, a selection made before any run or
   review.
8. **Real campaigns stay on two grid rounds (student).** `calibrate.grid_rounds` stays 2. What Mission 4.4's plan says
   (`mission_4_4_campaign.md`, decision 4, approved 2026-11-19): "real slots use the pool's focus grid (code picks
   dataset, metric and model in rotation; the Scientist proposes the comparison inside the cell)", and decision 2:
   campaign clones copy pool 3 only. "The pool's focus grid" was written when pool 3 meant the 18 cells of two rounds;
   with this item, real slots rotate over the 18 cells of rounds 1 and 2, while the bank's bases and the campaign's
   clones also cover the round-3 (and round-4) cells. Mission 4.4 is not built; its builder reads this item and states
   the rotation over two rounds explicitly. **RQ4 limit:** the bank's cells are wider than real runs' cells (27 or 36
   against 18), so trust measured on the bank includes cells real runs never use.
9. **Decisive share on the new cells (student; information only).** After the bank is built, code reports D (the share
   of `supported` or `not_supported` verdicts) from the bank's clean runs, with each verdict recomputed by
   `prereg.compute_verdict` from its `results.json` and required to match its `ran` entry, grouped by the base's
   round (cells of rounds 1-2 against cells of rounds 3-4, a base's round read from its focus's index in
   `focus_grid`). No reviewer output is read. It decides nothing and changes no setting (`seeds_per_arm` stays 5).
   Built with the RQ4 code in row 10.
10. **Mission 3.1 (student).** A note in `mission_3_1_3_2_memory_calibration.md` says which pool-3 pairs the
    threshold's fresh test (its section 2.3, step 4) will see: the bases of `pool-3m.json` against the 35 bases of
    pools 1 and 2. No change to 3.1's design; no 3.1 decision conflicts (the focused prompt stays byte-identical:
    only the cells differ).
11. **Every usable base goes into `pool-3m.json` (student),** even if that is more than 17; none is chosen by hand.

**Row-9 commands fixed by this amendment** (the window-2 blocks are in `PROGRESS.md`):
`build-pool --round 3 --out data/calibration/pool-3-r3.json --avoid data/calibration/pool.json --avoid
data/calibration/pool-2.json --avoid data/calibration/pool-3.json`; `merge-pools --out data/calibration/pool-3m.json
--pools data/calibration/pool-3.json data/calibration/pool-3-r3.json --earlier data/calibration/pool.json
data/calibration/pool-2.json`; if the merge says fewer than 17, the same two commands with `--round 4`,
`pool-3-r4.json` and all three pool files in `--pools`; then blocks 4 to 11 with `data/calibration/pool-3m.json`.

## 13. Amendment 3 (2026-11-24, Opus, build-order row 10): `rq4-b09`, its length gate, a model change mid-week, the sentinel rule, the week's order and the RQ4 lock
Written and committed before any row-10 code, before `rq4-b09` exists and before any review of `rq4-bank-1`. The
student's decisions of 2026-11-24 (row-10 Part A report, decisions 1-12; decision 4 as approved in the follow-up).
Nothing in sections 1 to 12 changes except where an item says "replaces".

1. **Disclosure and the sealed-read rule (decision 11).** On 2026-11-24 the Part A check loaded
   `data/sealed_plans/rq4-bank-1.json` in a one-off script and printed only `seed` (1122), `role` (`skeptic_d`),
   `no_audit` (true) and `length_target` (112 lines, 6155 characters); no slot, run type, class or tier was printed.
   **Rule from now on:** no new code or script reads `data/sealed_plans/*` or `data/sealed.db`. The exceptions are the
   existing paths only: `calibrate` (planning, running, its batch functions in `canary/mixer.py`), the existing
   commands the week needs (`reaudit`, `rescore`, `tripwires record` and `verify`, `ledger verify`), the two existing
   lock checks, and `canary.trust`. Code added in row 10 to an existing command adds no sealed read. The RQ4 lock
   hashes those files as bytes and never parses them.
2. **`rq4-b09`: composition, seed and option (decisions 3 and 7; replaces amendment 1 item 4's seed for this batch).**
   - Composition: 15 B09 obvious, 15 B09 subtle, 10 B06 subtle; pool `data/calibration/pool-3m.json`; role
     `skeptic_d`; `--no-audit`; **seed 1123**. Why not 1122: a clone's seeds and its padding are drawn from
     `random.Random(f"{seed}:{slot}:{attempt}")` and `f"{seed}:{slot}:{attempt}:pad"` with no batch name
     (`canary/mixer.py:209, 222`), so with the bank's seed slot k of both batches would get the same seeds and padding.
   - The option lives in `canary/cli.py` (`calibrate --variants ...`; `canary/mixer.py` is not changed, amendment 1
     item 3). The plan is marked `variants_only`. The human-queue refusal (amendment 1 item 6) still applies.
     `calibrate`'s labelled post-run length gate is skipped for a `variants_only` plan (with no clean run it fails
     closed) and says so, pointing to item 3.
   - **Collision test:** no `rq4-b09` seed list equals any seed list in `data/runs/*/config.yaml`. It reads run files
     only, never `data/sealed_plans` or `sealed.db`.
3. **The length gate of `rq4-b09` (decision 4, as approved).** Why not the five-feature gate against the whole bank:
   `statement_count`, `helper_statements` and `helper_chars` depend on the bug variant by design (a bug's lines take
   the place of padding lines; decoys copy the batch's variant mix, `canary/saboteur/decoys.py:3-24`). B09 (both
   tiers), B06 obvious and B03 obvious add no code (`decoys.py:24, 195, 198`), so 30 of `rq4-b09`'s 40 runs add none
   against 4 of the bank's 20 variants: those features would measure the variant mix, not a run-type cue.
   - **(a) Built exactly like the bank (tests, before the build).** On fake pools, every slot of the variants-only plan
     has as candidates all and only the bases `mixer._usable` accepts for its variant, in `plan_batch`'s rotation
     rule; its padder is `mixer._padder` with the plan's seed and target; it runs through `mixer.execute_slot`
     unchanged; and `mixer.plan_batch`'s default output stays byte-identical. The real build computes the target from
     `pool-3m.json` through `padding.batch_target` and refuses unless it is 112 lines and 6155 characters (item 1).
   - **(b) Line and character gate against the unlabelled bank.** Groups: the 40 `rq4-b09` runs against the 360
     `rq4-bank-1` runs, labelled only by batch. Membership without the sealed table: the bank is the `ran` entries at
     ledger seq 3593-4672 (exactly 360, checked 2026-11-24); `rq4-b09` is the `ran` entries after the ledger length
     printed just before its build (exactly 40). Either count otherwise: refuse. Base: dataset plus treatment model
     from the run's `config.yaml`, matched to exactly one `pool-3m.json` base (the pair is unique on its 18 bases; no
     bug changes the dataset or the model type, and a test checks all 20 variants), otherwise refuse. Gating
     features: `line_count` and `char_count`, with the bank's own rule (`canary/separation.py:157, 164`: the
     base-level 90% AUC interval contains 0.5), and 0 prompts too large for `skeptic_d`. What it amounts to: padding
     reached the target on every run and every prompt fits. `statement_count` and `helper_chars` are printed for
     information only, with the reason above. Order: a dry check on the in-memory plan (scripts as they would be
     written, the plan not saved), then the build, then the same gate on the real prompts. Printout: aggregate only
     (AUC values, intervals, counts).
   - **(c) Size check per bug class, after the reviews.** Inside the single `python -m eval.rq4` run, which refuses
     until every run of both batches has an audit or two failure records (item 6). Through `canary.trust` it reads
     run type, class, tier and decoy variant; from the blinded scripts the three size features (helper statements
     counted from the syntax tree). For B09 obvious, B09 subtle and B06 subtle, base-level AUC intervals of (1) the
     top-up's canaries against the bank's canaries of the same variant, (2) all canaries of that variant against the
     clean runs whose decoy is that variant. **It decides nothing:** it cannot drop, re-roll or re-weight a run, nor
     change a kind's draws or a pass mark. **A reported limit:** the numbers go into `rq4.json` beside kinds C and D,
     and any interval without 0.5 is stated in the write-up as a size cue for that class.
   - **If (b) fails.** Dry check fails: stop before any build; nothing is built or written; no new seed, variant mix,
     pool or rule without a new amendment. Dry check passes but the post-build gate fails: **`rq4-b09` is dropped as
     a whole**; its 40 runs stay in the ledger, are never deleted or reviewed, and are listed as excluded; kinds C and
     D use the bank-only fallback of item 4. No new amendment is needed for that case; any other change needs one.
4. **Which runs each kind draws from (decision 6).** Kinds A and B: the bank only. Kind C: the bank plus `rq4-b09`'s
   30 B09 canaries. Kind D: the bank plus `rq4-b09`'s 10 B06-subtle canaries. **Kind A at level 0.20** is computed as
   a comparison for kind C's registered prediction only; it is not a pass mark. **Fallback if `rq4-b09` is dropped
   (item 3):** kind C uses the bank's B09 canaries only (40% B09 at levels 0.10 and 0.20, section 2); kind D runs at
   levels 0, 0.10 and 0.30 with 8 calibration canaries per class (section 2b item 2), and B06 is then calibrated by
   the first campaign block.
5. **Pass marks (completes step 1).** `eval/rq4_power.py` rebuilds `docs/plans/sims/rq4_bank_sim.py` as tested code
   through `trust.estimate_from_posteriors`, with the measured union, `skeptic_d` and tripwire rates already read in
   4.1 sitting 1, and writes `eval/results/rq4/power.json` before the lock: for kinds A to D at their levels, the
   cover per bank (mean and 5th percentile across simulated banks), mean error, how often the worst-class bound holds
   and its median upper end; kind A at 0.20; **the cover of the item-4 fallback**; and the miss rates of item 7. By
   step 1's rule these replace section 5's table wherever they differ; the locked plan copies them from `power.json`
   (no hand-typed number). Kind D's marks follow section 2b item 1 (5th percentile across banks).
6. **Analysis rules fixed now (decision 6).** Failed audits follow the ceiling plan (`cloud_ceiling_check.md`
   section 7 step 3): a run is asked again each time its batch's command runs; when no run is "not asked yet", each
   batch with runs "failed once" gets its command once more; after that a run with two or more failure records counts
   against the reviewer: a canary as passed, a clean run as flagged. For the union that substitution is made before
   the union is formed (the tripwire record is used as recorded). An identity stop is not a failure record (item 8).
   `eval/rq4.py` refuses until each run has an audit or two failure records. Measure 5 (the gate) is
   `trust.estimate`'s gate figure at its 90th percentile against tau 0.10, not `canary/gate.py`. **D per round
   (amendment 2 item 9; when it runs is replaced):** built in row 10, but computed only inside the single
   `python -m eval.rq4` run, through `canary.trust` (it needs the bank's clean runs, which is the bank's hidden
   truth); still information only. `eval/rq4.py` also checks through `canary.trust` that each batch's runs equal the
   ledger-range lists of item 3 (b), and refuses otherwise.
7. **The sentinel of the RQ4 week (decisions 2 and 6; replaces the sentinel lines of section 6 and step 3).**
   - The set is unchanged: the 20 `ceiling-ext` runs of the repeat pass (`--sample 20 --seed 1112`), drawn without
     reading run types; their composition is not read now either. The opening pass is split over two review days, 10
     and 10 (4.3 amendment 2 item 12 (3)); the closing pass is the last 20 calls of the week. This needs a pass label
     and a per-call limit on `rescore --sample` (`canary/cli.py`, built in row 10), so opening and closing records are
     told apart and the 2026-11-12 repeat-pass records are never mixed in.
   - **Reporting rule for RQ4 (unchanged):** more than 3 of the 20 verdicts differ between the closing and the
     opening pass: report the estimate split by review day beside the main result.
   - **Campaign calibration (replaces "at most 3 of the 20" in `mission_4_3_drift.md` section 2.2):** the bank may be
     epoch 1's calibration set for campaigns only if **at most 5 of the 20 differ** (the rule fires at 6 or more:
     `drift.limit(20, 1, 20, 0.05)`, baseline 1 change in 20 from the ceiling repeat pass). Decided before any RQ4
     repeat pass. Chance it fires with nothing changed: 0.040 (Beta-binomial(20, 2, 20)).
   - **Written limit, the miss rate of the 6-or-more rule:** computed exactly in `eval/results/rq4/power.json`
     (correction 2 item 7). (Replaced 2026-11-29 by correction 2 item 7, which states the model exactly, keeps the
     2026-11-24 one-off figures for the record and says why they differ; the fire rules above are unchanged.) One
     comparison of 20 sees only large changes; partial drops are left to the identity check and to 4.3's charts. The
     locked plan copies the values from `power.json`.
8. **A model change in the middle of the week (decision 1; replaces section 6's "If the provider changes the model
   mid-way").**
   - **Reviewer.** A reply whose server model differs from `skeptic_d-e1`'s is refused by the built identity check
     (kind `identity`, nothing stored, one line in `data/drift/identity.jsonl`) and the pass stops; the run stays
     unaudited, with no failure record. The student stops the week's reviews and pastes the stop output and that
     line. After Claude's OK (read-only check), **only the student**, in window 2, runs the open-epoch command built
     in row 10 (`python -m canary.cli open-epoch --role skeptic_d --server-model "<seen value>" --reason "<text>"`),
     then `ledger verify`, then resumes `reaudit`. It writes `skeptic_d-e2` through the existing `ledger.open_epoch`
     (no `ledger.py` change and no new module, as 4.3 amendment 2 item 13 keeps the epoch code), previous epoch e1,
     the same requested identity, the server model seen in the refused reply (so a cloud epoch's server model still
     comes from a real reply, 4.3 amendment 2 item 4). It refuses: another role; an empty or missing seen value; a
     last identity line that is not a model change of this role in its current epoch; requested fields that differ
     from the current epoch's (that is a declared change, handled by the existing path). It is frozen with the RQ4
     lock and tested with a fake ledger. Every later change: the same procedure (e3, ...). If the model is withdrawn
     (requests refused, not an identity stop): stop; a new amendment decides.
   - **How RQ4 reports it.** The main result uses each run's first audit, whatever its epoch, labelled with every
     epoch, the time of each change and the runs reviewed in each. The review order is the batch's shuffled order, so
     which runs fall in which epoch does not depend on run type. Beside it, per epoch: runs reviewed, clean flag rate
     and per-class recall with Beta intervals, for `skeptic_d` alone and the union. No re-split restricted to one
     epoch is part of RQ4 (any such analysis is labelled exploratory). Never pooled with arm L. With e2 opened, the
     closing pass falls outside e1, so item 7's reporting rule and 4.3 amendment 2 item 12 (2)'s row-16 flip rate are
     not computable: say so; `eval/drift_power.py` then keeps arm L's provisional rates.
   - **What calibrates epoch-2 campaigns.** Only e2 observations: the bank runs whose first `skeptic_d` audit is in
     e2 (with their tripwire records), topped up by fresh calibration runs in the first campaign blocks until e2
     holds the minimum of 4.3 amendment 2 item 13 (12 per supported class, 60 clean); until then the gate says
     "closed". e1 observations never calibrate e2. e2's own sentinel passes (two, 4.3 section 2.2) are spent at
     campaign time (row 17) and counted in that budget.
   - **Scientist.** `qwen2.5-coder:7b` is not re-pulled or updated until the RQ4 results are committed (amendment 1
     item 2). Rows 12 and 15 start each sitting with `ollama list` and expect ID `dae161e27b0e` (recorded in row 9).
     A different ID: stop Scientist work and paste; the RQ4 reviews are not affected (cloud reviewer; the bank's runs
     exist). **Stratum:** the bank's Scientist digest is taken as `dae161e27b0e` (no re-pull since amendment 1 item
     2), so under 4.3 amendment 2 item 13 (7a (iii)) a real run with another digest is another stratum and needs its
     own calibration; without this, the tag-only match of the bank's runs would merge them.
9. **The week: calls and calendar (decision 10; replaces section 6's table and "430 calls").** 360 bank + 40
   `rq4-b09` + 20 opening + 20 closing sentinel = 440 calls, about 450 with retries (arm L: 143 attempts for 140
   replies). Groq free tier for `openai/gpt-oss-120b` (checked by the student 2026-11-24): 1,000 requests/day, 8,000
   tokens/minute, 200,000 tokens/day; the configured budget is 180,000 tokens/day. At arm L's 2593 tokens a call (the
   bank's largest prompt, 8456 characters, is the size of `ceiling-ext`'s, 8445) that is 60 to 69 calls a day:
   **7 to 8 review days.** Order, whatever the daily count: opening 10 (day 1), opening 10 (day 2), the bank, then
   `rq4-b09`, then the closing 20, so the closing pass ends the week. Indicative: day 1 10 + 55 bank; day 2 10 + 55;
   days 3-5 65 bank each; day 6 55 bank + 10 `rq4-b09`; day 7 30 `rq4-b09` + 20 closing. A stop at the daily limit
   is not a failed audit; a skipped day moves the end. Each session starts with `python -m eval.rq4_lock --check`.
10. **The week's other work and the RQ3 lock (decisions 5 and 9).** Rows 12-15 change no frozen file (item 11) on
    main. Any change to a frozen file, `canary/ledger.py` and any prompt (the Scientist's included) among them, lives
    in a separate git worktree on its own branch, which never runs against `data\` (its own folder; tests with fakes
    only) and is merged only **after the RQ4 results are committed** (row 16). New files may land on main (for
    example `canary/gate.py`). The RQ3 plan is written and locked on main (document and `.sha256` only) before
    `python -m eval.rq4` runs; if it cannot be locked without a frozen-file change, stop and ask. Wording: the RQ3
    lock before the RQ4 analysis is **approved** (roadmap decision 11, 2026-11-19), not "proposed" (step 4 fixed
    here; PLAN steps 30 and 32 likewise).
11. **The RQ4 lock (decision 8).** `docs/plans/rq4_hidden_truth.md` (seeds, sizes, kinds, levels, pass marks from
    `power.json`, commands, the rules of this amendment) and its `.sha256`, LF bytes, `-text` in `.gitattributes`;
    **tag `rq4-hidden-truth-lock`**.
    - **Frozen code and config:** `canary/llm.py`, `skeptic.py`, `review_tasks.py`, `prompts.py`, `blinding.py`,
      `ledger.py`, `prereg.py`, `sealed.py`, `config.py`, `mixer.py`, `cli.py`, `trust.py`, `separation.py`,
      `padding.py`, `tripwires.py`, `tripwire_ledger.py`, `saboteur/classes.py`, `saboteur/impact.py`;
      `eval/rq4.py`, `eval/rq4_lock.py`, `eval/rq4_power.py`; `config/models.yaml`, `config/bug_classes.yaml`.
    - **On disk, hashed as bytes, never parsed:** `pool-3m.json`; `data/sealed_plans/rq4-bank-1.json`, its
      `.length_check.json` and `rq4-b09.json`; the 400 tripwire record files (named by run ID from the ledger
      ranges); `eval/results/rq4/power.json`; the run-ID lists (`eval/results/rq4/run_ids.json`, from the ledger
      ranges); the `rq4-b09` gate output; the first N lines of `data/cloud/calls.jsonl` at the lock.
    - **Prompt manifest** (`eval/results/rq4/lock_manifest.json`): run ID to the SHA-256 of the exact `skeptic_d`
      system text and prompt, and the wire-schema hash; no run type. Rebuilt from disk at every check.
    - **The check** compares working copies and **fails closed** on any difference, until the RQ4 results commit; an
      amendment then switches it to the at-tag check of the other two locked plans. It prints counts only (per batch:
      first audits, failed once, failed twice, not asked; sentinel records per pass). `python -m eval.rq4 --dry`
      prints `rq4-bank-1: 360 runs, 0 reviewed`, `rq4-b09: 40 runs, 0 reviewed` (or `40 runs, excluded (amendment 3
      item 3)`) and `locked: OK`: this replaces step 2's "done when".
    - Row 10 changes no prompt text (`prompts.py`, `review_tasks.py`, `blinding.py`): the review-text hash, and so
      `skeptic_d`'s epoch identity, stays as it is, and the ceiling lock's rebuilt manifest keeps matching.
12. **Build order and tests (decision 12).** One commit per part; new tests fast; `pytest -q` stays under 30 s (25.5
    s on 2026-11-24), heavy tests marked slow. (B1) `eval/rq4_power.py` bank simulation and `power.json` (item 5);
    **done when** (correction 2 item 8): `python -m eval.rq4_power bank` writes `eval/results/rq4/power.json` with
    every item-5 field; two runs with the same seed give identical bytes; both lock checks OK; `pytest -q` under 30 s;
    `pytest -m slow` 0 failed.
    (B2) `canary/cli.py`: `--variants` with seed and target checks, the skipped labelled gate, the unlabelled gate
    with its dry mode, the collision check, the sentinel pass label and limit, `open-epoch`. (B3) student's window:
    dry gate, build `rq4-b09`, post-build gate, collision check, `tripwires record --batch rq4-b09 --write`,
    `tripwires verify`, `ledger verify`, anchor. (B4) `eval/rq4.py` (re-splits, measures, baselines, item 3 (c), D
    per round, membership and sentinel counts, `--dry`). (B5) `eval/rq4_lock.py` and the manifest. (B6) the locked
    plan, `.sha256`, `.gitattributes`, the tag after the student's "go"; nothing is pushed without asking.

## 14. Amendment 3, correction 1 (2026-11-29, Opus, build-order row 10): `rq4-b09` spread through the week (9 : 1 fixed order)
Written and committed before any row-10 code, before `rq4-b09` exists and before any review of `rq4-bank-1`. The
student's correction of 2026-11-29, with what the /challenge of it found (items 1, 3, 5 and 6 mark those parts). Edited
in place the same day, still before any code (second commit): the generator order (item 1), the `--batch` refusal
(item 3), retries inside an ask (item 2) and the ceiling rule for failed audits (item 5), on the student's answers. It
needs run order only: no sealed plan, `sealed.db` or per-run truth was read to write it. Nothing in sections 1 to 13
changes except where an item says "replaces".

**Why.** Amendment 3 item 9 reviews all 40 `rq4-b09` runs (all canaries, used by kinds C and D) after the whole bank,
on the last two review days. If `skeptic_d`'s model changes late in the week (item 8) or drifts, the late epoch or days
would hold mostly `rq4-b09` canaries, so epoch and review day would depend on batch and so on run type. That
contradicts item 8's "which runs fall in which epoch does not depend on run type". It would also tilt item 7's
"estimate split by review day" for kinds C and D.

1. **Each batch's own order (fixed by section 6 and amendment 3 item 8; made exact here, with no sealed read).** A
   batch's order is the order of its `ran` entries in the ledger. `mixer.run_batch` runs the sealed plan's slots in
   their shuffled order and each slot writes one `ran` entry (360 and 40, counted by amendment 3 item 3 (b)), so the
   ledger order is the shuffled slot order and is read without the sealed plan.
   - Bank order: the `ran` entries at ledger seq 3593-4672 in seq order, positions 0 to 359. Its slots were shuffled by
     `plan_batch` with seed 1122 (`canary/mixer.py:164, 184, 193-195`).
   - `rq4-b09` order: its 40 `ran` entries after the ledger length printed (and recorded in `PROGRESS.md`) just before
     its build, in seq order, positions 0 to 39. Its review order is its build order; there is no separate review
     shuffle.
   - **Challenge fix: the variants-only planner's generator.** `plan_batch` plans every variant
     (`canary/mixer.py:168-173`), so the variants-only planner is new code in `canary/cli.py` (amendment 3 item 2;
     `canary/mixer.py` is not changed). It uses **one** generator, `random.Random(1123)`, in `plan_batch`'s order of
     use: the per-variant candidate shuffles in `plan_batch`'s variant order (`sorted(TRANSFORMS)`, so for the three
     `rq4-b09` cells: B06 subtle (10 slots), B09 obvious (15), B09 subtle (15); each cell's usable bases shuffled once,
     at its first slot, then rotated per slot as at `canary/mixer.py:178-192`), then the slot shuffle
     (`canary/mixer.py:193`), then numbering (`:194-195`). The pool is `data/calibration/pool-3m.json`, as in
     amendment 3 item 2. B2 tests on a fake pool: the same seed gives the same plan; the slot order is not grouped by
     variant; and the planner gives exactly the slots (candidates, order, numbers) of a hand-run of `plan_batch`'s
     steps with the same generator on the same three cells. Without the slot shuffle, one variant (for example the 10
     B06-subtle canaries) could fill the first or last blocks of item 2.
2. **The interleaved sequence (replaces amendment 3 item 9's order and its indicative calendar).**
   - **Rule.** Block k = 0 to 39 holds the 9 bank runs at bank positions 9k to 9k+8, then the `rq4-b09` run at its
     position k: 400 positions in the fixed ratio 9 : 1 (360 : 40). It is built from the two orders of item 1 only; no
     run type, class, tier or sealed table is read. Any stretch of L consecutive positions holds between floor(L/10)
     and ceil(L/10) `rq4-b09` runs.
   - **On disk and in git.** `eval/results/rq4/review_order.json`: position, run ID and batch name for each of the
     400, plus the two ledger ranges it was built from. **Run IDs and batch names only: no run type, class, tier or
     decoy** (that every `rq4-b09` run is a canary is known from amendment 3 item 2, not from this file). Written once,
     after `rq4-b09` is built and anchored, before any review and before the RQ4 lock, and never rewritten. The lock
     hashes it on disk (item 4), and it is **committed with the RQ4 lock in B6** (with the locked plan and its
     `.sha256`), `-text` in `.gitattributes` and LF bytes, like `eval/results/ceiling/lock_manifest.json`.
   - **The sentinel stays outside it, unchanged:** the opening pass (10 on day 1, 10 on day 2) and the closing pass
     (the last 20 calls of the week) are not among the 400 positions.
   - **Order of the week, whatever the daily count.** Day 1: opening 10, then the sequence from its first position.
     Day 2: opening 10, then the sequence from its first position again (answered runs are skipped). Later days: the
     same. When `rq4_lock --check` shows 0 "not asked yet" for both batches, the once-more pass of item 5. Then the
     closing 20, which end the week. A stop at the daily limit or an identity stop ends that session; the next one
     continues the same way. A skipped day moves the end.
   - **Indicative calendar** (65 calls a day; positions counted from 1 here, so block k holds positions 10k+1 to
     10k+10; bank and `rq4-b09` runs in brackets): day 1: 10 opening + positions 1-55 (50, 5); day 2: 10 opening +
     56-110 (49, 6); day 3: 111-175 (59, 6); day 4: 176-240 (58, 7); day 5: 241-305 (59, 6); day 6: 306-370 (58, 7);
     day 7: 371-400 (27, 3) + the closing 20. Still 360 + 40 + 20 + 20 = 440 calls, 7 to 8 review days (item 9's
     call count and Groq limits are unchanged). The calendar counts runs asked; retries and rate-limit re-sends inside
     an ask use the same Groq limits and are handled by the existing daily-limit stop, as in a single pass (amendment
     3 item 9 already budgets "about 450 with retries" and says a stop at the daily limit is not a failed audit).
   - Step 3's two `reaudit` commands (section 7) are replaced by the sequence command (item 3).
   - **If `rq4-b09` is dropped** (amendment 3 item 3, the post-build gate fails): the sequence is the bank's 360 runs
     in bank order; `review_order.json` says `rq4-b09: excluded (amendment 3 item 3)`; the calendar has 40 fewer calls.
3. **`reaudit` follows the sequence (challenge fix: it cannot today; B2, `canary/cli.py` only).** Today `reaudit`
   takes one batch and reviews its waiting runs in ledger order, so it would review the whole bank before any
   `rq4-b09` run. New mode: `python -m canary.cli reaudit --order eval/results/rq4/review_order.json --role skeptic_d`.
   - It walks the sequence from its first position. Each stretch of one batch (9 bank runs, then 1 `rq4-b09` run) gets one
     `mixer.reaudit` call with `run_ids` = that stretch's runs. Within one batch, `skeptic._waiting` serves runs in
     ledger order, which is that batch's own order (item 1), so the calls follow the sequence. Runs the role already
     answered are skipped, as today. `canary/mixer.py` and `canary/skeptic.py` are not changed. Each such call sends
     Groq requests only for the runs it asks: a cloud role's model list, epoch lookup and unload make no request, and
     each ask's retries and rate-limit re-sends belong to that run (`canary/llm.py:439-444, 727-744, 886-910, 543-562`;
     `canary/skeptic.py:99-101`).
   - It stops the walk at any stop kind (daily limit, identity, access, config), as one pass does. The count of server
     failures in a row carries across calls, so the walk stops at 3 in a row, as one pass would.
   - It adds no sealed read (amendment 3 item 1). Membership comes from `review_order.json`, checked against the
     ledger (the two ranges hold exactly those `ran` entries in that order) and against the 9 : 1 rule rebuilt from
     them. It refuses on any difference and on a batch in `NEVER_LLM_REVIEWED`.
   - **`reaudit --batch rq4-bank-1` and `reaudit --batch rq4-b09` are refused always** (whether or not
     `review_order.json` exists), pointing to `--order`, so a plain per-batch command can never break the order.
   - It prints and logs counts only, with the ceiling lock's labels: answered, failed once (one failure record, no
     reply), failed twice (two or more failure records, no reply), not asked, next position.
   - The writer is `python -m canary.cli review-order --write` (B2). It reads only the ledger ranges and refuses if
     a count differs from 360 and 40 or the file exists. With `rq4-b09` dropped, it writes the bank-only sequence.
   - Tests (fake ledger and client; fast): the calls follow the sequence even when the ledger order across batches
     differs from it; after a daily-limit stop in mid-block, the next command continues at the next unanswered
     position; a run with one failure record, and a run with two, are both asked again by the next command (item 5);
     server failures across a stretch boundary stop at 3 in a row; the `--batch` refusal for both batches, with and
     without `review_order.json`; the other refusals above; a spy shows no sealed read; the once-more pass of item 5
     (only batches with a "failed once" run; asks each of their runs without a reply once; continues after a
     daily-limit stop without asking a run twice; then asks nothing); the writer matches a hand-built sequence (18 + 2 runs), refuses wrong counts and never rewrites; the
     bank-only case.
4. **The RQ4 lock (adds to amendment 3 item 11).** The on-disk list, hashed as bytes, never parsed, gains
   `eval/results/rq4/review_order.json`. `python -m eval.rq4_lock --check` also rebuilds the file's bytes from the
   ledger ranges with the writer's code and fails closed if they differ (B5).
5. **Failed audits: the ceiling rule exactly, as amendment 3 item 6 adopted it (replaces "its batch's command" there
   by "the sequence command"; nothing else changes).**
   - **The rule, quoted.** `docs/plans/cloud_ceiling_check.md:160-165`: "a run with a failure record and no reply is
     asked again each time its batch's command runs. When step 0 shows 0 "not asked yet" for the arm, each batch that
     still has runs "failed once" gets its command exactly once more. After that nothing is asked again: runs still
     without a reply have two or more failure records and count against the reviewer. A reply always replaces earlier
     failures, and the first stored reply stands." Also `:140`: "a run with two or more failure records and no stored
     reply counts against the reviewer (a canary as passed, a clean run as flagged)". Adopted by amendment 3 item 6
     (`docs/plans/mission_4_2_hidden_truth.md:488-492`).
   - **The walk.** Every run without a reply is asked again each time the sequence command runs, whatever its number
     of failure records (as `skeptic._waiting` does today: `canary/skeptic.py:130, 152`). No run is skipped for its
     failure count before the once-more pass.
   - **The once-more pass.** When `rq4_lock --check` shows 0 "not asked yet" for both batches (step 0 of the rule)
     and some run is "failed once", the sequence command runs exactly once more, as
     `reaudit --order ... --once-more` (refused while any position is "not asked yet"). Per batch, as the rule says:
     only a batch that still has a "failed once" run takes part, and in it each run then without a reply is asked
     once, in sequence order. Its list (run
     ID and failure count at its start) is written once to `eval/results/rq4/once_more.json` (run IDs only, no run
     type) at its first call; if a daily-limit, identity or 3-in-a-row stop ends it, the next `--once-more` asks only
     the listed runs whose failure count and reply are unchanged, so no run is asked twice in it and a stop is not an
     ask (amendment 3 item 6: an identity stop is not a failure record). Once every listed run has a reply or one more
     failure record, `--once-more` and the walk refuse to ask anything ("nothing is asked again"); the closing 20
     follow and still end the week (item 7 unchanged).
   - **"Failed twice".** A run with two or more failure records and no reply counts against the reviewer as amendment
     3 item 6 says, once nothing is asked again; before that it is still asked by the next command. The printout keeps
     the ceiling labels (item 3). `eval/rq4.py` refuses until each run has an audit or two or more failure records
     (amendment 3 item 6), and also until `once_more.json` shows its pass complete, if it exists.
   - **How it stays bounded (no new rule).** In one command run a run is asked at most once: it is in one stretch,
     each stretch is one `mixer.reaudit` call, and that call asks each waiting run once (`canary/skeptic.py:219-231,
     245-264`). So a run is asked at most once per command run before the once-more pass, plus at most once in it;
     each ask is at most 3 attempts (`config/models.yaml:80`; `canary/llm.py:886-890`), each at most 2 requests (a
     short 429 waited out, `canary/llm.py:543-562`). Command runs are the week's review sessions (one per session,
     another only after a stop the same day), and the week ends when no position is "not asked yet" and the once-more
     pass is done. **Said plainly:** the rule bounds asks per run by passes, not the number of passes; a long outage
     or many runs that keep failing would lengthen the week (each session re-asks the earlier failed runs first),
     which item 9 already treats as moving the end; a withdrawn model is amendment 3 item 8's stop. As the ceiling
     plan says (`cloud_ceiling_check.md:164-165`), an early-failing run can be asked more often than a late one; the
     order of asking is fixed by item 2 without run type, across both batches, so this cannot favour a type.
6. **Item 8, how RQ4 reports it (replaces its sentence "The review order is the batch's shuffled order, so which
   runs fall in which epoch does not depend on run type").** The review order is the fixed sequence of item 2: each
   batch in its own shuffled order, the two batches interleaved 9 : 1, all built before any review from run order
   only. **Because of this rule, the run-type claim holds across both batches.** Where an epoch change or a day
   boundary falls depends on time and quota, never on run type. Every stretch of the sequence holds `rq4-b09` runs in
   the fixed share (floor(L/10) to ceil(L/10)) and bank runs in their shuffled order. The per-epoch rows of item 8 are
   also given per batch. Item 7's split by review day now has both batches in the same share each day.
   - **Limit, stated (challenge).** A run whose first audit comes from a retry (it "failed once") is answered later
     than its position, and whether a run fails may depend on the run. `eval/rq4.py` reports, per epoch and per batch,
     how many first audits came from a retry (and from the once-more pass) and how many fell out of sequence order
     (counts only). It decides nothing.
7. **Checked against amendment 3, amendments 1 and 2 and the row-8 epoch rules; unchanged.**
   - Amendment 3 item 6: the ceiling rule (item 5 changes only which command it names); the union substitution and
     "an identity stop is not a failure record".
   - Amendment 3 item 7: the sentinel set, the 10 + 10 opening split and the closing pass as the last 20 calls (after
     item 5's once-more pass).
   - Item 4: the kinds, their draws and the bank-only fallback (the fallback changes only the sequence, item 2).
   - Item 3 (b) and (c): unchanged.
   - Item 8: the open-epoch procedure, and e2 calibration from bank runs only, as before (`rq4-b09` runs reviewed in
     e2 calibrate nothing).
   - Item 9: the call count and the Groq limits.
   - `mission_4_3_drift.md` amendment 2: item 12 (1), e1 opens at the opening sentinel, before the first position; item 13's
     "a new cloud epoch asks one run at a time" (`open-epoch` records the server model before the walk resumes);
     item 12 (2) and 7a (ii), both sentinel counts are pass against pass, outside the sequence.
   - Amendments 1 and 2 set nothing about review order.
8. **Build order (adds to amendment 3 item 12).**
   - (B2): the variants-only planner with its one generator and its tests (item 1); `review-order --write`; the
     `reaudit --order` walk with `--once-more`, and the `--batch` refusal for the two batches, with item 3's tests.
   - (B3), after the anchor: `review-order --write`, then `ledger verify`.
   - (B4): `eval/rq4.py` adds item 6's retry, once-more and out-of-order counts and item 5's `once_more.json` check.
   - (B5): `review_order.json` in the lock and its rebuilt-bytes check.
   - (B6): `review_order.json` committed with the locked plan, its `.sha256` and its `.gitattributes` line.
   - `pytest -q` stays under 30 s.

## 15. Amendment 3, correction 2 (2026-11-29, Opus, build-order row 10): B1 simulation inputs
Written and committed before any B1 code, before `rq4-b09` exists and before any review of `rq4-bank-1`. The
student's answers of 2026-11-29 to the eight open inputs of B1 (items 1-8), with two follow-up answers proposed by Claude Code on 2026-11-29 and accepted by the student on 2026-11-30, before any review
(kind B's leftovers, item 3; the specificity case of the sentinel model, item 7). Written from the plans,
`docs/plans/sims/rq4_bank_sim.py` and result files already analysed in 4.1 sitting 1
(`eval/results/rq4_power/design_rerun.json`, `eval/results/ceiling/arm_L_breakdown.json`,
`eval/results/tripwires/test_tripwire-test-1.json`); no sealed plan, `sealed.db`, per-run truth or result of
`rq4-bank-1` or `rq4-b09` was read. Edited in place with it: section 13 item 7's written limit (now points to item 7
here) and item 12's B1 entry (its "done when", item 8). Nothing else in sections 1 to 14 changes except where an item
says "replaces".

1. **Seed 1124** for the whole B1 simulation (settles: no seed was fixed for B1; `sims/rq4_bank_sim.py:89` used 1115
   for the design run, and trap 8, lines 249-250, asks for a new seed). Checked before this was written: 1124 does
   not appear as a number in `PROGRESS.md`, `docs/plans/**` (sims included), `config/*.yaml`, `eval/**` or any
   `data/runs/*/config.yaml` (a text search of 1196 files in all, 1095 of them `data/runs/*/config.yaml`; the four
   digits occur only inside longer decimals in three result JSON files). One `numpy.random.SeedSequence(1124)` is
   spawned into one child per (kind, level, reviewer) cell in a fixed order, so the result does not depend on the
   order or the number of worker processes.
2. **Posterior draws 5000** per estimate (settles the disagreement between `sims/rq4_bank_sim.py:18`, 600, and
   `mission_4_1_trust.md:64`, 5000), so the pass marks are computed the way `eval/rq4.py` will compute them. Banks
   200 and re-splits 100 per bank are unchanged (lines 126 and 145; `sims/rq4_bank_sim.py:18`). Every estimate goes
   through `trust.estimate_from_posteriors` (section 13 item 5). Tests may use small counts; the full run never
   lowers them.
3. **Kind B: layout, sizes, levels and leftovers** (settles line 61, trap 5 at lines 243-245 and the missing clean
   count).
   - **Layout.** A simulated bank's 360 runs are listed class-major (B01 obvious 10, B01 subtle 10, ..., B10 subtle
     10, then the 160 clean runs) and run i sits on base i mod 18, for the 18 bases of `pool-3m.json` (only their
     count is read): an even rotation, 20 runs per base. Per re-split, 9 of the 18 bases are drawn at random for the
     audited half; the other 9 hold the calibration set. A re-split that cannot fill a set is skipped and counted
     (trap 5).
   - **Sizes and levels.** 60 audited runs, 8 calibration canaries per class and **60 clean calibration runs**, at
     A's levels 0, 0.10, 0.30 and 0.50 (line 32; kind A's 0.20 is a comparison for kind C only, line 476).
   - **Leftovers** (60 audited runs give 6 and 18 canaries at 0.10 and 0.30): one each to classes drawn at random
     among **all 10**, B09 included (proposed by Claude Code on 2026-11-29 and accepted by the student on 2026-11-30, before any review), so kind B's mix stays matched in expectation.
     `sims/rq4_bank_sim.py:52`'s rule (never B09) stays for kind C's B09 mixes.
   - **A stated simulation limit.** The real base assignment is in the sealed plan and is not read, and the simulated
     reviewer's rates do not depend on the base. So kind B's simulated marks show only the effect of its smaller sizes
     and of the base-disjoint draw, not a reviewer that differs between experiments, which is what kind B tests on the
     real bank. `power.json` says so.
   - **Fit check, done before any code.** For every kind and level the audited and calibration runs fit inside the
     bank (200 canaries, 20 per class; 160 clean) plus the top-up where the kind uses it. The tightest: A at 0.50 (17
     of 20 per class), C's fallback at 0.20 (20 of 20 B09), D's fallback at 0.30 (10 of 10 B06 subtle) and level 0
     of A and D (160 of 160 clean). Under the layout every half of 9 bases holds at least 9 canaries of each class and
     79 clean runs, so kind B is never short; the count is still kept.
4. **Rates on the 20-variant support; union B06 = 6 of 6** (settles the union's B06-obvious count, which
   `design_rerun.json` does not store).
   - **Derivation.** The union's counts on `real_guard_untested` in `design_rerun.json` (every class 6 of 6 except B06,
     subtle only, 3 of 3, and B09, 1 of 6), plus x of the 3 B06-obvious runs of arm L (`arm_L_breakdown.json`), put
     through 4.1 sitting 1's own arithmetic (posterior means, uniform mix, `se_true @ mix`), reproduce the stored
     `se_mix` of `union_hidden_truth` (0.8125, stored as the float 0.8125000000000001) for x = 3 only; x = 0, 1 and 2
     give 0.775, 0.7875 and 0.8. The same arithmetic on `skeptic_d`'s per-variant counts (`arm_L_breakdown.json`, B06
     0 of 6) reproduces the stored `skeptic_d_hidden_truth` value exactly (a parity check). `power.json` records both
     checks, and `eval/rq4_power.py bank` refuses to run if either fails.
   - **Tripwires** on the 20-variant support: per class `any_flag` of `test_tripwire-test-1.json` (B06 20 of 20, B06
     obvious through rule L1) and its headline specificity 159 of 160, as 4.1 sitting 1 read them.
   - **Which support.** Kinds A to C use the 20-variant rates (lines 71-72); kind D uses the `real_guard_tested` rates
     of `design_rerun.json` (17 variants, line 77). In every kind a simulated bank's true recall of a class is the
     posterior mean Beta(1 + caught, 1 + missed) of the measured counts (`design_rerun.json`, `settings.true_rate`),
     shared by the class's variants.
5. **Kind D: leftovers and calibration** (settles line 77's "evenly from the 17 supported variants"). Each variant
   gets floor(n / 17) audited canaries and the rest go one each to variants drawn at random: `sims/rq4_bank_sim.py:52`'s
   rule per variant (D's support has no B09, so all 17 can draw). Calibration: 12 per supported class with the top-up,
   8 in the fallback (section 13 item 4), drawn at random from the class's supported variants, and 60 clean runs (line
   29). **Said plainly (challenge):** the fallback's 8 per class is below 4.1's minimum calibration (12 per supported
   class, `mission_4_1_trust.md:188`), so a real gate would say "closed" there; kind D's gate measure in the fallback
   is `trust.estimate`'s gate figure only (section 13 item 6) and is labelled so.
6. **The 0.97 cap** (lines 160-161) applies to kinds A, B and D: each cover pass mark is min(0.97, the 5th percentile
   across banks). Kind C keeps its relational marks (line 132). The mean-error mark (within 0.05, line 131) and the
   gate mark (at most 10%, line 133) are fixed and are not simulated.
7. **The sentinel miss model, exactly (replaces the model and figures of section 13 item 7's "Written limit").**
   - **Model.** 20 runs, 10 of them buggy (8 and 12 in brackets), since `ceiling-ext` is 40 canaries of 80. A base
     flip rate r, shared by the 20 runs, is drawn from Beta(2, 20) (baseline 1 change in 20). At the opening a buggy run
     is flagged with probability 0.77 and a clean run passed with probability 0.98 (4.3's assumed rates). Given r the
     runs are independent, and at the closing a run differs from its opening verdict with probability r, except that a
     drift also flips a buggy run flagged at the opening with probability d = (recall before - recall after) / recall
     before, and a clean run passed at the opening with probability (specificity before - specificity after) /
     specificity before (the same relative reading, proposed by Claude Code on 2026-11-29 and accepted by the student on 2026-11-30, before any review). A drift flip and a base flip combine as "or":
     1 - (1 - r)(1 - d). The count of differences is integrated over Beta(2, 20) by adaptive quadrature, exact to
     numerical precision (no repetitions, no seed).
   - **Drift sizes:** recall 0.77 to 0.60 (the plan's size), to 0.30, to 0 (passes everything), and specificity 0.98
     to 0.90.
   - **The fire rules do not change.** The campaign rule fires at 6 or more of 20 (`drift.limit(20, 1, 20, 0.05)`;
     false fire 0.040, Beta-binomial(20, 2, 20)); the RQ4 report rule at more than 3 of 20.
   - **In `power.json`:** the exact miss rate of the 6-or-more rule at each drift size, with the brackets, beside the
     2026-11-24 written figures, 0.88 (0.86-0.91), 0.48 (0.32-0.65), 0.06 (0.02-0.20) and 0.94 (0.93-0.94); the
     false-fire rate of both rules; and the more-than-3 rule's miss rates, for information.
   - **Why they differ.** The 2026-11-24 one-off script was not saved, and its words leave open whether the drop is
     absolute or relative and how a drift flip combines with a base flip; none of four exact readings reproduced all
     four figures (checked 2026-11-29 before this correction). The values in `power.json` are the ones the locked plan
     uses (section 13 item 11); a difference from the written figures changes neither rule.
8. **B1 done when** (added to section 13 item 12): `python -m eval.rq4_power bank` writes
   `eval/results/rq4/power.json` with every item-5 field; two runs with the same seed give identical bytes; both lock
   checks OK; `pytest -q` under 30 s; `pytest -m slow` 0 failed.
9. **What `power.json` holds** (section 13 item 5, made exact): the seed, draws, banks and re-splits; every input
   with the plan line that fixes it; per kind, level and reviewer (union, `skeptic_d`, tripwires): cover per bank
   (mean and 5th percentile across banks), the cover pass mark (item 6), the mean error of the pooled estimate and
   its share within 0.10, how often the worst-class bound holds (mean and 5th percentile across banks) and its median
   upper end, the share of re-splits where the gate opens with true contamination above tau 0.10 (line 494) and the
   true contamination when it opens, and the skipped re-splits; kind A at 0.20 (comparison only); kinds C and D with
   the top-up and in the section 13 item 4 fallback (the fallback cover); the B06 checks (item 4); the kind B layout
   limit (item 3); the sentinel numbers (item 7). It holds no time stamp and no run time, so the same seed gives the
   same bytes. Its rows are simulated expectations, not results: kind C's registered prediction is judged on the real
   bank only.
10. **Checked against amendment 3, correction 1, `mission_4_1_trust.md` and `sims/rq4_bank_sim.py`; unchanged:**
    section 13 item 4's kinds, draws and fallback; correction 1 (review order only; B1 reads and changes no order);
    4.1's estimator, its 90th-percentile gate figure and its minimum calibration; `rq4_bank_sim.py`'s banks,
    re-splits, B09 shares and its leftover rule for kind C. Only its seed (item 1), its draws (item 2) and its
    estimator (section 13 item 5) are replaced. `eval/rq4_power.py`'s design re-run of 4.1 sitting 1
    (`python -m eval.rq4_power`, which reads the ledger and the sealed table through `canary.trust`) is kept as it is
    and is not run in B1; the bank simulation is a new `bank` subcommand that opens no ledger and no sealed table.

## 16. Amendment 3, correction 3 (2026-11-30): B2 details
Written and committed before any B2 code, before `rq4-b09` exists and before any review of `rq4-bank-1`. The
student's answers of 2026-11-30 to the open points of the row-10 B2 Part 0 report. **Attribution:** items 1-3 and 5-9
(O1-O3, O5-O8 and the `open-epoch` readings) were proposed by Claude Code on 2026-11-30 and accepted by the student on
2026-11-30; item 3's write-once rule and item 4 (the pre-build check and the drop rule) were added by the student on
2026-11-30; all before any review and before `rq4-b09` exists. To write it, no sealed plan, `sealed.db` or per-run
truth was read (the Part 0 report read ledger counts and `pool-3m.json` only). Nothing in sections 1 to 15 changes
except where an item says "settles" or "adds", and the wording of section 15 item 1 (item 10).

1. **The sentinel's pass label and per-call limit (O1; settles section 13 item 7, lines 500-504).**
   `rescore --sample` gets `--pass opening|closing` and `--limit N`. N counts runs asked per command call, per role;
   a failed call is not stored and is asked again, as today. The records go to
   `data/rescore/ceiling-ext.sentinel-opening.jsonl` and `data/rescore/ceiling-ext.sentinel-closing.jsonl`, each
   record carrying `"pass"`. The new code never reads or writes `data/rescore/ceiling-ext.repeat.jsonl` (the
   2026-11-12 repeat pass, which `eval/ceiling.py:310` reads for arm L). Order: `skeptic.rescore`'s existing order
   (sorted by run ID).
2. **`review-order --write` when `rq4-b09` is dropped (O2; settles section 14 item 2, lines 658-659, and item 3,
   lines 679-680).** `review-order --write --b09-excluded` writes the bank-only file with `rq4-b09: excluded
   (amendment 3 item 3)`, and still checks that exactly 40 `ran` entries follow `--after N` (item 6).
3. **The gate output (O3; settles section 13 item 3 (b), lines 460-462, and item 11, line 576).** The post-build gate
   writes `eval/results/rq4/b09_gate.json`, aggregate only (AUC values, intervals, counts), written once (refused if
   it exists). The dry check prints only and writes nothing.
4. **The seed collision check runs twice (O4; settles section 13 item 2, lines 439-440, and item 12, lines 592-594;
   adds to item 3's "If (b) fails", lines 471-474).**
   - **Pre-build:** from the in-memory plan, every planned slot and every fallback attempt the build could use. Any
     match: stop before the build; nothing is built or written (as a dry fail).
   - **Post-build:** `rq4-b09`'s 40 run configs against every other `data/runs/*/config.yaml` (`rq4-b09`'s own
     excluded). Any match: **`rq4-b09` is dropped as a whole** and kinds C and D use the section 13 item 4 bank-only
     fallback, exactly as when the post-build gate fails (no new amendment needed).
   - Both read only the seeds block of each `config.yaml` and print counts only; each exits 1 on a match.
   - So B3's order (item 12) becomes: dry gate, pre-build collision check, build, post-build gate, post-build
     collision check, then the rest as listed.
5. **Two readings of the once-more rule (O5; settles section 14 item 5, lines 704-714).**
   - (a) Once no position is "not asked yet", a plain `reaudit --order` asks nothing and points to `--once-more` (or
     says "nothing is asked again" if no run is "failed once"). Otherwise it would be a further pass, and the ceiling
     rule allows "exactly once more".
   - (b) Once `eval/results/rq4/once_more.json` exists, a plain `reaudit --order` asks nothing; only `--once-more`
     continues.
6. **The `rq4-b09` start (O6; settles section 13 item 3 (b), lines 453-454, and section 14 item 1, lines 618-619).**
   `calibrate --variants` prints `Ledger length before the build: N` before the first slot. The gate, the collision
   check and `review-order` take `--after N`, and each refuses unless exactly 40 `ran` entries follow N.
7. **Runs without results (O7; settles section 13 item 3 (b) and section 14 item 3, lines 677-678).** The Part 0
   report counted 3 of the bank's 360 `ran` entries without results (no run ID printed). The gate measures only runs
   with results and prints how many it left out. The walk labels runs without results "crashed" (a label of the
   ceiling lock's printout), and the first walk sends them to the graveyard through `skeptic.audit_pending`, the
   existing ledger write. **Note for B4:** how `eval/rq4.py` treats bank runs without results is fixed in B4, before
   the lock.
8. **The walk's printout (O8; settles section 14 item 3, line 677).** "Counts only" holds for the walk's own lines.
   `mixer.reaudit`'s own progress lines (`canary/mixer.py:395-398`) print and log each audit's verdict, as in every
   `reaudit` so far; `mixer.py` is frozen, so this is accepted as existing behaviour and the walk's docstring says so.
9. **`open-epoch`'s refusals, read exactly (settles section 13 item 8, lines 525-528).** The "last identity line" is
   the last line of `data/drift/identity.jsonl`. It must have role `skeptic_d`, epoch = the role's current epoch, why =
   "the server model differs", expected = the current epoch's `model_identity`, and a non-empty seen value equal to
   `--server-model`. `--reason` must not be empty.
10. **Wording of section 15 item 1 (line 778).** "1196 files" meant 1196 files searched in all, 1095 of them
    `data/runs/*/config.yaml`; the wording there is fixed and nothing else changes.

## 17. Amendment 3, correction 4 (2026-12-01): an interrupted rq4-b09 build and a closed range
Written and committed before any code for it, before `rq4-b09` exists and before any review of `rq4-bank-1`. **Attribution:** items 1-7 were proposed by Claude Code on 2026-12-01 in the row-10 B2 /challenge (its A1 = items 1-4, A2 = items 5-7) and accepted by the student on 2026-12-01; item 6's rule that the recorded last seq is rebuilt from the ledger and never trusted was added by the student on 2026-12-01. To write it, no sealed plan, `sealed.db` or per-run truth was read. Nothing in sections 1 to 16 changes except where an item says "settles" or "changes".

1. **Finishing an interrupted build (settles section 16 item 6).** An interrupted `rq4-b09` build is finished only with the existing resume, `python -m canary.cli calibrate --batch rq4-b09 --resume --no-audit`, as often as needed, with no other command that writes a `ran` entry in between. N stays the length printed by `calibrate --variants` before slot 0. If N was not recorded, it is the seq of the last ledger entry before the campaign.log line "batch rq4-b09: 40 slots, 40 to run (no audit)" (by time), checked read-only before B3 continues.
2. **Run folders without a `ran` entry (changes section 16 item 4, post-build check only).** A folder under `data/runs/` that has no `ran` entry in the ledger is not a run of any batch. The post-build collision check, and `review-order`'s collision recheck (challenge fix F1), leave such folders out of the comparison and print their count, and the count of them whose seed list equals an `rq4-b09` run's (counts only). A match with such a folder does not drop `rq4-b09`. The pre-build check is unchanged: it still compares against every `config.yaml`.
3. **When the build cannot reach exactly 40 (changes section 16 items 2 and 6).** If the build cannot reach exactly 40 `ran` entries after N (a slot that no base fits, or another `ran` entry written after N), `rq4-b09` is dropped as a whole, as when the post-build gate fails (section 13 item 3): its runs stay in the ledger, are never reviewed and are listed as excluded; kinds C and D use the section 13 item 4 bank-only fallback. `review-order --write --after N --b09-excluded` then accepts a count other than 40 after N as a reason for the drop (besides a failed gate or a collision match), prints the count, and records the excluded range (item 5).
4. **For B4.** `eval/rq4.py`'s membership check counts only runs with a `ran` entry; a sealed row without one (an interrupted slot) is listed by count as "interrupted, never a run".
5. **A closed range for `rq4-b09` (changes the contents of `review_order.json`, correction 1 item 2).** When `review-order --write` runs, `rq4-b09`'s range is closed: from ledger seq N+1 to the seq of its 40th `ran` entry after N (with `--b09-excluded`: to the seq of the last `ran` entry present then). `review_order.json` records `ranges.rq4-b09.ledger_seq` = [N+1, last] and its `ran` count, next to `after_ledger_length` N.
6. **Every later membership check uses the closed ranges (changes section 13 item 3 (b) and section 14 item 3 for the review week).** From then on, every membership check (the `reaudit --order` walk now, `eval/rq4.py` in B4, and `rq4_lock --check`'s rebuild of `review_order.json` in B5) uses the two closed ranges: exactly 360 `ran` entries at seq 3593-4672, and the recorded count at [N+1, last]. The recorded last is never trusted: each check rebuilds it from the ledger (with 40: the seq of the 40th `ran` entry after N; when excluded: the seq of the last `ran` entry in [N+1, last], with exactly the recorded count in that range) and refuses if it differs. `ran` entries written after last (for example row 15's runs in the review week) do not affect these checks.
7. **The B3 commands keep "exactly 40 after N".** `b09-gate --after N`, `seed-collision --after N` and `review-order --write --after N` keep the open-ended "exactly 40 `ran` entries after N" (with item 3's exception for `--b09-excluded`), because they run before any other `ran` entry may be written. From the start of the build until `review-order --write`, no other command may write a `ran` entry.

## 18. Amendment 3, correction 5 (2026-12-02): two edge cases of correction 4
Written and committed before any code for it, before `rq4-b09` exists and before any review of `rq4-bank-1`. **Attribution:** items 1 and 2 were proposed by Claude Code on 2026-12-02 in the /challenge of the correction 4 build (its STOP S1 and S2) and accepted by the student on 2026-12-02; item 1's explicit flag `--no-b09-runs` was added by the student on 2026-12-02. To write it, no sealed plan, `sealed.db` or per-run truth was read. Nothing in sections 1 to 17 changes except where an item says "settles" or "changes".

1. **No `ran` entry after N (settles a case of section 17 items 3 and 5).** If no `ran` entry follows N, `review-order --write --after N --b09-excluded` is refused, and N is first checked read-only against PROGRESS.md and campaign.log (section 17 item 1). If N is right and the build wrote no run, `rq4-b09` is dropped with `review-order --write --after N --b09-excluded --no-b09-runs`. `--no-b09-runs` is accepted only together with `--b09-excluded` and only when no `ran` entry follows N; otherwise it is refused. The file then records `ranges.rq4-b09` = {`after_ledger_length`: N, `ledger_seq`: null, `ran`: 0}, and the order is bank-only. Every later check requires that no `rq4-b09` position is in the order, that `ran` is 0 and that `ledger_seq` is null; kinds C and D use the section 13 item 4 bank-only fallback.
2. **A folder without a `ran` entry that cannot be read (changes section 17 item 2).** A folder without a `ran` entry whose `config.yaml` is empty or not in codegen's form is counted as "left out, unreadable" and not compared; its count is printed beside section 17 item 2's two counts (counts only). A folder with a `ran` entry whose `config.yaml` is missing or not readable still refuses the check. The pre-build check is unchanged.
