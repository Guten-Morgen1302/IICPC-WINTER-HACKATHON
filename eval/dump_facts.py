"""Dump the fact base and the Evidence ID Registry of one repository as JSON. A permanent tool.

    python eval/dump_facts.py PATH [--name NAME] [--out FILE] [--summary] [--no-verify]

PATH is a git repository folder or a .bundle file (cloned to a temporary folder). Exit codes: 0 ok, 1 failure,
2 usage error. With --summary only counts and the budget hits are printed.
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile

try:
    from eval.common import fail, usage
except ImportError:  # run as a script from another folder
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from eval.common import fail, usage

from evidence_engine import factbase
from evidence_engine.registry import Registry


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("path")
    parser.add_argument("--name")
    parser.add_argument("--out")
    parser.add_argument("--summary", action="store_true")
    parser.add_argument("--no-verify", action="store_true")
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        raise SystemExit(2 if exc.code else 0)
    if not os.path.exists(args.path):
        usage("%s does not exist" % args.path, "pass a git folder or a .bundle file")
    work = None
    repo_path = args.path
    if args.path.endswith(".bundle"):
        work = tempfile.mkdtemp(prefix="dumpfacts-")
        repo_path = os.path.join(work, "repo")
        done = subprocess.run(["git", "clone", "-q", "--branch", "main", args.path, repo_path],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if done.returncode != 0:
            fail("REPO_UNREADABLE", "git could not clone the bundle: %s" % done.stderr.decode("utf-8", "replace")[:200],
                 "check that the bundle has a branch main")
    if work is None and subprocess.run(["git", "-C", repo_path, "rev-parse", "--verify", "--quiet", "main^{commit}"],
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode != 0:
        # development convenience only: the harness always provides branch main
        work = tempfile.mkdtemp(prefix="dumpfacts-")
        clone = os.path.join(work, "repo")
        done = subprocess.run(["git", "clone", "-q", repo_path, clone], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if done.returncode == 0:
            subprocess.run(["git", "-C", clone, "branch", "-m", "main"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            repo_path = clone
    name = args.name or os.path.basename(args.path).replace(".bundle", "").rstrip("/\\") or "repo"
    registry = Registry()
    try:
        facts = factbase.build_repo_facts(name, repo_path, registry)
    except factbase.NotARepository as exc:
        fail("REPO_UNREADABLE", str(exc), "point at a git repository")
    problems = [] if args.no_verify else registry.verify({name: repo_path})
    out = {"facts": facts, "registry_ids": registry.ids(), "verify_problems": problems}
    if args.summary:
        t = facts["tests"]
        out = {"repo": name, "head": facts["head"], "files": len(facts["files"]), "symbols": len(facts["symbols"]),
               "imports": len(facts["imports"]), "manifests": len(facts["manifests"]), "test_declarations": t["total"],
               "commits": (facts["history"] or {}).get("total_commits"), "registry_items": len(registry),
               "budget_hits": facts["budget_hits"], "verify_problems": len(problems)}
    text = json.dumps(out, indent=1, sort_keys=True)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as handle:
            handle.write(text + "\n")
    else:
        print(text)
    if problems:
        fail("EVIDENCE_UNVERIFIED", "%d registry item(s) failed the self-check, first: %s" % (len(problems), problems[0]),
             "this is a bug in the fact base; fix before Gate 2 exits")
    return 0


if __name__ == "__main__":
    sys.exit(main())
