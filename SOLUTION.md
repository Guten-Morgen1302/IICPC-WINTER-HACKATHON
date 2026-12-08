# SOLUTION: Evidence Engine, a deterministic AI interviewer

PS3 "AI Interviewer", IICPC Winter Hackathon 2026. One participant. The interviewer is a local, offline, CPU-only program. A small sentence-encoder model reads answers and returns only typed signals over evidence IDs. Every verdict, level, ranking and quote comes from deterministic code over those signals and over facts read from the repositories.

**Length note (limit 2,500 words, hard limit 5,000):** this file is longer than 2,500 words because it holds the tables the problem statement asks for (every heuristic with its threshold and source, the Judge ablation, the latency report) and a full list of where the system fails, plus the bonus pipeline. Most of the words are table cells.

## 1. Run it

```bash
docker build -t submission .
cd starter-kit
python3 -m harness run --docker-image submission --candidate candidates/candidate_01 \
  --mode copilot --script examples/scripts/demo_script.json --out ../runs/demo
python3 -m harness repro --docker-image submission --script examples/scripts/demo_script.json --out ../runs/repro
```

No network is needed at run time (weights are pinned and baked into the image at build time; `HF_HUB_OFFLINE=1`, `TRANSFORMERS_OFFLINE=1`). `JUDGE=encoder` is the default; `JUDGE=lexical` selects the model-free baseline. If the weights or libraries are missing the engine falls back to the lexical judge and records `JUDGE_UNAVAILABLE`. `scripts/gate.sh N` runs build, smoke, 12 interviews, rank and repro on the built image; `scripts/repro-all.sh` runs `repro` for every sample candidate in both modes; `scripts/test-in-docker.sh` runs the whole pytest suite inside the pinned image.

## 2. Architecture

The judgment path is a straight line. Only the Judge stage may use a model, and it can emit only typed signals.

```
 resume + JD + repos + build logs
              |
              v
 +--------------------------+
 | Fact Base                |  files, languages, symbols, imports,
 | (read-only git sandbox)  |  manifests, tests, build logs,
 +--------------------------+  history, blame
              |
              v
 +--------------------------+
 | Evidence ID Registry     |  every fact -> exact line range,
 |                          |  full commit id or log quote
 +--------------------------+
              |
              v
 +--------------------------+
 | PII scrub + Forensics    |  scrubbed resume, fairness_canary,
 |                          |  R / C / info signals
 +--------------------------+
              |
              v
 +--------------------------+
 | Probe generator          |  anchored probes, lookup resistance,
 | + planner                |  10-question budget
 +--------------------------+
              |
     answers  v
 +--------------------------+
 | Pluggable Judge          |  encoder (default) | lexical
 | typed signals only       |  validated; wrapper falls back
 +--------------------------+  to lexical on any failure
              |
              v
 +--------------------------+
 | Wald SPRT + verdict      |  A = 1.877, B = -3.750
 | rules                    |  two-key Not Author lock
 +--------------------------+
              |
              v
 +--------------------------+
 | Report (notes, report)   |  verdict, levels, cited evidence
 +--------------------------+
              |  final reports + JD only
              v
 +--------------------------+
 | rank()                   |  fresh object, no model, no network
 +--------------------------+
```

Stages and where they live: `factbase.py`, `gitio.py`, `langs.py`, `manifests.py`, `buildlog.py` (fact base); `registry.py` (evidence IDs); `pii.py`, `forensics.py`, `claims.py` (scrub and signals); `probes.py`, `planner.py` (probes); `judge.py`, `judge_semantic.py`, `models.py` (Judge); `sprt.py`, `interview.py` (SPRT, verdicts, report); `rank.py`; `adapter.py`, `engine.py` (the harness protocol, seven methods). Design rationale and the full gate history are in `docs/designs/ps3-evidence-engine.md`; interview mechanics in `docs/interview.md`.

### 2.1 The Judge interface

`Judge.assess(ctx)` returns `{anchor_id, relation (supports | contradicts | absent | off_topic), level_hint 1..4 or null, cited_answer_span_ids, cited_fact_ids, confidence_bucket (low | medium | high)}` per anchor, plus an optional follow-up hint. No free text, no verdict, no score, no raw float. `validate_result` keeps a signal only if its anchor is in the context, its enums are valid and its cited IDs exist; unknown IDs are dropped and counted (`UNKNOWN_EVIDENCE_ID`), and more than 2 dropped IDs invalidate the output. An exception, a 12 s timeout, invalid output, an empty result or a refusal falls back to the lexical judge for that turn and is recorded. A different judge is a new class and a line in `get_judge`; a test runs a whole interview with a different judge and no other change.

