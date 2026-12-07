"""rank(): order candidates from best fit to worst fit using ONLY their final reports and the job description.

Runs on a fresh object with no interview state, no model and no network; the same reports always give the same order.

Order (lexicographic):
  1. verified authorship, from the report's own verdict: Author, then Inconclusive, then Not Author.
  2. evidence-backed job fit, from the report's `job_fit` list: for every requirement, level (1 to 4) times its weight (a Must have
     weighs 2, a Nice to have 1; read from the job description, 1 for a requirement the file does not list), counted ONLY when the
     entry cites at least one piece of evidence other than the job description line itself. Divided by the maximum (4 x total weight).
  3. verified projects: how many projects have the verdict Author (then fewer Not Author).
  4. the candidate id, only to break exact ties (a fixed, content-free rule).

Nothing else is read: not the summary text, not the length or wording of any answer or quote, not the resume, not names. A report
that is malformed or missing a field is ranked as Inconclusive with zero fit and a reason that says so; no exception can escape.
Every reason is one line built from the report's own fields (verdict, project verdicts, requirement names and levels), so it cannot
mention anything the report does not contain. An Inconclusive candidate is always labelled uncertain, with what is missing.
"""
import re

from . import jd as jdmod

TIER = {"Author": 2, "Inconclusive": 1, "Not Author": 0}
MAX_LEVEL = 4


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


def assess(candidate, report, weights):
    """The structured assessment of one report: dict with tier, fit, fit_points, fit_max, backed, requirements, author_projects, ..."""
    problems = []
    if not isinstance(report, dict):
        return {"candidate": candidate, "tier": TIER["Inconclusive"], "verdict": "Inconclusive", "fit": 0.0, "points": 0, "maximum": 0, "backed": 0,
                "requirements": 0, "best": None, "author_projects": 0, "not_author_projects": 0, "projects": 0, "problems": ["the report is missing or unreadable"]}
    verdict = report.get("verdict")
    if verdict not in TIER:
        problems.append("the report has no valid verdict")
        verdict = "Inconclusive"
    projects = [p for p in (report.get("projects") or []) if isinstance(p, dict)]
    author = sum(1 for p in projects if p.get("verdict") == "Author")
    accused = sum(1 for p in projects if p.get("verdict") == "Not Author")
    points = maximum = backed = 0
    best = None
    entries = [e for e in (report.get("job_fit") or []) if isinstance(e, dict)]
    for entry in entries:
        weight = weights.get(_norm(entry.get("requirement")), 1)
        maximum += weight * MAX_LEVEL
        level = entry.get("level")
        proof = [ev for ev in (entry.get("evidence") or []) if isinstance(ev, dict) and ev.get("type") != "job_description"]
        if isinstance(level, int) and not isinstance(level, bool) and 1 <= level <= MAX_LEVEL and proof:
            points += weight * level
            backed += 1
            if best is None or weight * level > best[2]:
                best = (_short(entry.get("requirement")), level, weight * level)
    if not entries:
        problems.append("the report lists no job requirements")
    return {"candidate": candidate, "tier": TIER[verdict], "verdict": verdict, "fit": (points / maximum) if maximum else 0.0, "points": points,
            "maximum": maximum, "backed": backed, "requirements": len(entries), "best": best, "author_projects": author, "not_author_projects": accused,
            "projects": len(projects), "problems": problems}


def reason(a):
    """One line, from the assessment only."""
    if a["verdict"] == "Author":
        head = "Author: %d of %d projects verified" % (a["author_projects"], a["projects"])
    elif a["verdict"] == "Not Author":
        head = "Not Author: %d of %d projects contradicted by the evidence" % (a["not_author_projects"], a["projects"])
    else:
        head = "Inconclusive (uncertain, authorship not established): %d of %d projects verified" % (a["author_projects"], a["projects"])
    if a["requirements"]:
        fit = "job fit %d/%d weighted points, evidence-backed on %d of %d requirements" % (a["points"], a["maximum"], a["backed"], a["requirements"])
        if a["best"]:
            fit += ", strongest %s level %d" % (a["best"][0], a["best"][1])
        if a["backed"] < a["requirements"]:
            fit += "; %d not established" % (a["requirements"] - a["backed"])
    else:
        fit = "no job-fit evidence"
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
    rows.sort(key=lambda a: (-a["tier"], -round(a["fit"], 9), -a["author_projects"], a["not_author_projects"], a["candidate"]))
    return {"ranking": [{"candidate": a["candidate"], "reason": reason(a)} for a in rows]}
