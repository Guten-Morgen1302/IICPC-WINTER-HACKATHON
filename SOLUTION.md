# Solution: Evidence Engine

This is my solution writeup for PS3 (AI Interviewer) in the IICPC Winter Hackathon 2026. Evidence Engine is an offline, CPU-only technical interviewer. A small local sentence encoder converts candidate answers into typed signals over verified Evidence IDs, and deterministic Python code handles everything else: git forensics, questioning, SPRT math, verdicts, citations, and ranking.

## 1. Running it

```bash
docker build -t submission .
cd starter-kit
python3 -m harness run --docker-image submission --candidate candidates/candidate_01 \
  --mode copilot --script examples/scripts/demo_script.json --out ../runs/demo
python3 -m harness repro --docker-image submission --script examples/scripts/demo_script.json --out ../runs/repro