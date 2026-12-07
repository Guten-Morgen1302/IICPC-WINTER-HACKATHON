# Gate 7: latency and resource report (shipped configuration: `JUDGE=encoder`, CPU only)

Reproduce (candidates 01 to 03 only; run alone, parallel jobs inflate every number):

    python eval/perf.py --out runs/perf.json          # 3 complete AI-only interviews, 10 questions each
    docker run --rm -v "$PWD/runs:/app/runs" submission:gate7 python eval/perf.py --out /app/runs/perf-container.json

What was measured: 3 interviews (candidates 01, 02, 03, fluent persona, deep probes), 22 `record()` calls, 25 `suggest()` calls, 22 `asked()` calls.
n is small; p95 over 22 calls is nearly the max. Both machines: 8 logical CPUs, torch limited to 1 thread. The container run is the one that counts for the submission.

| metric | container (shipped) | host (Windows, same code) |
|---|---|---|
| clean prep, `start()` mean / max | 4.49 s / 7.86 s | 6.00 s / 7.30 s |
| model load (encoder, once per process) | 7.69 s | 27.8 s |
| `record()` mean / p95 / max | 0.388 s / 0.920 s / 0.982 s | 0.249 s / 0.668 s / 0.754 s |
| `suggest()`, `asked()`, `notes`, `report` | about 1 ms each (max 2 ms) | about 1 ms each (max 2 ms) |
| peak RSS | 589 MB | 728 MB |
| cgroup peak memory | 455 MB | n/a |
| VRAM | 0 (CPU torch, no CUDA device touched) | 0 |

Limits for comparison: `start` 600 s, other calls 15 s watchdog, RAM under 12 GB. Every call is far inside them.
`record()` is the only call that runs the model; the encoder is warmed at `start` (README sentences pre-embedded), which removed the first-call spike seen earlier.

## Docker image

- Final image `submission:gate7`: **2.04 GB** (python:3.11.18-slim-trixie, CPU torch 2.14.0, transformers 5.17.0, encoder weights 88 MB, SHA-256 pinned).
  An earlier build that also carried the NLI and LLM weights was 7.65 GB; those arms were dropped from the image (`requirements-llm.txt` documents the experimental `llm` arm).
- Build time with a cold cache: 535 to 823 s (network needed at build time only: pip and the pinned model files). Run time needs no network (`HF_HUB_OFFLINE=1`).
- Run footprint: the 455 MB cgroup peak above.

## Not measured

- No T4 or any GPU run (the encoder needs none). The Kaggle T4 `llm` run never started, so `llm` has no GPU number.
- No measurement on a different CPU model; numbers are from one laptop.
