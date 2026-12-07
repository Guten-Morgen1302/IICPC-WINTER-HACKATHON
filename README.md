# Evidence Engine: a deterministic AI interviewer (IICPC Winter Hackathon 2026, PS3)

Status: **Gate 7 (real `rank()`, Trust & Stress tests, latency report; see docs/performance.md; Judge ablation in docs/ablation.md; ships `JUDGE=encoder`)**. All seven harness methods return schema-valid replies; the brief is built from a
fact base (files, languages, symbols, imports, manifests, tests, build logs, history, blame) in which every fact
carries an Evidence ID resolved to exact line ranges, full commit ids or verbatim log quotes. Nothing is judged yet
(every verdict is Inconclusive). Design and gates: [docs/designs/ps3-evidence-engine.md](docs/designs/ps3-evidence-engine.md).

## Build and run (copy-paste)

```bash
docker build -t submission .
# one interview with the kit harness (Linux, macOS or WSL):
cd starter-kit
python3 -m harness run --docker-image submission --candidate candidates/candidate_01 \
  --mode copilot --script examples/scripts/demo_script.json --out ../runs/demo
```

On Windows use WSL; the Docker shim translates paths so no Docker Desktop setting changes:
`scripts/wsl-docker-shim.sh --self-test` prints `PASS: docker.exe reachable, daemon up, -v translation works`.

## One-command gate and smoke test

```bash
scripts/gate.sh 1      # preflight, build, smoke, 6 candidates x 2 modes, rank, repro; tags submission:gate1
scripts/test-in-docker.sh   # the same pytest suite inside the pinned Python 3.11 + Debian git image
scripts/smoke.sh       # warm check on the built image, no rebuild: PASS smoke: 7 replies match expected.jsonl
python -m pytest tests -q   # protocol, envelope, wrapper, coverage matrix, fact base, fuzz, limits (174 tests)
python eval/dump_facts.py PATH [--summary]   # dump the fact base and registry of one repo or .bundle
```

`gate.sh` ends with `GATE 1 PASS: ...` or `GATE 1 FAIL at step '<step>': <reason>` plus a `fix:` line.
Output of every run is under `runs/` (gitignored).

Measured on the dev machine (Docker Desktop, WSL2, base image already cached): cold build without cache
about 40 s, warm `smoke.sh` about 1.4 s, full `gate.sh` about 7.5 min (12 interviews, rank, repro).

## Layout

- `evidence_engine/`: `adapter.py` (stdin/stdout loop, exception wrapper, error envelope, stderr trace),
  `engine.py` (seven methods), `factbase.py` (facts per repository), `registry.py` (Evidence ID Registry),
  `langs.py` (symbols, imports, tests), `manifests.py`, `buildlog.py`, `config.py` (every declared default; `heuristics` are generated from it),
  `errors.py` (stable codes), `gitio.py` (read-only git in a sanitized git dir: no repo config, hooks or attributes can run; timeouts and output caps), `ingest.py` (resume and JD parsing).
- `scripts/`: `gate.sh`, `smoke.sh`, `repro-all.sh`, `test-in-docker.sh`, `wsl-native.sh`, `wsl-docker-shim.sh`. `docs/signals.md` lists every declared signal; `docs/interview.md` explains probes, planner, Judge and verdict rules.
- `tests/`: pytest suite and the smoke fixture. `docs/`: [ablation](docs/ablation.md), [calibration](docs/calibration.md), [protocol](docs/protocol.md), [error codes](docs/errors.md).
- `starter-kit/`: the organisers' harness and sample candidates (unmodified).

No network at run time; models and packages are added at later gates and pinned exactly.
