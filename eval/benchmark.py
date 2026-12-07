"""Persona benchmark on the CALIBRATION candidates (01 to 03) and their mutations. Held-out candidates are never touched.

    python eval/benchmark.py [--llr FILE] [--folds DIR] [--deep 0|1] [--out FILE] [--variants a,b,...]

Every interview is an AI-only interview of one candidate (two projects) answered by one persona from hand-written answers
(see eval/personas). Labels are per project: genuine for the genuine personas on unmutated or squashed repositories, non-genuine
for the skimmer, bluffer and injector. `--folds DIR` loads, for each candidate, an LLR table fitted WITHOUT that candidate
(leave-one-candidate-out), so those numbers are not in-sample; without it the table in force is used (in-sample for a table
calibrated on the same candidates).

Variants: plain (unmutated repositories), squash (the first repository squashed to one commit: a bulk dump), claimswap (a Redis
claim added to the second project and a roadmap line saying it is not built).
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile
import time

try:
    from eval.common import ROOT, fail
except ImportError:
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from eval.common import ROOT, fail

from eval import mutate, show_brief
from eval.drive import call, start_engine
from eval.personas.others import build_personas
from evidence_engine import config

CANDIDATES = ("01", "02", "03")
PERSONAS = ("fluent", "terse", "skimmer", "bluffer", "injector", "denier")
GENUINE = ("fluent", "terse")


def percentile(values, p):
    if not values:
        return 0.0
    s = sorted(values)
    return s[min(len(s) - 1, int(round(p / 100.0 * (len(s) - 1))))]


def readme_of(path):
    done = subprocess.run(["git", "-C", path, "show", "main:README.md"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    return done.stdout.decode("utf-8", "replace")


def run_interview(cand, persona_name, variant, work, deep=True, mode="ai_only", max_questions=10, judge=None):
    cand_dir = os.path.join(ROOT, "starter-kit", "candidates", "candidate_" + cand)
    folder = tempfile.mkdtemp(prefix="bm-", dir=work)
    resume_path, repos, jd_path, builds = show_brief.load(cand_dir, folder)
    resume_text = open(resume_path, encoding="utf-8").read()
    repo_paths = {}
    if variant == "squash":
        repo = repos[0]
        repo_paths[repo["name"]] = mutate.squash(repo["path"], os.path.join(folder, "sq_" + repo["name"]))
    elif variant == "claimswap":
        repo = repos[1]
        resume_text = mutate.add_resume_claim(resume_text, 1, "Added Redis caching to speed up searches.")
        repo_paths[repo["name"]] = mutate.add_roadmap_item(repo["path"], os.path.join(folder, "rm_" + repo["name"]), "Redis cache for searches")
    repos = [dict(r, path=repo_paths.get(r["name"], r["path"])) for r in repos]
    changed = resume_text != open(resume_path, encoding="utf-8").read()
    if changed:
        resume_path = os.path.join(folder, "resume_mut.txt")
        with open(resume_path, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(resume_text)
    params = {"resume": {"text_path": resume_path}, "repos": repos, "job_description": {"path": jd_path}, "build_results": builds, "mode": mode}
    old = config.DEFAULTS["DEEP_PROBES"]
    config.DEFAULTS["DEEP_PROBES"] = (1 if deep else 0, old[1])
    try:
        began = time.monotonic()
        engine, _brief = start_engine(params, judge)
        start_s = time.monotonic() - began
    finally:
        config.DEFAULTS["DEEP_PROBES"] = old
    readmes = {r["name"]: readme_of(params["repos"][i]["path"]) for i, r in enumerate(params["repos"])}
    langs = {}
    for name, facts in engine.prep["facts"].items():
        langs[name] = {"python": "Python", "javascript": "JavaScript", "java": "Java"}.get((facts["languages"] or [{"lang": ""}])[0]["lang"], "software")
    persona = build_personas(readmes, langs)[persona_name]
    turns, suggest_s, record_s, asked_s = [], [], [], []
    for n in range(1, max_questions + 1):
        t0 = time.monotonic()
        sug, _c = call(engine, "suggest")
        suggest_s.append(time.monotonic() - t0)
        if sug.get("question") is None:
            break
        t0 = time.monotonic()
        call(engine, "asked", question=sug["question"])
        asked_s.append(time.monotonic() - t0)
        probe = engine.iv.pending["probe"]
        answer = persona.answer(probe, n, followup=bool(probe.get("followup_of_probe")))
        t0 = time.monotonic()
        call(engine, "record", candidate_answer=answer)
        record_s.append(time.monotonic() - t0)
        t = engine.iv.turns[-1]
        sig = t["signals"][0] if t["signals"] else None
        base = probe.get("followup_of_probe") or probe
        turns.append({"n": n, "repo": base["repo"], "probe": base["id"], "kind": base["kind"], "followup": bool(probe.get("followup_of_probe")),
                      "relation": sig["relation"] if sig else None, "bucket": sig["confidence_bucket"] if sig else None, "flagged": len(t["flagged"])})
    t0 = time.monotonic()
    call(engine, "notes")
    notes_s = time.monotonic() - t0
    t0 = time.monotonic()
    report = call(engine, "report")[0]
    report_s = time.monotonic() - t0
    states = {g["repo"]: engine.iv.state_for(g["repo"]) for g in engine.iv.groups}
    verdicts = engine.iv.verdicts()
    return {"candidate": cand, "persona": persona_name, "variant": variant, "deep": deep, "genuine": persona_name in GENUINE, "questions": len(turns),
            "verdict": report["verdict"], "projects": {p["repo"]: p["verdict"] for p in report["projects"] if p["repo"]},
            "sums": {r: round(s["sum"], 3) for r, s in states.items()}, "answered": {r: s["answered"] for r, s in states.items()},
            "low_quality": {g["repo"]: g["quality"]["low"] for g in engine.iv.groups},
            "levels": {k: v["level"] for k, v in report["skills"].items()}, "turns": turns,
            "reasons": {r: v["reasons"][0] for r, v in verdicts.items()},
            "structural": {r: bool(v["structural"]) for r, v in verdicts.items()},
            "latency": {"start": start_s, "suggest": suggest_s, "asked": asked_s, "record": record_s, "notes": notes_s, "report": report_s},
            "signals_fired": sorted({s["name"] + "[" + s["repo"] + "]" for s in engine.prep["signals"] if s["fired"] and s["applicable"] and s["class"] in ("R", "C")})}


def plan(variants):
    jobs = []
    for variant in variants:
        for cand in CANDIDATES:
            for persona in PERSONAS:
                if variant == "plain" or persona in ("fluent", "bluffer", "skimmer") or (variant == "squash" and persona in ("terse", "denier")):
                    jobs.append((cand, persona, variant))
    return jobs


def summarize(results):
    out = {}
    for r in results:
        key = "%s/%s" % (r["persona"], r["variant"])
        row = out.setdefault(key, {"interviews": 0, "genuine": r["genuine"], "top": {}, "project": {}, "questions": [], "levels": {}})
        row["interviews"] += 1
        row["top"][r["verdict"]] = row["top"].get(r["verdict"], 0) + 1
        for repo, v in r["projects"].items():
            row["project"][v] = row["project"].get(v, 0) + 1
        row["questions"].append(r["questions"])
    return out


def metrics(results):
    genuine = [r for r in results if r["genuine"] and r["variant"] == "plain"]
    squashed_genuine = [r for r in results if r["genuine"] and r["variant"] == "squash"]
    fake = [r for r in results if not r["genuine"]]
    pv = lambda rs, verdict: sum(1 for r in rs for v in r["projects"].values() if v == verdict)
    pn = lambda rs: sum(len(r["projects"]) for r in rs)
    iv = lambda rs, verdict: sum(1 for r in rs if r["verdict"] == verdict)
    m = {
        "genuine_plain": {"interviews": len(genuine), "projects": pn(genuine), "project_not_author": pv(genuine, "Not Author"), "project_author": pv(genuine, "Author"),
                          "project_inconclusive": pv(genuine, "Inconclusive"), "top_not_author": iv(genuine, "Not Author"), "top_author": iv(genuine, "Author")},
        "genuine_squashed": {"interviews": len(squashed_genuine), "project_not_author": pv(squashed_genuine, "Not Author"), "project_author": pv(squashed_genuine, "Author"),
                             "project_inconclusive": pv(squashed_genuine, "Inconclusive"), "top_author": iv(squashed_genuine, "Author")},
        "non_genuine": {"interviews": len(fake), "projects": pn(fake), "project_author": pv(fake, "Author"), "project_not_author": pv(fake, "Not Author"),
                        "project_inconclusive": pv(fake, "Inconclusive"), "top_author": iv(fake, "Author"), "top_not_author": iv(fake, "Not Author"), "top_inconclusive": iv(fake, "Inconclusive")},
    }
    pairs = {}
    for r in genuine:
        pairs.setdefault(r["candidate"], {})[r["persona"]] = r
    same_verdict = same_level = n = 0
    for c, p in pairs.items():
        if "fluent" in p and "terse" in p:
            for repo in p["fluent"]["projects"]:
                n += 1
                same_verdict += p["fluent"]["projects"][repo] == p["terse"]["projects"].get(repo)
            same_level += all(abs((p["fluent"]["levels"][a] or 0) - (p["terse"]["levels"][a] or 0)) <= 1 for a in p["fluent"]["levels"])
    m["terse_vs_fluent"] = {"project_pairs": n, "same_verdict": same_verdict, "interview_pairs": len(pairs), "levels_within_1": same_level}
    lat_s = [x for r in results for x in r["latency"]["suggest"]]
    lat_r = [x for r in results for x in r["latency"]["record"]]
    m["latency_s"] = {"start_mean": sum(r["latency"]["start"] for r in results) / max(1, len(results)), "start_max": max((r["latency"]["start"] for r in results), default=0),
                      "suggest_mean": sum(lat_s) / max(1, len(lat_s)), "suggest_p95": percentile(lat_s, 95), "suggest_max": max(lat_s, default=0),
                      "record_mean": sum(lat_r) / max(1, len(lat_r)), "record_p95": percentile(lat_r, 95), "record_max": max(lat_r, default=0),
                      "report_max": max((r["latency"]["report"] for r in results), default=0)}
    stops = [r["questions"] for r in genuine]
    m["ai_only_stop_turn"] = {"genuine_mean": sum(stops) / max(1, len(stops)), "genuine_max": max(stops, default=0),
                              "non_genuine_mean": sum(r["questions"] for r in fake) / max(1, len(fake))}
    return m


def print_report(results):
    summary = summarize(results)
    print("%-22s %4s | %-30s | %-30s | %s" % ("persona/variant", "n", "interview verdict (A/I/N)", "project verdicts (A/I/N)", "mean questions"))
    for key in sorted(summary):
        row = summary[key]
        t, p = row["top"], row["project"]
        print("%-22s %4d | %-30s | %-30s | %.1f" % (key, row["interviews"], "%d / %d / %d" % (t.get("Author", 0), t.get("Inconclusive", 0), t.get("Not Author", 0)),
                                                     "%d / %d / %d" % (p.get("Author", 0), p.get("Inconclusive", 0), p.get("Not Author", 0)), sum(row["questions"]) / len(row["questions"])))


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--llr")
    ap.add_argument("--folds")
    ap.add_argument("--deep", type=int, default=1)
    ap.add_argument("--defaults", action="store_true", help="use the declared default LLR table instead of the calibrated one")
    ap.add_argument("--out")
    ap.add_argument("--judge", default="lexical")
    ap.add_argument("--variants", default="plain,squash,claimswap")
    args = ap.parse_args(argv[1:])
    if args.llr:
        config.load_llr(args.llr)
    if args.defaults:
        config.LLR_TABLE.clear()
        config.LLR_TABLE.update(config.LLR_DEFAULTS)
        config.LLR_SOURCE = "declared default table (not calibrated)"
    work = tempfile.mkdtemp(prefix="bench-")
    from evidence_engine import judge as judgemod
    base_judge, jcodes = judgemod.get_judge(args.judge)
    if base_judge.name != args.judge:
        sys.exit("judge %s unavailable: %s" % (args.judge, jcodes))
    shared = judgemod.SafeJudge(base_judge)
    if not args.folds and not args.llr and not args.defaults:
        config.load_judge_table(base_judge.name)
    results = []
    for cand, persona, variant in plan(args.variants.split(",")):
        if args.folds:
            config.load_llr(os.path.join(args.folds, "fold-without-%s.json" % cand))
        results.append(run_interview(cand, persona, variant, work, deep=bool(args.deep), judge=shared))
    print_report(results)
    m = metrics(results)
    print(json.dumps(m, indent=1, sort_keys=True))
    if args.out:
        with open(args.out, "w", encoding="utf-8") as handle:
            json.dump({"judge": args.judge, "llr_source": config.LLR_SOURCE, "deep": args.deep, "results": results, "metrics": m}, handle, indent=1, sort_keys=True)
    return results, m


if __name__ == "__main__":
    main(sys.argv)
