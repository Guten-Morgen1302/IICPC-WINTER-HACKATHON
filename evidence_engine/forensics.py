"""Authorship forensics: candidate identity resolution and the signal registry.

Every signal declares exactly the kit's heuristic keys: name, raw_value, threshold, verdict, source (raw_value and
threshold are a number or text). A signal also carries internal fields (class, strong, fired, evidence, effect) that
never enter the report's `heuristics` but feed the verdict engine in Gate 4:

  class R  history and authorship        class C  resume claim against the repository
  class I  interview (Gate 4)            class info  context only, never blocks Author

Not Author needs a strong R signal (or two strong C contradictions) plus a failed interview probe (Gate 4); nothing in
this file can produce a verdict. Injection text is flagged and has zero weight (`effect` 0) unless the policy toggle
is `negative`, where it may only lower (`effect` -1).
"""
import datetime
import math

from . import config


# ---- candidate git identity ----------------------------------------------------------------------------------------

def jaro_winkler(a, b):
    """Jaro-Winkler similarity in [0, 1] (prefix scale 0.1, prefix length at most 4)."""
    if a == b:
        return 1.0
    la, lb = len(a), len(b)
    if not la or not lb:
        return 0.0
    window = max(la, lb) // 2 - 1
    ma, mb = [False] * la, [False] * lb
    matches = 0
    for i in range(la):
        for j in range(max(0, i - window), min(lb, i + window + 1)):
            if not mb[j] and a[i] == b[j]:
                ma[i] = mb[j] = True
                matches += 1
                break
    if not matches:
        return 0.0
    k = transpositions = 0
    for i in range(la):
        if ma[i]:
            while not mb[k]:
                k += 1
            if a[i] != b[k]:
                transpositions += 1
            k += 1
    jaro = (matches / la + matches / lb + (matches - transpositions / 2) / matches) / 3
    prefix = 0
    for x, y in zip(a[:4], b[:4]):
        if x != y:
            break
        prefix += 1
    return jaro + prefix * 0.1 * (1 - jaro)


def _norm_name(name):
    return " ".join("".join(c if c.isalpha() else " " for c in name.lower()).split())


def name_similarity(a, b):
    a, b = _norm_name(a), _norm_name(b)
    if not a or not b:
        return 0.0
    sorted_a, sorted_b = " ".join(sorted(a.split())), " ".join(sorted(b.split()))
    return max(jaro_winkler(a, b), jaro_winkler(sorted_a, sorted_b))


def resolve_identity(resume_name, resume_emails, authors):
    """Which repository authors are the candidate? `authors`: dicts with name and email.

    Exact email equality with an email in the resume wins; else a name similarity >= IDENTITY_SIMILARITY against the
    resume name. Returns {status: resolved|unknown, emails: [...], how: email|name|None, reason}.
    """
    threshold = config.get("IDENTITY_SIMILARITY")
    mail = {e.lower() for e in resume_emails}
    by_email = sorted({a["email"] for a in authors if a["email"] and a["email"].lower() in mail})
    if by_email:
        return {"status": "resolved", "emails": by_email, "how": "email", "reason": "a repository author email equals a resume email"}
    if resume_name:
        by_name = sorted({a["email"] for a in authors if a.get("name") and name_similarity(resume_name, a["name"]) >= threshold})
        if by_name:
            return {"status": "resolved", "emails": by_name, "how": "name",
                    "reason": "a repository author name is at least %.2f similar to the resume name" % threshold}
    return {"status": "unknown", "emails": [], "how": None,
            "reason": "no repository author matches the resume by email or by name (similarity >= %.2f)" % threshold}


# ---- signals -------------------------------------------------------------------------------------------------------------

def _signal(name, repo, cls, strong, fired, raw_value, threshold, verdict, source, evidence=(), effect=0, applicable=True):
    return {"name": name, "repo": repo, "class": cls, "strong": bool(strong and fired), "fired": bool(fired),
            "applicable": applicable, "raw_value": raw_value, "threshold": threshold, "verdict": verdict, "source": source,
            "evidence": [e for e in evidence if e], "effect": effect}


def heuristic(signal):
    """The report's `heuristics` entry of a signal: exactly the five keys of the kit schema."""
    name = "%s[%s]" % (signal["name"], signal["repo"]) if signal["repo"] else signal["name"]
    return {"name": name, "raw_value": signal["raw_value"], "threshold": signal["threshold"],
            "verdict": signal["verdict"], "source": signal["source"]}


