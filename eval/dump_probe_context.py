"""Print, for each probe of one calibration repository, the question and the code or history it is about.

    python eval/dump_probe_context.py selfchat [--readme]

Used to write persona answers from the code itself. It deliberately never prints a probe's anchor (the terms a good answer
must contain), so answers written from this output are independent of the probe generator. Calibration repositories only.
"""
import os
import re
import subprocess
import sys
import tempfile

try:
    from eval.common import ROOT, usage
except ImportError:
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from eval.common import ROOT, usage

from eval import show_brief
from evidence_engine import brief, probes

CAL = {"selfchat": "01", "tlawng-raft": "01", "campus-eats": "02", "splitkar": "02", "parcel-tracker": "03", "roomsplit": "03"}


def git(repo, *args):
    return subprocess.run(["git", "-C", repo] + list(args), stdout=subprocess.PIPE, stderr=subprocess.PIPE).stdout.decode("utf-8", "replace")


def excerpt(repo, path, line, before=3, after=9):
    text = git(repo, "show", "main:" + path).split("\n")
    lo = max(1, line - before)
    return "\n".join("%4d| %s" % (n, text[n - 1][:110]) for n in range(lo, min(len(text), line + after) + 1))


def main(argv):
    if len(argv) < 2 or argv[1] not in CAL:
        usage("pass one calibration repository name: %s" % ", ".join(sorted(CAL)), "python eval/dump_probe_context.py selfchat")
    name = argv[1]
    cand = os.path.join(ROOT, "starter-kit", "candidates", "candidate_" + CAL[name])
    r, repos, j, b = show_brief.load(cand, tempfile.mkdtemp(prefix="ctx-"))
    prep = brief.prepare(r, repos, j, b)
    path = prep["repo_paths"][name]
    if "--readme" in argv:
        print(git(path, "show", "main:README.md")[:2600])
        print("FILES:", " ".join(f["path"] for f in prep["facts"][name]["files"] if not f["vendored"])[:900])
        return
    for g in probes.generate(prep, prep["registry"]):
        if g["repo"] != name:
            continue
        for p in g["probes"]:
            print("\n#### %s  [%s]" % (p["id"], p["kind"]))
            print("Q:", p["question"])
            reg = prep["registry"]
            shown = 0
            for ev in p["evidence"]:
                item = reg.evidence(ev)
                if not item or shown >= 2:
                    continue
                if item["type"] == "code":
                    print("  code %s:%d-%d" % (item["path"], item["start_line"], item["end_line"]))
                    print(excerpt(path, item["path"], item["start_line"], 2, min(14, item["end_line"] - item["start_line"] + 4)))
                    shown += 1
                elif item["type"] == "commit" and p["kind"] in ("bugfix",):
                    out = git(path, "show", "--unified=1", "--no-renames", "--format=%h %s", item["commit"])
                    print("  commit", "\n".join(out.split("\n")[:34]))
                    shown += 1
                elif item["type"] == "commit" and p["kind"] == "first_commits":
                    print("  commit", git(path, "show", "--stat", "--format=%h %s", item["commit"]).strip()[:600])
                    shown += 1


if __name__ == "__main__":
    main(sys.argv)