### 2.2 Verdict rules (`sprt.py`)

- Likelihood ratios come from a table fitted per judge and per (relation, confidence) cell (`evidence_engine/calibration/<judge>.json`); `absent` and `off_topic` are clamped at -0.5; the highest-magnitude value counts per anchor, halved when two or more probes hit the anchor; per anchor +/-1.5, per area +/-3, prior +/-1.5.
- **Author**: sum >= A (A + 1.0 for a project flagged `LOW_PROBE_QUALITY`), a credited understanding level of at least 2, and no strong history or claim signal on the project.
- **Not Author** is a two-key lock, a code-level invariant checked by a 3000-case property test: a strong history signal (or two strong claim contradictions of different claims) AND a failed probe on a topic different from every deciding signal's topic AND sum <= B - 0.5. An admission alone, with a clean history, is deliberately not enough.
- Everything else is Inconclusive. Fewer than 2 answered probes is always Inconclusive. The top-level verdict is Author if at least one project is Author and none is Not Author, Not Author in the mirror case, otherwise Inconclusive.

### 2.3 `rank()` (`rank.py`)

Input: the final reports and the job description. It runs on a fresh object with no interview state, no model and no network, and gives the same order for the same reports in any input order. Order, lexicographic:

1. verdict tier from the report: Author, then Inconclusive, then Not Author;
2. sum of the verified rubric levels (ownership, understanding, design reasoning, job fit), each counted only when it cites an answer, code span or commit;
3. evidence-backed job fit over the JD requirements (Must have weighs 2, Nice to have 1). A requirement counts when its own `job_fit` entry has a level and cites evidence other than the JD line; otherwise it counts only when the report's cited evidence supports it (a cited test file for Testing, a cited commit plus an ownership level for Version control, a cited storage- or HTTP-named code path for those requirements). Such entries are labelled "derived" in the reason. Answer wording is never read;
4. number of projects with verdict Author, then fewer Not Author;
5. candidate id, only to break exact ties.

Every reason is one line built from the report's own fields. An Inconclusive candidate is always labelled uncertain, and when more than one Inconclusive candidate is ordered the line says the order among them is uncertain. A malformed report ranks last as Inconclusive; no exception escapes. Demo (`eval/rank_demo.py`, candidates 01 to 03 plus a bluffer and a skimmer on 01 and 02's repositories): 03 (rubric 12/16, job fit 36/40), 01 (9/16, 24/40), 02 (9/16, 18/40), then the two Inconclusive candidates (0/16, flagged uncertain).

## 3. Engineering and security highlights

| Item | What it does | Where / how it was checked |
|---|---|---|
| Hostile-repository isolation | Every git command runs against a throwaway bare git dir with none of the candidate's `.git/config`, hooks or attributes; only the objects are borrowed (alternates). `git blame` runs a `textconv` program named in a repository's own config, so blame runs only inside this sandbox. `core.hooksPath=/dev/null`, `core.fsmonitor=false`, `protocol.allow=never`. | `evidence_engine/gitio.py`; `test_hostile_repo_config_hooks_and_attributes_do_not_run` |
| No candidate code is run | Blobs come from `ls-tree` and `cat-file` only; no working-tree path is resolved. Every git call has a timeout and a streaming output cap; scans have counter caps (`BUDGET_HIT:<name>`). | `gitio.py`, `config.py`, limits and fuzz tests |
| Injection policy toggle | `EVIDENCE_INJECTION_POLICY`: `zero_weight` (default: flag only, effect 0) or `negative` (effect -1: an Author with a flagged answer becomes Inconclusive, never a raise). Claim statuses, signals and relevance order are identical under both policies; the override is recorded in `heuristics`. | `docs/signals.md`; tests |
| 15 s watchdog | `suggest`, `asked`, `record`, `notes` and `report` each run in a worker thread with a 15 s watchdog; on a fire the caller gets a valid minimal reply with `WATCHDOG_FIRED`. The abandoned worker changes state only inside the engine lock after checking its token, so it cannot commit late. The Judge gets only the time left in the call (12 s limit). | `adapter.py`, `docs/interview.md` |
| Determinism | No model on the verdict path; all output iteration is sorted; one torch thread; work bounded by counters. Tests re-run the pipeline in subprocesses under different `PYTHONHASHSEED` values; the Dockerfile does not pin `PYTHONHASHSEED`, the code is written not to depend on it. `repro` replays one script twice and compares replies. | `tests/test_factbase.py`, `test_gate3.py`, `test_gate4.py`; `scripts/repro-all.sh`: **12 of 12 identical** on the final commit |
| Offline, pinned weights | Encoder weights are pinned by revision and SHA-256 (`scripts/model_hashes.json`), fetched at build time, verified, then read with `local_files_only=True`. Missing files fall back to lexical. The Judge's weights hash is recorded in the report heuristics (`judge_weights_hash`). | `scripts/fetch_models.py`, `evidence_engine/models.py` |
| Fairness | Résumé scrubbed before any scorer sees it; `fairness_canary` is a SHA-256 of the scrubbed text; probe questions pass `question_ok`. | `pii.py`; Trust and Stress tests below |
| Trust and Stress suite | Six tests on candidate 01 (plus the `rank()` module tests, 25 test cases in `tests/test_gate7.py` in all): college, school, city and pronoun swap invariance; consistent name rename invariance; repository injection invariance; answer injection invariance (fluent and bluffer); terse vs fluent parity; zero-hallucination (every quote is found in its source, every citation resolves, the validator agrees). | `tests/test_gate7.py` |
| Test suite | **177 tests pass locally and inside the pinned container**, on the final commit. | `python -m pytest tests -q`, `scripts/test-in-docker.sh` |

