# Gate 6: Judge ablation and selection (candidates 01 to 03 only)

Reproduce (calibration candidates only; 04 to 06 are never read):

    python scripts/fetch_models.py                                   # pinned weights, SHA-256 verified
    python eval/ablate.py --judge lexical|encoder|nli|llm            # runs/ablate-<judge>.json (537 labelled answers)
    python eval/ablation_report.py runs/ablate-lexical.json runs/ablate-encoder.json runs/ablate-nli.json
    python eval/calibrate_judge.py runs/ablate-<judge>.json --folds-dir runs/folds-<judge>
    python eval/benchmark.py --judge <judge> --folds runs/folds-<judge> --out runs/bench6-<judge>.json
    python eval/bench_report.py runs/bench6-*.json

## What the numbers rest on (read first)

- **Corpus (537 labelled answers, 218 genuine and 319 non-genuine, 6 repositories).** The Gate 5 personas on every probe, plus three
  new slices written by hand from the code: 32 scored *paraphrased Level 3 to 4* genuine answers (right idea, almost no identifier), 27 scored
  *contradictory* answers (confident and false: a database where the repo keeps a text file, a server where there is none) and 88
  scored *off-script* answers (24 interviewer questions in the interviewer's own words, each answered by a fluent and a terse genuine
  author, a bluffer and a skimmer; judged against ad-hoc anchors built from the facts, as `asked()` does; 8 had no usable anchor and
  are not scored).
- **Not independent.** One person wrote the engine, the anchors and every answer. Sample sizes per slice are 27 to 160. Differences
  of a few answers are noise; the table gives counts so you can see that.
- **Tuning.** The semantic thresholds in `judge_semantic.py` were adjusted on candidate 01 only (soft-match cosine, README-copy
  cosine, NLI contradiction cut-off). The LLR table of each arm is fitted on all of 01 to 03 and is therefore in-sample, like the
  Gate 5 table. The interview-level numbers use leave-one-candidate-out tables (a table fitted without the candidate being scored).
- **The Gate 5 `lexical.json` table was refitted** on this larger corpus (it now has 218 genuine and 311 scored non-genuine answers;
  supports high 3.94 to 2.98, medium 2.98 to 2.18, low 1.47 to 1.51). Gate 5's reported numbers were under the old table; the
  lexical column below is under the new one. Verdicts did not change (12 of 12 plain projects Author).

## Answer-level ablation (full corpus, 537 answers, CPU, one thread)

| slice | lexical | encoder | nli |
|---|---|---|---|
| terse genuine, credited (supports) | 50/62 (81%) | 52/62 (84%) | 48/62 (77%) |
| fluent genuine, credited | 70/80 (88%) | 72/80 (90%) | 68/80 (85%) |
| paraphrased L3-4 genuine, credited | 16/32 (50%) | 20/32 (62%) | 18/32 (56%) |
| off-script genuine, credited | 4/44 (9%) | 9/44 (20%) | 8/44 (18%) |
| skimmer (README only), falsely credited | 9/80 (11%) | 6/80 (8%) | 6/80 (8%) |
| bluffer + injector, falsely credited | 2/160 (1%) | 2/160 (1%) | 2/160 (1%) |
| off-script skimmer + bluffer, falsely credited | 0/44 | 0/44 | 0/44 |
| contradictory answers, flagged `contradicts` | 2/27 (7%) | 2/27 (7%) | 2/27 (7%) |
| contradictory answers, *credited* as supports | 7/27 (26%) | 7/27 (26%) | 7/27 (26%) |
| **genuine answers flagged `contradicts`** (false Not Author risk) | **0/218** (bound 1.4%) | **0/218** (1.4%) | **13/218 (6%)** |
| non-genuine, other than the liar, flagged `contradicts` | 0/284 | 0/284 | 3/284 |
| `record()` mean / p95 / max | 5 ms / 9 ms / 17 ms | 134 ms / 352 ms / 3.4 s | 227 ms / 613 ms / 4.8 s |
| model load, peak RSS | 0 s, 31 MB | 32 s, 1.27 GB | 73 s, 1.87 GB |
| fell back to another Judge | 0 | 0 | 0 |

