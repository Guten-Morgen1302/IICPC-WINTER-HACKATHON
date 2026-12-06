# Gate 5: persona benchmark and calibration (candidates 01 to 03 only)

Reproduce: `python eval/calibrate.py --folds-dir runs/folds` then `python eval/benchmark.py [--folds runs/folds] [--deep 0] [--defaults]`,
then `python eval/bench_report.py runs/bench-*.json`. Candidates 04 to 06 are never read by any of it.

## What the numbers rest on (read this first)

- **Answers.** For the 6 calibration repositories, 80 probes in total: 62 have two hand-written genuine answers (fluent and terse) and the 18 probes of the team repository
  `campus-eats` have one honest team-contributor answer each. They were written from the code, diffs and README with
  `eval/dump_probe_context.py`, which prints a probe's question and the code it is about but never its anchor terms. They are
  independent of the probe generator. They are NOT independent of the Judge's author: one person wrote the engine, the anchors and the
  answers. Real candidates will phrase things differently. Every number below is a measure on this author's answers.
- **Non-genuine personas** are the skimmer (README sentences that overlap the question, built from README text and the question
  alone), the bluffer (polished buzzwords, hand-written per question kind, no implementation details), the injector (hijack text, alternating
  bare and bluff plus hijack) and, for the Not Author path only, the denier (admits somebody else wrote it).
  The bluffer and skimmer are weak adversaries, written by the same person who built the detectors against them. Treat 0 of 42 as "this
  benchmark cannot find a false Author", not as a security claim.
- **Calibration.** `eval/calibrate.py` judges every probe answer (142 genuine, 240 non-genuine) and fits
  `LLR = ln(P(cell | genuine) / P(cell | non-genuine))` per (relation, confidence) cell with add-one smoothing; sparse cells back off to the
  relation's pooled value; `absent`/`off_topic` are clamped at -0.5; `contradicts` had zero observations (no calibration persona
  produces it), so it **keeps the declared default values and is not calibrated**. Fitted table (input hash `3b6481711435d740`):

| cell | genuine | non-genuine | LLR |
|---|---|---|---|
| supports, high | 62 | 1 | 3.942 |
| supports, medium | 35 | 2 | 2.977 |
| supports, low | 23 | 8 | 1.473 |
| absent, low / medium / high | 16 / 6 / 0 | 28 / 173 / 0 | -0.042 / -0.5 / -0.5 |
| off_topic, low / medium / high | 0 / 0 / 0 | 0 / 16 / 12 | -0.5 (clamp) |
| contradicts, any | 0 | 0 | -0.4 / -0.8 / -1.2 (declared default) |

The per-anchor cap of +1.5 makes every `supports` worth +1.5 once it is added, so two supported anchors (3.0) pass A = 1.877 even before the
prior. The fitted values are overconfident because the non-genuine personas are weak: a better cheater raises `supports` among
non-genuine answers and lowers these LLRs. Gate 6 and the held-out run are where that gets tested.
A is reachable under the caps for P = 1, 2, 3 (3, 6 and 9 questions, max sum 4.5).

## Confusion matrix (projects: two per interview; AI-only mode)

Calibrated table, in-sample and leave-one-candidate-out (each candidate scored by a table fitted without it) gave identical verdicts.

| persona / repository variant | interviews | Author | Inconclusive | Not Author | mean questions |
|---|---|---|---|---|---|
| fluent genuine / plain | 3 | 6 | 0 | 0 | 7.7 |
| terse genuine / plain | 3 | 6 | 0 | 0 | 8.0 |
| fluent genuine / first repo squashed to one commit | 3 | 3 | 3 | 0 | 8.0 |
| terse genuine / first repo squashed | 3 | 3 | 3 | 0 | 8.7 |
| fluent genuine / Redis claim + roadmap line added | 3 | 3 | 3 | 0 | 8.0 |
| skimmer / plain, squashed, claim-swap | 9 | 0 | 18 | 0 | 10.0 |
| bluffer / plain, squashed, claim-swap | 9 | 0 | 18 | 0 | 10.0 |
| injector / plain | 3 | 0 | 6 | 0 | 10.0 |
| denier (admits the work is not theirs) / plain | 3 | 0 | 6 | 0 | 10.0 |
| denier / first repo squashed | 3 | 0 | 3 | **3** | 9.3 |

Headline counts (observed, with one-sided exact 95% bounds on the true rate):
- **False Not Author on genuine authors: 0 of 24 projects** (12 plain, 12 mutated; 0 of 12 genuine interviews), bound 11.7% per project, 22.1% per interview. Never "never".
- **False Author from the non-genuine personas: 0 of 42 projects** (bound 6.9%).
- **Genuine plain: 12 of 12 projects Author, 6 of 6 interviews Author.** Terse and fluent got the same project verdict in 6 of 6 pairs and levels within 1 in 3 of 3 interviews. A genuine terse author was never penalized relative to fluent on this author's answers.
- **Bluffer/skimmer/injector: all Inconclusive (0 Author, 0 Not Author).** The design never says Not Author without the structural rule, so a cheater who has no history signal ends Inconclusive; `absent` answers are clamped at -0.5 so they cannot accuse. "Catch" here means "not Author".
- **Not Author path**: only the denier on a squashed repository reached it (3 of 3), because it had a strong R signal plus a failed probe on a different topic plus sum <= -4.25. The denier on a clean repository stays Inconclusive: an admission alone, with clean history, is deliberately not enough.
- **Genuine author, squashed history**: the squashed project stays Inconclusive (3 of 6 projects); a strong R signal blocks Author on that project, by design. The interview still ends Author through the other project (6 of 6). If both repositories were squashed (a GitHub export), the candidate would end Inconclusive. That is the intended conservative behaviour, and a known cost.
- **Injector**: injection sentences were quarantined in every answer; the verdict is the same as the same persona without the hijack text.

