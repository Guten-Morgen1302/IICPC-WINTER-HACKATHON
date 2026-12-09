# Evidence Engine: a deterministic AI interviewer (IICPC Winter Hackathon 2026, PS3)

Status: **Gates 1 to 8 done.** `JUDGE=encoder` is the default (all-MiniLM-L6-v2 on CPU, pinned offline weights); `rank()` orders candidates from their
final reports and the job description only. Write-ups: [RESEARCH.md](RESEARCH.md) (prior art, threat model, benchmark limits) and
[SOLUTION.md](SOLUTION.md) (architecture, thresholds, ablation, latency, limitations). Design and gates:
[docs/designs/ps3-evidence-engine.md](docs/designs/ps3-evidence-engine.md). Measured numbers: [docs/performance.md](docs/performance.md),
[docs/ablation.md](docs/ablation.md), [docs/calibration.md](docs/calibration.md).

## Build and run (copy-paste)

```bash
docker build -t submission .
# one interview with the kit harness (Linux, macOS or WSL):
cd starter-kit
python3 -m harness run --docker-image submission --candidate candidates/candidate_01 \
  --mode copilot --script examples/scripts/demo_script.json --out ../runs/demo
python3 -m harness repro --docker-image submission --script examples/scripts/demo_script.json --out ../runs/repro
```

The harness starts the container with `--network none --pull never`; the image needs no network at run time (weights are baked in at build time).
`JUDGE=lexical` selects the model-free baseline.

On Windows use WSL; the Docker shim translates paths so no Docker Desktop setting changes:
`scripts/wsl-docker-shim.sh --self-test` prints `PASS: docker.exe reachable, daemon up, -v translation works`.

## One-command gate and smoke test

```bash
scripts/gate.sh 8      # preflight, build, smoke, 6 candidates x 2 modes, rank, repro; tags submission:gate8
scripts/repro-all.sh   # repro for every sample candidate in both modes (12 of 12 identical expected)
scripts/test-in-docker.sh   # the same pytest suite inside the pinned Python 3.11 + Debian git image
scripts/smoke.sh       # warm check on the built image, no rebuild: PASS smoke: 7 replies match expected.jsonl
python -m pytest tests -q   # protocol, envelope, wrapper, coverage matrix, fact base, fuzz, limits (177 tests)
python eval/dump_facts.py PATH [--summary]   # dump the fact base and registry of one repo or .bundle
```

`gate.sh` ends with `GATE 8 PASS: ...` or `GATE 8 FAIL at step '<step>': <reason>` plus a `fix:` line.
Output of every run is under `runs/` (gitignored).

Measured on the dev machine (Docker Desktop, WSL2): image build with the model download 535 to 823 s, image 2.04 GB, full `gate.sh 7` 697 to 1010 s
(12 interviews, rank, repro). Per-turn latency and memory: [docs/performance.md](docs/performance.md).

## Layout

- `evidence_engine/`: `adapter.py` (stdin/stdout loop, exception wrapper, error envelope, stderr trace),
  `engine.py` (seven methods), `factbase.py` (facts per repository), `registry.py` (Evidence ID Registry),
  `langs.py` (symbols, imports, tests), `manifests.py`, `buildlog.py`, `config.py` (every declared default; `heuristics` are generated from it),
  `errors.py` (stable codes), `judge*.py` and `models.py` (pluggable Judge, encoder), `sprt.py`, `interview.py`, `rank.py`, `gitio.py` (read-only git in a sanitized git dir: no repo config, hooks or attributes can run; timeouts and output caps), `ingest.py` (resume and JD parsing).
- `scripts/`: `gate.sh`, `smoke.sh`, `repro-all.sh`, `test-in-docker.sh`, `wsl-native.sh`, `wsl-docker-shim.sh`. `docs/signals.md` lists every declared signal; `docs/interview.md` explains probes, planner, Judge and verdict rules.
- `tests/`: pytest suite and the smoke fixture. `docs/`: [ablation](docs/ablation.md), [calibration](docs/calibration.md), [protocol](docs/protocol.md), [error codes](docs/errors.md).
- `bonus_sourcing/`: the separate JD-to-candidate sourcing pipeline (GitHub API, offline tests, sample run); `eval/colab_llm_ablation.ipynb`: one-click Colab T4 notebook for the missing `JUDGE=llm` ablation row.
- `starter-kit/`: the organisers' harness and sample candidates (unmodified).

No network at run time; the encoder weights and packages are pinned exactly (`scripts/model_hashes.json`, `requirements-models.txt`) and baked into the image.

[![Architecture diagram of guten-morgen1302/iicpc-winter-hackathon](https://gitdiagram.com/guten-morgen1302/iicpc-winter-hackathon/diagram.png)](https://gitdiagram.com/guten-morgen1302/iicpc-winter-hackathon?utm_source=readme&utm_medium=picture)
