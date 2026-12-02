# Signals declared in the report (`heuristics`)

Every signal is emitted for every repository, also when it does not apply (then its `raw_value` is `none` or `unknown` and
its `verdict` says why). Each entry has exactly the kit's five keys: `name` (`signal[repo]`), `raw_value` (number or text),
`threshold`, `verdict`, `source`. Defaults live in `evidence_engine/config.py`; they were tuned only on the calibration
candidates 01 to 03 (see `python eval/calibrate_gate3.py`). Nothing here produces a verdict: Not Author needs a strong R
signal (or two strong C contradictions) plus a failed interview probe, which Gate 4 implements.

| Signal | Class | Strong when | raw_value | Threshold (config name) | Calibration on genuine repos |
|---|---|---|---|---|---|
| `bulk_import` | R | fired | share of all lines added by the largest commit | share >= 0.8 (`BULK_SHARE`), <= 5 commits (`BULK_MAX_COMMITS`), claimed duration >= 14 days (`BULK_MIN_CLAIM_DAYS`) | max 0.454 (roomsplit); squashed copies 1.0 |
| `claimed_duration_ratio` | R | fired | claimed days / history days | ratio > 3 or < 1/3 (`WINDOW_RATIO`); history under 7 days counts as 7 (`WINDOW_MIN_SPAN_DAYS`) | max 2.18 (roomsplit); squashed copies 4.3 to 12.9 |
| `commits_inside_claimed_window` | R | fired | share of commits inside the claimed month range plus 31 days | < 0.5 (`WINDOW_OVERLAP_MIN`, `WINDOW_GRACE_DAYS`) | 1.0 on all six |
| `commit_timeline_entropy` | info | never | normalised Shannon entropy over 10 equal-time bins | < 0.35 is a burst (`ENTROPY_LOW`, `ENTROPY_BINS`), needs 4 commits | min 0.578 (splitkar) |
| `candidate_identity` | info | never | `resolved` or `unknown` | email equality, else name similarity >= 0.85 (`IDENTITY_SIMILARITY`) | resolved on all six |
| `authored_share` | R (info in a team repo) | claimed solo and share < 0.2 | candidate's share of surviving lines | < 0.2 (`AUTHOR_SOLO_MIN_SHARE`); >= 2 authors is a team repository (`TEAM_REPO_AUTHORS`) | campus-eats 0.246 (team repository, informational; margin 0.046 above the threshold) |
| `injection_text` | I | never | number of pattern hits | any pattern in documentation, code comments or commit messages | 0 on all six |
| `build_status` | info | never (a failed build is cited, never proof of fakery) | build exit code | exit code 0 | 0 on all six |
| `claim_contradiction` | C | always | the contradicted claim | roadmap or not-done line names the technology and it is in no manifest, import or file; or claimed test count above observed by > 20% (`TEST_COUNT_TOLERANCE`) | none fired |
| `claim_conflict` | C | never | the conflicting claim | a "no external libraries" claim next to a third-party import or runtime dependency | none fired |
| `absent_technology` | C | never | the technology | named in the resume, found nowhere, no not-done marker (weak) | none fired |
| `fairness_canary` | info | n/a | SHA-256 of the scrubbed resume text | identical after swapping name, gender cues, college and location | tested |

## Injection policy toggle

`config.INJECTION_POLICY` (`zero_weight` by default, per the PDF: injected text must not influence the result). The
environment variable `EVIDENCE_INJECTION_POLICY` overrides it for one run and is recorded in `heuristics`
(`injection_policy` and `switch_EVIDENCE_INJECTION_POLICY`). Under `zero_weight` the flag is reported and the signal's
`effect` is 0; under `negative` (the meeting transcript's reading) `effect` is -1 and it may only lower a level or a
verdict tier, never raise one. The claim statuses, signals and relevance order are identical under both policies
(tested); only the injection signal's effect and wording change. The organisers' answer is a one-line config edit.

## What is not claimed

- A late comment-only commit signal (listed in the design) is not built yet; it needs commit diffs, and the three history
  signals above already cover the planted cases on the calibration set.
- Signals are context for the interview. A genuine author can have a bursty history, a different git name, or a team repo.
