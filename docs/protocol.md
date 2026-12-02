# Protocol: one request and reply per method

JSON lines on standard input and output. Replies only on stdout; one structured trace line per call on stderr.
Paths in `start` point inside `/data` (read-only) in Docker. These are real replies of the Gate 1 skeleton
(`tests/fixtures/smoke/requests.jsonl` and `expected.jsonl` hold the exact bytes).

| Method | Request params | Reply |
|---|---|---|
| `start` | `resume {pdf_path, text_path}`, `repos [{name, url, path}]`, `job_description {path}`, `build_results [...]`, `mode` (`copilot` or `ai_only`) | `{"result": {"summary", "projects": [...], "plan": [...]}}` |
| `suggest` | `{}` | `{"result": {"question": "...", "reason": "...", "area": "..."}}` or `{"question": null, "reason": "..."}` (the stop signal in `ai_only`) |
| `asked` | `{"question": "..."}` | `{"result": {}}` |
| `record` | `{"candidate_answer": "..."}` | `{"result": {"assessment", "follow_up", "evidence"}}` |
| `notes` | `{}` | `{"result": {"verified": [], "contradicted": [], "unclear": [...]}}` with 12 + N coverage cells |
| `report` | `{}` | `{"result": {"verdict", "evidence", "summary", "projects", "skills", "job_fit", "heuristics"}}` |
| `rank` | `job_description`, `reports [{candidate, report}]` | `{"result": {"ranking": [{"candidate", "reason"}]}}`; called on a fresh object, no `start` first |

Example (`start` before anything else, `suggest` before `start` is the one misuse that gets an error envelope):

```json
{"method": "suggest", "params": {}}
{"error": {"code": "PROTOCOL_BEFORE_START", "message": "PROTOCOL_BEFORE_START: suggest was called before start", "fix": "send start first", "recovery": "do_first", "side_effects": "none"}}
```

Error codes: [errors.md](errors.md).
