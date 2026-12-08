# Sample run (real GitHub API, unauthenticated)

Command (run from the repository root, 2026-12-08):

    python -m bonus_sourcing --jd starter-kit/ranking/job_description.md --out runs/bonus --max-candidates 4 --call-budget 40 --cache runs/bonus-cache --bundles

Input: the organisers' shared sample job description (`starter-kit/ranking/job_description.md`): 4 must-have and 2 nice-to-have requirements.
Queries sent: `database storage in:readme,description fork:false size:>50 stars:<200 pushed:>2025-12-08`; `http api in:readme,description fork:false size:>50 stars:<200 pushed:>2025-12-08`.
Result: 4 candidates, 0 live API calls in the final run (the earlier calls of the same session were cached; unauthenticated limit 60 an hour, authenticated = False).

| rank | handle | score | verified requirements | recommendation |
|---|---|---|---|---|
| 1 | hemi1986 | 1.00 | 5 | worth_a_human_look |
| 2 | hil6626 | 0.75 | 4 | worth_a_human_look |
| 3 | JACKYCHU5200321 | 0.75 | 4 | worth_a_human_look |
| 4 | globalimagess | 0.25 | 1 | weak_match |

Files: `candidates.json` (full output with the cited repository URLs, detail and API paths per verified requirement). `--bundles` wrote four folders in the kit's format;
all four pass the kit's own validator (`harness.candidate.validate_candidate_folder`), and `evidence_engine.brief.prepare` ingested one of them (2 repositories, 6 requirements).
The bundles are not committed (they contain other people's code).

Read this with care: the sample JD is language-agnostic, so the search has no language filter and these are arbitrary matching developers, not people chosen for the role.
The file holds third parties' public GitHub handles and repository links only (no name, email or bio). Run with `--redact` before sharing it more widely, and remove any handle on request.
Two of the first live attempts hit GitHub limits and stopped as designed (a shared-IP hourly limit already at 0, then a plain 403 on one repository, now skipped and noted instead of stopping the run).
