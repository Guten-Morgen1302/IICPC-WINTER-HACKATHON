"""rank(): order candidates from best fit to worst fit using ONLY their final reports and the job description.

Runs on a fresh object with no interview state, no model and no network; the same reports always give the same order.

Order (lexicographic):
  1. verified authorship, from the report's own verdict: Author, then Inconclusive, then Not Author.
  2. verified rubric levels: the sum of the levels (1 to 4) of ownership, understanding, design_reasoning and job_fit in `skills`,
     each counted only when it cites evidence (an answer quote, code span or commit). A null level counts 0.
  3. evidence-backed job fit over the job description's requirements (weight: Must 2, Nice 1, else 1; level 1 to 4). A requirement
     counts when (a) its own `job_fit` entry has a level and cites evidence other than the job description line, or else (b) it maps
     to a canonical skill that the report itself backs: Programming and Version control -> ownership level (needs a cited commit for
     Version control), Design reasoning -> design_reasoning level, Testing -> understanding level when a cited code span is a test
     file, storage / HTTP / API requirements -> understanding level when a cited code or commit path names the technology
     (store, file, db, ledger, json ... / http, api, server, handler ...). Only cited code paths are read for (b), never answer
     wording, so fluent writing cannot raise it. Such a requirement is marked derived in the reason.
  4. verified projects: how many projects have the verdict Author (then fewer Not Author).
  5. the candidate id, only to break exact ties (a fixed, content-free rule).

Nothing else is read: not the summary text, not the length or wording of any answer or quote, not the resume, not names. A report
that is malformed or missing a field is ranked as Inconclusive with zero fit and a reason that says so; no exception can escape.
Every reason is one line built from the report's own fields (verdict, project verdicts, requirement names and levels), so it cannot
mention anything the report does not contain. An Inconclusive candidate is always labelled uncertain, with what is missing.
"""
import re

from . import jd as jdmod

TIER = {"Author": 2, "Inconclusive": 1, "Not Author": 0}
MAX_LEVEL = 4
AREAS = ("ownership", "understanding", "design_reasoning", "job_fit")
_TEST_PATH = re.compile(r"(^|/)(tests?|spec|__tests__)/|(^|/)test_[^/]*$|[^/]*_test\.[a-z]+$|[^/]*Tests?\.[a-z]+$", re.I)
_STORAGE = re.compile(r"stor|file|db|database|sql|ledger|persist|json|csv|cache|repo", re.I)
_HTTP = re.compile(r"http|api|server|route|handler|endpoint|request|rest|client", re.I)


def _norm(text):
    return re.sub(r"\s+", " ", (text or "").strip().lower())


def _requirement_weights(jd_text):
    """{normalised requirement text: weight} from the job description (Must have 2, Nice to have 1)."""
    try:
        return {_norm(item["text"]): item["weight"] for item in jdmod.parse(jd_text or "")}
    except Exception:
        return {}


def _short(requirement):
    """The label of a requirement for a reason line: the text before the first colon (e.g. `Testing`), at most 40 characters."""
    head = (requirement or "").split(":")[0].strip()
    return (head or "requirement")[:40]


def _cited(skills, area):
    """The cited evidence of one skill, only when its level is a valid 1 to 4."""
    entry = skills.get(area) if isinstance(skills, dict) else None
    if not isinstance(entry, dict):
        return 0, []
    level = entry.get("level")
    proof = [ev for ev in (entry.get("evidence") or []) if isinstance(ev, dict) and ev.get("type") in ("answer", "code", "commit")]
    if isinstance(level, int) and not isinstance(level, bool) and 1 <= level <= MAX_LEVEL and proof:
        return level, proof
    return 0, []


def _derived(label, skills, projects):
    """(level, note) for a requirement that has no level of its own, from cited code paths and skill levels only; (0, None) if not backed."""
    low = label.lower()
    paths, commits = [], 0
    for ev in [e for a in AREAS for e in _cited(skills, a)[1]] + [e for p in projects for e in (p.get("evidence") or []) if isinstance(e, dict)]:
        if ev.get("type") == "code" and isinstance(ev.get("path"), str):
            paths.append(ev["path"])
        elif ev.get("type") == "commit":
            commits += 1
    own, und, des = _cited(skills, "ownership")[0], _cited(skills, "understanding")[0], _cited(skills, "design_reasoning")[0]
    if "design" in low:
        return des, "design_reasoning level %d" % des if des else None
    if "version" in low or "git" in low:
        return (own, "ownership level %d with a cited commit" % own) if own and commits else (0, None)
    if "test" in low:
        hit = next((p for p in sorted(set(paths)) if _TEST_PATH.search(p)), None)
        return (und, "understanding level %d, cited test %s" % (und, hit)) if und and hit else (0, None)
    if "program" in low:
        return (own, "ownership level %d, cited code" % own) if own and paths else (0, None)
    for rx, name in ((_HTTP, "HTTP"), (_STORAGE, "storage")):
        wanted = ("http" in low or "api" in low) if name == "HTTP" else ("stor" in low or "data" in low)
        if wanted:
            hit = next((p for p in sorted(set(paths)) if rx.search(p)), None)
            return (und, "understanding level %d, cited %s" % (und, hit)) if und and hit else (0, None)
    return 0, None


