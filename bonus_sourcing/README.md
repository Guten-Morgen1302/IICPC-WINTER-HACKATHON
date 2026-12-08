# Bonus: JD to candidate sourcing (separate from the interviews)

Takes a job description, either refuses it as too vague (with the reason) or extracts the must-have and nice-to-have requirements,
searches public GitHub repositories for people whose code may fit, verifies each person from code signals, and writes a ranked list.
It can also write each candidate as a folder in the starter kit's format so the offline engine can interview them.

It is **standalone**: it does not import `evidence_engine`, is not copied into the Docker image (`.dockerignore` excludes it) and is the
only part of the project that uses the internet.

## Run

```bash
pip install -r bonus_sourcing/requirements.txt
python -m bonus_sourcing --jd starter-kit/ranking/job_description.md --out runs/bonus --max-candidates 4 --cache runs/bonus-cache
#   --bundles   also write harness-format candidate folders under runs/bonus/bundles/ (clones the public repositories)
#   --redact    replace handles with hashes and drop profile URLs in candidates.json
#   --denylist FILE   handles to skip, one per line (do-not-contact requests)
#   GITHUB_TOKEN=...  optional environment variable: raises the limits; never printed or stored
python -m pytest bonus_sourcing/tests -q     # 19 tests, all GitHub responses mocked, no network
```

Exit code 0 = candidates written, 2 = job description refused as too vague, 3 = stopped by the API limits with nothing found.

## What it does

1. **Requirements** (`jd_requirements.py`, deterministic, no model). Bullets under Must have / Nice to have / a Requirements heading become requirements
   (must = weight 2, nice = weight 1) mapped to skills that public code can show (programming, testing, version control, storage, HTTP API, a language).
   Refused as vague when no list is found or fewer than 2 requirements are checkable. Soft skills are listed as unverifiable and never searched.
2. **Search** (`pipeline.py`). At most 3 repository searches, e.g. `database storage in:readme,description fork:false size:>50 stars:<200 pushed:>YYYY-MM-DD`.
   Owners of the hits who are people (not organisations, not bots, not on the deny-list) become candidates, most hits first.
3. **Verify** (`pipeline.py`). For each candidate, up to 2 of their own non-fork repositories: owner share of commits (`/contributors`), number of source and test files
   (`/git/trees`), language and keywords. A requirement counts only with a cited repository and detail (and the API paths used). Score = weighted share of the checkable requirements with evidence.
   Requirements code cannot show (design reasoning) are listed under `to_probe_in_interview`: the offline engine then checks them.
4. **Output** (`candidates.json`): requirements, queries, candidates with `score`, `verified` (requirement, repository URL, detail), `unverified`, `to_probe_in_interview`, `caveats`, API call count and last rate-limit headers.
5. **Bundles** (`bundles.py`, `--bundles`): `candidate.json`, `resume.txt` / `resume.pdf` (public repository facts only, no name or email), `job_description.md`, `repos/<name>.bundle`
   (branch `main`), and a placeholder `build_results/` (status `failure`, log says "NOT BUILT": the pipeline never builds or runs a candidate's code). A test checks a produced folder with the kit's own validator.

## Public-source terms and rate limits (read from GitHub's pages on 2026-12-08)

| Source | What it says | What this pipeline does |
|---|---|---|
| Terms of Service, section H (API Terms) | Abuse or excessively frequent API requests can suspend access; tokens may not be shared to exceed limits; the API may not be used "for spamming purposes, including for the purposes of selling GitHub users' personal information, such as to recruiters, headhunters, and job boards". | One sequential client; a hard call budget; no token sharing; no resale; no outreach. |
| Acceptable Use Policies, section 7 (Information Usage Restrictions) | Information from the Service may not be used for spamming, including "unsolicited emails to users" or selling personal information to recruiters, headhunters and job boards; use must comply with the GitHub Privacy Statement. | Collects no email, name, bio or contact detail; the output is public profile and repository links for a human to review; nothing is sent to anyone. |
| Acceptable Use Policies, section 8 (Privacy) | Collected personal information may only be used for the purpose the user authorised, must be secured, and "do not contact" requests must be honoured. | `--denylist` skips handles; `--redact` hashes handles; the saved sample holds only public handles and repository links. |
| REST API rate limits | Unauthenticated: 60 requests an hour. Authenticated: 5,000. Search: 10 a minute unauthenticated, 30 authenticated. Secondary limits: at most 100 concurrent requests; on 403 or 429 wait for `retry-after` or the reset time and do not keep requesting. | Sequential, 6.5 s between searches (2.5 s with a token), 1 s between other calls, default budget 45 calls, cache, and a stop (no retry loop) at the first 403 or 429. |

Pages: docs.github.com site-policy (GitHub Terms of Service, GitHub Acceptable Use Policies) and docs.github.com/en/rest (rate limits, search). Terms change; re-read them before any real use.
**This is a research prototype.** Section 7 means a recruiting product built on it would need its own legal review; none was done here. Other sites (LinkedIn and similar) are not used.

## Limits

- Owner share counts commits, not lines; it is a weak sign of authorship. The interview is where authorship is actually tested.
- Only 2 repositories per person are checked; the keyword search can miss strong candidates and returns whoever matches (the `stars:<200` filter is a heuristic for individually owned projects).
- The sample JD is language-agnostic, so the search has no language filter and the results are arbitrary developers, not people suited to the real role. The pipeline idea is what is shown.
- Unauthenticated limits are per IP and shared: a run can start with 0 requests left (it then stops and says so).
- Not run against LinkedIn or any site other than GitHub.
