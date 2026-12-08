"""Search public GitHub repositories for a job description's requirements, then verify each candidate from code signals.

Steps: (1) requirements from the JD or a refusal; (2) up to MAX_QUERIES repository searches built from the requirements;
(3) owners of the hits (people, not organisations or bots, not on the deny-list) become candidates; (4) each candidate is verified
from up to REPOS_PER_CANDIDATE of their own, non-fork repositories: who wrote the commits (contributor counts), how many source
and test files the tree has, language and keywords; (5) a score = weighted share of the checkable requirements that have evidence.
Nothing here reads emails, names, bios or any contact detail, and nothing contacts anyone. Evidence lists the public API URLs used.
"""
import hashlib
import re
from datetime import datetime, timedelta, timezone

from . import github_api
from .jd_requirements import KEYWORDS, SKILLS, extract

MAX_QUERIES = 3
PER_QUERY = 10
REPOS_PER_CANDIDATE = 2
MIN_OWNER_SHARE = 0.5
MIN_SOURCE_FILES = 3
MIN_COMMITS = 10
SOURCE_EXT = (".py", ".java", ".js", ".ts", ".go", ".rs", ".c", ".cpp", ".cc", ".h", ".cs", ".rb", ".kt", ".swift", ".php")
_TEST = re.compile(r"(^|/)(tests?|spec|__tests__)/|(^|/)test_[^/]*$|[^/]*_test\.[a-z]+$|[^/]*(Test|Tests)\.[a-z]+$", re.I)


def build_queries(reqs, now=None):
    """Repository search strings from the requirements (language qualifier when the JD names one), at most MAX_QUERIES."""
    now = now or datetime.now(timezone.utc)
    recent = (now - timedelta(days=365)).strftime("%Y-%m-%d")
    langs = reqs["languages"][:1]
    queries = []
    for item in sorted(reqs["requirements"], key=lambda i: -i["weight"]):
        words = []
        for skill in item["skills"]:
            words += list(SKILLS[skill][1])
        if not words:
            continue
        q = " ".join(dict.fromkeys(words)) + " in:readme,description fork:false size:>50 stars:<200 pushed:>" + recent
        for lang in (item["languages"][:1] or langs):
            q += " language:" + lang
        if q not in queries:
            queries.append(q)
        if len(queries) >= MAX_QUERIES:
            break
    return queries


def find_candidates(client, queries, denylist=()):
    """{login: {"hits": n, "repos": [full_name]}} for people who own a repository that matched a query."""
    pool = {}
    for q in queries:
        data = client.get("/search/repositories", {"q": q, "sort": "updated", "per_page": PER_QUERY}) or {}
        for repo in data.get("items", []):
            owner = repo.get("owner") or {}
            login = owner.get("login", "")
            if owner.get("type") != "User" or login.endswith("[bot]") or repo.get("fork") or login.lower() in denylist:
                continue
            entry = pool.setdefault(login, {"hits": 0, "repos": []})
            entry["hits"] += 1
            if repo["full_name"] not in entry["repos"]:
                entry["repos"].append(repo["full_name"])
    return pool


def _repo_signals(client, repo, login):
    """Evidence about one repository: owner commit share, source files, test files, keywords."""
    full = repo["full_name"]
    contrib = client.get("/repos/%s/contributors" % full, {"per_page": 5}) or []
    total = sum(c.get("contributions", 0) for c in contrib)
    mine = sum(c.get("contributions", 0) for c in contrib if c.get("login", "").lower() == login.lower())
    branch = repo.get("default_branch") or "main"
    tree = client.get("/repos/%s/git/trees/%s" % (full, branch), {"recursive": 1}) or {}
    paths = [t["path"] for t in tree.get("tree", []) if t.get("type") == "blob"]
    source = [p for p in paths if p.lower().endswith(SOURCE_EXT) and not _TEST.search(p)]
    tests = [p for p in paths if _TEST.search(p)]
    text = " ".join([repo.get("name", ""), repo.get("description") or "", " ".join(repo.get("topics") or [])] + paths).lower()
    return {"repo": full, "meta": {"description": repo.get("description"), "language": repo.get("language"), "size": repo.get("size", 0), "html_url": repo.get("html_url")},
            "url": repo.get("html_url"), "language": repo.get("language"), "owner_commits": mine, "total_commits": total,
            "owner_share": (mine / float(total)) if total else 0.0, "source_files": source, "test_files": tests, "text": text,
            "truncated": bool(tree.get("truncated")), "api": ["/repos/%s/contributors" % full, "/repos/%s/git/trees/%s" % (full, branch)]}


