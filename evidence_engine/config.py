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
    "LOW_QUALITY_A_MARGIN": (1.0, "weak-evidence repos (LOW_PROBE_QUALITY) raise the Author boundary to A + this, instead of a hard cap"),
    "SKELETON_AI_ONLY_QUESTIONS": (5, "Gate 1 skeleton only: ai_only ends after this many questions"),
}
INJECTION_POLICY = "zero_weight"  # one-line policy edit once organisers answer Open Question 1


def get(name):
    return DEFAULTS[name][0]


def runtime_switches():
    """Environment switches that are set; each is recorded in `heuristics`."""
    switches = {}
    judge = os.environ.get("JUDGE")
    if judge:
        switches["JUDGE"] = judge if judge in JUDGES else "lexical"
    if os.environ.get("EVIDENCE_TRACE"):
        switches["EVIDENCE_TRACE"] = os.environ["EVIDENCE_TRACE"]
    return switches


def heuristics():
    """The `heuristics` list of a report, generated from this table."""
    entries = [
        {"name": "sprt_boundary_A", "raw_value": round(BOUND_A, 3),
         "threshold": "sum >= A decides Author", "verdict": "declared, not yet applied (Gate 1 skeleton)",
         "source": "Wald 1945, alpha=%s" % ALPHA},
        {"name": "sprt_boundary_B", "raw_value": round(BOUND_B, 3),
         "threshold": "sum <= B - %s and the structural rule decides Not Author" % NOT_AUTHOR_EXTRA_MARGIN,
         "verdict": "declared, not yet applied (Gate 1 skeleton)", "source": "Wald 1945, beta=%s" % BETA},
        {"name": "injection_policy", "raw_value": INJECTION_POLICY, "threshold": "none",
         "verdict": "text in README, comments, commits and answers is data", "source": "declared default"},
        {"name": "sprt_sum", "raw_value": 0.0, "threshold": "none",
         "verdict": "no evidence scored yet (Gate 1 skeleton)", "source": "declared default"},
    ]
    for name in sorted(DEFAULTS):
        value, why = DEFAULTS[name]
        entries.append({"name": name, "raw_value": value, "threshold": "none",
                        "verdict": "declared default", "source": why})
    for name, value in sorted(runtime_switches().items()):
        entries.append({"name": "switch_" + name, "raw_value": value, "threshold": "none",
                        "verdict": "set by environment", "source": "runtime switch"})
    return entries
