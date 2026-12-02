"""Preparation: everything `start` does, as one function that returns plain data.

resume + job description + repositories + build results  ->  brief, notes, signals, heuristics, codes

Order of operations is fixed by the design:
1. parse the resume and read the candidate's name and emails (git identity is resolved from the ORIGINAL header);
2. build the PII-scrubbed text; claims are extracted from it, and its SHA-256 is the fairness canary;
3. build the fact base of each repository and register every citable object in the Evidence ID Registry;
4. check claims, compute signals, rank projects by job relevance, assemble the brief from facts and IDs only.
Every evidence object in the output comes from the registry (a resume quote is checked against the original resume).
"""
import re

from . import buildlog, claims, config, factbase, forensics, jd, pii, relevance, resume
from .ingest import read_text
from .registry import Registry

AREA_ORDER = ("ownership", "understanding", "design_reasoning", "job_fit")
_BULLET_MARK = re.compile(r"^\s*(?:[-*•●▪–]|\d+[.)])\s+")


def _unique(name, used):
    base, k = name, 2
    while name in used:
        name = "%s (%d)" % (base, k)
        k += 1
    used.add(name)
    return name


def _scrubbed_bullet(bullet, scrub_lines):
    parts = []
    for n in bullet["lines"]:
        line = scrub_lines[n - 1] if n - 1 < len(scrub_lines) else ""
        parts.append(_BULLET_MARK.sub("", line, count=1).strip() if n == bullet["lines"][0] else line.strip())
    return " ".join(p for p in parts if p)


def prepare(resume_path, repos, jd_path, build_results, registry=None):
    registry = Registry() if registry is None else registry     # an empty Registry is falsy, so `or` would drop it
    codes = []
    resume_text = read_text(resume_path)
    parsed = resume.parse(resume_text)
    scrubbed, pinfo = pii.scrub(resume_text, parsed)
    scrub_lines = scrubbed.split("\n")
    canary = pii.canary(scrubbed)
    if pinfo["fallback"]:
        codes.append("SCRUB_FALLBACK")
    reqs = jd.parse(read_text(jd_path))
    builds = dict((b["repo"], b) for b in build_results)
    repo_paths = dict((r["name"], r["path"]) for r in repos)

    # ---- facts per repository ---------------------------------------------------------------------------------
    facts_by_repo = {}
    for repo in sorted(repos, key=lambda r: r["name"]):
        build = builds.get(repo["name"])
        facts = None
        try:
            log = run = None
            if build is not None:
                log, _ = buildlog.read_limited(build.get("build_log_path"))
                if log is None:
                    codes.append("BUILD_RESULT_UNKNOWN")
                run, _ = buildlog.read_limited(build.get("run_output_path"))
            facts = factbase.build_repo_facts(repo["name"], repo["path"], registry, build, log, run)
        except Exception:
            facts = None
        if facts is None:
            codes.append("REPO_UNREADABLE")
        facts_by_repo[repo["name"]] = facts
    bad = {}
    for name, facts in facts_by_repo.items():
        if facts is not None:
            bad[name] = set(i for i, _why in registry.verify(repo_paths, only_repo=name))
            if bad[name]:
                codes.append("EVIDENCE_UNVERIFIED")

    # ---- resume projects -> repositories ----------------------------------------------------------------------------
    entries, used_repos, used_names = [], set(), set()
    for rp in parsed["projects"]:
        free = [r for r in repos if r["name"] not in used_repos]
        repo = resume.match_repo(rp, free)
        if repo:
            used_repos.add(repo["name"])
        entries.append({"rp": rp, "repo": repo["name"] if repo else None, "name": _unique(rp["name"] or "Project", used_names)})
    for repo in sorted(repos, key=lambda r: r["name"]):
        if repo["name"] not in used_repos:
            entries.append({"rp": None, "repo": repo["name"], "name": _unique(repo["name"], used_names)})

    header = parsed["header"]
    all_signals = []
    for e in entries:
        facts = facts_by_repo.get(e["repo"]) if e["repo"] else None
        e["facts"] = facts
        e["claims"] = _claims(e["rp"], facts, scrub_lines, resume_text, registry, bad.get(e["repo"], set()))
        e["signals"] = _signals(e, facts, header)
        all_signals.extend(e["signals"])

    # ---- relevance order ---------------------------------------------------------------------------------------------------
    pool = []
    for e in entries:
        words = relevance.jd.tokens(" ".join(b["text"] for b in e["rp"]["bullets"])) if (e["rp"] and e["facts"] is None) else ()
        pool.append({"key": (e["repo"] or "") + "\0" + e["name"], "entry": e, "tokens": relevance.bag(e["facts"], words)})
    ranked = relevance.rank(pool, reqs)
    brief_projects, plan_notes = [], []
    for item in ranked:
        e = item["entry"]
        e["relevance"] = item["relevance"]
        e["matched"] = item["matched"]
        brief_projects.append(_project(e, registry, bad, builds))

    notes = _notes(entries, registry, bad)
    flagged = sorted({s["name"] for s in all_signals if s["fired"] and s["applicable"] and s["class"] in ("R", "C")})
    summary = ("%d project(s) are listed in order of relevance to the job description; %d repository(ies) were read. "
               "Nothing is judged before the interview. " % (len(brief_projects), sum(1 for f in facts_by_repo.values() if f)))
    summary += ("Flagged for the interview: %s." % ", ".join(flagged)) if flagged else "No history, authorship or claim signal fired."
    brief = {"summary": summary, "projects": brief_projects, "plan": _plan(entries, reqs)}

    heur = [forensics.heuristic(s) for s in all_signals]
    heur.append({"name": "fairness_canary", "raw_value": canary, "threshold": "identical before and after swapping name, gender cues, college and location",
                 "verdict": "SHA-256 of the whitespace-normalised resume text actually given to scorers (header, education, name, contacts, places and gender cues removed); documents the scrub, it is not a runtime detector",
                 "source": "evidence_engine/pii.py"})
    if pinfo["fallback"]:
        heur.append({"name": "scrub_fallback", "raw_value": 5, "threshold": "no section heading found in the resume",
                     "verdict": "the header could not be parsed, so the first 5 resume lines were dropped from scorer input", "source": "evidence_engine/pii.py"})
    for name, facts in sorted(facts_by_repo.items()):
        for hit in (facts or {}).get("budget_hits", []):
            codes.append(hit)
            heur.append({"name": "%s[%s]" % (hit, name), "raw_value": name, "threshold": "work cap in config.py",
                         "verdict": "work stopped at the cap, so facts for this repository are partial", "source": "evidence_engine/config.py"})
    return {"brief": brief, "notes": notes, "signals": all_signals, "heuristics": heur, "codes": codes, "entries": entries,
            "requirements": reqs, "facts": facts_by_repo, "canary": canary, "resume": parsed, "registry": registry,
            "scrubbed": scrubbed, "repo_paths": repo_paths, "resume_text": resume_text}