def _ordinal(iso):
    try:
        return datetime.datetime.strptime(iso, "%Y-%m-%dT%H:%M:%SZ").toordinal()
    except (TypeError, ValueError):
        return None


def _pct(x):
    return "%d%%" % round(100 * x)


def bulk_import(repo, facts, claimed_days):
    h = facts["history"]
    big = h["largest_commit"] if h else None
    share_min, max_commits, min_days = config.get("BULK_SHARE"), config.get("BULK_MAX_COMMITS"), config.get("BULK_MIN_CLAIM_DAYS")
    threshold = "fires when the largest commit adds >= %s of all lines added, there are <= %d commits, and the resume claims >= %d days" % (
        share_min, max_commits, min_days)
    source = "git log --numstat on main (largest commit share, commit count) and the resume dates; config BULK_SHARE, BULK_MAX_COMMITS, BULK_MIN_CLAIM_DAYS"
    if not h or not big or not h["total_commits"]:
        return _signal("bulk_import", repo, "R", True, False, "none", threshold, "not applicable: the repository has no commits", source, applicable=False)
    share = big["share"]
    commits = h["total_commits"]
    if claimed_days is None:
        return _signal("bulk_import", repo, "R", True, False, share, threshold,
                       "not applicable: the resume states no duration for this project (largest commit %s of lines, %d commit(s))" % (_pct(share), commits),
                       source, big["evidence"], applicable=False)
    fired = share >= share_min and commits <= max_commits and claimed_days >= min_days
    if fired:
        verdict = "FIRED: one commit adds %s of all lines added, %d commit(s) over %.1f day(s), against a claimed %d day(s)" % (
            _pct(share), commits, h["span_days"], claimed_days)
    else:
        verdict = "not fired: largest commit adds %s of lines, %d commit(s), %.1f day(s) of history, %d day(s) claimed" % (
            _pct(share), commits, h["span_days"], claimed_days)
    return _signal("bulk_import", repo, "R", True, fired, share, threshold, verdict, source,
                   big["evidence"] + h["oldest_evidence"] + h["newest_evidence"])


def claimed_duration_ratio(repo, facts, claimed_days):
    h = facts["history"]
    ratio_max, floor = config.get("WINDOW_RATIO"), config.get("WINDOW_MIN_SPAN_DAYS")
    threshold = "fires when claimed days / history days is above %s or below 1/%s (history shorter than %s days counts as %s)" % (
        ratio_max, ratio_max, floor, floor)
    source = "first and last commit times on main versus the dates in the resume; config WINDOW_RATIO, WINDOW_MIN_SPAN_DAYS"
    if not h or not h["total_commits"] or claimed_days is None:
        return _signal("claimed_duration_ratio", repo, "R", True, False, "none", threshold,
                       "not applicable: no history or no claimed duration", source, applicable=False)
    span = max(h["span_days"], floor)
    ratio = claimed_days / span
    fired = ratio > ratio_max or ratio < 1.0 / ratio_max
    verdict = ("FIRED: " if fired else "not fired: ") + "%d day(s) claimed against %.1f day(s) of history (ratio %.2f)" % (claimed_days, h["span_days"], ratio)
    return _signal("claimed_duration_ratio", repo, "R", True, fired, round(ratio, 3), threshold, verdict, source,
                   h["oldest_evidence"] + h["newest_evidence"])


def commits_inside_window(repo, facts, window):
    h = facts["history"]
    grace, minimum = config.get("WINDOW_GRACE_DAYS"), config.get("WINDOW_OVERLAP_MIN")
    threshold = "fires when fewer than %s of the commits fall inside the claimed window plus %d days either side" % (minimum, grace)
    source = "commit dates on main versus the month range in the resume; config WINDOW_OVERLAP_MIN, WINDOW_GRACE_DAYS"
    if not h or not h["commits"] or window is None:
        return _signal("commits_inside_claimed_window", repo, "R", True, False, "none", threshold,
                       "not applicable: no history or no month range in the resume", source, applicable=False)
    days = [_ordinal(c["time"]) for c in h["commits"]]
    days = [d for d in days if d is not None]
    inside = sum(1 for d in days if window[0] - grace <= d <= window[1] + grace)
    share = inside / len(days) if days else 0.0
    fired = share < minimum
    verdict = ("FIRED: " if fired else "not fired: ") + "%d of %d commits are inside the claimed window" % (inside, len(days))
    return _signal("commits_inside_claimed_window", repo, "R", True, fired, round(share, 3), threshold, verdict, source,
                   h["oldest_evidence"] + h["newest_evidence"])