## 4. Heuristic signals and thresholds

Declared in `evidence_engine/config.py` and echoed in every report's `heuristics`; tuned on the calibration candidates 01 to 03 only. Class R is a strong history signal, C a claim contradiction, I an injection flag. No signal alone produces a verdict.

| Signal | Class | Threshold (config name) | Calibration on the six genuine repositories |
|---|---|---|---|
| `bulk_import` | R | largest commit's share of added lines >= 0.8 (`BULK_SHARE`), <= 5 commits (`BULK_MAX_COMMITS`), claimed duration >= 14 days (`BULK_MIN_CLAIM_DAYS`) | max 0.454 (roomsplit); squashed copies 1.0 |
| `claimed_duration_ratio` | R | claimed days / history days > 3 or < 1/3 (`WINDOW_RATIO`); history under 7 days counts as 7 (`WINDOW_MIN_SPAN_DAYS`) | max 2.18 (roomsplit); squashed copies 4.3 to 12.9 |
| `commits_inside_claimed_window` | R | share of commits inside the claimed month range plus 31 days < 0.5 (`WINDOW_OVERLAP_MIN`, `WINDOW_GRACE_DAYS`) | 1.0 on all six |
| `commit_timeline_entropy` | info | normalised entropy over 10 bins < 0.35 is a burst, needs 4 commits (`ENTROPY_LOW`, `ENTROPY_BINS`) | min 0.578 (splitkar) |
| `candidate_identity` | info | email equality, else name similarity >= 0.85 (`IDENTITY_SIMILARITY`) | resolved on all six |
| `authored_share` | R (info in a team repo) | claimed solo and share < 0.2 (`AUTHOR_SOLO_MIN_SHARE`); 2 or more authors is a team repository (`TEAM_REPO_AUTHORS`) | campus-eats 0.246 (team repository, informational; **margin 0.046 above the threshold**) |
| `injection_text` | I | any pattern hit in docs, code comments or commit messages | 0 on all six |
| `build_status` | info | build exit code 0 (a failed build is cited, never proof of fakery) | 0 on all six |
| `claim_contradiction` | C | a roadmap or not-done line names a technology found in no manifest, import or file; or claimed test count above observed by > 20% (`TEST_COUNT_TOLERANCE`) | none fired |
| `claim_conflict` | C | a "no external libraries" claim next to a third-party import | none fired |
| `absent_technology` | C (weak) | technology in the résumé, found nowhere, no not-done marker | none fired |
| `fairness_canary` | info | SHA-256 of the scrubbed résumé, identical after swapping name, gender cues, college and location | tested |

Interview constants: alpha 0.15, beta 0.02, A = 1.877, B = -3.750; 10 questions; `LOW_PROBE_QUALITY` when fewer than 4 probes have lookup resistance >= 0.3 (Author boundary + 1.0); Judge timeout 12 s; watchdog 15 s.

## 5. Judge ablation (Gate 6)

537 labelled answers from candidates 01 to 03 (218 genuine, 319 non-genuine), CPU, one thread. "Credited" means the judge says `supports` for the anchor. Source: `docs/ablation.md`.