def _claims(rp, facts, scrub_lines, resume_text, registry, bad):
    """Claim dicts for a project: {object (harness claim), results, quote_id}. `bad` are IDs that failed verification."""
    out = []
    if rp is None:
        return out
    for bullet in rp["bullets"]:
        quote_id = registry.quote("resume", bullet["text"], resume_text)
        text = _scrubbed_bullet(bullet, scrub_lines)
        for r in claims.check_bullet(bullet, text, facts):
            repo_ids = [i for i in r["evidence_ids"] if i and i not in bad]
            status = r["status"]
            if status in ("verified", "contradicted") and not repo_ids:
                status = "unverifiable"
                r = dict(r, strong=False, reason=r["reason"] + " (no citable evidence)")
            evidence, _unknown = registry.resolve(([quote_id] if quote_id else []) + repo_ids)
            out.append({"object": {"claim": r["claim"], "status": status, "evidence": evidence}, "result": dict(r, status=status),
                        "quote_id": quote_id, "bullet": bullet})
    return out


def _signals(e, facts, header):
    if facts is None or facts.get("empty"):
        return []
    rp = e["rp"]
    repo = e["repo"]
    claimed = rp["claimed_days"] if rp else None
    window = rp["window"] if rp else None
    authors = (facts["history"] or {}).get("authors", []) + ((facts["blame"] or {}).get("authors", []))
    identity = forensics.resolve_identity(header["name"], header["emails"], authors)
    e["identity"] = identity
    solo = bool(rp) and not rp["team_words"]
    out = [forensics.bulk_import(repo, facts, claimed), forensics.claimed_duration_ratio(repo, facts, claimed),
           forensics.commits_inside_window(repo, facts, window), forensics.timeline_entropy(repo, facts)]
    out.extend(forensics.author_attribution(repo, facts, identity, solo))
    out.append(forensics.injection_text(repo, facts))
    out.append(forensics.build_versus_claims(repo, facts))
    out.extend(forensics.claim_signals(repo, [c["result"] for c in e["claims"]]))
    return out


def _project(e, registry, bad, builds):
    facts = e["facts"]
    repo = e["repo"]
    skip = bad.get(repo, set())
    build = builds.get(repo) if repo else None
    statements = []
    if facts is not None and not facts.get("empty"):
        for st in factbase.statements(facts, registry):
            ids = [i for i in st["evidence"] if i not in skip]
            ev, _ = registry.resolve(ids)
            if ev:
                statements.append({"text": st["text"], "evidence": ev})
        statements.extend(_signal_statements(e, registry, skip))
        h = facts["history"] or {}
        nfiles = len([f for f in facts["files"] if not f["vendored"]])
        nlines = sum(x["lines"] for x in facts["languages"])
        primary = facts["languages"][0]["lang"] if facts["languages"] else "unknown language"
        overview = "Repository %s: %d file(s), %d line(s), mostly %s; %d commit(s) on main." % (repo, nfiles, nlines, primary, h.get("total_commits", 0))
    elif facts is not None:
        overview = "Repository %s has no commits on main (%s)." % (repo, ", ".join(facts["notes"]))
    elif repo:
        overview = "Repository %s could not be read (REPO_UNREADABLE)." % repo
    else:
        overview = "No repository was found for this resume project, so nothing about it can be checked against code."
    claim_objects = [c["object"] for c in e["claims"]]
    if not claim_objects and e["rp"] is None:
        claim_objects = []
    return {"name": e["name"], "repo": repo, "overview": overview, "relevance": e.get("relevance", "Not ranked."),
            "build_status": build["status"] if build is not None else "unknown", "claims": claim_objects, "statements": statements}


