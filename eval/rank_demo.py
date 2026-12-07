"""A real ranking from real interviews: the three calibration candidates interviewed under the shared job description by their
genuine fluent persona, plus a bluffer and a README skimmer interviewed on candidate 01's repositories (so they compete with it),
then rank() on the final reports only. Prints the ranking and writes runs/rank-demo.json. Calibration candidates only."""
import json
import os
import sys
import tempfile

try:
    from eval.common import ROOT
except ImportError:
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from eval.common import ROOT

from eval import benchmark, show_brief
from eval.drive import call, start_engine
from eval.personas.others import build_personas
from evidence_engine import config, judge as judgemod
from evidence_engine.engine import Engine

JD = os.path.join(ROOT, "starter-kit", "ranking", "job_description.md")


def interview(cand, persona, shared, work):
    folder = tempfile.mkdtemp(dir=work)
    resume_path, repos, _jd, builds = show_brief.load(os.path.join(ROOT, "starter-kit", "candidates", "candidate_" + cand), folder)
    params = {"resume": {"text_path": resume_path}, "repos": repos, "job_description": {"path": JD}, "build_results": builds, "mode": "ai_only"}
    engine, _ = start_engine(params, shared)
    readmes = {r["name"]: benchmark.readme_of(r["path"]) for r in repos}
    who = build_personas(readmes, {r["name"]: "Python" for r in repos})[persona]
    for n in range(1, 11):
        sug, _c = call(engine, "suggest")
        if sug.get("question") is None:
            break
        call(engine, "asked", question=sug["question"])
        probe = engine.iv.pending["probe"]
        call(engine, "record", candidate_answer=who.answer(probe, n, followup=bool(probe.get("followup_of_probe"))))
    return call(engine, "report")[0]


def main():
    judge, _ = judgemod.get_judge("encoder")
    config.load_judge_table(judge.name)
    shared = judgemod.SafeJudge(judge)
    work = tempfile.mkdtemp(prefix="rankdemo-")
    runs = [("01", "fluent", "01-genuine"), ("02", "fluent", "02-genuine"), ("03", "fluent", "03-genuine"),
            ("01", "bluffer", "01-bluffer"), ("02", "skimmer", "02-skimmer")]
    reports = [{"candidate": label, "report": interview(c, p, shared, work)} for c, p, label in runs]
    fresh = Engine()                                                  # a new object, `start` never called, no model loaded
    ranking = fresh.rank({"path": JD}, reports)
    again = Engine().rank({"path": JD}, list(reversed(reports)))
    assert ranking == again, "rank is not deterministic"
    for i, r in enumerate(ranking["ranking"], 1):
        print("%d. %s: %s" % (i, r["candidate"], r["reason"]))
    json.dump({"ranking": ranking, "reports": reports}, open(os.path.join(ROOT, "runs", "rank-demo.json"), "w"), indent=1)


if __name__ == "__main__":
    main()
