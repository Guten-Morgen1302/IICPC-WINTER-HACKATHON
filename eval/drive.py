"""Drive an Engine through a scripted interview in-process (no harness), for tests and calibration.

    from eval.drive import make_engine, drive, anchor_answer

`anchor_answer(probe, share=1.0, terse=False)` composes an answer from a probe's anchor terms (every group's first
alternative, `share` of the groups). It is circular by construction (the persona text is built from the anchors the Judge
scores), so it is used to test mechanics and fairness invariances, never as accuracy evidence; see the design's circularity
disclosure. Held-out candidates (04 to 06) are never driven through this before the Gate 5 freeze.
"""
import os
import sys

try:
    from eval.common import ROOT
except ImportError:
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from eval.common import ROOT

from evidence_engine import adapter, config
from evidence_engine.engine import Engine
from eval import show_brief


def start_params(candidate_dir, work=None, mode="copilot", resume_text=None, repo_paths=None):
    resume_path, repos, jd_path, builds = show_brief.load(candidate_dir, work)
    if repo_paths:
        repos = [dict(r, path=repo_paths.get(r["name"], r["path"])) for r in repos]
    if resume_text is not None:
        resume_path = os.path.join(work or os.path.dirname(resume_path), "resume_override.txt")
        open(resume_path, "w", encoding="utf-8", newline="\n").write(resume_text)
    return {"resume": {"text_path": resume_path}, "repos": repos, "job_description": {"path": jd_path}, "build_results": builds, "mode": mode}


def make_engine(candidate_dir, work=None, mode="copilot", judge=None, **kw):
    params = start_params(candidate_dir, work, mode, **kw)
    return start_engine(params, judge)


def start_engine(params, judge=None):
    engine = Engine(judge)
    engine._calls = [{"method": "start", "params": params, "result": None, "error": None}]
    reply, code = adapter.handle(engine, {"method": "start", "params": params})
    assert code is None or code == "WATCHDOG_FIRED", reply
    engine._calls[0]["result"] = reply["result"]
    return engine, reply["result"]


def call(engine, method, **params):
    reply, code = adapter.handle(engine, {"method": method, "params": params})
    if hasattr(engine, "_calls"):
        engine._calls.append({"method": method, "params": params, "result": reply.get("result"), "error": reply.get("error")})
    return reply["result"] if "result" in reply else reply, code


def validate_run(engine, folder):
    """Validate every recorded call of an engine with the harness's own validator against a real reference folder
    (bare clones of the repositories, the resume, the job description and the build logs). Returns (problems, warnings)."""
    import shutil
    import subprocess
    sys.path.insert(0, os.path.join(ROOT, "starter-kit"))
    from harness import validate
    from harness.reference import Reference
    params = engine._calls[0]["params"]
    ref = os.path.join(str(folder), "reference")
    os.makedirs(os.path.join(ref, "repos"), exist_ok=True)
    shutil.copy(params["resume"]["text_path"], os.path.join(ref, "resume.txt"))
    shutil.copy(params["job_description"]["path"], os.path.join(ref, "job_description.md"))
    for repo in params["repos"]:
        subprocess.run(["git", "clone", "-q", "--bare", repo["path"], os.path.join(ref, "repos", repo["name"] + ".git")], check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for b in params["build_results"]:
        dest = os.path.join(ref, "build_results", b["repo"])
        os.makedirs(dest, exist_ok=True)
        for src, name in ((b.get("build_log_path"), "build.log"), (b.get("run_output_path"), "run_output.txt")):
            if src and os.path.exists(src):
                shutil.copy(src, os.path.join(dest, name))
    return validate.validate_transcript({"calls": engine._calls}, Reference(str(folder)))


def anchor_answer(probe, share=1.0, terse=False, skip=()):
    groups = [g for i, g in enumerate(probe["anchor"]["groups"]) if i not in skip]
    take = max(1, int(round(len(groups) * share))) if groups else 0
    words = []
    for g in groups[:take]:
        alt = g["alts"][0].replace("*", "")
        words.append(alt)
    if terse:
        return " ".join(words) + "."
    return "I did it like this. It involves %s, and that is how it works." % ", ".join(words)


def drive(engine, answer_fn, questions=10, ask_suggested=True, stop_on_null=True):
    """Ask what the engine suggests and answer with `answer_fn(probe_dict_or_None, suggestion)`. Returns the list of turns."""
    log = []
    for _ in range(questions):
        sug, _code = call(engine, "suggest")
        if sug.get("question") is None:
            if stop_on_null:
                break
            continue
        call(engine, "asked", question=sug["question"])
        probe = engine.iv.pending["probe"] if engine.iv.pending else None
        answer = answer_fn(probe, sug)
        fb, _ = call(engine, "record", candidate_answer=answer)
        log.append({"suggestion": sug, "probe": probe, "answer": answer, "feedback": fb})
    return log
