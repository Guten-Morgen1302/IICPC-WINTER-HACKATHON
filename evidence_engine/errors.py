"""Stable error codes and the adapter error envelope.

Codes never change once released; prose may. Error replies are reserved for
protocol misuse. Every data or model problem degrades into a valid reply plus
a note and a code instead.
"""

# code -> (what it means, the fix)
CODES = {
    "PROTOCOL_BEFORE_START": ("a method other than start or rank was called before start",
                              "send start first"),
    "PROTOCOL_BAD_PARAMS": ("the request params do not match the method", "fix the params named in the message"),
    "JUDGE_TIMEOUT": ("the Judge exceeded its time limit; the lexical Judge was used", "none, recorded in notes"),
    "JUDGE_INVALID_JSON": ("the Judge returned invalid JSON; the lexical Judge was used", "none, recorded in notes"),
    "JUDGE_EMPTY": ("the Judge returned no signals; the lexical Judge was used", "none, recorded in notes"),
    "JUDGE_REFUSAL": ("the Judge returned refusal-style text; the lexical Judge was used", "none, recorded in notes"),
    "JUDGE_EXCEPTION": ("the Judge raised an exception; the lexical Judge was used", "none, recorded in notes"),
    "UNKNOWN_EVIDENCE_ID": ("a Judge cited an unknown Evidence ID; it was dropped", "none, counted by the registry"),
    "REPO_UNREADABLE": ("a repository could not be read; only that repo is marked unreadable",
                        "check the bundle"),
    "BLOB_SKIPPED": ("a blob was over the size cap or binary and was skipped", "none, recorded"),
    "BUILD_RESULT_UNKNOWN": ("the build result is missing or unreadable; status is unknown", "none"),
    "SCRUB_FALLBACK": ("the resume header could not be parsed; the first 5 lines were dropped", "none"),
    "WATCHDOG_FIRED": ("a method hit the 15 s watchdog and returned a minimal reply",
                       "none; the run is not reproducible"),
    "CALIBRATION_A_UNREACHABLE": ("the Author boundary cannot be reached under the caps",
                                  "revisit the caps or the LLR table"),
    "JUDGE_UNAVAILABLE": ("the requested Judge is not built into this image; the lexical Judge is used", "none, recorded in notes"),
    "EVIDENCE_UNVERIFIED": ("a statement cited evidence that failed the registry self-check and was dropped",
                            "none, recorded"),
    "INTERNAL_ERROR": ("an unexpected exception was caught; a degraded valid reply was returned",
                       "read the traceback file named in the trace line"),
}

RECOVERY = ("retry", "fix_and_retry", "do_first", "ask_human")
SIDE_EFFECTS = ("none", "partial", "complete", "unknown")


class ProtocolError(Exception):
    def __init__(self, code, message, fix=None, recovery="fix_and_retry", side_effects="none"):
        super().__init__(message)
        assert code in CODES, code
        self.code = code
        self.message = message
        self.fix = fix or CODES[code][1]
        self.recovery = recovery
        self.side_effects = side_effects

    def envelope(self):
        return {"error": {"code": self.code, "message": "%s: %s" % (self.code, self.message),
                          "fix": self.fix, "recovery": self.recovery, "side_effects": self.side_effects}}
