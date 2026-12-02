"""Print the Gate 3 preparation of one candidate folder in a readable form (claims, statuses, signals, order).

    python eval/show_brief.py starter-kit/candidates/candidate_01 [--signals] [--repo-dir DIR]

The repositories are cloned from the .bundle files into a temporary folder. For development use on calibration candidates.
"""
import json
import os
import subprocess
import sys
import tempfile

try:
    from eval.common import ROOT, fail, usage
except ImportError:
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from eval.common import ROOT, fail, usage

from evidence_engine import brief


def load(candidate_dir, work=None):
    """(resume_path, repos, jd_path, build_results) for a kit candidate folder, repos cloned to `work`."""
    meta = json.load(open(os.path.join(candidate_dir, "candidate.json"), encoding="utf-8"))
    work = work or tempfile.mkdtemp(prefix="showbrief-")
    repos = []
    for r in meta["repos"]:
        dest = os.path.join(work, r["name"])
        subprocess.run(["git", "clone", "-q", "--branch", "main", os.path.join(candidate_dir, r["bundle"]), dest],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
        repos.append({"name": r["name"], "url": r["url"], "path": dest})
    builds = []
    for b in meta["build_results"]:
        item = dict(b)
        item["build_log_path"] = os.path.join(candidate_dir, b["build_log"]) if b.get("build_log") else None
        item["run_output_path"] = os.path.join(candidate_dir, b["run_output"]) if b.get("run_output") else None
        builds.append(item)
    return (os.path.join(candidate_dir, meta["resume"]["text"]), repos, os.path.join(candidate_dir, meta["job_description"]), builds)


def main(argv):
    if len(argv) < 2 or not os.path.isdir(argv[1]):
        usage("pass a candidate folder", "python eval/show_brief.py starter-kit/candidates/candidate_01")
    resume_path, repos, jd_path, builds = load(argv[1])
    prep = brief.prepare(resume_path, repos, jd_path, builds)
    print("canary", prep["canary"][:16], "| codes", prep["codes"], "| requirements", len(prep["requirements"]))
    for p in prep["brief"]["projects"]:
        print("\n## %s (repo %s, build %s)" % (p["name"], p["repo"], p["build_status"]))
        print("  relevance:", p["relevance"])
        for c in p["claims"]:
            print("  [%s] %s" % (c["status"], c["claim"][:110]))
        for st in p["statements"]:
            print("  - %s" % st["text"][:200])
    if "--signals" in argv:
        print()
        for s in prep["signals"]:
            if s["applicable"]:
                print("  %-34s %-16s fired=%-5s strong=%-5s raw=%s" % (s["name"] + "[" + s["repo"] + "]", s["class"], s["fired"], s["strong"], s["raw_value"]))


if __name__ == "__main__":
    main(sys.argv)