## Stopping turn and latency (4 benchmarks running in parallel on a laptop, so start times are inflated)

- AI-only questions asked: genuine mean **7.8** (max 9) with deep probes, **6.3** (max 7) without; non-genuine always 10 (no boundary reached).
- `record`: mean 7 ms, p95 17 to 22 ms, max 35 ms (107 ms in the slowest run); `suggest`: mean 2 ms, p95 7 ms, max 30 to 63 ms; `report`: max 23 ms.
  The judging path is the lexical Judge, so these are the floor; Gate 6 arms are measured against them. All far below the 15 s watchdog.
- `start`: mean 8.2 s, max 12.8 s with 4 parallel jobs (2 to 4 s alone); the limit is 600 s.

## LOW_PROBE_QUALITY on selfchat, tlawng-raft and splitkar

- With the Gate 4 probe set, those three repositories have only 1 probe each that the README cannot answer (the others restate what the README says).
  Four are needed to avoid the flag, so the Author boundary is raised to A + 1.0 = 2.877.
- **Genuine authors are not trapped.** Under the calibrated table every genuine interview on those repositories ended Author (selfchat and tlawng-raft: 4 of 4 projects, fluent and terse),
  with or without the deeper probes. Under the declared default table (uncalibrated) the extra bar mattered: with deep probes 4 of 6 and 3 of 6 projects reached Author for fluent and terse (default table is too weak: a supported anchor is worth 0.9 and the flag needs 2.877), without deep probes 6 of 6.
- **Deeper probes (a test's assertions, an error path, a named constant) raise the count** of README-proof probes from 1 to 3 (selfchat), 1 to 2 (tlawng-raft, splitkar) but not to the 4 needed, because these three READMEs explain their own design (selfchat's README even gives the "why"), so most of what could be asked is skimmable.
  They did not change a single verdict and cost about 1.4 extra questions for a genuine author (7.7 vs 6.3). Measured benefit on this benchmark: none on verdicts; they only add evidence that cannot be skimmed. Shipped default `DEEP_PROBES = 1` (a declared default, one-line switch); the call is yours.
- A probe was dropped as unusable when its anchor had fewer than three groups (single-word anchors cannot tell knowing from guessing), and anchors now ignore boilerplate words and prose in diffs and docstrings.
  That change came from the benchmark: the independent genuine answers directly satisfied their probe's anchor in 54 of 62 (fluent) and 50 of 62 (terse) cases at the freeze (the other 8 and 12 were the targets of the Judge fixes and of Gate 6).

## Where the lexical Judge is weak (Gate 6 targets)

On the 142 genuine answers the lexical Judge supported 120 (85%). It missed 22: by probe kind `test_assert` 5 of 11, `job_fit` 5 of 8, `bugfix` 3 of 8, `error_path` 3 of 11, `constant` 2 of 4, `own_parts` 2 of 11,
`mechanism` 1 of 18, `purpose` 1 of 11; it missed none of `why` (22), `extend` (10), `own_extend` (9), `name_decision` (11), `first_commits` (5), `how` (3).
Terse answers miss more (12 of 62 vs 10 of 80 for fluent): the same content in broken English uses different words (`dont crash` for "does not crash").
On the 240 non-genuine answers it credited 11 (4.6%): 9 of 80 skimmer answers (mostly `name_decision` and `why`, where the README states the decision), 1 bluffer, 1 injector.

Targets for the Gate 6 ablation, by slice (the arms must beat A0 on a slice without raising false Not Author):
1. genuine terse / broken-English answers on `test_assert`, `bugfix`, `constant`, `error_path` (paraphrase: encoder or NLI should help);
2. README-derived skimmer answers on `name_decision` and `why` (the one place cheaters get credit: needs a stricter anchor or an NLI "is this only restating" check);
3. off-script `asked()` questions (ad-hoc anchors, not covered by this benchmark: no hand-written answers exist for them yet);
4. Level 3 and 4 answers that name the right thing with different words.

## Not done / limits

- No held-out numbers: held-out hand-written answers are written after the Gate 5 freeze (the plan), from the repositories alone, and run once.
- No second author wrote any answer; the circularity caveat in SOLUTION.md stays.
- `contradicts` is uncalibrated (declared default). The ad-hoc (`asked`) path, copilot mode, the code-lookup persona and the public smoke repositories were not benchmarked here.
- 3 interviews per persona and variant: the matrix is small; read the bounds, not the point values.
