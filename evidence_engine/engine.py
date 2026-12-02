"""The seven methods. Gate 3: the brief is prepared from the resume, job description and repositories (see brief.py).
Answers are still not judged (Gate 4), so every verdict is Inconclusive and every level is null."""
from . import brief, config
from .errors import ProtocolError
from .ingest import first_words
from .jd import BULLET as _JD_BULLET  # noqa: F401  (kept for the rank aggregate in a later gate)
from .registry import Registry

QUESTIONS = (
    ("understanding", "In a few sentences, what does {project} do?", "Level 1: what the project does."),
    ("understanding", "What happens inside {project}, step by step, when it runs?", "Level 2: how it works."),
    ("ownership", "Which part of {project} took you the longest to write?", "An author can say where the time went."),
    ("design_reasoning", "Why is {project} structured the way it is?", "Level 3: why a trade-off was made."),
    ("ownership", "How did you find the hardest bug you fixed in {project}?", "Debugging stories are hard to fake."),
    ("understanding", "How do you build {project}?", "Comparable with the build result."),
    ("design_reasoning", "What would break first in {project} if the input became ten times larger?",
     "Level 4: adapting to new constraints."),
    ("job_fit", "Which requirement of this job does {project} show best?", "Links the project to the job."),
    ("design_reasoning", "With one more week, what would you change in {project}?", "Shows the known weak spots."),
    ("ownership", "What did you build first in {project}?", "Comparable with the commit history."),
)
NO_LEVEL = {"level": None, "evidence": []}
METHODS = ("start", "suggest", "asked", "record", "notes", "report", "rank")


class Engine(object):
    """`rank` is the documented exception to start-first."""

    def __init__(self):
        self.started = False
        self.mode = "copilot"
        self.projects = []
        self.requirements = []
        self.turns = []
        self.question = ""
        self.asked_count = 0
        self.codes = []  # stable codes recorded during the run
        self.registry = Registry()
        self.facts = {}
        self.prep = None
        self.extra_heuristics = []
        self.ledger = {"verified": [], "contradicted": [], "unclear": []}

    def _need_start(self, method):
        if not self.started:
            raise ProtocolError("PROTOCOL_BEFORE_START", "%s was called before start" % method, recovery="do_first")

    def start(self, resume, repos, job_description, build_results, mode):
        if mode not in config.MODES:
            raise ProtocolError("PROTOCOL_BAD_PARAMS", "mode must be one of %s, got %r" % (config.MODES, mode))
        self.mode = mode
        self.turns, self.question, self.asked_count = [], "", 0
        self.registry = Registry()
        prep = brief.prepare(resume["text_path"], repos, job_description["path"], build_results, self.registry)
        self.prep = prep
        self.codes = list(prep["codes"])
        self.facts = prep["facts"]
        self.extra_heuristics = list(prep["heuristics"])
        self.ledger = prep["notes"]
        self.requirements = prep["requirements"]
        self.projects = []
        for p in prep["brief"]["projects"]:
            ev = []
            for st in p["statements"]:
                if st["evidence"] and st["evidence"][0] not in ev:
                    ev.append(st["evidence"][0])
            self.projects.append({"name": p["name"], "repo": p["repo"], "evidence": ev[:2]})
        self.started = True
        return prep["brief"]

    def suggest(self):
        self._need_start("suggest")
        number = self.asked_count + 1
        limit = config.get("QUESTION_LIMIT")
        if number > limit:
            return {"question": None, "reason": "The limit of %d questions is reached." % limit}
        if self.mode == "ai_only" and number > config.get("SKELETON_AI_ONLY_QUESTIONS"):
            return {"question": None, "reason": "AI-only skeleton: stops after %d questions." % config.get("SKELETON_AI_ONLY_QUESTIONS")}
        area, question, reason = QUESTIONS[number - 1]
        if not self.projects:
            return {"question": question.format(project="your main project"), "reason": reason, "area": area}
        project = self.projects[(number - 1) % len(self.projects)]
        reply = {"question": question.format(project=project["name"]), "reason": reason, "area": area, "project": project["name"]}
        if project["evidence"]:
            reply["evidence"] = project["evidence"]
        return reply

    def asked(self, question):
        self._need_start("asked")
        if self.asked_count < config.get("QUESTION_LIMIT"):
            self.asked_count += 1
        self.question = question
        return {}

    def record(self, candidate_answer):
        self._need_start("record")
        words, quote = first_words(candidate_answer)
        self.turns.append({"question": self.question, "words": words, "quote": quote})
        feedback = {"assessment": "Turn %d is recorded. The answer has %d word(s). Answers are not judged yet (Gate 4)."
                    % (len(self.turns), words), "follow_up": None}
        if words == 0:
            feedback["follow_up"] = "The answer was empty. Could you answer the last question again?"
        if quote is not None:
            feedback["evidence"] = [{"type": "answer", "turn": len(self.turns), "quote": quote}]
        return feedback

    def _matrix(self):
        """Coverage matrix: 12 cells (3 skill areas x levels 1-4) plus one per requirement, all as `unclear` notes whose
        text starts with `[coverage]`. Invariant: the cell notes always total 12 + N."""
        cells = []
        for area in config.SKILL_AREAS:
            for level in config.LEVELS:
                cells.append({"text": "[coverage] %s level %d: uncovered, no answered question targeted it." % (area, level), "evidence": []})
        for req in self.requirements:
            cells.append({"text": "[coverage] job requirement: uncovered. %s" % req["text"], "evidence": []})
        return cells

    def notes(self):
        self._need_start("notes")
        return {"verified": list(self.ledger["verified"]), "contradicted": list(self.ledger["contradicted"]),
                "unclear": list(self.ledger["unclear"]) + self._matrix()}

    def _answer_evidence(self):
        return [{"type": "answer", "turn": n, "quote": t["quote"]} for n, t in enumerate(self.turns, 1) if t["quote"] is not None]

    def report(self):
        self._need_start("report")
        by_name = {p["name"]: p for p in self.prep["brief"]["projects"]}
        return {
            "verdict": "Inconclusive",
            "evidence": self._answer_evidence(),
            "summary": "Gate 3: the brief is built, answers are not judged yet, so the verdict is Inconclusive and every level is null. "
            "A null level means not covered. %d answer(s) were recorded." % len(self.turns),
            "projects": [{"name": p["name"], "repo": p["repo"], "verdict": "Inconclusive", "evidence": p["evidence"]} for p in self.projects],
            "skills": {area: dict(NO_LEVEL) for area in config.SKILL_AREAS},
            "job_fit": [{"requirement": req["text"], "level": None,
                         "evidence": [{"type": "job_description", "quote": req["text"]}]} for req in self.requirements],
            "heuristics": config.heuristics() + list(self.extra_heuristics),
        }

    def rank(self, job_description, reports):
        # Fresh object, start was not called. Gate 3: ordered by candidate id.
        return {"ranking": [{"candidate": e["candidate"],
                             "reason": "Gate 3: nothing is compared yet; ordered by candidate id."}
                            for e in sorted(reports, key=lambda e: e["candidate"])]}
