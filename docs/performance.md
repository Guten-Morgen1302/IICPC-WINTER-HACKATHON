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

## `rank()` (measured 2026-12-11, container `submission:gate8`, `--network none --pull never`)

Input: the 5 final reports of `eval/rank_demo.py` (candidates 01, 02, 03 genuine, 01 bluffer, 02 skimmer; saved in `runs/rank-demo.json`) plus the starter-kit job description. No interview is run in this measurement. `rank()` loads no model and keeps no interview state.

| metric | measured | limit |
|---|---|---|
| `Engine().rank()` call alone, 20 calls on fresh objects | 4.57 ms mean / 5.82 ms max (first call 4.88 ms) | 600 s |
| `import evidence_engine.engine` (once per process) | 0.50 s | |
| fresh `python -m evidence_engine` process, one `rank` request on stdin, 5 runs (inside the container) | 0.248 s mean / 0.297 s max | 600 s |
| full `docker run` from the host, container start included, 5 runs | 1.38 s mean / 1.22 s min / 1.62 s max | 600 s |
| engine-reported `elapsed_s` for the request (3 runs) | 0.014 to 0.030 s | |
| peak RSS of the `rank` process | 23.2 MB | 12 GB |

The ranking from the separate process matched the in-process ranking, and the reply carried all 5 candidates. Only 5 reports were timed, so the numbers say nothing about hundreds of candidates. The cgroup peak and a host (non-container) number were not measured for `rank()`.

## Docker image

- Final image `submission:gate8` (the submission tag; same size and same engine code and Dockerfile as `submission:gate7`, which the numbers above were measured on; `git diff` of `evidence_engine/` and `Dockerfile` between the two is empty): **2.04 GB** (python:3.11.18-slim-trixie, CPU torch 2.14.0, transformers 5.17.0, encoder weights 88 MB, SHA-256 pinned).
  An earlier build that also carried the NLI and LLM weights was 7.65 GB; those arms were dropped from the image (`requirements-llm.txt` documents the experimental `llm` arm).
- Build time with a cold cache: 535 to 823 s (network needed at build time only: pip and the pinned model files). Run time needs no network (`HF_HUB_OFFLINE=1`).
- Run footprint: the 455 MB cgroup peak above.

## Not measured

- No T4 or any GPU run (the encoder needs none). The Kaggle T4 `llm` run never started, so `llm` has no GPU number.
- No measurement on a different CPU model; numbers are from one laptop.
