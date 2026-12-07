"""Single source of every declared default.

Each entry has a name, a value and a one-line rationale. The report's
`heuristics` list is generated from this table, so the plan, the code and the
report cannot drift apart. Enums are defined here once and used everywhere.
"""
import math
import os

# ---- enums -----------------------------------------------------------------
MODES = ("copilot", "ai_only")
VERDICTS = ("Author", "Not Author", "Inconclusive")
AREAS = ("ownership", "understanding", "design_reasoning", "job_fit")
SKILL_AREAS = ("ownership", "understanding", "design_reasoning")
LEVELS = (1, 2, 3, 4)
INJECTION_POLICIES = ("zero_weight", "negative")
JUDGES = ("lexical", "encoder", "nli", "llm")

# ---- SPRT (Wald 1945) -------------------------------------------------------
ALPHA = 0.15  # P(accept Author | not author): a missed cheater, the cheaper error
BETA = 0.02   # P(accept Not Author | author): a false accusation, the costly error
BOUND_A = math.log((1 - BETA) / ALPHA)   # Author boundary, 1.877
BOUND_B = math.log(BETA / (1 - ALPHA))   # Not Author boundary, -3.750
NOT_AUTHOR_EXTRA_MARGIN = 0.5

# ---- declared defaults: (value, rationale) -----------------------------------
DEFAULTS = {
    "DEEP_PROBES": (1, "1 adds probes from deeper internals (a test's assertions, an error path, a named constant); 0 is the Gate 4 probe set"),
    "COVERED_CELL_WEIGHT_PCT": (25, "a probe that only repeats cells already covered keeps this percent of its information gain, so a project with few good probes can still gather evidence"),
    "QUESTION_LIMIT": (10, "PS3 rule: at most 10 questions per interview"),
    "WATCHDOG_S": (15, "hard safety limit under the harness 20 s per-call limit"),
    "JUDGE_TIMEOUT_S": (12, "Judge call limit, then fall back to the lexical Judge"),
    "GIT_TIMEOUT_S": (30, "per git subprocess call"),
    "GIT_REPO_TIMEOUT_S": (120, "per repository total git time"),
    "GIT_OUTPUT_CAP_BYTES": (16 * 1024 * 1024, "output cap per git call"),
    "COMMIT_CAP": (20000, "commits read per repository"),
    "SENTENCE_CAP": (60, "sentences embedded per answer"),
    "ANCHOR_CAP": (30, "anchors scored per call"),
    "ANSWER_CHAR_CAP": (8000, "answer characters judged; quotes come from the original"),
    "BLOB_CAP_BYTES": (1024 * 1024, "blobs over 1 MB are skipped and recorded"),
    "GUARD_BAND": (1e-5, "encoder scores within this of a threshold snap to the conservative side"),
    "IDENTITY_SIMILARITY": (0.85, "Jaro-Winkler threshold for the candidate's git identity"),
    "FILE_CAP": (3000, "files inventoried per repository"),
    "PARSE_FILE_CAP": (800, "files parsed for symbols, imports and tests per repository"),
    "TOTAL_READ_BYTES_CAP": (48 * 1024 * 1024, "blob bytes read per repository"),
    "LINE_LENGTH_CAP": (400, "characters of a line given to a regular expression"),
    "SYMBOL_CAP_PER_FILE": (300, "symbols recorded per file"),
    "SPAN_CAP": (20000, "evidence spans registered per repository"),
    "BLAME_FILE_CAP": (60, "files blamed per repository, in sorted path order"),
    "BLAME_LINE_CAP": (20000, "lines blamed per repository"),
    "BRACE_SCAN_LINES": (2000, "lines scanned to find the end of a brace-delimited symbol"),
    "LOG_BYTES_CAP": (2 * 1024 * 1024, "build log and run output bytes read"),
    "TEST_SPAN_CAP": (200, "test declarations cited per file"),
    "STATEMENT_EVIDENCE_CAP": (3, "evidence objects per brief statement"),
    "BULK_SHARE": (0.8, "bulk_import fires when the largest commit adds at least this share of all lines added (tuned on calibration repos only)"),
    "BULK_MAX_COMMITS": (5, "bulk_import needs at most this many commits (a real history has more)"),
    "BULK_MIN_CLAIM_DAYS": (14, "bulk_import only applies against a claimed duration of at least this many days"),
    "WINDOW_RATIO": (3.0, "claimed duration versus history span differing by more than this factor is a mismatch (Next Steps: 3x)"),
    "WINDOW_MIN_SPAN_DAYS": (7.0, "history spans shorter than this count as this long when comparing, so a one-week sprint is not a mismatch"),
    "WINDOW_OVERLAP_MIN": (0.5, "share of commits that must fall inside the claimed window plus grace"),
    "WINDOW_GRACE_DAYS": (31, "resume dates are month precise; this many days either side of the claimed window still count as inside"),
    "ENTROPY_BINS": (10, "equal-time bins for the commit timeline entropy"),
    "ENTROPY_LOW": (0.35, "normalised commit timeline entropy below this is flagged as a burst (informational)"),
    "ENTROPY_MIN_COMMITS": (4, "fewer commits than this give no entropy verdict"),
    "AUTHOR_SOLO_MIN_SHARE": (0.2, "claimed solo ownership with an authored share of surviving lines below this is a strong R signal"),
    "TEAM_REPO_AUTHORS": (2, "this many distinct authors or more makes a repository a team repository"),
    "TEST_COUNT_TOLERANCE": (0.2, "a claimed test count above the observed count by more than this fraction is contradicted"),
    "ROADMAP_CAP": (40, "roadmap lines recorded per repository"),
    "INJECTION_CAP": (20, "injection hits recorded per repository"),
    "DECISION_CAP": (60, "design decision hits recorded per repository"),
    "SUPPORT_MIN_PCT": (50, "an anchor is supported when at least this percent of its term groups are matched (and every required group)"),
    "HIGH_PCT": (80, "support at or above this percent of groups is high confidence"),
    "MEDIUM_PCT": (60, "support at or above this percent of groups is medium confidence"),
    "ANCHOR_LLR_CAP": (1.5, "each anchor contributes at most this much log-odds"),
    "REPEAT_DISCOUNT": (0.5, "an anchor hit by two or more probes is multiplied by this"),
    "AREA_LLR_CLIP": (3.0, "the anchors of one area add at most this much log-odds"),
    "PRIOR_CAP": (1.5, "the repository prior is clipped to this log-odds"),
    "PRIOR_CLEAN_BONUS": (0.4, "prior bonus: identity resolved, authored >= 80% of lines, >= 5 commits and no strong signal"),
    "PRIOR_STRONG_R": (-0.8, "prior penalty per strong R signal"),
    "PRIOR_STRONG_C": (-0.5, "prior penalty per strong C contradiction"),
    "ABSENT_LLR_FLOOR": (-0.5, "absent and off_topic answers never move the sum below this per anchor (a terse genuine author is not accused)"),
    "FOLLOWUPS_PER_ANCHOR": (2, "follow-ups spent on one anchor at most"),
    "FOLLOWUPS_PER_PROJECT": (1, "follow-ups spent on one project when two or more projects are probed"),
    "MIN_ANSWERED_FOR_STOP": (3, "answered probes a project needs before a boundary can end an AI-only interview"),
    "MIN_ANSWERED_FOR_VERDICT": (2, "a project with fewer answered probes is Inconclusive"),
    "LOW_QUALITY_MIN_PROBES": (4, "fewer probes than this with lookup resistance >= LOOKUP_MIN marks the project LOW_PROBE_QUALITY"),
    "LOOKUP_MIN": (0.3, "lookup resistance at or above this counts as a good probe"),
    "HISTORY_PROBE_COMMITS": (2, "bug-fix style history probes per repository"),
    "DIFF_BYTES_CAP": (200000, "bytes of one commit diff read for a history probe"),
    "NEGATION_GUARD": (0, "OFF (measured, rejected): words inside a negation's scope are not matched to anchor terms (evidence_engine/guards.py); cost 4 genuine terse credits for 0 liars caught"),
    "NUMBER_GUARD": (0, "OFF (measured, rejected): a constant answer stating a number different from the code fact is a contradiction; +1 of 27 liars, too thin to ship"),
    "LOW_QUALITY_A_MARGIN": (1.0, "weak-evidence repos (LOW_PROBE_QUALITY) raise the Author boundary to A + this, instead of a hard cap"),
    
}
# Provisional (relation, confidence bucket) -> LLR table. Gate 5's calibration script replaces it, per Judge arm, with
# values computed from labelled interviews of the calibration set; until then these are declared defaults.
LLR_TABLE = {
    ("supports", "low"): 0.3, ("supports", "medium"): 0.6, ("supports", "high"): 0.9,
    ("contradicts", "low"): -0.4, ("contradicts", "medium"): -0.8, ("contradicts", "high"): -1.2,
    ("absent", "low"): -0.1, ("absent", "medium"): -0.3, ("absent", "high"): -0.5,
    ("off_topic", "low"): -0.1, ("off_topic", "medium"): -0.3, ("off_topic", "high"): -0.5,
}
LLR_SOURCE = "provisional default table; Gate 5 replaces it with the calibration run"
CALIBRATION_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "calibration", "lexical.json")


