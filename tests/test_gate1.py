"""Gate 1 contract tests: protocol, envelope, wrapper, coverage matrix, harness validation.

Run from the repo root:  python -m pytest tests -q
The harness validator is imported from the kit (starter-kit/harness) and used on the real replies.
"""
import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "starter-kit"))

from evidence_engine import adapter, config  # noqa: E402
from evidence_engine.engine import Engine  # noqa: E402
from evidence_engine.errors import CODES  # noqa: E402

FIX = os.path.join(ROOT, "tests", "fixtures", "smoke")


def start_params(tmp_path, requirements, mode="copilot"):
    jd = tmp_path / "jd.md"
    jd.write_text("# Role\n\n## Requirements\n" + "".join("- Requirement %d\n" % i for i in range(requirements)))
    resume = tmp_path / "resume.txt"
    resume.write_text("# Sam\n\nSkills: Python\n")
    return {"resume": {"text_path": str(resume)}, "repos": [], "job_description": {"path": str(jd)},
            "build_results": [], "mode": mode}


def call(engine, method, params=None):
    reply, code = adapter.handle(engine, {"method": method, "params": params or {}})
    return reply, code


def checker():
    from harness import validate
    problems, warnings = [], []
    return validate, validate._Checker("t", None, {}, problems, warnings), problems


@pytest.mark.parametrize("n", [0, 1, 30])
def test_coverage_matrix_is_12_plus_n_and_harness_valid(tmp_path, n):
    engine = Engine()
    reply, code = call(engine, "start", start_params(tmp_path, n))
    assert code is None
    for _ in range(3):  # invariant holds before turn 1 and after every record
        notes = call(engine, "notes")[0]["result"]
        total = sum(1 for group in ("verified", "contradicted", "unclear") for n in notes[group] if n["text"].startswith("[coverage]"))
        assert total == 12 + n
        validate, chk, problems = checker()
        validate._validate_notes(chk, notes, set())
        assert problems == []
        call(engine, "asked", {"question": "q"})
        call(engine, "record", {"candidate_answer": "an answer"})


def test_heuristics_shape_and_generated_from_config(tmp_path):
    engine = Engine()
    call(engine, "start", start_params(tmp_path, 2))
    report = call(engine, "report")[0]["result"]
    for entry in report["heuristics"]:
        assert set(entry) == {"name", "raw_value", "threshold", "verdict", "source"}
    names = {e["name"] for e in report["heuristics"]}
    assert set(config.DEFAULTS) <= names and {"injection_policy", "sprt_sum"} <= names


def test_method_before_start_returns_envelope():
    reply, code = call(Engine(), "suggest")
    assert code == "PROTOCOL_BEFORE_START"
    err = reply["error"]
    assert set(err) == {"code", "message", "fix", "recovery", "side_effects"}
    assert err["code"] in CODES and err["recovery"] == "do_first"


def test_rank_works_without_start_and_is_order_invariant():
    reports = [{"candidate": c, "report": {}} for c in ("b", "c", "a")]
    first = call(Engine(), "rank", {"job_description": {}, "reports": reports})[0]
    second = call(Engine(), "rank", {"job_description": {}, "reports": list(reversed(reports))})[0]
    assert first == second and [r["candidate"] for r in first["result"]["ranking"]] == ["a", "b", "c"]
    assert call(Engine(), "rank", {"job_description": {}, "reports": []})[0] == {"result": {"ranking": []}}


def test_bad_params_and_unknown_method():
    assert call(Engine(), "start", {"mode": "x"})[1] == "PROTOCOL_BAD_PARAMS"
    assert call(Engine(), "nope")[1] == "PROTOCOL_BAD_PARAMS"
    assert adapter.handle(Engine(), None)[1] == "PROTOCOL_BAD_PARAMS"


@pytest.mark.parametrize("method,params", [("suggest", {}), ("asked", {"question": "q"}),
                                           ("record", {"candidate_answer": "a"}), ("notes", {}),
                                           ("report", {})])
def test_wrapper_degrades_every_method(tmp_path, monkeypatch, method, params):
    monkeypatch.setenv("EVIDENCE_RUN_DIR", str(tmp_path))
    engine = Engine()
    call(engine, "start", start_params(tmp_path, 1))

    def boom(*a, **k):
        raise RuntimeError("injected")
    monkeypatch.setattr(engine, method, boom)
    reply, code = call(engine, method, params)
    assert code == "INTERNAL_ERROR" and "result" in reply
    assert any(p.name.startswith("evidence_engine_traceback_" + method) for p in tmp_path.iterdir())
    if method == "report":
        validate, chk, problems = checker()
        assert reply["result"]["verdict"] == "Inconclusive"


def test_budget_and_ai_only_stop(tmp_path):
    engine = Engine()
    call(engine, "start", start_params(tmp_path, 0, mode="ai_only"))
    # no repositories: nothing can be grounded, so the AI-only interview ends at once (a null question) instead of guessing
    reply = call(engine, "suggest")[0]["result"]
    assert reply["question"] is None and reply["reason"]
    report = call(engine, "report")[0]["result"]
    assert report["verdict"] == "Inconclusive" and all(s["level"] is None for s in report["skills"].values())


def test_sprt_bounds():
    assert round(config.BOUND_A, 3) == 1.877 and round(config.BOUND_B, 3) == -3.750


def test_stdout_is_replies_only_and_trace_goes_to_stderr():
    import subprocess
    with open(os.path.join(FIX, "requests.jsonl"), "rb") as handle:
        data = handle.read()
    # paths in the fixture are /data/..., so rewrite them to the host fixture folder
    data = data.replace(b"/data/", (FIX.replace("\\", "/") + "/").encode())
    done = subprocess.run([sys.executable, "-m", "evidence_engine"], input=data, cwd=ROOT,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    lines = [l for l in done.stdout.decode().splitlines() if l.strip()]
    assert len(lines) == 7 and all("result" in json.loads(l) for l in lines)
    traces = [json.loads(l) for l in done.stderr.decode().splitlines() if l.strip()]
    assert len(traces) == 7 and all("method" in t for t in traces)


def test_errors_doc_lists_every_code():
    text = open(os.path.join(ROOT, "docs", "errors.md"), encoding="utf-8").read()
    for code in CODES:
        assert "## %s" % code in text
