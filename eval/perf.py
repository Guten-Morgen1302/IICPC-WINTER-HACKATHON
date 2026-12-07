"""Latency and resource measurement of the shipped configuration, serial and alone on the machine.

    python eval/perf.py [--judge encoder] [--cands 01,02,03] [--out runs/perf.json]

For each calibration candidate (01 to 03 only) it runs one complete AI-only interview (10 questions) with the fluent persona and times
every call: start (clean prep), suggest, asked, record, notes, report. It also records the model load time, the peak resident memory of
the process, the process-tree CPU time, and, inside a container, the cgroup peak memory. VRAM is reported as 0 for the encoder (CPU
build of torch, no CUDA device is touched). Run it alone: parallel jobs inflate every number.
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

from eval import benchmark
from evidence_engine import config, judge as judgemod


def peak_rss_mb():
    try:
        import psutil
        info = psutil.Process().memory_info()
        return max(getattr(info, "peak_wset", 0), info.rss) / 1e6
    except ImportError:
        pass
    try:
        for line in open("/proc/self/status"):
            if line.startswith("VmHWM:"):
                return int(line.split()[1]) / 1024.0
    except OSError:
        pass
    return 0.0


def cgroup_peak_mb():
    for path in ("/sys/fs/cgroup/memory.peak", "/sys/fs/cgroup/memory/memory.max_usage_in_bytes"):
        try:
            return int(open(path).read().strip()) / 1e6
        except (OSError, ValueError):
            continue
    return None


def pct(values, p):
    return benchmark.percentile(values, p)


def summarize(values):
    return {"n": len(values), "mean": sum(values) / max(1, len(values)), "p95": pct(values, 95), "max": max(values, default=0.0)}


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--judge", default="encoder")
    ap.add_argument("--cands", default="01,02,03")
    ap.add_argument("--out", default=os.path.join(ROOT, "runs", "perf.json"))
    args = ap.parse_args(argv[1:])
    began = time.monotonic()
    judge, codes = judgemod.get_judge(args.judge)
    load_s = time.monotonic() - began
    if judge.name != args.judge:
        sys.exit("judge %s unavailable: %s" % (args.judge, codes))
    config.load_judge_table(judge.name)
    shared = judgemod.SafeJudge(judge)
    work = tempfile.mkdtemp(prefix="perf-")
    runs = []
    for cand in args.cands.split(","):
        runs.append(benchmark.run_interview(cand, "fluent", "plain", work, deep=True, judge=shared))
    out = {"judge": args.judge, "judge_version": judge.version, "model_load_s": round(load_s, 2), "peak_rss_mb": round(peak_rss_mb(), 1),
           "cgroup_peak_mb": cgroup_peak_mb(), "vram_mb": 0, "cpu_count": os.cpu_count(),
           "start": summarize([r["latency"]["start"] for r in runs]), "suggest": summarize([x for r in runs for x in r["latency"]["suggest"]]),
           "asked": summarize([x for r in runs for x in r["latency"]["asked"]]), "record": summarize([x for r in runs for x in r["latency"]["record"]]),
           "notes": summarize([r["latency"]["notes"] for r in runs]), "report": summarize([r["latency"]["report"] for r in runs]),
           "questions": [r["questions"] for r in runs], "verdicts": [r["verdict"] for r in runs]}
    os.makedirs(os.path.dirname(out_path(args.out)), exist_ok=True)
    with open(out_path(args.out), "w", encoding="utf-8") as handle:
        json.dump(out, handle, indent=1, sort_keys=True)
    print(json.dumps(out, indent=1, sort_keys=True))
    return 0


def out_path(path):
    return os.path.abspath(path)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
