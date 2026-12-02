"""Regenerate docs/errors.md from evidence_engine/errors.py (the single source of the stable codes).

    python eval/gen_errors_doc.py
"""
import os
import sys

try:
    from eval.common import ROOT
except ImportError:
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from eval.common import ROOT

from evidence_engine.errors import CODES


def main():
    out = ["# Error codes", "",
           "Generated from `evidence_engine/errors.py` by `python eval/gen_errors_doc.py`. Codes never change once released; prose may.",
           "Error *replies* (the envelope below) are reserved for protocol misuse. Every other problem degrades into a valid reply plus a note and a code.",
           "`BUDGET_HIT:<NAME>` codes (for example `BUDGET_HIT:COMMIT_CAP`) are recorded as `heuristics` entries when a work cap in `config.py` stops work; the facts for that repository are then partial.",
           "", "```json",
           '{"error": {"code": "PROTOCOL_BEFORE_START", "message": "...", "fix": "...", "recovery": "retry|fix_and_retry|do_first|ask_human", "side_effects": "none|partial|complete|unknown"}}',
           "```", ""]
    for code in sorted(CODES):
        what, fix = CODES[code]
        out += ["## %s" % code, "", "- What: %s." % what.rstrip("."), "- Fix: %s." % fix.rstrip("."), ""]
    with open(os.path.join(ROOT, "docs", "errors.md"), "w", encoding="utf-8", newline="\n") as handle:
        handle.write("\n".join(out))
    print("wrote docs/errors.md (%d codes)" % len(CODES))


if __name__ == "__main__":
    main()
