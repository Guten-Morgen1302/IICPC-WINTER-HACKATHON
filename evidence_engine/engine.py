"""The seven methods. Gate 4: probes, planner, Judge, SPRT, notes and report are real; the only model that can enter is the
Judge, behind its interface (see judge.py).

Concurrency: every method may be abandoned by the adapter's 15 s watchdog. A method computes without holding the engine lock
and changes state only inside `with self.lock`, after checking that its call token was not cancelled, so an abandoned call can
never change the interview afterwards.
"""
import os
import threading
import time

from . import brief, config, judge as judgemod, pii, rank as rankmod, resume as resumemod
from .errors import ProtocolError
from .interview import Interview
from .registry import Registry

NO_LEVEL = {"level": None, "evidence": []}
METHODS = ("start", "suggest", "asked", "record", "notes", "report", "rank")
TURN_METHODS = ("suggest", "asked", "record", "notes", "report")


class Token(object):
    """One call's cancellation token. `done` and `result` are set by the call itself when it committed."""

    def __init__(self, deadline=None):
        self.cancelled = False
        self.done = False
        self.result = None
        self.deadline = deadline

    def time_left(self, margin=1.0):
        return None if self.deadline is None else max(0.0, self.deadline - time.monotonic() - margin)


class Engine(object):
    """`rank` is the documented exception to start-first."""

    def __init__(self, judge=None):
        self.started = False
        self.mode = "copilot"
        self.requirements = []
        self.codes = []
        self.registry = Registry()
        self.iv = None
        self.prep = None
        self.lock = threading.RLock()
        self.local = threading.local()
        self.last_notes = None
        self._judge = judge

    # ---- plumbing ---------------------------------------------------------------------------------------------------------
    def _token(self):
        return getattr(self.local, "token", None) or Token()

    def new_token(self, watchdog_s):
        return Token(time.monotonic() + watchdog_s)

    def _need_start(self, method):
        if not self.started:
            raise ProtocolError("PROTOCOL_BEFORE_START", "%s was called before start" % method, recovery="do_first")

    def _matrix(self):
        """Static coverage matrix (every cell uncovered), used when a degraded reply is needed."""
        cells = []
        for area in config.SKILL_AREAS:
            for level in config.LEVELS:
                cells.append({"text": "[coverage] %s level %d: uncovered, no answered question targeted it." % (area, level), "evidence": []})
        for req in self.requirements:
            cells.append({"text": "[coverage] job requirement: uncovered. %s" % req["text"], "evidence": []})
        return cells

    # ---- methods ---------------------------------------------------------------------------------------------------------------
    def start(self, resume, repos, job_description, build_results, mode):
        if mode not in config.MODES:
            raise ProtocolError("PROTOCOL_BAD_PARAMS", "mode must be one of %s, got %r" % (config.MODES, mode))
        registry = Registry()
        prep = brief.prepare(resume["text_path"], repos, job_description["path"], build_results, registry)
        lines = prep["resume_text"].split("\n")
        secrets = pii.collect(prep["resume"], lines)
        banned = set(secrets["name"]) | {w for w in secrets["words"] if len(w) >= 5}
        if self._judge is not None:
            safe, judge_codes = (self._judge if isinstance(self._judge, judgemod.SafeJudge) else judgemod.SafeJudge(self._judge)), []
        else:
            # models are loaded only when there is something to judge (a start with no repositories asks no probe)
            judge, judge_codes = judgemod.get_judge(os.environ.get("JUDGE") if repos else None)
            safe = judgemod.SafeJudge(judge)
            if judge.name != "lexical":                      # the lexical table is loaded when the engine is imported
                config.load_judge_table(judge.name)
        iv = Interview(prep, registry, mode, safe, banned)
        warm = getattr(safe.primary, "warm", None)
        if warm is not None:
            try:                                           # a speed-up only: any failure leaves the Judge to embed lazily
                warm([t for facts in prep["facts"].values() for t in facts.get("doc_sentences", [])])
            except Exception:
                pass
        with self.lock:
            self.mode, self.registry, self.prep, self.iv = mode, registry, prep, iv
            self.requirements = prep["requirements"]
            self.codes = list(prep["codes"]) + judge_codes
            for c in judge_codes:
                iv.codes.append(c)
            self.last_notes = None
            self.started = True
        return prep["brief"]

    def suggest(self):
        self._need_start("suggest")
        tok = self._token()
        reply, probe = self.iv.suggest_plan()
        with self.lock:
            if tok.cancelled:
                return reply
            self.iv.suggested = probe
        return reply

    def asked(self, question):
        self._need_start("asked")
        tok = self._token()
        entry = self.iv.plan_asked(question)
        if entry is None:
            return {}
        with self.lock:
            if tok.cancelled:
                return {}
            self.iv.commit_asked(entry)
        return {}

    def record(self, candidate_answer):
        self._need_start("record")
        tok = self._token()
        iv = self.iv
        with self.lock:
            if iv.pending is None and iv.suggested is not None:
                entry = iv.plan_asked(iv.suggested["question"])
                if entry is not None and not tok.cancelled:
                    iv.commit_asked(entry)
        turn = iv.prepare_turn(candidate_answer, tok.time_left())
        with self.lock:
            if tok.cancelled:
                return {"assessment": "This answer could not be judged in time.", "follow_up": None}
            iv.commit(turn)
            feedback = iv.feedback(turn)
            tok.done, tok.result = True, feedback
        return feedback

    def notes(self):
        self._need_start("notes")
        notes = self.iv.notes()
        with self.lock:
            self.last_notes = notes
        return notes

    def report(self):
        self._need_start("report")
        return self.iv.report()

    def rank(self, job_description, reports):
        """Fresh object, `start` not called: a deterministic order from the reports and the job description alone (see rank.py)."""
        return rankmod.rank(job_description, reports)

    # ---- watchdog fallback (called by the adapter after cancelling the token) ---------------------------------------------------------
    def on_watchdog(self, method, params):
        """A minimal valid reply for a method that hit the watchdog, and the state change that keeps the log consistent."""
        with self.lock:
            if self.iv is not None:
                self.iv.watchdog_fires += 1
                if "WATCHDOG_FIRED" not in self.iv.codes:
                    self.iv.codes.append("WATCHDOG_FIRED")
            if "WATCHDOG_FIRED" not in self.codes:
                self.codes.append("WATCHDOG_FIRED")
            if method == "suggest":
                return {"question": None, "reason": "A time limit was reached (WATCHDOG_FIRED); no suggestion was made."}
            if method == "asked":
                if self.iv is not None and self.iv.asked_log is not None:
                    entry = self.iv.minimal_asked(params.get("question", ""))
                    if self.iv.pending is None or self.iv.pending is not entry:
                        self.iv.commit_asked(entry)
                return {}
            if method == "record":
                if self.iv is not None:
                    self.iv.mark_unjudged(params.get("candidate_answer", ""), "WATCHDOG_FIRED")
                return {"assessment": "This answer was recorded but not judged: the time limit was reached (WATCHDOG_FIRED).", "follow_up": None}
            if method == "notes":
                base = self.last_notes or {"verified": [], "contradicted": [], "unclear": self._matrix()}
                note = {"text": "[code] WATCHDOG_FIRED: this notes reply is the last complete ledger; the current one could not be built in time.", "evidence": []}
                return {"verified": list(base["verified"]), "contradicted": list(base["contradicted"]), "unclear": list(base["unclear"]) + [note]}
            return None