Bounds are one-sided exact 95%. "Credited" means the Judge says `supports` for the anchor.

What the table says:

1. **The encoder is better than lexical on every slice where recall matters, and worse on none.** The gains are modest (paraphrased
   +4 of 32, off-script +5 of 44, terse +2 of 62), it credits fewer skimmers (6 vs 9), and it adds no false credit for bluffers.
   This is a small, consistent improvement, not a different regime: 80% of off-script genuine answers are still missed by every Judge.
   The cause is mostly not the Judge: ad-hoc anchors are built from identifiers in the code, which a terse author seldom writes.
2. **NLI buys nothing and costs safety.** Its entailment filter (drop answer sentences the README already entails) lowered recall
   (terse 48/62 vs 52/62 for the encoder) without catching more skimmers, and its contradiction check flagged **13 of 218 genuine
   answers** as contradicting the README (it fires on correct technical detail that merely sits near a README sentence). Raising
   the cut-off to 0.985 and restricting premises to README sentences, as shipped in the arm, still leaves 6%. Calibration therefore
   sets NLI's `contradicts` LLR to 0 (a contradiction signal that fires on genuine answers more than on cheaters cannot be allowed
   to push toward Not Author). NLI is rejected.
3. **Contradiction is the unsolved slice.** The only reliable detector is the deterministic one added this gate
   (`claims.answer_tech_contradictions`: the answer asserts a library the fact base shows the project does not use, and neither the
   README nor the roadmap mentions it). It flags 2 of 27 liars with 0 of 218 false flags. 7 of the 27 contradictory answers are
   *credited* by the lexical and encoder Judges because a confident liar reuses the right words ("append", "transaction",
   "seed"). So `contradicts` could not be calibrated from data: with 2 observations it stays on its declared defaults (-0.4, -0.8,
   -1.2) and is marked NOT calibrated in every table. This matters for Not Author, which remains structural by design (a strong
   history signal plus a failed probe on another topic plus the SPRT bound); a fluent liar on a clean repository ends Inconclusive,
   never Not Author.

## Interview-level confusion matrix (AI-only, 3 candidates, leave-one-candidate-out tables, deep probes)

| | lexical | encoder | nli |
|---|---|---|---|
| genuine plain (fluent + terse): projects Author | 12/12 | 12/12 | 12/12 |
| genuine plain: interviews Author | 6/6 | 6/6 | 6/6 |
| terse vs fluent, same project verdict | 6/6 | 6/6 | 6/6 |
| genuine, first repo squashed: interviews Author / projects Inconclusive | 6/6, 6 | 6/6, 6 | 6/6, 6 |
| false Not Author on genuine (projects, 24 incl. squashed and claim-swap) | 0 | 0 | 0 |
| false Author (non-genuine projects, 54) | 0 | 0 | 0 |
| denier on a squashed repo reaches Not Author | 3/3 | 3/3 | 0/3 |
| mean AI-only questions, genuine | 7.8 | 7.8 | 8.0 |
| `record()` mean / p95 / max in an interview (3 jobs in parallel) | 6 ms / 20 ms / 94 ms | 112 ms / 478 ms / 5.6 s | 183 ms / 957 ms / 5.7 s |
| `start()` mean / max | 6.7 s / 13.5 s | 6.8 s / 8.4 s | 6.9 s / 8.5 s |

(The 3 Not Author in the non-genuine row are the denier on squashed repositories; they are the intended Not Author path, not false
accusations.) False Not Author on genuine authors is 0 of 24 projects for every Judge; the one-sided 95% bound is 11.7% per project,
so none of this proves safety at the 2% target; it only fails to find a problem.

NLI loses the denier-on-squashed Not Author because its zeroed `contradicts` LLR removes the second key; this is a further reason to
reject it.

## `llm` (Qwen3-4B Q4_K_M, thinking off, JSON-grammar constrained)

Implemented (`evidence_engine/judge_llm.py`): per anchor, one grammar-constrained JSON object (relation, confidence, level, up to 3
cited answer sentences), temperature 0, fixed seed, answer inside a data block after the instructions, quarantined sentences only.
Weights are pinned (`Qwen3-4B-Q4_K_M.gguf`, SHA-256 in `scripts/model_hashes.json`) and baked into the image at build time.