def load_llr(path):
    """Replace LLR_TABLE in place with a calibration run's table (a JSON file written by eval/calibrate.py) and return
    its input hash. The file is versioned and records the labelled-interview counts it was computed from."""
    import json
    with open(path, encoding="utf-8") as handle:
        data = json.load(handle)
    LLR_TABLE.clear()
    for key, value in data["table"].items():
        relation, bucket = key.split("|")
        LLR_TABLE[(relation, bucket)] = float(value)
    global LLR_SOURCE
    LLR_SOURCE = "calibration run %s (judge %s)" % (data["input_hash"], data["judge"])
    return data["input_hash"]


def load_judge_table(name):
    """Load the LLR table calibrated for the Judge `name` (calibration/<name>.json) when that file exists; returns True if it did.
    Each Judge arm has its own table: the cells mean different things for a lexical and a semantic Judge."""
    path = os.path.join(os.path.dirname(CALIBRATION_FILE), "%s.json" % name)
    if not os.path.exists(path):
        return False
    load_llr(path)
    return True


RELATIONS = ("supports", "contradicts", "absent", "off_topic")
BUCKETS = ("low", "medium", "high")
LLR_DEFAULTS = dict(LLR_TABLE)   # the declared defaults; a calibration run keeps them for relations it has no data for
INJECTION_POLICY = "zero_weight"  # one-line policy edit once organisers answer Open Question 1
# `zero_weight`: injected text is flagged and changes nothing (the PDF: it must not influence the result).
# `negative`: a flag may only lower a level or verdict tier, never raise one (the meeting transcript).
# The environment variable EVIDENCE_INJECTION_POLICY overrides it for a run and is recorded in `heuristics`.


