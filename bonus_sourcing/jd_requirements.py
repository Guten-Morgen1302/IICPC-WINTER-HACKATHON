"""Turn a job description into must-have and nice-to-have requirements, or refuse it as too vague, with the reason.

Deterministic, no model: bullets under a "Must have" / "Nice to have" label (or under a Requirements-type heading, counted as
must have) are requirements. Each is mapped to canonical skills that can be checked in public code. A requirement that maps to
no skill (a soft skill such as "team player") is listed as unverifiable and never searched.
"""
import re

# canonical skill -> (words in a requirement that name it, GitHub search words, how it is verified)
SKILLS = {
    "programming": (("program", "write code", "software", "develop", "complete program", "service"), (), "multi_file_project"),
    "testing": (("test", "unit test", "pytest", "junit", "automated test"), (), "has_tests"),
    "version_control": (("git", "version control", "commit"), (), "commit_history"),
    "storage": (("database", "sql", "storage", "data store", "sqlite", "postgres", "mongodb", "files, a database"), ("database", "storage"), "keyword"),
    "http_api": (("http", "rest", "api", "web service", "flask", "django", "express", "fastapi"), ("http", "api"), "keyword"),
    "design": (("design", "architecture", "trade-off", "tradeoff", "why your project"), (), "interview_only"),
}
KEYWORDS = {"storage": ("sql", "sqlite", "database", "db", "store", "storage", "ledger", "json", "csv", "mongo", "postgres", "redis"),
            "http_api": ("http", "api", "server", "route", "rest", "flask", "django", "express", "fastapi", "handler", "endpoint")}
LANGUAGES = {"python": "Python", "java": "Java", "javascript": "JavaScript", "typescript": "TypeScript", "go": "Go", "golang": "Go",
             "rust": "Rust", "c++": "C++", "c#": "C#", "ruby": "Ruby", "kotlin": "Kotlin", "swift": "Swift", "php": "PHP"}
_MUST = re.compile(r"must[- ]have|required|requirements?:|minimum", re.I)
_NICE = re.compile(r"nice[- ]to[- ]have|good[- ]to[- ]have|preferred|bonus|plus:", re.I)
_SECTION = re.compile(r"^#{1,6}\s*(requirements?|qualifications?|what you.ll need|skills)\b", re.I)
_BULLET = re.compile(r"^\s*(?:[-*\u2022]|\d+[.)])\s+(.*\S)\s*$")
MIN_CHECKABLE = 2


def _skills_of(text):
    low = text.lower()
    found = []
    for name, (words, _search, _how) in SKILLS.items():
        for w in words:
            if re.search(r"(?<![a-z])" + re.escape(w), low):
                found.append(name)
                break
    return found


def _languages_of(text):
    low = text.lower()
    out = []
    for key, lang in LANGUAGES.items():
        if re.search(r"(?<![a-z0-9+#])" + re.escape(key) + r"(?![a-z0-9+#])", low) and lang not in out:
            out.append(lang)
    return out


def extract(jd_text):
    """{"status": "ok"|"refused", "reason", "requirements": [{text, kind, weight, skills, languages}], "languages", "unverifiable"}."""
    mode, items = None, []
    for line in (jd_text or "").splitlines():
        stripped = line.strip()
        if _SECTION.match(stripped):
            mode = mode or "must"
            continue
        m = _BULLET.match(line)
        if not m:
            if stripped and not stripped.startswith("#"):
                if _NICE.search(stripped) and stripped.endswith(":"):
                    mode = "nice"
                elif _MUST.search(stripped) and stripped.endswith(":"):
                    mode = "must"
            elif stripped.startswith("#"):
                mode = "nice" if _NICE.search(stripped) else ("must" if _MUST.search(stripped) else (mode if _SECTION.match(stripped) else None))
            continue
        if mode:
            text = m.group(1).strip()
            items.append({"text": text, "kind": mode, "weight": 2 if mode == "must" else 1, "skills": _skills_of(text), "languages": _languages_of(text)})
    languages = []
    for it in items:
        for lang in it["languages"]:
            if lang not in languages:
                languages.append(lang)
    checkable = [i for i in items if i["skills"] or i["languages"]]
    unverifiable = [i["text"] for i in items if not (i["skills"] or i["languages"])]
    base = {"requirements": items, "languages": languages, "unverifiable": unverifiable}
    if not items:
        return dict(base, status="refused", reason="No requirement list found: no bullets under a Must have, Nice to have or Requirements heading, so there is nothing concrete to search for.")
    if len(checkable) < MIN_CHECKABLE:
        return dict(base, status="refused", reason="Too vague: %d of %d requirements name a skill or language that can be checked in public code (at least %d are needed). Unverifiable: %s." % (
            len(checkable), len(items), MIN_CHECKABLE, "; ".join(unverifiable[:4]) or "none"))
    return dict(base, status="ok", reason="")
