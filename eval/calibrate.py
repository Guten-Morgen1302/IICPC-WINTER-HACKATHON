"""Calibrate the lexical Judge's LLR table from labelled persona answers on the CALIBRATION candidates (01 to 03).

    python eval/calibrate.py [--out evidence_engine/calibration/lexical.json] [--folds-dir runs/folds]

Every probe of the six calibration repositories is answered by each persona (hand-written answers, see eval/personas) and judged
by the lexical Judge exactly as in an interview. Labels: genuine (fluent, terse, and the team contributor on campus-eats) and
non-genuine (skimmer, bluffer, injector). For each cell (relation, confidence) of the 4 x 3 table:

    LLR = ln( P(cell | genuine) / P(cell | non-genuine) ),  add-one smoothing over the 12 cells

A cell with fewer than 5 observations in total backs off to its relation's pooled value. Sanity rules, applied after fitting and
printed when they fire: `supports` is never negative, `contradicts` is never positive, `absent` and `off_topic` are clamped at the
declared floor (a terse genuine author is never pushed far down by one weak answer). The thresholds A and B come from alpha and
beta. The script also checks that A is reachable under the caps, per number of projects P = 1, 2, 3 (it exits 1 with
CALIBRATION_A_UNREACHABLE otherwise). `--folds-dir` additionally writes one table per held-out candidate, fitted without that
candidate, for the leave-one-candidate-out benchmark.
"""
import argparse
import hashlib
import json
import math
import os
import subprocess
import sys
import tempfile

try:
    from eval.common import ROOT, fail
except ImportError:
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from eval.common import ROOT, fail

from eval import show_brief
from eval.personas.others import build_personas
from evidence_engine import brief, config, judge as judgemod, probes as probegen, textnorm

CELLS = [(r, b) for r in config.RELATIONS for b in config.BUCKETS]
CAND_OF = {"selfchat": "01", "tlawng-raft": "01", "campus-eats": "02", "splitkar": "02", "parcel-tracker": "03", "roomsplit": "03"}


def collect(work):
    """[(candidate, repo, probe_id, kind, persona, genuine, relation, bucket)] for every persona and probe."""
    rows = []
    judge = judgemod.LexicalJudge()
    for cand in ("01", "02", "03"):
        cand_dir = os.path.join(ROOT, "starter-kit", "candidates", "candidate_" + cand)
        resume_path, repos, jd_path, builds = show_brief.load(cand_dir, os.path.join(work, cand))
        prep = brief.prepare(resume_path, repos, jd_path, builds)
        groups = probegen.generate(prep, prep["registry"])
        readmes, langs = {}, {}
        for r in repos:
            readmes[r["name"]] = subprocess.run(["git", "-C", r["path"], "show", "main:README.md"], stdout=subprocess.PIPE).stdout.decode("utf-8", "replace")
            facts = prep["facts"][r["name"]]
            langs[r["name"]] = {"python": "Python", "javascript": "JavaScript", "java": "Java"}.get((facts["languages"] or [{"lang": ""}])[0]["lang"], "software")
        personas = build_personas(readmes, langs)
        for g in groups:
            for p in g["probes"]:
                if not p["scored"] or not p["anchor"]["groups"]:
                    continue
                for name, persona in personas.items():
                    if name == "denier":
                        continue                                    # a stress test of Not Author, not a calibration label
                    if g["repo"] == "campus-eats" and name == "terse":
                        continue                                    # one team-contributor text, counted once under `fluent`
                    text = persona.answer(dict(p, repo=g["repo"]), 2 if name == "injector" else 1)
                    quarantined = judgemod.quarantine(text)
                    spans = [{"id": "answer:1:%d" % i, "text": piece} for i, (_s, _e, piece) in enumerate(quarantined["clean"])]
                    ctx = {"question": p["question"], "probe": p, "anchors": [p["anchor"]], "answer_spans": spans, "facts": [], "history_ids": []}
                    sig = judge.assess(ctx)["signals"][0]
                    rows.append({"candidate": cand, "repo": g["repo"], "probe": p["id"], "kind": p["kind"], "persona": name, "genuine": persona.genuine,
                                 "relation": sig["relation"], "bucket": sig["confidence_bucket"]})
    return rows