def injection_policy():
    """The injection policy in force: the environment override when valid, else the declared default."""
    policy = os.environ.get("EVIDENCE_INJECTION_POLICY")
    return policy if policy in INJECTION_POLICIES else INJECTION_POLICY


def watchdog_s():
    """The per-call watchdog in seconds. EVIDENCE_WATCHDOG_S overrides it for tests; an override is recorded in `heuristics`
    and marks the run non-reproducible."""
    raw = os.environ.get("EVIDENCE_WATCHDOG_S")
    try:
        return float(raw) if raw else float(DEFAULTS["WATCHDOG_S"][0])
    except ValueError:
        return float(DEFAULTS["WATCHDOG_S"][0])


def get(name):
    return DEFAULTS[name][0]


def runtime_switches():
    """Environment switches that are set; each is recorded in `heuristics`."""
    switches = {}
    judge = os.environ.get("JUDGE")
    if judge:
        switches["JUDGE"] = judge if judge in JUDGES else "lexical"
    policy = os.environ.get("EVIDENCE_INJECTION_POLICY")
    if policy:
        switches["EVIDENCE_INJECTION_POLICY"] = policy if policy in INJECTION_POLICIES else INJECTION_POLICY
    if os.environ.get("EVIDENCE_WATCHDOG_S"):
        switches["EVIDENCE_WATCHDOG_S"] = os.environ["EVIDENCE_WATCHDOG_S"] + " (override: the run is not reproducible)"
    if os.environ.get("EVIDENCE_TRACE"):
        switches["EVIDENCE_TRACE"] = os.environ["EVIDENCE_TRACE"]
    return switches


def heuristics():
    """The `heuristics` list of a report, generated from this table."""
    entries = [
        {"name": "sprt_boundary_A", "raw_value": round(BOUND_A, 3),
         "threshold": "sum >= A decides Author", "verdict": "applied by the verdict engine",
         "source": "Wald 1945, alpha=%s" % ALPHA},
        {"name": "sprt_boundary_B", "raw_value": round(BOUND_B, 3),
         "threshold": "sum <= B - %s and the structural rule decides Not Author" % NOT_AUTHOR_EXTRA_MARGIN,
         "verdict": "applied by the verdict engine", "source": "Wald 1945, beta=%s" % BETA},
        {"name": "injection_policy", "raw_value": injection_policy(), "threshold": "zero_weight or negative",
         "verdict": "text in README, comments, commits and answers is data", "source": "declared default"},
    ]
    for (relation, bucket), llr in sorted(LLR_TABLE.items()):
        entries.append({"name": "llr[%s,%s]" % (relation, bucket), "raw_value": llr, "threshold": "none",
                        "verdict": "log-likelihood ratio added for an anchor with this relation and confidence",
                        "source": LLR_SOURCE})
    for name in sorted(DEFAULTS):
        value, why = DEFAULTS[name]
        entries.append({"name": name, "raw_value": value, "threshold": "none",
                        "verdict": "declared default", "source": why})
    for name, value in sorted(runtime_switches().items()):
        entries.append({"name": "switch_" + name, "raw_value": value, "threshold": "none",
                        "verdict": "set by environment", "source": "runtime switch"})
    return entries


if os.path.exists(CALIBRATION_FILE):
    load_llr(CALIBRATION_FILE)