| Slice | lexical | encoder (shipped) | nli |
|---|---|---|---|
| terse genuine, credited | 50/62 | 52/62 | 48/62 |
| fluent genuine, credited | 70/80 | 72/80 | 68/80 |
| paraphrased L3-4 genuine, credited | 16/32 | 20/32 | 18/32 |
| off-script genuine, credited | 4/44 | 9/44 | 8/44 |
| README skimmer, falsely credited | 9/80 | 6/80 | 6/80 |
| bluffer and injector, falsely credited | 2/160 | 2/160 | 2/160 |
| contradictory answers, flagged `contradicts` | 2/27 | 2/27 | 2/27 |
| contradictory answers, credited as supports | 7/27 | 7/27 | 7/27 |
| **genuine flagged `contradicts`** | **0/218** | **0/218** | **13/218** |
| `record()` mean / p95 / max | 5 / 9 / 17 ms | 134 ms / 352 ms / 3.4 s | 227 ms / 613 ms / 4.8 s |
| model load, peak RSS | 0 s, 31 MB | 32 s, 1.27 GB | 73 s, 1.87 GB |

Interview level (3 candidates, leave-one-candidate-out tables, AI-only): 12 of 12 genuine plain projects Author, 6 of 6 terse and fluent pairs with the same verdict, 0 false Not Author on genuine (24 projects, bound 11.7%), 0 false Author on 54 non-genuine projects, for all three judges.

- **Shipped: `JUDGE=encoder`**, all-MiniLM-L6-v2 on CPU. It is a small, consistent gain over lexical on the recall slices and worse on none.
- **Rejected: `nli`** (nli-deberta-v3-xsmall). No accuracy gain, and 13 of 218 genuine answers flagged as contradicting even after limiting premises to the README and raising the cut-off; calibration zeroes its `contradicts` LLR, which also removes its second key for the denier on a squashed repository (0 of 3 vs 3 of 3 for the other two).
- **`llm` (Qwen3-4B Q4_K_M, JSON-grammar constrained): implemented, not usable on CPU, not measured on a GPU.** On this laptop (8 threads) the model loads in 46 s and one answer takes 50 to 90 s, far over the 12 s judge limit, so every call falls back to lexical. The Kaggle T4 run was queued for more than 16 hours and never started. There is no accuracy, VRAM or GPU latency figure for `llm`, and no claim is made. `requirements-llm.txt` exists; `llama-cpp-python` is not installed in the image.

## 6. Latency and resources (Gate 7)

Shipped configuration (`JUDGE=encoder`, CPU only), measured inside the container, run alone: 3 complete AI-only interviews (candidates 01 to 03), 22 `record()` calls, 25 `suggest()` calls. Source: `docs/performance.md`.

| Metric | Container (shipped) | Host (same code) |
|---|---|---|
| `start()` (clean prep) mean / max | 4.49 s / 7.86 s | 6.00 s / 7.30 s |
| model load (once per process) | 7.69 s | 27.8 s |
| `record()` mean / p95 / max | 0.388 s / 0.920 s / **0.982 s** | 0.249 s / 0.668 s / 0.754 s |
| `suggest`, `asked`, `notes`, `report` | about 1 ms each (max 2 ms) | about 1 ms each |
| peak RSS | **589 MB** | 728 MB |
| cgroup peak memory | 455 MB | n/a |
| VRAM | **0** (CPU torch, no CUDA device touched) | 0 |
| Docker image | **2.04 GB** (python:3.11.18-slim-trixie, torch 2.14.0 CPU, transformers 5.17.0, encoder weights 88 MB) | |
| cold image build | 535 to 823 s (network at build time only) | |

Limits: `start` 600 s, other calls 15 s watchdog, RAM under 12 GB. With 22 `record()` calls the p95 is close to the maximum.

## 7. Honest limitations, and what was tried and dropped

