# TODOS

## Research and docs

### DONE 2026-12-02: reference note on public claims of commercial AI interviewers

Written to docs/research/commercial-ai-interviewers.md (HackerRank Chakra help articles, CodeSignal, CoderPad, HireVue read; Mercor blocked by bot protection and micro1 no longer shows an interviewer product, both left as open items for a manual read).

### Bonus pipeline: JD to candidate search

**What:** Turn a vague job description into must-have and nice-to-have requirements and search the public internet for candidates, verifying each.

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
