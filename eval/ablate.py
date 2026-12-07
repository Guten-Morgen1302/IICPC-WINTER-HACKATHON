"""Run one Judge over the Gate 6 corpus (eval/corpus.py) exactly as an interview would, and write a row per record.

    python eval/ablate.py --judge lexical|encoder|nli|llm [--out runs/ablate-nli.json] [--timeout 12] [--limit N] [--cands 01,02,03]

The Judge runs inside the real SafeJudge (timeout, validation, lexical fallback), so a Judge that is slow or invalid is scored for
what an interview would have got, and `used` records which Judge produced the signal. `--timeout` overrides the per-call limit
(config JUDGE_TIMEOUT_S) so a slow arm can also be measured without falling back. Calibration candidates only.
"""
import argparse
import json
import os
import sys
import tempfile
import time

try:
    from eval.common import ROOT
except ImportError:
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from eval.common import ROOT

from eval import corpus
from evidence_engine import config, judge as judgemod


def rss_mb():
    try:
        import psutil
        return psutil.Process().memory_info().rss / 1e6
    except ImportError:
        try:
            import resource
            return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0
        except ImportError:
            return None


def run(judge_name, cands, timeout=None, limit=None, work=None, stride=1):
    work = work or tempfile.mkdtemp(prefix="abl-")
    rows, peak = [], 0.0
    t0 = time.monotonic()
    judge, codes = judgemod.get_judge(judge_name)
    load_s = time.monotonic() - t0
    if judge.name != judge_name:
        raise SystemExit("judge %s unavailable: %s" % (judge_name, codes))
    if timeout is not None:
        config.DEFAULTS["JUDGE_TIMEOUT_S"] = (timeout, config.DEFAULTS["JUDGE_TIMEOUT_S"][1])
    config.load_judge_table(judge.name)
    for cand in cands:
        engine, readmes, langs = corpus.start(cand, work)
        iv = engine.iv
        iv.judge = judgemod.SafeJudge(judge)
        recs = corpus.records(cand, engine, readmes, langs)
        if stride > 1:
            recs = recs[::stride]                           # a fixed, deterministic subset (every stride-th record)
        if limit:
            recs = recs[:limit]
        for rec in recs:
            probe = corpus.resolve_probe(iv, rec)
            iv.pending = {"probe": probe, "question": rec["question"] if rec["slice"] == "offscript" else probe["question"]}
            began = time.monotonic()
            turn = iv.prepare_turn(rec["answer"], None)
            took = time.monotonic() - began
            sig = turn["signals"][0] if turn["signals"] else None
            if len(rows) % 10 == 9:
                print("  %d rows, last %.1f s" % (len(rows) + 1, took), file=sys.stderr, flush=True)
            mem = rss_mb()
            peak = max(peak, mem or 0.0)
            rows.append({k: rec[k] for k in ("cand", "repo", "weak", "probe", "kind", "slice", "persona", "genuine", "expect", "question", "answer")}
                        | {"mapped_probe": probe["id"], "anchor_kind": probe["anchor"]["kind"], "scored": bool(probe["anchor"]["groups"]),
                           "relation": sig["relation"] if sig else None, "bucket": sig["confidence_bucket"] if sig else None,
                           "level_hint": sig["level_hint"] if sig else None, "used": turn["judge"], "codes": turn["codes"], "flagged": len(turn["flagged"]),
                           "seconds": round(took, 4), "rss_mb": round(mem, 1) if mem else None})
        print("cand %s done: %d rows (%.0f s elapsed)" % (cand, len(rows), time.monotonic() - t0), file=sys.stderr)
    return {"judge": judge_name, "version": judge.version, "weights_hash": judge.weights_hash, "load_seconds": round(load_s, 2),
            "peak_rss_mb": round(peak, 1), "timeout": config.get("JUDGE_TIMEOUT_S"), "llr_source": config.LLR_SOURCE, "rows": rows}


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--judge", required=True)
    ap.add_argument("--out")
    ap.add_argument("--timeout", type=float)
    ap.add_argument("--limit", type=int)
    ap.add_argument("--stride", type=int, default=1)
    ap.add_argument("--cands", default="01,02,03")
    args = ap.parse_args(argv[1:])
    result = run(args.judge, args.cands.split(","), args.timeout, args.limit, stride=args.stride)
    out = args.out or os.path.join(ROOT, "runs", "ablate-%s.json" % args.judge)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8") as handle:
        json.dump(result, handle, indent=1, sort_keys=True)
    print("wrote %s (%d rows, load %.1f s, peak RSS %s MB)" % (out, len(result["rows"]), result["load_seconds"], result["peak_rss_mb"]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