def timeline_entropy(repo, facts):
    h = facts["history"]
    bins, low, minimum = config.get("ENTROPY_BINS"), config.get("ENTROPY_LOW"), config.get("ENTROPY_MIN_COMMITS")
    threshold = "normalised Shannon entropy of commit counts over %d equal-time bins below %s is a burst (informational)" % (bins, low)
    source = "commit timestamps on main; config ENTROPY_BINS, ENTROPY_LOW, ENTROPY_MIN_COMMITS"
    if not h or h["read_commits"] < minimum:
        return _signal("commit_timeline_entropy", repo, "info", False, False, "none", threshold,
                       "not applicable: fewer than %d commits" % minimum, source, applicable=False)
    times = sorted(_ordinal_seconds(c["time"]) for c in h["commits"])
    start, end = times[0], times[-1]
    counts = [0] * bins
    for t in times:
        k = bins - 1 if end == start else min(bins - 1, int((t - start) * bins / (end - start)))
        counts[k] += 1
    total = float(sum(counts))
    entropy = -sum((c / total) * math.log(c / total) for c in counts if c) / math.log(bins)
    fired = entropy < low
    verdict = ("burst: " if fired else "spread: ") + "%d commits over %.1f days, entropy %.3f (context only, never blocks Author)" % (
        len(times), h["span_days"], entropy)
    return _signal("commit_timeline_entropy", repo, "info", False, fired, round(entropy, 4), threshold, verdict, source,
                   h["oldest_evidence"] + h["newest_evidence"])


def _ordinal_seconds(iso):
    try:
        return datetime.datetime.strptime(iso, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=datetime.timezone.utc).timestamp()
    except (TypeError, ValueError):
        return 0.0


def author_attribution(repo, facts, identity, solo_claimed):
    h, bl = facts["history"], facts["blame"]
    minimum, team = config.get("AUTHOR_SOLO_MIN_SHARE"), config.get("TEAM_REPO_AUTHORS")
    threshold = ("strong R when the resume claims the project as the candidate's own and the candidate authored < %s of surviving lines; "
                 "a repository with >= %d authors is reported as a team repository (informational)" % (minimum, team))
    source = "git blame --porcelain over capped files on main and git log authors; identity: email equality else Jaro-Winkler >= %s; config AUTHOR_SOLO_MIN_SHARE" % config.get("IDENTITY_SIMILARITY")
    out = []
    id_threshold = "email equality with a resume email, else name similarity >= %s" % config.get("IDENTITY_SIMILARITY")
    n_authors = len(h["authors"]) if h else 0
    out.append(_signal("candidate_identity", repo, "info", False, identity["status"] == "unknown", identity["status"],
                       id_threshold, "%s (%s)" % (identity["status"], identity["reason"]),
                       "resume header (read before the PII scrub) and git log authors", [], applicable=True))
    if not h or not bl or not bl["lines_blamed"]:
        out.append(_signal("authored_share", repo, "R", True, False, "none", threshold, "not applicable: no blamed lines", source, applicable=False))
        return out
    if identity["status"] != "resolved":
        out.append(_signal("authored_share", repo, "R", True, False, "unknown", threshold,
                           "not applicable: the candidate is not matched to any repository author, so no authored-share signal can fire (%d author(s) in the repository)" % n_authors,
                           source, [], applicable=False))
        return out
    mine = [a for a in bl["authors"] if a["email"] in identity["emails"]]
    lines = sum(a["lines"] for a in mine)
    share = lines / bl["lines_blamed"]
    commits = sum(a["commits"] for a in h["authors"] if a["email"] in identity["emails"])
    ev = [i for a in mine for i in a["evidence"]] or [i for a in bl["authors"][:1] for i in a["evidence"]]
    team_repo = n_authors >= team
    fired = solo_claimed and share < minimum
    if fired:
        verdict = "FIRED: the candidate authored %s of surviving lines (%d of %d) and %d of %d commits, while the resume presents the project as their own" % (
            _pct(share), lines, bl["lines_blamed"], commits, h["total_commits"])
    elif team_repo:
        verdict = "team repository: %d authors; the candidate authored %s of surviving lines (%d of %d) and %d of %d commits (informational%s)" % (
            n_authors, _pct(share), lines, bl["lines_blamed"], commits, h["total_commits"],
            ", resume claims it as their own" if solo_claimed else "")
    else:
        verdict = "not fired: the candidate authored %s of surviving lines (%d of %d) and %d of %d commits" % (
            _pct(share), lines, bl["lines_blamed"], commits, h["total_commits"])
    sig = _signal("authored_share", repo, "R", True, fired, round(share, 4), threshold, verdict, source, ev)
    if team_repo and not fired:
        sig["class"] = "info"
    out.append(sig)
    return out


