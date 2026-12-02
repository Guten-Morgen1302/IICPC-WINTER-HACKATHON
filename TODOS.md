# TODOS

## Research and docs

### Reference note on public claims of 4-5 commercial AI interviewers

**What:** Read the public docs and marketing claims of 4-5 commercial AI interviewer products and write a short reference note for RESEARCH.md. Candidates from the Product Hunt search: Hyring, Talently.ai, Final Round AI, CodeSignal, HackerPulse.

**Why:** RESEARCH.md is judged on how complete the research is. The note must record only what the vendors publicly claim, not how the products work internally.

**Context:** The user asked for this after /autoplan finishes (2026-12-02). Product names and taglines are already in the design doc's Verified facts section; nothing else has been read. Use only public pages, and record each claim with its URL and date.

**Effort:** S
**Priority:** P2
**Depends on:** /autoplan finished and the user's go-ahead

## Scope deferrals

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
