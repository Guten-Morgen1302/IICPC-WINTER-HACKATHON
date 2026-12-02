# Interview engine (Gate 4)

How a question is chosen, how an answer is scored, and where a model may enter. Code: `probes.py`, `planner.py`, `judge.py`,
`sprt.py`, `interview.py`, `engine.py`, `adapter.py`.

## The Judge interface (the only place a model can enter)

```
Judge.assess(ctx) -> {signals: [{anchor_id, relation: supports|contradicts|absent|off_topic, level_hint: 1..4|null,
                                 cited_answer_span_ids: [id], cited_fact_ids: [id], confidence_bucket: low|medium|high}],
                      follow_up_hint: probe_id|null}
ctx = {question, probe: {id, area, level, kind, topic}, anchors, answer_spans: [{id, text}], facts: [{id, text}], history_ids}
```

No free text, no verdict, no score, no raw float. `validate_result` keeps a signal only if its anchor is in the context, its
enums are valid and its cited IDs exist; unknown IDs are dropped and counted (`UNKNOWN_EVIDENCE_ID`); more than 2 dropped IDs
make the output invalid. An exception, a timeout (12 s), invalid JSON, an empty result or a refusal falls back to the lexical
Judge for that turn and is recorded (`JUDGE_*` in notes and `heuristics`). The planner, the SPRT and the report only see
validated signals, so a Gate 6 arm (encoder, NLI, Qwen on a T4) is a new `Judge` subclass and a line in `get_judge`; a test
runs the whole interview with a different Judge class and no other change.

The lexical Judge scores content only: coverage of an anchor's term groups (identifier-aware, light stemming, term wildcards),
required groups, an in-order check for component sequences, "I don't know" and filler detection. It has no length, grammar or
fluency feature: padding an answer with filler or writing it in broken English does not change the relation (tested).

## Probes (`probes.py`)

Every probe carries one anchor, registry evidence IDs, the matrix cells it covers, a lookup resistance and a tier. Built from
facts, the import graph and capped git reads, never from README, comment or commit-message text.

| Level | Ownership | Understanding | Design reasoning |
|---|---|---|---|
| 1 | which parts did you write (`own_parts`) | what it does and its main parts (`purpose`) | name one design decision that is really in the code (`name_decision`) |
| 2 | your first commits, in order (`first_commits`) | ordered components from the import graph (`how`); fix a failed build (`build_error`) | mechanism of a symbol in its own words (`mechanism`) |
| 3 | a small add-and-remove commit: what was wrong (`bugfix`, diff identifiers) | decision rationale (shared with design) | rationale tied to a detected decision, not a restatement (`why`; the rationale group is required) |
| 4 | change your largest module under a new constraint (`own_extend`) | extension of a decision (shared) | extension naming a module the import graph says is affected (`extend`) |

Plus `claim_check` probes (a resume claim the repository contradicts or cannot find; zero SPRT weight, the claim stays
flagged) and `job_fit` probes (one per matched requirement, level 2). Questions are one line, about the project or the job only,
and pass `question_ok` (no personal or protected-attribute terms, no name, college or place of the candidate).

Lookup resistance: 0.0 when the repository's README text alone would already satisfy the anchor's support rule, else 1 minus
the share of groups it matches. Anchor terms are chosen to prefer words that are not in the README. A project with fewer than 4
probes at resistance >= 0.3 is `LOW_PROBE_QUALITY`: its Author boundary becomes A + 1.0 (not a cap).

## Planner (`planner.py`)

Allocation of the 10 questions over projects with a readable repository (in relevance order): P=1: 10; P=2: 5 and 5; P=3: 3 each
plus one shared slot (the project closest to a boundary or in conflict); P>=4: only the first three are probed, the rest are
`NOT_PROBED` and Inconclusive. Each project opens with an easy probe (`purpose`, `own_parts` or `how`), then the probe with the
highest information gain (level weight x lookup resistance x remaining uncertainty x bonus over uncovered cells); each of the
four areas is asked at least once while the budget allows. A vague answer (`absent` or `off_topic` below high confidence) or a
conflict earns one follow-up (at most 2 per anchor, 1 per project when P >= 2); follow-ups come out of the same budget.

`asked(question)`: an exact or nearest match (shared identifiers >= 2 or cosine >= 0.3) maps to a probe; otherwise an ad-hoc
probe is built from the facts of the identifiers in the question (body identifiers of the matching symbols as anchors), and a
question that names nothing is recorded but never scored. `record` judges against the question actually asked, `notes` updates,
and the next `suggest` skips the covered cells within the same 10-question cap.

AI-only stop: `suggest` returns a null question when the budget is spent, when every probed project crossed a boundary after at
least 3 answered probes (a project at the Author boundary without a credited understanding level of 2 keeps asking while an
understanding probe remains), or when nothing useful remains.

## SPRT and verdicts (`sprt.py`)

LLR per (relation, confidence) from the provisional table in `config.LLR_TABLE` (Gate 5 recalibrates it per Judge arm);
`absent` and `off_topic` are clamped at -0.5. Per anchor: the highest-magnitude LLR, times 0.5 when two or more probes hit it,
clipped to +/-1.5; opposite signs (`supports` with `contradicts`) cancel to 0, are listed as unclear and allow one follow-up.
Per area clip +/-3. Prior clipped to +/-1.5. A = 1.877, B = -3.750 (alpha 0.15, beta 0.02).

- **Author**: sum >= A (A' = A + 1.0 for a LOW_PROBE_QUALITY project), a credited understanding level >= 2, no strong R or C
  signal on the project.
- **Not Author** (two-key lock, a code-level invariant checked by a 3000-case property test): a strong R signal, or two strong C
  contradictions of different claims, AND a failed probe on a topic different from every deciding signal's topic (a failed probe
  is a `contradicts`, or two `absent`/`off_topic` answers at high confidence on one anchor), AND sum <= B - 0.5.
- Everything else is Inconclusive; fewer than 2 answered probes is always Inconclusive. Top level: Author if at least one
  project is Author and none is Not Author; Not Author if at least one is Not Author and none is Author; otherwise Inconclusive.
- Answer-side injection text is quarantined before judging (sentence level), so it adds no token to any score. Policy
  `zero_weight`: nothing changes. Policy `negative`: Author becomes Inconclusive for a project with a flagged answer.

Levels are credited per matrix cell: a supported `design_reasoning:3 / understanding:3` probe credits both areas. A null level
says in the summary whether it was "not covered" or "asked but below level 1".

## Watchdog (`adapter.py`)

`suggest`, `asked`, `record`, `notes` and `report` each run in a worker thread with a 15 s watchdog (`config.WATCHDOG_S`;
`EVIDENCE_WATCHDOG_S` overrides it for tests and is recorded as non-reproducible). On a fire the caller gets a valid minimal
reply with `WATCHDOG_FIRED` (a null suggestion, the last complete notes plus a note, an unjudged turn, an empty-level
report). The abandoned worker changes state only inside the engine lock after checking its token, so it can never commit late.
The Judge also gets only the time left in the call.