def injection_text(repo, facts):
    hits = facts["injection"]
    policy = config.injection_policy()
    threshold = "any injection pattern in documentation, code comments or commit messages (policy: %s)" % policy
    source = "pattern list in evidence_engine/techs.py over README and docs lines, comment lines and commit subjects; config INJECTION_POLICY or EVIDENCE_INJECTION_POLICY"
    if not hits:
        return _signal("injection_text", repo, "I", False, False, 0, threshold, "none found", source)
    where = {}
    for hit in hits:
        where[hit["where"]] = where.get(hit["where"], 0) + 1
    places = ", ".join("%s %d" % (k, where[k]) for k in sorted(where))
    first = hits[0]
    if policy == "negative":
        effect, text = -1, "flagged (%s); policy negative: may only lower a level or verdict tier, never raise one" % places
    else:
        effect, text = 0, "flagged (%s); policy zero_weight: the text is treated as data and changes no score, claim status or verdict" % places
    patterns = ", ".join(sorted({h["pattern"] for h in hits}))
    where_at = ("%s:%d" % (first["file"], first["line"])) if first["file"] else "a commit message"
    text += "; patterns: %s; first at %s (the text itself is not repeated here)" % (patterns, where_at)
    return _signal("injection_text", repo, "I", False, True, len(hits), threshold, text, source,
                   [i for h in hits[:3] for i in h["evidence"]], effect=effect)


def build_versus_claims(repo, facts):
    b = facts.get("build")
    threshold = "build exit code 0 (a failed build is cited and never treated as proof of fakery)"
    source = "build_results entry and the build log and run output given to start"
    if not b or b.get("exit_code") is None:
        return _signal("build_status", repo, "info", False, False, "unknown", threshold, "not applicable: no build result for this repository", source, applicable=False)
    ev = [facts["build"]["evidence_status"]]
    for key in ("build_log", "run_output"):
        part = b.get(key)
        if part and part["errors"] and b["status"] == "failure":
            ev.extend(part["errors"][0]["evidence"])
            break
    if b["status"] == "failure":
        return _signal("build_status", repo, "info", True, True, b["exit_code"], threshold,
                       "build failed (exit %s); cited as a fact, not as proof of fakery; claims about how the project runs are unverifiable" % b["exit_code"],
                       source, ev)
    return _signal("build_status", repo, "info", False, False, b["exit_code"], threshold,
                   "build succeeded (exit %s)" % b["exit_code"], source, ev)


def claim_signals(repo, claim_results):
    """Signals from checked claims: strong C contradictions, weaker conflicts and absent technologies."""
    out = []
    for c in claim_results:
        if c["status"] == "contradicted":
            strong = c["strong"]
            out.append(_signal("claim_contradiction" if strong else "claim_conflict", repo, "C", strong, True,
                               c["detail"] or c["kind"],
                               "strong C: absence demonstrated by a roadmap or not-done line, or a claimed test count above the observed count by > %s; other conflicts are weaker" % config.get("TEST_COUNT_TOLERANCE"),
                               "contradicted: %s" % c["reason"], "resume bullet checked against manifests, imports, build output and documentation roadmap lines", c["evidence_ids"]))
        elif c.get("absent"):
            out.append(_signal("absent_technology", repo, "C", False, True, c["detail"],
                               "technology named in the resume and found in no manifest, import or file, with no not-done marker (weak, not a contradiction)",
                               "unverifiable: %s" % c["reason"], "resume bullet checked against manifests, imports and files", []))
    return out