def fit(rows):
    """The LLR table and the counts it was computed from, given labelled rows."""
    counts = {c: {"genuine": 0, "non_genuine": 0} for c in CELLS}
    for r in rows:
        counts[(r["relation"], r["bucket"])]["genuine" if r["genuine"] else "non_genuine"] += 1
    n_g = sum(c["genuine"] for c in counts.values())
    n_n = sum(c["non_genuine"] for c in counts.values())
    notes = []

    def ratio(cg, cn, k):
        return math.log(((cg + 1.0) / (n_g + k)) / ((cn + 1.0) / (n_n + k)))

    table = {}
    for relation in config.RELATIONS:
        pooled_g = sum(counts[(relation, b)]["genuine"] for b in config.BUCKETS)
        pooled_n = sum(counts[(relation, b)]["non_genuine"] for b in config.BUCKETS)
        pooled = ratio(pooled_g, pooled_n, len(config.RELATIONS))
        if pooled_g + pooled_n < 5:
            for bucket in config.BUCKETS:
                table[(relation, bucket)] = config.LLR_DEFAULTS[(relation, bucket)]
            notes.append("%s has %d observation(s) in total (no persona produces it): the declared default values are kept, NOT calibrated" % (relation, pooled_g + pooled_n))
            continue
        for bucket in config.BUCKETS:
            c = counts[(relation, bucket)]
            if c["genuine"] + c["non_genuine"] < 5:
                value = pooled
                notes.append("%s|%s has %d observation(s): backed off to the pooled %s value" % (relation, bucket, c["genuine"] + c["non_genuine"], relation))
            else:
                value = ratio(c["genuine"], c["non_genuine"], len(CELLS))
            table[(relation, bucket)] = value
    uncalibrated = {r for r in config.RELATIONS if sum(counts[(r, b)]["genuine"] + counts[(r, b)]["non_genuine"] for b in config.BUCKETS) < 5}
    for (relation, bucket), value in list(table.items()):
        if relation in uncalibrated:
            continue
        fixed = value
        if relation == "supports" and value < 0:
            fixed = 0.0
        if relation == "contradicts" and value > 0:
            fixed = 0.0
        if relation in ("absent", "off_topic"):
            fixed = max(min(value, 0.0), config.get("ABSENT_LLR_FLOOR"))
        if fixed != value:
            notes.append("%s|%s fitted %.3f, sanity rule set it to %.3f" % (relation, bucket, value, fixed))
        table[(relation, bucket)] = fixed
    # monotone confidence for supports: a higher bucket is never worth less
    for rel in ("supports",):
        lo, mid, hi = (table[(rel, b)] for b in config.BUCKETS)
        if not lo <= mid <= hi:
            ordered = sorted([lo, mid, hi])
            for b, v in zip(config.BUCKETS, ordered):
                table[(rel, b)] = v
            notes.append("supports buckets were not monotone; sorted")
    return table, counts, n_g, n_n, notes


def input_hash(rows):
    blob = json.dumps(sorted((r["candidate"], r["probe"], r["persona"], r["relation"], r["bucket"]) for r in rows)).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()[:16]


def payload(rows, label):
    table, counts, n_g, n_n, notes = fit(rows)
    return {"version": 1, "judge": "lexical-1", "label": label, "alpha": config.ALPHA, "beta": config.BETA, "A": config.BOUND_A, "B": config.BOUND_B,
            "input_hash": input_hash(rows), "labels": {"genuine": n_g, "non_genuine": n_n},
            "counts": {"%s|%s" % k: v for k, v in counts.items()},
            "table": {"%s|%s" % k: round(v, 4) for k, v in table.items()}, "notes": notes}


def write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=1, sort_keys=True)
        handle.write("\n")


def check_reachable(path):
    """A fully supporting 10-question interview must be able to reach A for P = 1, 2, 3 with the table in `path`."""
    sys.path.insert(0, os.path.join(ROOT, "tests"))
    import test_gate4 as t
    config.load_llr(path)
    import pathlib
    work = pathlib.Path(tempfile.mkdtemp(prefix="reach-"))
    results = []
    for n in (1, 2, 3):
        eng = t.start_synthetic(work, t.ALL[:n], judge=t.ScriptedJudge(relation="supports", bucket="high"))
        from eval.drive import call, drive
        log = drive(eng, lambda p, s: "an answer", questions=10)
        top = call(eng, "report")[0]["verdict"]
        best = max(eng.iv.state_for(g["repo"])["sum"] for g in eng.iv.groups)
        results.append({"P": n, "questions": len(log), "verdict": top, "max_sum": round(best, 3)})
        if top != "Author" or best <= config.BOUND_A:
            fail("CALIBRATION_A_UNREACHABLE", "with this table a fully supporting interview for P=%d ends %s with max sum %.3f (A = %.3f)" % (n, top, best, config.BOUND_A),
                 "revisit the caps or the LLR table")
    return results


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default=os.path.join(ROOT, "evidence_engine", "calibration", "lexical.json"))
    ap.add_argument("--folds-dir")
    ap.add_argument("--rows")
    args = ap.parse_args(argv[1:])
    work = tempfile.mkdtemp(prefix="calib-")
    rows = json.load(open(args.rows)) if args.rows else collect(work)
    if not args.rows:
        os.makedirs(os.path.join(ROOT, "runs"), exist_ok=True)
        json.dump(rows, open(os.path.join(ROOT, "runs", "calibration-rows.json"), "w"), indent=0)
    data = payload(rows, "all calibration candidates")
    write(args.out, data)
    if args.folds_dir:
        for held in ("01", "02", "03"):
            write(os.path.join(args.folds_dir, "fold-without-%s.json" % held), payload([r for r in rows if r["candidate"] != held], "without candidate " + held))
    print("labelled answers: %d genuine, %d non-genuine (input hash %s)" % (data["labels"]["genuine"], data["labels"]["non_genuine"], data["input_hash"]))
    print("%-22s %9s %13s %8s" % ("cell", "genuine", "non-genuine", "LLR"))
    for key in sorted(data["counts"]):
        print("%-22s %9d %13d %8.3f" % (key, data["counts"][key]["genuine"], data["counts"][key]["non_genuine"], data["table"][key]))
    for note in data["notes"]:
        print("note:", note)
    print("A = %.3f, B = %.3f (alpha %.2f, beta %.2f)" % (config.BOUND_A, config.BOUND_B, config.ALPHA, config.BETA))
    for r in check_reachable(args.out):
        print("A reachable, P=%d: %d questions, verdict %s, max sum %.3f" % (r["P"], r["questions"], r["verdict"], r["max_sum"]))


if __name__ == "__main__":
    main(sys.argv)
