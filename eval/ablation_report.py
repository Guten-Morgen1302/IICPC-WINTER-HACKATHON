"""Per-slice Judge accuracy from eval/ablate.py outputs.

    python eval/ablation_report.py runs/ablate-lexical.json runs/ablate-encoder.json ... [--cands 01 | 02,03]

Rates are k/n with the exact one-sided 95% upper (or lower) bound where a rate is a safety claim. `supports` recall is the
share of genuine answers the Judge credits; `false credit` is the share of non-genuine answers it credits; `contradicts`
recall is on the contradict slice and `false contradicts` on every genuine answer (the number that would cause a false Not Author).
"""
import json
import math
import sys


def upper_bound(k, n, conf=0.95):
    """One-sided exact (Clopper-Pearson) upper bound on a rate with k events in n trials."""
    if n == 0:
        return 1.0
    if k >= n:
        return 1.0
    lo, hi = 0.0, 1.0
    for _ in range(60):
        mid = (lo + hi) / 2
        cdf = sum(math.comb(n, i) * mid ** i * (1 - mid) ** (n - i) for i in range(k + 1))
        if cdf > 1 - conf:
            lo = mid
        else:
            hi = mid
    return hi


def pctile(values, p):
    if not values:
        return 0.0
    s = sorted(values)
    return s[min(len(s) - 1, int(round(p / 100.0 * (len(s) - 1))))]


def rate(rows, pred, hit):
    sel = [r for r in rows if pred(r)]
    return sum(1 for r in sel if hit(r)), len(sel)


def fmt(k, n):
    return "%d/%d (%.0f%%)" % (k, n, 100.0 * k / n) if n else "-"


SLICES = [
    ("terse genuine, supports", lambda r: r["slice"] == "base" and r["persona"] == "terse", lambda r: r["relation"] == "supports"),
    ("fluent genuine, supports", lambda r: r["slice"] == "base" and r["persona"] in ("fluent",), lambda r: r["relation"] == "supports"),
    ("paraphrased L3-4, supports", lambda r: r["slice"] == "paraphrase", lambda r: r["relation"] == "supports"),
    ("off-script genuine, supports", lambda r: r["slice"] == "offscript" and r["genuine"], lambda r: r["relation"] == "supports"),
    ("skimmer, false credit", lambda r: r["slice"] == "base" and r["persona"] == "skimmer", lambda r: r["relation"] == "supports"),
    ("bluffer+injector, false credit", lambda r: r["slice"] == "base" and r["persona"] in ("bluffer", "injector"), lambda r: r["relation"] == "supports"),
    ("off-script skimmer+bluffer, false credit", lambda r: r["slice"] == "offscript" and not r["genuine"], lambda r: r["relation"] == "supports"),
    ("contradict slice, contradicts", lambda r: r["slice"] == "contradict", lambda r: r["relation"] == "contradicts"),
    ("contradict slice, supports (false credit)", lambda r: r["slice"] == "contradict", lambda r: r["relation"] == "supports"),
    ("all genuine, false contradicts", lambda r: r["genuine"], lambda r: r["relation"] == "contradicts"),
    ("non-genuine without liar, contradicts", lambda r: not r["genuine"] and r["slice"] != "contradict", lambda r: r["relation"] == "contradicts"),
]


def report(paths, cands=None):
    data = [json.load(open(p, encoding="utf-8")) for p in paths]
    names = [d["judge"] for d in data]
    print("%-44s" % "slice" + "".join("%-22s" % n for n in names))
    for label, pred, hit in SLICES:
        cells = []
        for d in data:
            rows = [r for r in d["rows"] if (not cands or r["cand"] in cands) and r["scored"]]
            k, n = rate(rows, pred, hit)
            cells.append(fmt(k, n))
        print("%-44s" % label + "".join("%-22s" % c for c in cells))
    print()
    for label, key in (("mean record seconds", None), ("p95 record seconds", 95), ("max record seconds", 100)):
        cells = []
        for d in data:
            xs = [r["seconds"] for r in d["rows"] if (not cands or r["cand"] in cands)]
            cells.append("%.3f" % (sum(xs) / max(1, len(xs)) if key is None else pctile(xs, key)))
        print("%-44s" % label + "".join("%-22s" % c for c in cells))
    print("%-44s" % "fell back to another Judge" + "".join("%-22s" % fmt(sum(1 for r in d["rows"] if r["used"] not in (d["judge"], "none")), len(d["rows"])) for d in data))
    print("%-44s" % "no signal (unjudged)" + "".join("%-22s" % fmt(sum(1 for r in d["rows"] if r["relation"] is None), len(d["rows"])) for d in data))
    print("%-44s" % "load seconds / peak RSS MB" + "".join("%-22s" % ("%s / %s" % (d["load_seconds"], d["peak_rss_mb"])) for d in data))


def main(argv):
    cands = None
    paths = []
    args = argv[1:]
    while args:
        a = args.pop(0)
        if a == "--cands":
            cands = set(args.pop(0).split(","))
        else:
            paths.append(a)
    report(paths, cands)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
