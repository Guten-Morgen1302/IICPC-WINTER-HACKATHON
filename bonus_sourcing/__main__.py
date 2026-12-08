"""python -m bonus_sourcing --jd job_description.md --out out_dir [--max-candidates 5] [--bundles] [--redact] [--denylist FILE] [--cache DIR]

Exit codes: 0 candidates written, 2 the job description was refused as too vague (reason printed and saved), 3 stopped by the API limits with nothing found.
"""
import argparse
import json
import os
import sys

from . import bundles, github_api, pipeline


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--jd", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--max-candidates", type=int, default=4)
    ap.add_argument("--call-budget", type=int, default=45, help="hard cap on API requests (the unauthenticated limit is 60 per hour)")
    ap.add_argument("--bundles", action="store_true", help="also write harness-format candidate folders (clones public repositories)")
    ap.add_argument("--redact", action="store_true", help="replace handles with hashes and drop profile URLs in the saved JSON")
    ap.add_argument("--denylist", help="file of logins to skip, one per line (do-not-contact requests)")
    ap.add_argument("--cache", help="directory for cached API responses")
    args = ap.parse_args(argv[1:])
    jd = open(args.jd, encoding="utf-8").read()
    deny = [l.strip() for l in open(args.denylist, encoding="utf-8")] if args.denylist and os.path.isfile(args.denylist) else []
    client = github_api.GitHubClient(token=os.environ.get("GITHUB_TOKEN") or None, cache_dir=args.cache, call_budget=args.call_budget)
    result = pipeline.run(jd, client, max_candidates=args.max_candidates, denylist=deny, redact=args.redact)
    result["authenticated"] = bool(client.token)
    os.makedirs(args.out, exist_ok=True)
    with open(os.path.join(args.out, "candidates.json"), "w", encoding="utf-8", newline="\n") as handle:
        json.dump(result, handle, indent=2)
    if result["status"] != "ok":
        print("REFUSED: " + result["reason"])
        return 2
    print("%d candidate(s), %d API call(s), %d from cache. notes: %s" % (len(result["candidates"]), result["api_calls"], result["cache_hits"], result["notes"] or "none"))
    for c in result["candidates"]:
        print("%d. %s score %.2f (%s) verified %d, to probe in interview %d" % (c["rank"], c["login"], c["score"], c["recommendation"], len(c["verified"]), len(c["to_probe_in_interview"])))
    if args.bundles and not args.redact:
        for c in result["candidates"]:
            meta = c.get("repos_meta", {})
            folder = os.path.join(args.out, "bundles", "candidate_" + c["login"].lower())
            written = bundles.write_candidate(folder, c, jd, meta)
            print("bundle %s: %d repo(s)" % (folder, len(written["repos"])))
    return 0 if result["candidates"] or result["notes"] == [] else 3


if __name__ == "__main__":
    sys.exit(main(sys.argv))
