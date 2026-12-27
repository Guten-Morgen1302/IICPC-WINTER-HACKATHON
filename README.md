# Evidence Engine

**An offline, CPU-only, deterministic AI technical interviewer (IICPC Winter Hackathon 2026, PS3).**
It reads the code and git history first, scores a candidate's answers through a pluggable Judge that can only emit typed signals over Evidence IDs, and decides with Wald's SPRT plus a two-key `Not Author` safety lock, so that an accusation is never made on one suspicious signal.

![Python 3.11](https://img.shields.io/badge/python-3.11-blue)
![Runtime](https://img.shields.io/badge/runtime-offline%20(--network%20none)-success)
![Resources](https://img.shields.io/badge/VRAM%200%20%7C%20peak%20RSS%20589%20MB-informational)
![Tests](https://img.shields.io/badge/tests-177%20%2B%2021%20passing-brightgreen)
![Repro](https://img.shields.io/badge/repro-12%2F12%20identical-brightgreen)
![Bonus](https://img.shields.io/badge/bonus-sourcing%20included-blueviolet)

**Deliverables:** [RESEARCH.md](RESEARCH.md) · [SOLUTION.md](SOLUTION.md) · [Latency and resource report](docs/performance.md) · [Judge ablation](docs/ablation.md) · [Bonus sourcing](bonus_sourcing/README.md)

## Quickstart (copy-paste)

```bash
docker build -t submission .
cd starter-kit

# one interview with the kit harness (mode: copilot or ai_only)
python3 -m harness run --docker-image submission --candidate candidates/candidate_01 \
  --mode ai_only --script examples/scripts/demo_script.json --out ../runs/demo

# same script twice, replies compared
python3 -m harness repro --docker-image submission --script examples/scripts/demo_script.json --out ../runs/repro
```

The harness starts the container with `--network none --pull never`. The image needs no network at run time: the encoder weights are pinned by revision and SHA-256 and baked in at build time. `JUDGE=encoder` is the default; `JUDGE=lexical` selects the model-free baseline.

Full verification (from the repo root; on Windows run it inside WSL, the Docker shim translates paths: `scripts/wsl-docker-shim.sh --self-test`):

```bash
scripts/gate.sh 8            # build, smoke, 6 candidates x 2 modes, rank, repro; ends "GATE 8 PASS"
scripts/repro-all.sh         # repro for every sample candidate in both modes: "REPRO PASS: 12 of 12 identical"
scripts/test-in-docker.sh    # the 177-test pytest suite inside the pinned Python 3.11 image
```

<details>
<summary>More commands</summary>

```bash
scripts/smoke.sh                              # warm check on the built image, no rebuild
python -m pytest tests -q                     # 177 tests (local)
python -m pytest bonus_sourcing/tests -q      # 21 tests, GitHub responses mocked, no network
python eval/rank_demo.py                      # five interviews, then rank() on the final reports
python eval/dump_facts.py PATH [--summary]    # fact base and evidence registry of one repo or .bundle
```

`gate.sh` ends with `GATE 8 PASS: ...` or `GATE 8 FAIL at step '<step>': <reason>` plus a `fix:` line. Output of every run goes to `runs/` (gitignored). Measured on the dev machine (Docker Desktop, WSL2): image build with the model download 535 to 823 s, full `gate.sh` 697 to 1,109 s.

</details>

## What it does about the PS3 traps

| Trap | What the engine does | Where |
|---|---|---|
| Hallucinated citations | The Judge returns only typed signals (relation, confidence, level, cited IDs). Unknown IDs are dropped and counted; more than 2 invalidate the output. Every quote and code span resolves through the Evidence ID Registry. | `judge.py`, `registry.py` |
| Hostile repository | No candidate code is ever run. Every git command runs against a throwaway bare git dir with none of the repository's config, hooks or attributes (closes the `git blame` `textconv` risk); timeouts and output caps on every call. | `gitio.py` |
| README skimming and bluffing | Probes are built from code, imports, tests and history, not README text; each has a lookup-resistance score. The encoder Judge drops answer sentences that copy a README sentence (cosine ≥ 0.90). | `probes.py`, `judge_semantic.py` |
| Prompt injection (repo and answers) | Injection patterns in docs, comments and commit messages are flagged with zero weight; injected sentences in answers are quarantined before judging. `EVIDENCE_INJECTION_POLICY`: `zero_weight` (default) or `negative`. | `forensics.py`, `config.py` |
| Fairness | Resume is scrubbed before any scorer sees it; `fairness_canary` records a hash of the scrubbed text; questions pass a protected-attribute filter. The lexical Judge has no fluency or length feature; terse and fluent genuine answers got the same project verdict in 6 of 6 pairs. | `pii.py`, `probes.py` |
| Asymmetric cost of errors | Wald SPRT with alpha 0.15 (miss a cheater) and beta 0.02 (false accusation): A = 1.877, B = -3.750. `Not Author` needs a strong history signal AND a failed probe on a different topic AND sum ≤ B - 0.5. Everything else is `Inconclusive`. | `sprt.py` |
| Ranking | `rank()` runs on a fresh object from the final reports and the JD only: no interview state, no model, no network. It ignores answer fluency and length and labels `Inconclusive` candidates as uncertain. | `rank.py` |
| Reproducibility | No model on the verdict path, sorted iteration, one torch thread. `repro-all.sh`: 12 of 12 identical. | `scripts/repro-all.sh` |

## Architecture

The pipeline is a straight line; only the Judge stage may use a model, and it can emit only typed signals.

```
resume + JD + repos + build logs
  -> fact base (read-only git sandbox) -> Evidence ID registry
  -> PII scrub + forensics signals -> probe generator / planner
  -> pluggable Judge (typed signals) -> Wald SPRT + verdict rules
  -> report -> rank()
```

The module graph of the repository, generated by GitDiagram:

[![Architecture diagram of guten-morgen1302/iicpc-winter-hackathon](docs/img/architecture.png)](https://gitdiagram.com/guten-morgen1302/iicpc-winter-hackathon?utm_source=readme&utm_medium=picture)

[![Architecture diagram of guten-morgen1302/iicpc-winter-hackathon](https://gitdiagram.com/guten-morgen1302/iicpc-winter-hackathon/diagram.png)](https://gitdiagram.com/guten-morgen1302/iicpc-winter-hackathon?utm_source=readme&utm_medium=picture)

*Auto-generated from the repository (the sourcing, harness and evaluation groups in it are `bonus_sourcing/`, `starter-kit/` and `eval/`). Click for the interactive version.*

<details>
<summary>Module map: <code>evidence_engine/</code></summary>

| Stage | Files |
|---|---|
| Protocol and safety | `adapter.py` (stdin/stdout loop, 15 s watchdog, error envelope), `engine.py` (the seven methods), `errors.py` |
| Fact base and evidence | `factbase.py`, `gitio.py`, `langs.py`, `manifests.py`, `buildlog.py`, `techs.py`, `registry.py` |
| Preparation | `ingest.py`, `resume.py`, `jd.py`, `brief.py`, `claims.py`, `forensics.py`, `pii.py`, `relevance.py` |
| Interview | `probes.py`, `anchors.py`, `planner.py`, `interview.py` |
| Judges | `judge.py` (interface, validation, `SafeJudge` fallback), `judge_semantic.py` (encoder, shipped; NLI, rejected), `judge_llm.py` (experimental), `models.py` (offline loaders) |
| Decision | `sprt.py`, `rank.py`, `config.py` (every declared default; heuristics are generated from it), `calibration/` (per-Judge LLR tables) |

Interview mechanics: [docs/interview.md](docs/interview.md). Every heuristic with its threshold and source: [docs/signals.md](docs/signals.md). Full design and gate history: [docs/designs/ps3-evidence-engine.md](docs/designs/ps3-evidence-engine.md).

</details>

## Verified benchmarks

**Performance versus limits** (container, `JUDGE=encoder`, CPU only; 3 interviews, 22 `record()` calls; source: [docs/performance.md](docs/performance.md)):

| Metric | Measured | Limit |
|---|---|---|
| `start()` (clean prep) | 4.49 s mean / 7.86 s max | 600 s |
| `record()` | 0.388 s mean / 0.982 s max | 20 s per call (engine watchdog 15 s) |
| `suggest()`, `asked()`, `notes`, `report` | about 1 ms each (max 2 ms) | 20 s per call |
| `rank()` (5 final reports, separate from the interviews) | 4.6 ms mean / 5.8 ms max for the call; 0.25 s for a fresh process; 1.4 s mean for a full `docker run` | 600 s |
| Peak RSS | 589 MB for interviews (cgroup peak 455 MB); 23 MB for `rank` | 12 GB RAM |
| VRAM | 0 (CPU torch) | 16 GB |
| Docker image | 2.04 GB | n/a |

**Judge ablation** (537 labelled answers from candidates 01 to 03; source: [docs/ablation.md](docs/ablation.md)):

| Slice | lexical | **encoder (shipped)** | nli (rejected) |
|---|---|---|---|
| terse genuine answers credited | 50/62 | **52/62** | 48/62 |
| paraphrased genuine credited | 16/32 | **20/32** | 18/32 |
| off-script genuine credited | 4/44 | **9/44** | 8/44 |
| README skimmer falsely credited | 9/80 | **6/80** | 6/80 |
| genuine answers flagged `contradicts` | 0/218 | **0/218** | 13/218 |

`llm` (Qwen3-4B, JSON-grammar constrained) is experimental: on CPU it takes 50 to 90 s per answer, over the judge limit, and its Kaggle T4 run never started, so it has no accuracy or GPU numbers. [`eval/colab_llm_ablation.ipynb`](eval/colab_llm_ablation.ipynb) is ready to fill that row on a Colab T4.

**Read these numbers with the caveats:** one person wrote the engine, the anchors and every benchmark answer, so results are on the author's own answers and are not independent. Thresholds and tables were tuned on candidates 01 to 03 only; candidates 04 to 06 were held out and never inspected (exit codes and `repro` only). The false-`Not Author` bound is 11.7% per project (0 of 24), which neither shows nor refutes the 2% target. Known weak spots: off-script recall is 9 of 44, and 7 of 27 confident false answers are credited as supports. `contradicts` stays on declared defaults (not calibrated). Details: [SOLUTION.md](SOLUTION.md), [docs/calibration.md](docs/calibration.md).

## Bonus: JD-to-candidate sourcing (`bonus_sourcing/`)

<details>
<summary>A separate, online pipeline; it is not part of the interviews or the offline image</summary>

- Refuses a vague job description with a reason, otherwise extracts must-have and nice-to-have requirements.
- Searches public GitHub repositories through the official REST API only, then verifies each candidate from code signals (owner commit share, source and test files, language), citing the repository for each verified requirement.
- Collects no email, name, bio or contact detail and sends nothing; stops at the first rate-limit response; hard call budget, cache, deny-list, `--redact`. GitHub's terms and limits are summarised in [bonus_sourcing/README.md](bonus_sourcing/README.md). A real recruiting use would need its own legal review.
- `--bundles` writes each candidate in the starter kit's folder format so the offline engine can interview them. 21 offline tests with mocked responses; one real sample run is in `bonus_sourcing/sample_output/`.

```bash
pip install -r bonus_sourcing/requirements.txt
python -m bonus_sourcing --jd starter-kit/ranking/job_description.md --out runs/bonus --max-candidates 4
```

</details>

## Repository map

```
Dockerfile, Dockerfile.test       the offline image and the test image
evidence_engine/                  the submission: interviewer engine (module map above)
bonus_sourcing/                   isolated JD-to-candidate sourcing pipeline, tests, sample output
eval/                             benchmark, ablation, calibration, personas, mutations, perf, rank demo, Colab notebook
scripts/                          gate.sh, repro-all.sh, smoke.sh, test-in-docker.sh, WSL helpers, model fetch + hashes
tests/                            pytest suite (177 tests) and the smoke fixture
docs/                             performance, ablation, calibration, signals, interview, protocol, errors, design, research notes, architecture diagram (docs/img/)
starter-kit/                      the organisers' harness and sample candidates (unmodified)
RESEARCH.md, SOLUTION.md          the written documents
```

## Credits and licences

This project is built on open-source software and one open pre-trained model. Each keeps its own licence and none is modified; the model weights are downloaded at image build time from their pinned revision and are not stored in this repository.

| Component | Used for | Licence |
|---|---|---|
| [`sentence-transformers/all-MiniLM-L6-v2`](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2) (revision `1110a243`) | the shipped `encoder` Judge | Apache-2.0 (per its model card) |
| [PyTorch](https://pytorch.org) `torch` 2.14.0 (CPU build) | runs the encoder | BSD-3-Clause (the wheel's metadata lists BSD, MIT, Apache-2.0 and BSL-1.0 parts) |
| [`transformers`](https://github.com/huggingface/transformers) 5.17.0 | tokenizer and model loading | Apache-2.0 |
| [`huggingface_hub`](https://github.com/huggingface/huggingface_hub) 1.31.0 | pinned, checksummed model download at build time | Apache-2.0 |
| [NumPy](https://numpy.org) 2.2.3 | arrays | BSD-3-Clause |
| [pytest](https://pytest.org) 9.1.1 | the test suite (test image only) | MIT |
| [`requests`](https://github.com/psf/requests) 2.33.1 | `bonus_sourcing` GitHub REST client (not in the offline image) | Apache-2.0 |

Their own dependencies (for example `safetensors` and `tokenizers`) come with them under their own licences. The starter kit and its sample candidates belong to the organisers. `bonus_sourcing` queries only public GitHub data through the official API; see [bonus_sourcing/README.md](bonus_sourcing/README.md) for the terms it follows.