def _verify_item(item, sig_list):
    """(evidence dict or None) for one requirement across the checked repositories."""
    for skill in item["skills"]:
        how = SKILLS[skill][2]
        if how == "interview_only":
            continue
        for s in sig_list:
            own = s["owner_share"] >= MIN_OWNER_SHARE
            if how == "multi_file_project" and own and len(s["source_files"]) >= MIN_SOURCE_FILES:
                return _ev(item, s, skill, "%d source files, owner wrote %d of %d commits" % (len(s["source_files"]), s["owner_commits"], s["total_commits"]))
            if how == "has_tests" and own and s["test_files"]:
                return _ev(item, s, skill, "%d test files (e.g. %s), owner wrote %d of %d commits" % (len(s["test_files"]), s["test_files"][0], s["owner_commits"], s["total_commits"]))
            if how == "commit_history" and s["owner_commits"] >= MIN_COMMITS:
                return _ev(item, s, skill, "owner wrote %d commits" % s["owner_commits"])
            if how == "keyword" and own and len(s["source_files"]) >= MIN_SOURCE_FILES:
                hit = next((k for k in KEYWORDS.get(skill, ()) if re.search(r"(?<![a-z])" + re.escape(k), s["text"])), None)
                if hit:
                    return _ev(item, s, skill, "keyword '%s' in the repository name, description, topics or file paths; owner wrote %d of %d commits" % (hit, s["owner_commits"], s["total_commits"]))
    for lang in item["languages"]:
        for s in sig_list:
            if s["language"] == lang and s["owner_share"] >= MIN_OWNER_SHARE:
                return _ev(item, s, "language", "primary language %s, owner wrote %d of %d commits" % (lang, s["owner_commits"], s["total_commits"]))
    return None


def _ev(item, s, skill, detail):
    return {"requirement": item["text"], "skill": skill, "repo": s["repo"], "url": s["url"], "detail": detail, "api": s["api"]}


def verify_candidate(client, login, reqs, hint_repos):
    user = client.get("/users/%s" % login)
    if not user or user.get("type") != "User":
        return None
    repos = client.get("/users/%s/repos" % login, {"type": "owner", "sort": "pushed", "per_page": 30}) or []
    own = [r for r in repos if not r.get("fork") and not r.get("archived") and r.get("size", 0) > 0]
    own.sort(key=lambda r: (r["full_name"] not in hint_repos, -(r.get("size", 0) > 0), r["full_name"]))
    sigs, skipped = [], []
    for r in own[:REPOS_PER_CANDIDATE]:
        try:
            sigs.append(_repo_signals(client, r, login))
        except github_api.Forbidden as exc:
            skipped.append("%s skipped: %s" % (r["full_name"], exc))
    verified, unverified, probe, weight_ok, weight_all = [], [], [], 0, 0
    for item in reqs["requirements"]:
        if not (item["skills"] or item["languages"]):
            continue
        if all(SKILLS[s][2] == "interview_only" for s in item["skills"]) and not item["languages"]:
            probe.append(item["text"])
            continue
        weight_all += item["weight"]
        ev = _verify_item(item, sigs)
        if ev:
            verified.append(ev)
            weight_ok += item["weight"]
        else:
            unverified.append(item["text"])
    score = round(weight_ok / float(weight_all), 3) if weight_all else 0.0
    caveats = ["Owner share counts commits, not lines; it is a weak sign of authorship, not proof.",
               "Only %d of %d public repositories were checked." % (len(sigs), len(own))]
    caveats += skipped
    if any(s["truncated"] for s in sigs):
        caveats.append("A file tree was truncated by the API; file counts are lower bounds.")
    return {"login": user["login"], "profile_url": user["html_url"], "public_repos": user.get("public_repos"), "account_created": (user.get("created_at") or "")[:10],
            "score": score, "verified": verified, "unverified": unverified, "to_probe_in_interview": probe,
            "repos_checked": [s["repo"] for s in sigs], "repos_meta": {s["repo"]: s["meta"] for s in sigs}, "caveats": caveats,
            "recommendation": "worth_a_human_look" if score >= 0.5 and verified else "weak_match"}


def run(jd_text, client, max_candidates=5, denylist=(), now=None, redact=False):
    reqs = extract(jd_text)
    jd_hash = hashlib.sha256((jd_text or "").encode("utf-8")).hexdigest()[:16]
    out = {"jd_sha256_16": jd_hash, "status": reqs["status"], "reason": reqs["reason"], "must_have": [i["text"] for i in reqs["requirements"] if i["kind"] == "must"],
           "nice_to_have": [i["text"] for i in reqs["requirements"] if i["kind"] == "nice"], "unverifiable": reqs["unverifiable"], "languages": reqs["languages"],
           "queries": [], "candidates": [], "notes": []}
    if reqs["status"] != "ok":
        return out
    out["queries"] = build_queries(reqs, now)
    deny = set(d.lower() for d in denylist)
    try:
        pool = find_candidates(client, out["queries"], deny)
        order = sorted(pool, key=lambda l: (-pool[l]["hits"], l.lower()))[:max_candidates]
        for login in order:
            res = verify_candidate(client, login, reqs, pool[login]["repos"])
            if res:
                out["candidates"].append(res)
    except github_api.ApiError as exc:
        out["notes"].append("stopped early: %s" % exc)
    out["candidates"].sort(key=lambda c: (-c["score"], -len(c["verified"]), c["login"].lower()))
    for i, c in enumerate(out["candidates"], 1):
        c["rank"] = i
        if redact:
            c["login"] = "candidate-" + hashlib.sha256(c["login"].encode()).hexdigest()[:8]
            c["profile_url"], c["repos_checked"], c["repos_meta"] = None, [r.split("/")[1] for r in c["repos_checked"]], {}
            for ev in c["verified"]:
                ev["url"], ev["repo"], ev["api"] = None, ev["repo"].split("/")[1], []
    out["api_calls"] = client.calls
    out["cache_hits"] = client.cached
    out["last_rate_limit_headers"] = client.last_limit
    return out
