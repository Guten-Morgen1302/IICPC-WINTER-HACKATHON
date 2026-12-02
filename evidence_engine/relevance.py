"""JD relevance: order projects by how many job requirements their repository facts match.

Order only: every project is still verified. The token bag of a project comes from facts (languages, manifests,
imports, symbol names, paths, test frameworks, design decisions, history), never from README text. A requirement
matches when one of its content words, or a declared synonym, is in the bag. The score is the sum of the weights
(Must 2, Nice 1; unlabelled requirements 1) of the matched requirements; ties are broken by repository name.
"""
import re

from . import jd

SYNONYMS = {
    "testing": ["test", "tests", "unittest", "pytest", "junit", "jest", "mocha", "assert"],
    "tests": ["test", "unittest", "pytest", "junit", "jest"],
    "tested": ["test", "tests", "unittest", "pytest", "junit", "jest"],
    "unit": ["test", "tests", "unittest", "junit"],
    "rest": ["http", "server", "api", "endpoint", "status", "route"],
    "api": ["http", "server", "endpoint", "route", "rest"],
    "apis": ["http", "server", "endpoint", "route", "rest"],
    "http": ["server", "request", "status"],
    "database": ["sql", "sqlite", "postgresql", "mysql", "schema", "mongodb", "redis"],
    "databases": ["sql", "sqlite", "postgresql", "mysql", "schema"],
    "relational": ["sql", "sqlite", "postgresql", "mysql", "schema", "foreign"],
    "sql": ["sql", "sqlite", "postgresql", "mysql", "schema", "select", "insert"],
    "queries": ["sql", "select", "insert"],
    "etl": ["pipeline", "transform", "csv"],
    "pipeline": ["pipeline", "transform", "csv"],
    "pipelines": ["pipeline", "transform", "csv"],
    "version": ["git", "commit", "history", "commits"],
    "control": ["git", "commit", "history"],
    "git": ["git", "commit", "commits", "history"],
    "commits": ["commit", "commits", "history", "git"],
    "history": ["history", "commit", "git"],
    "programming": ["code", "program", "function", "class", "module"],
    "program": ["code", "function", "class", "module", "main"],
    "service": ["server", "http", "endpoint", "daemon"],
    "services": ["server", "http", "endpoint"],
    "oop": ["class", "interface", "inheritance", "object"],
    "object": ["class", "interface", "object"],
    "oriented": ["class", "interface"],
    "design": ["decision", "design", "schema", "architecture"],
    "scheduling": ["cron", "schedule", "scheduler", "timer", "tick"],
    "cron": ["cron", "schedule", "scheduler"],
    "quality": ["validation", "validate"],
    "validation": ["validation", "validate"],
    "concurrent": ["locking", "lock", "thread", "mutex", "transactions"],
    "concurrency": ["locking", "lock", "thread", "mutex", "transactions"],
    "consistency": ["transactions", "locking", "checksum", "validation"],
    "documentation": ["readme", "docs", "markdown"],
    "communication": ["readme", "docs", "markdown", "commit"],
    "javascript": ["javascript", "node", "js"],
    "python": ["python"],
    "java": ["java"],
}


def _split(identifier):
    return [p.lower() for p in re.split(r"[^A-Za-z0-9]+", re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", identifier)) if len(p) >= 2]


def bag(facts, resume_tokens=()):
    """The set of lower-case tokens that describe a repository, from facts only. Resume tokens (when given, for a project
    without a repository) are added; they are the candidate's own words and count as a weaker, last-resort source."""
    tokens = set(resume_tokens)
    if facts is None or facts.get("empty"):
        return tokens
    for lang in facts["languages"]:
        tokens.add(lang["lang"])
        tokens.add("code")
    for m in facts["manifests"]:
        tokens.add(m["ecosystem"])
        for d in m["deps"]:
            tokens.update(_split(d["name"]))
    for imp in facts["imports"]:
        tokens.update(_split(imp["target"])[:3])
    for sym in facts["symbols"][:400]:
        tokens.update(_split(sym["name"]))
        if sym["kind"] in ("class", "interface"):
            tokens.add("class")
    for f in facts["files"][:300]:
        if not f["vendored"]:
            tokens.update(_split(f["path"]))
    for t in facts["tests"]["files"]:
        tokens.add("test")
        tokens.add(t["framework"].split()[0])
        tokens.update(_split(t["framework"]))
    for d in facts["decisions"]:
        tokens.update(_split(d["name"]))
    h = facts["history"]
    if h and h["total_commits"] > 1:
        tokens.update(["git", "commit", "commits", "history"])
    if any(f["path"].lower().startswith("readme") for f in facts["files"]):
        tokens.update(["readme", "docs", "markdown"])
    return tokens


def _vocabulary():
    from . import techs
    words = set(SYNONYMS)
    for name, spec in techs.TECH.items():
        words.add(name)
        words.update(_split(name))
    return words


VOCABULARY = None


def match(requirement, tokens):
    """The tokens of the bag that match a requirement. Only technical vocabulary counts (technologies, languages and the
    declared synonym keys), so common words such as `after` or `run` can never make a project look relevant."""
    global VOCABULARY
    if VOCABULARY is None:
        VOCABULARY = _vocabulary()
    head = requirement["text"].split(":")[0].strip() if ":" in requirement["text"] and len(requirement["text"].split(":")[0]) <= 40 else ""
    words = requirement["tokens"] if not head else [w for w in jd.tokens(head)]
    hit = set()
    for word in words:
        if word not in VOCABULARY:
            continue
        if word in tokens:
            hit.add(word)
        for syn in SYNONYMS.get(word, ()):
            if syn in tokens:
                hit.add(syn)
    return sorted(hit)


def rank(projects, requirements):
    """projects: list of {key, repo, tokens}. Returns the same dicts with score, matched [(requirement, tokens)] and
    a deterministic `relevance` sentence, ordered most relevant first (ties by repo/key)."""
    out = []
    for p in projects:
        matched = []
        score = 0
        for req in requirements:
            hit = match(req, p["tokens"])
            if hit:
                matched.append((req, hit))
                score += req["weight"]
        total = sum(r["weight"] for r in requirements)
        if not requirements:
            sentence = "The job description has no parseable requirements, so the project is not ranked against it."
        elif not matched:
            sentence = "Matches none of the %d requirement(s) by repository facts (languages, dependencies, imports, symbols, tests)." % len(requirements)
        else:
            parts = ["%s [%s] via %s" % (_short(r["text"]), r["level"], ", ".join(h[:4])) for r, h in matched[:4]]
            sentence = "Matches %d of %d requirement(s) (weight %d of %d): %s." % (len(matched), len(requirements), score, total, "; ".join(parts))
        q = dict(p)
        q.update(score=score, matched=matched, relevance=sentence)
        out.append(q)
    out.sort(key=lambda p: (-p["score"], p["key"]))
    return out


def _short(text):
    text = text.split(":")[0] if len(text.split(":")[0]) <= 40 else text
    return text if len(text) <= 48 else text[:45].rstrip() + "..."