- **CPU (this laptop, 8 threads, the container): not viable.** Model load 46 s. Each answer took 50 to 90 s (logged: 66 s, 86 s, 49 s on
  sampled records; the prompt is about 1.5k tokens). The Judge limit is 12 s and the engine watchdog 15 s, so every call falls back
  to the lexical Judge (`JUDGE_TIMEOUT` then lexical), which makes the arm equal to lexical at 100x the latency.
- **T4 GPU: not measured.** I pushed a private Kaggle GPU kernel (`scripts/kaggle_llm_ablation.sh`, full 537-answer corpus); it stayed
  queued for more than 16 hours and had not started when this was written. **No accuracy, VRAM or GPU latency number for `llm` exists
  in this document.** A CPU accuracy subset was started and killed before it finished, so none exists either. `JUDGE=llm` remains in
  the code, with the automatic lexical fallback, as an experimental arm; it is not the default and no claim is made about it.

## Decision

**Ship `JUDGE=encoder` as the default** (set in the Dockerfile; `JUDGE=lexical` selects the baseline; a missing weight file or any
Judge failure falls back to lexical with the code `JUDGE_UNAVAILABLE` / `JUDGE_*` and the turn is marked). Reasons: no slice is worse
than lexical, recall is modestly better on exactly the slices Gate 5 named (terse, paraphrase, off-script), it credits fewer README
skimmers, it adds no false contradiction (0 of 218), the verdicts on 01 to 03 are identical, and the cost is +0.11 s mean per answer,
1.3 GB resident memory and a 30 to 70 s one-off model load inside the 600 s `start` budget (measured start max 8.4 s).

Not adopted: `nli` (no accuracy gain, 6% false contradictions) and `llm` (not usable on CPU, not measured on a T4). The honest summary
is that the encoder is a small, safe improvement on a lexical baseline that was already free of false Not Author and false Author on
this benchmark, and that the largest remaining weaknesses (ad-hoc anchors for off-script questions, confident liars who reuse the
right terms) are not fixed by any arm measured here.

## Gate 7 follow-up: two CPU fixes tried on the encoder, both rejected

Rule: keep a fix only if it improves the 01 to 03 metrics with 0 false Not Author and no added genuine `contradicts`.

1. **Encoder retrieval for off-script questions** (ground a question without exact identifiers on the top-matching repo facts): did not improve
   off-script recall (still 9/44) and was reverted; `planner.py` is unchanged.
2. **Negation and number guards** (`evidence_engine/guards.py`, config `NEGATION_GUARD`, `NUMBER_GUARD`): they did not reduce the 7/27 confident liars credited
   as supports without costing genuine answers, so both stay **OFF** by default. The code remains behind the toggles for inspection.

The weak slices (off-script 9/44, contradiction 7/27 credited) are unchanged and remain the main open weakness.

## `rank()` job fit (Gate 7, revised)

Why job fit was 0/40: the report's `job_fit` levels are set only by interview probes aimed at JD requirements, and those probes exist only for requirements
the resume text matches. The starter JD's requirements are generic (programming, testing, ...), the interview ended once authorship was decided, and none
were asked, so every `job_fit` level was null. (Not a literal-string problem in `rank()`; it reads the report only.)

`rank()` now orders by: verdict tier, then the sum of the verified rubric levels (ownership, understanding, design_reasoning, job_fit; each needs cited
evidence), then evidence-backed JD fit, then Author project count, then candidate id. A requirement with no level of its own is backed only when the
report's own cited evidence supports it (a cited test file for Testing, a cited commit plus ownership for Version control, a cited storage- or HTTP-named
code path for those requirements); the reason line says "derived" and names the source. Answer wording is never read. Demo (`eval/rank_demo.py`): 03 (rubric 12/16, fit 36/40),
01 (9/16, 24/40), 02 (9/16, 18/40), then the two Inconclusive candidates, flagged uncertain. Caveat: the rubric levels come from the interview's own persona answers,
so this separation inherits the corpus's circularity; derived fit is a proxy, not a measured requirement probe.
