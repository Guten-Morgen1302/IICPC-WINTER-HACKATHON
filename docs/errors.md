# Error codes

Generated from `evidence_engine/errors.py` by `python eval/gen_errors_doc.py`. Codes never change once released; prose may.
Error *replies* (the envelope below) are reserved for protocol misuse. Every other problem degrades into a valid reply plus a note and a code.
`BUDGET_HIT:<NAME>` codes (for example `BUDGET_HIT:COMMIT_CAP`) are recorded as `heuristics` entries when a work cap in `config.py` stops work; the facts for that repository are then partial.

```json
{"error": {"code": "PROTOCOL_BEFORE_START", "message": "...", "fix": "...", "recovery": "retry|fix_and_retry|do_first|ask_human", "side_effects": "none|partial|complete|unknown"}}
```

## BLOB_SKIPPED

- What: a blob was over the size cap or binary and was skipped.
- Fix: none, recorded.

## BUILD_RESULT_UNKNOWN

- What: the build result is missing or unreadable; status is unknown.
- Fix: none.

## CALIBRATION_A_UNREACHABLE

- What: the Author boundary cannot be reached under the caps.
- Fix: revisit the caps or the LLR table.

## EVIDENCE_UNVERIFIED

- What: a statement cited evidence that failed the registry self-check and was dropped.
- Fix: none, recorded.

## INTERNAL_ERROR

- What: an unexpected exception was caught; a degraded valid reply was returned.
- Fix: read the traceback file named in the trace line.

## JUDGE_EMPTY

- What: the Judge returned no signals; the lexical Judge was used.
- Fix: none, recorded in notes.

## JUDGE_EXCEPTION

- What: the Judge raised an exception; the lexical Judge was used.
- Fix: none, recorded in notes.

## JUDGE_INVALID_JSON

- What: the Judge returned invalid JSON; the lexical Judge was used.
- Fix: none, recorded in notes.

## JUDGE_REFUSAL

- What: the Judge returned refusal-style text; the lexical Judge was used.
- Fix: none, recorded in notes.

## JUDGE_TIMEOUT

- What: the Judge exceeded its time limit; the lexical Judge was used.
- Fix: none, recorded in notes.

## JUDGE_UNAVAILABLE

- What: the requested Judge is not built into this image; the lexical Judge is used.
- Fix: none, recorded in notes.

## PROTOCOL_BAD_PARAMS

- What: the request params do not match the method.
- Fix: fix the params named in the message.

## PROTOCOL_BEFORE_START

- What: a method other than start or rank was called before start.
- Fix: send start first.

## REPO_UNREADABLE

- What: a repository could not be read; only that repo is marked unreadable.
- Fix: check the bundle.

## SCRUB_FALLBACK

- What: the resume header could not be parsed; the first 5 lines were dropped.
- Fix: none.

## UNKNOWN_EVIDENCE_ID

- What: a Judge cited an unknown Evidence ID; it was dropped.
- Fix: none, counted by the registry.

## WATCHDOG_FIRED

- What: a method hit the 15 s watchdog and returned a minimal reply.
- Fix: none; the run is not reproducible.
