"""Hand-written persona answers for the calibration repositories (candidates 01 to 03).

Written by the project author from the repository code and README, using `eval/dump_probe_context.py`, which shows a probe's
question and the code or diff it is about but never its anchor terms. So the answers are independent of the probe generator.
They are NOT independent of the Judge's author (the same person), and that caveat is stated in SOLUTION.md.

Each module defines ANSWERS: {probe_id: {"fluent": text, "terse": text}} for the genuine author personas. Optional "f" keys hold
a second answer used for a follow-up question; without one a genuine persona repeats its answer.
"""