def assess(candidate, report, weights):
    """The structured assessment of one report: dict with tier, fit, fit_points, fit_max, backed, requirements, author_projects, ..."""
    problems = []
    if not isinstance(report, dict):
        return {"candidate": candidate, "tier": TIER["Inconclusive"], "verdict": "Inconclusive", "fit": 0.0, "points": 0, "maximum": 0, "backed": 0, "derived": 0, "rubric": {}, "rubric_sum": 0,
                "requirements": 0, "best": None, "author_projects": 0, "not_author_projects": 0, "projects": 0, "problems": ["the report is missing or unreadable"]}
    verdict = report.get("verdict")
    if verdict not in TIER:
        problems.append("the report has no valid verdict")
        verdict = "Inconclusive"
    projects = [p for p in (report.get("projects") or []) if isinstance(p, dict)]
    author = sum(1 for p in projects if p.get("verdict") == "Author")
    accused = sum(1 for p in projects if p.get("verdict") == "Not Author")
    skills = report.get("skills") if isinstance(report.get("skills"), dict) else {}
    rubric = {area: _cited(skills, area)[0] for area in AREAS}
    points = maximum = backed = derived = 0
    best = None
    entries = [e for e in (report.get("job_fit") or []) if isinstance(e, dict)]
    for entry in entries:
        weight = weights.get(_norm(entry.get("requirement")), 1)
        maximum += weight * MAX_LEVEL
        level = entry.get("level")
        proof = [ev for ev in (entry.get("evidence") or []) if isinstance(ev, dict) and ev.get("type") != "job_description"]
        note = None
        if not (isinstance(level, int) and not isinstance(level, bool) and 1 <= level <= MAX_LEVEL and proof):
            level, note = _derived(_short(entry.get("requirement")), skills, projects)
        if level:
            points += weight * level
            backed += 1
            derived += 1 if note else 0
            if best is None or weight * level > best[2]:
                best = (_short(entry.get("requirement")), level, weight * level, note)
    if not entries:
        problems.append("the report lists no job requirements")
    return {"candidate": candidate, "tier": TIER[verdict], "verdict": verdict, "fit": (points / maximum) if maximum else 0.0, "points": points,
            "maximum": maximum, "backed": backed, "derived": derived, "rubric": rubric, "rubric_sum": sum(rubric.values()),
            "requirements": len(entries), "best": best, "author_projects": author, "not_author_projects": accused,
            "projects": len(projects), "problems": problems}


def reason(a):
    """One line, from the assessment only."""
    if a["verdict"] == "Author":
        head = "Author: %d of %d projects verified" % (a["author_projects"], a["projects"])
    elif a["verdict"] == "Not Author":
        head = "Not Author: %d of %d projects contradicted by the evidence" % (a["not_author_projects"], a["projects"])
    else:
        head = "Inconclusive (uncertain, authorship not established): %d of %d projects verified" % (a["author_projects"], a["projects"])
    rub = "rubric %d/%d (%s)" % (a["rubric_sum"], MAX_LEVEL * len(AREAS), ", ".join("%s %s" % (k.replace("_reasoning", ""), a["rubric"].get(k) or "-") for k in AREAS)) if a["rubric"] else "no rubric levels"
    if a["requirements"]:
        fit = "job fit %d/%d weighted points, backed on %d of %d requirements" % (a["points"], a["maximum"], a["backed"], a["requirements"])
        if a["derived"]:
            fit += " (%d derived from cited evidence)" % a["derived"]
        if a["best"]:
            fit += ", strongest %s level %d" % (a["best"][0], a["best"][1])
            if a["best"][3]:
                fit += " [%s]" % a["best"][3]
        if a["backed"] < a["requirements"]:
            fit += "; %d not established" % (a["requirements"] - a["backed"])
    else:
        fit = "no job-fit evidence"
    fit = rub + "; " + fit
    text = "%s; %s" % (head, fit)
    if a["problems"]:
        text += "; note: %s" % "; ".join(a["problems"])
    return re.sub(r"\s+", " ", text)


def rank(job_description, reports):
    """The reply to `rank`: {"ranking": [{"candidate", "reason"}]} best fit first, every candidate once."""
    jd_text = ""
    try:
        with open((job_description or {}).get("path", ""), encoding="utf-8", errors="replace") as handle:
            jd_text = handle.read()
    except Exception:
        jd_text = ""
    weights = _requirement_weights(jd_text)
    seen, rows = set(), []
    for entry in reports if isinstance(reports, list) else []:
        if not isinstance(entry, dict) or not isinstance(entry.get("candidate"), str) or entry["candidate"] in seen:
            continue
        seen.add(entry["candidate"])
        rows.append(assess(entry["candidate"], entry.get("report"), weights))
    rows.sort(key=lambda a: (-a["tier"], -a["rubric_sum"], -round(a["fit"], 9), -a["author_projects"], a["not_author_projects"], a["candidate"]))
    for a in rows:
        if a["verdict"] == "Inconclusive" and sum(1 for b in rows if b["verdict"] == "Inconclusive") > 1:
            a["problems"] = list(a["problems"]) + ["order among Inconclusive candidates is uncertain because authorship is unverified"]
    return {"ranking": [{"candidate": a["candidate"], "reason": reason(a)} for a in rows]}
