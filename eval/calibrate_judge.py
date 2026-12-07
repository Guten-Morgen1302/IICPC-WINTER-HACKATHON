"""Fit one Judge arm's LLR table from its eval/ablate.py output (all slices, calibration candidates 01 to 03).

    python eval/calibrate_judge.py runs/ablate-encoder.json [--out evidence_engine/calibration/encoder.json]

Same formula, smoothing, back-off and sanity rules as eval/calibrate.py (`fit`); the labels are the corpus labels: genuine
(fluent, terse, team contributor, paraphraser, off-script genuine) against non-genuine (skimmer, bluffer, injector, liar).
`contradicts` now has data from the liar slice, so it is calibrated whenever a Judge produced at least 5 such observations;
otherwise the declared default is kept and said so. The table is in-sample (the thresholds of the semantic Judges were set on
candidate 01 only; the table uses 01 to 03), exactly like the Gate 5 lexical table.
"""
import argparse
import json
import os
import sys

try:
    from eval.common import ROOT
except ImportError:
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from eval.common import ROOT

from eval import calibrate
from evidence_engine import config


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("ablate")
    ap.add_argument("--out")
    ap.add_argument("--folds-dir")
    args = ap.parse_args(argv[1:])
    data = json.load(open(args.ablate, encoding="utf-8"))
    rows = [{"candidate": r["cand"], "probe": r["mapped_probe"], "persona": r["persona"], "genuine": r["genuine"], "relation": r["relation"], "bucket": r["bucket"]}
            for r in data["rows"] if r["relation"] is not None and r["scored"]]
    payload = calibrate.payload(rows, "all calibration candidates, all slices")
    payload["judge"] = data["version"]
    payload["weights_hash"] = data["weights_hash"]
    out = args.out or os.path.join(ROOT, "evidence_engine", "calibration", "%s.json" % data["judge"])
    calibrate.write(out, payload)
    if args.folds_dir:
        for held in ("01", "02", "03"):
            part = calibrate.payload([r for r in rows if r["candidate"] != held], "without candidate " + held)
            part["judge"] = data["version"]
            calibrate.write(os.path.join(args.folds_dir, "fold-without-%s.json" % held), part)
    print("%s: %d genuine, %d non-genuine, input hash %s -> %s" % (data["judge"], payload["labels"]["genuine"], payload["labels"]["non_genuine"], payload["input_hash"], out))
    for key in sorted(payload["counts"]):
        c = payload["counts"][key]
        print("  %-20s genuine %3d  non-genuine %3d  LLR %7.3f" % (key, c["genuine"], c["non_genuine"], payload["table"][key]))
    for note in payload["notes"]:
        print("  note:", note)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
