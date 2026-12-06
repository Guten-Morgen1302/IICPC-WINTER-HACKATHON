"""Print a compact comparison of benchmark result files:  python eval/bench_report.py runs/bench-a.json runs/bench-b.json ..."""
import json
import sys

ORDER = {"Author": 0, "Inconclusive": 1, "Not Author": 2}


def load(path):
    d = json.load(open(path))
    per = {}
    for r in d["results"]:
        key = "%s/%s" % (r["persona"], r["variant"])
        a = per.setdefault(key, [0, 0, 0, 0, 0])
        for v in r["projects"].values():
            a[ORDER[v]] += 1
        a[3] += r["questions"]
        a[4] += 1
    return d, per


def main(paths):
    loaded = [(p,) + load(p) for p in paths]
    keys = sorted({k for _p, _d, per in loaded for k in per})
    print("%-18s" % "persona/variant" + "".join("| %-22s" % p.split("/")[-1][:22] for p, _d, _p in loaded))
    print("%-18s" % "(A/I/N, mean q)" + "".join("| %-22s" % "" for _ in loaded))
    for k in keys:
        row = "%-18s" % k
        for _p, _d, per in loaded:
            a = per.get(k)
            row += "| %-22s" % ("%d/%d/%d  q=%.1f" % (a[0], a[1], a[2], a[3] / a[4]) if a else "-")
        print(row)
    for p, d, _per in loaded:
        m = d["metrics"]
        print("\n%s  [%s, deep=%s]" % (p, d["llr_source"][:40], d["deep"]))
        for name in ("genuine_plain", "genuine_squashed", "non_genuine", "terse_vs_fluent", "ai_only_stop_turn"):
            print("  %-18s %s" % (name, {k: (round(v, 2) if isinstance(v, float) else v) for k, v in m[name].items()}))
        print("  latency_s          %s" % {k: round(v, 3) for k, v in m["latency_s"].items()})


if __name__ == "__main__":
    main(sys.argv[1:])