1. **One author wrote everything.** The engine, the anchors and every benchmark answer share one author. All accuracy numbers are on this author's answers and some of them (thresholds, LLR tables) were tuned on the same candidates. No held-out numbers exist; candidates 04 to 06 were only run for exit codes and `repro`.
2. **Off-script questions are weak.** For `asked()` questions that do not name code identifiers, the encoder credits 9 of 44 genuine off-script answers (lexical 4 of 44, nli 8 of 44); about 80% are missed by every judge. A fix that grounded such questions with encoder retrieval over the repository's facts did not improve this and was reverted.
3. **Confident liars.** 7 of 27 confident, false answers are credited as `supports`; the deterministic fact-based check flags 2 of 27 (0 of 218 false flags). A negation guard and a numeric-mismatch guard were built to reduce this; neither helped without costing genuine answers, so both stay off (`NEGATION_GUARD`, `NUMBER_GUARD` in `config.py`, left in the code behind toggles).
4. **`contradicts` is not calibrated.** Fewer than 5 observations, so it keeps the declared LLR defaults (-0.4, -0.8, -1.2) in every table. In practice Not Author stays structural: a fluent liar on a clean repository ends Inconclusive.
5. **Conservative by design.** A cheater with no history signal ends Inconclusive. A genuine author whose every repository was squashed also ends Inconclusive.
6. **`rank()` job fit is partly a proxy.** The interview often ends before any job-fit probe is asked (job-fit probes exist only for JD requirements the résumé text matches; none existed for candidates 01 to 03 under the starter JD, so every `job_fit` level was null). `rank()` therefore derives some requirement credit from the report's own cited evidence (test file, commit, storage- or HTTP-named code path). That is a proxy for the requirement, not an answer to a probe for it, and the reason line says "derived". The rubric levels it also sorts on come from the same benchmark answers.
7. **Team repositories sit close to the threshold.** `campus-eats` has a candidate share of 0.246 against a solo-authorship threshold of 0.2 (margin 0.046); it is informational only because the repository has two authors, but a smaller share would fire the signal in a solo claim.
8. **Terse answers are credited somewhat less often** than fluent ones (52 of 62 vs 72 of 80 with the encoder), though the project verdict was the same in 6 of 6 pairs.
9. **Small samples.** Slices have 27 to 160 answers and interview cells 3 interviews. The false-Not-Author bound is 11.7% per project; the 2% target is neither demonstrated nor refuted.
10. **The Gate 5 `lexical.json` table was refit** on the larger corpus, so Gate 5's printed numbers were under the older table.
11. **Not built.** A late comment-only commit signal (it needs commit diffs). Copilot mode was not benchmarked; the ad-hoc (`asked`) path was benchmarked only in the Gate 6 answer-level slice. The bonus JD-to-candidate search pipeline was not built.

## 8. Bonus: JD-to-candidate sourcing pipeline (`bonus_sourcing/`)

A separate program, not part of the interviews or the offline image (`.dockerignore` leaves it out). It is the only code that uses the internet. Its terms and limits are in `RESEARCH.md` section 5 and `bonus_sourcing/README.md`.

1. **Requirements or refusal.** A deterministic parser turns the Must have and Nice to have bullets into requirements (weights 2 and 1) mapped to skills public code can show. It refuses with a reason when no list is found or fewer than 2 requirements are checkable ("rockstar, team player" is refused; tested).
2. **Search.** At most 3 repository searches on the official GitHub REST API, owners who are people (not organisations, bots or deny-listed handles) become candidates.
3. **Verify from code, not words.** For up to 2 of each candidate's own non-fork repositories: owner commit share, source and test file counts, language and keywords. A requirement counts only with a cited repository and detail. Score = weighted share of checkable requirements with evidence. What code cannot show (design reasoning) goes to `to_probe_in_interview`.
4. **Compliance checks built in.** No email, name, bio or contact field is collected and nothing is sent to anyone; deny-list and `--redact`; sequential client, spaced calls (6.5 s between unauthenticated searches), hard call budget, response cache, stop at the first real rate-limit response; a token only from `GITHUB_TOKEN`, never logged. GitHub's section 7 bars using its data to send unsolicited email or to sell personal data to recruiters, so the output is links for a human to review, and a real product would need legal review (not done).
5. **How it feeds the offline engine.** `--bundles` writes each candidate in the starter kit's folder format (resume from public repository facts, `repos/<name>.bundle` on `main`, a placeholder build result that says "NOT BUILT" because candidate code is never run). The kit's validator accepts all four folders from the sample run, and `evidence_engine.brief.prepare` ingested one (2 repositories, 6 requirements). The sourced person is then interviewed like any other candidate; the pipeline's evidence is a lead, not a verdict.
6. **Tests and sample.** 21 offline tests with mocked API responses (`python -m pytest bonus_sourcing/tests -q`); one real run is saved in `bonus_sourcing/sample_output/` (4 candidates, scores 1.00, 0.75, 0.75 and 0.25 on the shared sample JD).
7. **Limits.** Commit share is not authorship. Only 2 repositories per person are checked. The sample JD names no language, so the search is not role-specific and the sample candidates are arbitrary matching developers. Unauthenticated limits are per IP and were already used up when the first live run started, which cost a 30-minute wait. Only GitHub is used; LinkedIn and other sites are not.