_SIGNAL_TEXT = {
    "bulk_import": "History signal bulk_import", "claimed_duration_ratio": "History signal claimed_duration_ratio",
    "commits_inside_claimed_window": "History signal commits_inside_claimed_window",
    "commit_timeline_entropy": "Commit timeline", "authored_share": "Authorship", "injection_text": "Injection-like text",
    "build_status": "Build", "claim_contradiction": "Claim contradiction", "claim_conflict": "Claim conflict",
}


def _signal_statements(e, registry, skip):
    out = []
    for s in e["signals"]:
        show = (s["fired"] and s["applicable"] and s["name"] not in ("absent_technology",)) or \
               (s["name"] == "candidate_identity" and s["raw_value"] == "unknown") or \
               (s["name"] == "authored_share" and s["verdict"].startswith("team repository"))
        if not show:
            continue
        ids = [i for i in s["evidence"] if i not in skip]
        if s["name"] == "candidate_identity":
            ids = ids or [i for i in (e["facts"].get("head_evidence"),) if i]
        ev, _ = registry.resolve(ids[:config.get("STATEMENT_EVIDENCE_CAP")])
        if ev:
            label = _SIGNAL_TEXT.get(s["name"], s["name"])
            out.append({"text": "%s: %s." % (label, s["verdict"].rstrip(".")), "evidence": ev})
    return out


def _plan(entries, reqs):
    flags = {}
    for e in entries:
        for s in e["signals"]:
            if s["fired"] and s["applicable"]:
                flags.setdefault(s["name"], []).append(e["repo"])
    decisions = sorted({d["name"] for e in entries if e["facts"] for d in e["facts"]["decisions"] if not d["in_test"]
                        and d["name"] not in ("argparse_cli", "validation", "sql_query")})
    own = "Ask which parts the candidate wrote and compare with the commit history."
    if any(k in flags for k in ("bulk_import", "claimed_duration_ratio", "commits_inside_claimed_window", "authored_share")):
        own += " Ask how the history came about (flagged: %s)." % ", ".join(sorted(k for k in flags if k in ("bulk_import", "claimed_duration_ratio", "commits_inside_claimed_window", "authored_share")))
    under = "Ask what each project does and how it works, using the files and build output cited in the statements."
    design = "Ask why the project is built the way it is."
    if decisions:
        design += " Design decisions seen in code: %s." % ", ".join(d.replace("_", " ") for d in decisions[:6])
    fit = "Ask how each project relates to the requirements of the job."
    if reqs:
        fit += " Requirements: %s." % "; ".join(r["text"].split(":")[0][:40] for r in reqs[:4])
    return [{"area": "ownership", "focus": own}, {"area": "understanding", "focus": under},
            {"area": "design_reasoning", "focus": design}, {"area": "job_fit", "focus": fit}]


def _notes(entries, registry, bad):
    """Ledger notes beyond the coverage matrix. They are all `unclear`: a repository finding is something to confirm
    with the candidate, and the harness expects verified and contradicted notes to also cite the conversation, which
    cannot exist before the first answer. Verified claims are not repeated here; they are in the brief. Gate 4 moves
    items to verified or contradicted when an answer supports or contradicts them."""
    unclear = []
    for e in entries:
        skip = bad.get(e["repo"], set())
        for c in e["claims"]:
            r = c["result"]
            if r["status"] != "contradicted":
                continue
            unclear.append({"text": "[claim] %s: the repository contradicts a resume claim; to confirm in the interview. %s" % (e["name"], r["reason"]),
                            "evidence": c["object"]["evidence"]})
        for s in e["signals"]:
            if not (s["fired"] and s["applicable"]) or s["name"] in ("claim_contradiction", "claim_conflict", "absent_technology"):
                continue
            ids = [i for i in s["evidence"] if i not in skip]
            ev, _ = registry.resolve(ids[:config.get("STATEMENT_EVIDENCE_CAP")])
            if not ev:
                continue
            unclear.append({"text": "[forensics] %s (%s, class %s%s): %s" % (e["name"], s["name"], s["class"], ", strong" if s["strong"] else "", s["verdict"]),
                            "evidence": ev})
    return {"verified": [], "contradicted": [], "unclear": unclear}
