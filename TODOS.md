# TODOS

## Research and docs

### DONE 2026-12-02: reference note on public claims of commercial AI interviewers

Written to docs/research/commercial-ai-interviewers.md (HackerRank Chakra help articles, CodeSignal, CoderPad, HireVue read; Mercor blocked by bot protection and micro1 no longer shows an interviewer product, both left as open items for a manual read).

### DONE 2026-12-09: Bonus pipeline, JD to candidate search

Built as `bonus_sourcing/` (separate from the offline image): refuses a vague job description, searches public GitHub through the official REST API, verifies from code signals, writes ranked candidates and optional harness-format bundles. 21 offline tests; one real sample run in `bonus_sourcing/sample_output/`. Its terms and rate-limit notes are in `bonus_sourcing/README.md`.

Open before the repository goes public: rerun with `--redact` and replace the sample output (it holds four real third-party GitHub handles).

**Original note.** **What:** Turn a vague job description into must-have and nice-to-have requirements and search the public internet for candidates, verifying each.

**Why:** Worth up to 10 bonus points; judged as a pipeline idea.

**Context:** Deferred by the design doc until every success criterion passes. It is the only part allowed to use the internet, runs separately from interviews, and RESEARCH.md must state which services are used and their Terms and Conditions.

**Effort:** L
**Priority:** P3
**Depends on:** Gates 1-7 passing

### Kaggle and Colab notebook mirror

**What:** Mirror the Docker submission as a notebook whose last cell is `run(MyCopilot())`.

**Why:** The PDF allows three submission forms; one is enough.

**Context:** The Docker image is the primary submission. A notebook needs the same pinned dependencies installed in setup cells.

**Effort:** M
**Priority:** P4
**Depends on:** Docker submission working
**Status:** not done. Docker is the submission form; `eval/colab_llm_ablation.ipynb` is a separate notebook that only measures the experimental `llm` Judge and has never been run.
