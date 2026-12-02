"""The seven methods. Gate 1 skeleton: valid replies, real evidence, no judgment yet."""
from . import buildlog, config, factbase, gitio
from .registry import Registry
from .errors import ProtocolError
from .ingest import bullet_text, find_in_resume, first_words, has_text, read_text, requirement_lines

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
PLAN = (
    ("ownership", "Ask which parts the candidate wrote and compare with the commit history."),
    ("understanding", "Ask what each project does and how it works."),
    ("design_reasoning", "Ask why the project is built the way it is."),
    ("job_fit", "Ask how each project relates to the requirements of the job."),
)
NO_LEVEL = {"level": None, "evidence": []}
METHODS = ("start", "suggest", "asked", "record", "notes", "report", "rank")


class Engine(object):
    """Skeleton interviewer. `rank` is the documented exception to start-first."""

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
        self.extra_heuristics = []

    def _need_start(self, method):
        if not self.started:
            raise ProtocolError("PROTOCOL_BEFORE_START", "%s was called before start" % method,
                                recovery="do_first")

    def start(self, resume, repos, job_description, build_results, mode):
        if mode not in config.MODES:
            raise ProtocolError("PROTOCOL_BAD_PARAMS", "mode must be one of %s, got %r" % (config.MODES, mode))
        self.mode = mode
        self.turns, self.question, self.asked_count, self.codes = [], "", 0, []
        self.registry = Registry()
        self.facts = {}
        self.extra_heuristics = []
        resume_lines = read_text(resume["text_path"]).split("\n")
        self.requirements = requirement_lines(read_text(job_description["path"]).split("\n"))
        builds = dict((result["repo"], result) for result in build_results)
        self.projects = []
        brief_projects = []
        repo_paths = {}
        for repo in sorted(repos, key=lambda r: r["name"]):
            name, claims = find_in_resume(resume_lines, repo)
            while any(name == project["name"] for project in self.projects):
                name = "%s (%s)" % (name, repo["name"])
            build = builds.get(repo["name"])
            repo_paths[repo["name"]] = repo["path"]
            facts = None
            try:
                build_log = run_text = None
                if build is not None:
                    build_log, _cut = buildlog.read_limited(build.get("build_log_path"))
                    if build_log is None:
                        self.codes.append("BUILD_RESULT_UNKNOWN")
                    run_text, _cut = buildlog.read_limited(build.get("run_output_path"))
                facts = factbase.build_repo_facts(repo["name"], repo["path"], self.registry, build, build_log, run_text)
            except Exception:
                facts = None
            if facts is None:
                self.codes.append("REPO_UNREADABLE")
                self.projects.append({"name": name, "repo": repo["name"], "commits": 0, "evidence": []})
                brief_projects.append({
                    "name": name, "repo": repo["name"],
                    "overview": "Repository %s could not be read (REPO_UNREADABLE)." % repo["name"],
                    "relevance": "Not judged.", "build_status": "unknown",
                    "claims": [], "statements": [],
                })
                continue
            self.facts[repo["name"]] = facts
            bad = set(i for i, _why in self.registry.verify(repo_paths, only_repo=repo["name"]))
            if bad:
                self.codes.append("EVIDENCE_UNVERIFIED")
            statements = []
            for st in factbase.statements(facts, self.registry):
                ids = [i for i in st["evidence"] if i not in bad]
                evidence, _unknown = self.registry.resolve(ids)
                if evidence:
                    statements.append({"text": st["text"], "evidence": evidence})
            for hit in facts["budget_hits"]:
                self.codes.append(hit)
                self.extra_heuristics.append({
                    "name": hit, "raw_value": repo["name"], "threshold": "work cap in config.py",
                    "verdict": "work stopped at the cap, so facts for this repository are partial",
                    "source": "evidence_engine/config.py"})
            head_ids = [facts.get("head_evidence")] + (facts["top_file"]["evidence"] if facts.get("top_file") else [])
            evidence, _unknown = self.registry.resolve([i for i in head_ids if i and i not in bad])
            commits = (facts["history"] or {}).get("total_commits", 0)
            nfiles = len([f for f in facts["files"] if not f["vendored"]])
            nlines = sum(e["lines"] for e in facts["languages"])
            primary = facts["languages"][0]["lang"] if facts["languages"] else "unknown language"
            self.projects.append({"name": name, "repo": repo["name"], "commits": commits, "evidence": evidence})
            brief_projects.append({
                "name": name, "repo": repo["name"],
                "overview": "Repository %s: %d file(s), %d line(s), mostly %s; %d commit(s) on main."
                % (repo["name"], nfiles, nlines, primary, commits)
                if not facts["empty"] else "Repository %s is empty (no commits on main)." % repo["name"],
                "relevance": "Not judged yet (Gate 2 fact base only).",
                "build_status": build["status"] if build is not None else "unknown",
                "claims": [{"claim": bullet_text(line), "status": "unverifiable",
                            "evidence": [{"type": "resume", "quote": line}]} for line in claims],
                "statements": statements,
            })
        self.started = True
        return {
            "summary": "Gate 1 skeleton. %d project(s) matched to repositories by resume links. "
            "Nothing is judged: every claim is unverifiable." % len(brief_projects),
            "projects": brief_projects,
            "plan": [{"area": area, "focus": focus} for area, focus in PLAN],
        }

    def suggest(self):
        self._need_start("suggest")
        number = self.asked_count + 1
        limit = config.get("QUESTION_LIMIT")
        if number > limit:
            return {"question": None, "reason": "The limit of %d questions is reached." % limit}
        if self.mode == "ai_only" and number > config.get("SKELETON_AI_ONLY_QUESTIONS"):
            return {"question": None, "reason": "AI-only skeleton: stops after %d questions."
                    % config.get("SKELETON_AI_ONLY_QUESTIONS")}
        area, question, reason = QUESTIONS[number - 1]
        if not self.projects:
            return {"question": question.format(project="your main project"), "reason": reason, "area": area}
        project = self.projects[(number - 1) % len(self.projects)]
        reply = {"question": question.format(project=project["name"]), "reason": reason,
                 "area": area, "project": project["name"]}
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
        feedback = {"assessment": "Turn %d is recorded. The answer has %d word(s). Answers are not judged "
                    "yet (Gate 1 skeleton)." % (len(self.turns), words), "follow_up": None}
        if words == 0:
            feedback["follow_up"] = "The answer was empty. Could you answer the last question again?"
        if quote is not None:
            feedback["evidence"] = [{"type": "answer", "turn": len(self.turns), "quote": quote}]
        return feedback

    def _matrix(self):
        """Coverage matrix: 12 cells (3 skill areas x levels 1-4) plus one per requirement, all as
        `unclear` notes. Invariant: verified + contradicted + unclear cell notes total 12 + N."""
        cells = []
        for area in config.SKILL_AREAS:
            for level in config.LEVELS:
                cells.append({"text": "[coverage] %s level %d: uncovered, no answered question targeted it."
                              % (area, level), "evidence": []})
        for line in self.requirements:
            cells.append({"text": "[coverage] job requirement: uncovered. %s" % (bullet_text(line) or line),
                          "evidence": []})
        return cells

    def notes(self):
        self._need_start("notes")
        return {"verified": [], "contradicted": [], "unclear": self._matrix()}

    def _answer_evidence(self):
        return [{"type": "answer", "turn": n, "quote": t["quote"]}
                for n, t in enumerate(self.turns, 1) if t["quote"] is not None]

    def report(self):
        self._need_start("report")
        return {
            "verdict": "Inconclusive",
            "evidence": self._answer_evidence(),
            "summary": "Gate 1 skeleton: nothing is judged, so the verdict is Inconclusive and every level "
            "is null. A null level means not covered. %d answer(s) were recorded." % len(self.turns),
            "projects": [{"name": p["name"], "repo": p["repo"], "verdict": "Inconclusive",
                          "evidence": p["evidence"]} for p in self.projects],
            "skills": {area: dict(NO_LEVEL) for area in config.SKILL_AREAS},
            "job_fit": [{"requirement": bullet_text(line), "level": None,
                         "evidence": [{"type": "job_description", "quote": line}]}
                        for line in self.requirements],
            "heuristics": config.heuristics() + list(getattr(self, "extra_heuristics", [])),
        }

    def rank(self, job_description, reports):
        # Fresh object, start was not called. Gate 1: ordered by candidate id.
        return {"ranking": [{"candidate": e["candidate"],
                             "reason": "Gate 1 skeleton: nothing is compared; ordered by candidate id."}
                            for e in sorted(reports, key=lambda e: e["candidate"])]}
