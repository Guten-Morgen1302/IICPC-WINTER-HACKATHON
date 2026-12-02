"""Shared error helper for every eval script: a code, what happened, and the fix. Exit 2 for usage errors,
1 for failures (for example CALIBRATION_A_UNREACHABLE)."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


def fail(code, what, fix, exit_code=1):
    sys.stderr.write("%s: %s\nfix: %s\n" % (code, what, fix))
    sys.exit(exit_code)


def usage(what, fix):
    fail("USAGE", what, fix, exit_code=2)
