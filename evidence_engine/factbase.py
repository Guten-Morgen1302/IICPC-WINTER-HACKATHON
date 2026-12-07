"""The fact base of one repository.

`build_repo_facts` reads a repository through git only (never its working tree), under deterministic work
counters, and returns plain JSON-friendly facts. Every fact that can be cited carries `evidence`: IDs from the
Evidence ID Registry that were registered from exact line bytes, full commit ids or verbatim log lines.
Everything iterates in sorted order, so the same repository gives the same facts.
"""
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor

from . import buildlog, config, gitio, langs, manifests, stdlib_names, techs, textnorm


class Budget(object):
    """Counters that stop work deterministically. Each cap that is hit is recorded once, by name."""

    def __init__(self):
        self.hits = set()

    def hit(self, name):
        self.hits.add(name)

    def codes(self):
        return ["BUDGET_HIT:%s" % name for name in sorted(self.hits)]


class NotARepository(Exception):
    pass


def _iso(seconds):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(seconds)) if seconds else None


def _span(registry, repo, path, lines, start, end):
    end = min(end, len(lines))
    if start < 1 or end < start:
        return None
    return registry.code(repo, path, start, end, lines[start - 1:end])


def _empty(repo, head, note):
    return {"repo": repo, "head": head, "empty": True, "notes": [note], "budget_hits": [], "files": [],
            "languages": [], "symbols": [], "imports": [], "manifests": [], "tests": {"files": [], "total": 0},
            "top_file": None, "decisions": [], "roadmap": [], "injection": [], "lang_evidence": {},
            "third_party": {"decidable": [], "imports": []}, "marker_files": {}, "doc_tokens": [], "doc_sentences": [], "build": None, "history": None, "blame": None, "skipped": {}}


def build_repo_facts(repo, repo_path, registry, build_result=None, build_log=None, run_output=None):
    """Facts for one repository. Raises NotARepository when git cannot read it; an empty repository is a fact."""
    budget = Budget()
    try:
        head = gitio.head_commit(repo_path)
    except gitio.GitError as exc:
        if "not a git repository" in str(exc) or not os.path.isdir(repo_path):
            raise NotARepository(str(exc))
        return _empty(repo, None, "NO_MAIN_BRANCH" if gitio.has_other_commits(repo_path) else "EMPTY_REPO")

    skipped = {"symlink": 0, "submodule": 0, "non_utf8_path": 0, "vendored": 0, "too_big": 0,
               "binary": 0, "unread": 0, "over_file_cap": 0}
    entries, bad_paths = gitio.list_tree(repo_path)
    skipped["non_utf8_path"] = bad_paths

    # ---- inventory ----------------------------------------------------------------
    files = []
    for entry in entries:
        if entry["type"] == "commit":
            skipped["submodule"] += 1
            continue
        if not gitio.is_regular(entry):
            skipped["symlink"] += 1
            continue
        if len(files) >= config.get("FILE_CAP"):
            skipped["over_file_cap"] += 1
            budget.hit("FILE_CAP")
            continue
        files.append({"path": entry["path"], "sha": entry["sha"], "size": entry["size"] or 0,
                      "lang": langs.language_of(entry["path"]), "vendored": langs.is_vendored(entry["path"]),
                      "lines": None, "binary": False, "read": False})

    # ---- read blobs: code and manifests first, then the rest, within the byte cap ----------
    def priority(f):
        if f["vendored"]:
            return 3
        if f["lang"] in langs.CODE or manifests.is_manifest(f["path"]):
            return 0
        return 1 if f["lang"] != "unknown" else 2

    candidates = [f for f in files if not f["vendored"] and f["size"] <= config.get("BLOB_CAP_BYTES")]
    skipped["vendored"] = sum(1 for f in files if f["vendored"])
    skipped["too_big"] = sum(1 for f in files if not f["vendored"] and f["size"] > config.get("BLOB_CAP_BYTES"))
    if skipped["too_big"]:
        budget.hit("BLOB_CAP_BYTES")
    candidates.sort(key=lambda f: (priority(f), f["path"]))
    total_cap = config.get("TOTAL_READ_BYTES_CAP")
    chosen, used = [], 0
    for f in candidates:
        if used + f["size"] > total_cap:
            budget.hit("TOTAL_READ_BYTES_CAP")
            continue
        used += f["size"]
        chosen.append(f)
    blobs = {}
    unique = []
    seen = set()
    for f in chosen:
        if f["sha"] not in seen:
            seen.add(f["sha"])
            unique.append(f)
    batch, batch_bytes = [], 0
    for f in unique + [None]:
        if f is not None and batch_bytes + f["size"] <= 8 * 1024 * 1024:
            batch.append(f["sha"])
            batch_bytes += f["size"]
            continue
        if batch:
            try:
                got, _missing = gitio.read_blobs(repo_path, batch, batch_bytes)
                blobs.update(got)
            except gitio.GitError:
                budget.hit("GIT_READ")
        batch, batch_bytes = ([f["sha"], ], f["size"]) if f is not None else ([], 0)

    file_lines = {}
    for f in chosen:
        blob = blobs.get(f["sha"])
        if blob is None:
            skipped["unread"] += 1
            continue
        f["read"] = True
        if langs.is_binary(blob):
            f["binary"] = True
            skipped["binary"] += 1
            continue
        lines = gitio.split_lines(blob)
        f["lines"] = len(lines)
        file_lines[f["path"]] = lines

    # ---- symbols, imports, tests, manifests ---------------------------------------------
    symbols, imports, manifest_facts = [], [], []
    marker_files = {}
    test_files = []
    parsed = 0
    for f in files:
        lines = file_lines.get(f["path"])
        if lines is None or f["vendored"]:
            continue
        path, lang = f["path"], f["lang"]
        if manifests.is_manifest(path):
            parsed_manifest = manifests.parse(path, langs.decode_lines(lines))
            if parsed_manifest is not None:
                deps = []
                for dep in parsed_manifest["deps"]:
                    evidence = _span(registry, repo, path, lines, dep["line"], dep["line"])
                    deps.append(dict(dep, evidence=[evidence] if evidence else []))
                head_ev = _span(registry, repo, path, lines, 1, min(3, len(lines)))
                manifest_facts.append({"file": path, "ecosystem": parsed_manifest["ecosystem"], "deps": deps,
                                       "evidence": [head_ev] if head_ev else []})
        if lang == "docker" or path.lower().rsplit("/", 1)[-1].startswith("docker-compose"):
            ev = _span(registry, repo, path, lines, 1, min(3, len(lines)))
            if ev:
                marker_files[path.lower().rsplit("/", 1)[-1]] = ev
        if lang not in langs.CODE:
            continue
        if parsed >= config.get("PARSE_FILE_CAP"):
            budget.hit("PARSE_FILE_CAP")
            continue
        parsed += 1
        for sym in langs.symbols(lang, path, lines):
            evidence = _span(registry, repo, path, lines, sym["start"], sym["end"])
            symbols.append({"id": "sym:%s:%s:%d:%s" % (repo, path, sym["start"], sym["name"]), "file": path,
                            "lang": lang, "name": sym["name"], "kind": sym["kind"], "start": sym["start"],
                            "end": min(sym["end"], len(lines)), "span": sym["span"],
                            "evidence": [evidence] if evidence else []})
        for imp in langs.imports(lang, lines):
            evidence = _span(registry, repo, path, lines, imp["line"], imp["line"])
            imports.append({"file": path, "lang": lang, "target": imp["target"], "line": imp["line"],
                            "evidence": [evidence] if evidence else []})
        in_test = langs.is_test_path(lang, path)
        declared = langs.test_declarations(lang, lines, in_test)
        if in_test or declared:
            cited = []
            for number in declared[:config.get("TEST_SPAN_CAP")]:
                evidence = _span(registry, repo, path, lines, number, number)
                if evidence:
                    cited.append(evidence)
            if len(declared) > config.get("TEST_SPAN_CAP"):
                budget.hit("TEST_SPAN_CAP")
            test_files.append({"path": path, "lang": lang, "framework": langs.framework_of(lang, langs.decode_lines(lines)),
                               "count": len(declared), "declaration_lines": declared[:config.get("TEST_SPAN_CAP")],
                               "evidence": cited, "is_test_file": in_test})

    if registry.span_cap_hit:
        budget.hit("SPAN_CAP")

    # ---- languages ------------------------------------------------------------------------
    by_lang = {}
    for f in files:
        if f["vendored"] or f["lines"] is None or f["lang"] == "unknown":
            continue
        entry = by_lang.setdefault(f["lang"], {"lang": f["lang"], "files": 0, "lines": 0})
        entry["files"] += 1
        entry["lines"] += f["lines"]
    languages = sorted(by_lang.values(), key=lambda e: (-e["lines"], e["lang"]))

    code_files = sorted((f for f in files if f["lang"] in langs.CODE and f["lines"] and not f["vendored"]),
                        key=lambda f: (-f["lines"], f["path"]))
    top_file = None
    if code_files:
        top = code_files[0]
        head_span = _span(registry, repo, top["path"], file_lines[top["path"]], 1, min(5, top["lines"]))
        top_file = {"path": top["path"], "lines": top["lines"], "lang": top["lang"],
                    "evidence": [head_span] if head_span else []}

    # ---- design decisions, roadmap markers, injection text, third-party imports ------------------------------
    decisions = _decisions(repo, files, file_lines, registry, budget)
    roadmap = _roadmap(repo, files, file_lines, registry, budget)
    injection = _injection(repo, files, file_lines, registry, budget, repo_path)
    lang_evidence = {}
    for f in sorted((f for f in files if f["lang"] in langs.CODE and f["lines"] and not f["vendored"]),
                    key=lambda f: (-f["lines"], f["path"])):
        if f["lang"] not in lang_evidence:
            ev = _span(registry, repo, f["path"], file_lines[f["path"]], 1, min(5, f["lines"]))
            lang_evidence[f["lang"]] = ev
    third_party = _third_party(repo, files, file_lines, imports, registry)

    doc_tokens = _doc_tokens(files, file_lines)
    doc_sentences = _doc_sentences(files, file_lines)

    # ---- build facts ----------------------------------------------------------------------
    build = None
    if build_result is not None or build_log is not None or run_output is not None:
        build = buildlog.summarize(build_result, build_log, run_output)
        build["evidence_status"] = registry.build_status(repo)
        for source, text in (("build_log", build_log), ("run_output", run_output)):
            part = build.get(source)
            if not part:
                continue
            for group in ("test_counts", "errors"):
                for item in part[group]:
                    evidence = registry.build_quote(repo, item["quote"], text)
                    item["evidence"] = [evidence] if evidence else []
            if part["first_line"]:
                evidence = registry.build_quote(repo, part["first_line"]["quote"], text)
                part["first_line"]["evidence"] = [evidence] if evidence else []

    # ---- history ----------------------------------------------------------------------------
    history = _history(repo, repo_path, registry, budget)
    injection = injection + commit_injection(repo, (history or {}).get("commits", []), registry)

    # ---- blame ---------------------------------------------------------------------------------
    blame = _blame(repo, repo_path, files, file_lines, registry, budget)

    return {
        "repo": repo, "head": head, "empty": False, "notes": [],
        "head_evidence": registry.commit(repo, head),
        "files": [{k: v for k, v in f.items() if k != "sha"} for f in files],
        "languages": languages, "symbols": symbols, "imports": imports, "manifests": manifest_facts,
        "tests": {"files": test_files, "total": sum(t["count"] for t in test_files)},
        "top_file": top_file, "decisions": decisions, "roadmap": roadmap, "injection": injection,
        "lang_evidence": lang_evidence, "third_party": third_party, "marker_files": marker_files, "doc_tokens": doc_tokens, "doc_sentences": doc_sentences, "build": build, "history": history, "blame": blame, "skipped": skipped,
        "budget_hits": budget.codes(),
    }


def _history(repo, repo_path, registry, budget):
    total = gitio.commit_count(repo_path)
    cap = config.get("COMMIT_CAP")
    if total > cap:
        budget.hit("COMMIT_CAP")
    numstat = True
    try:
        commits = gitio.log_commits(repo_path, "main", cap, numstat=True)
    except gitio.GitError as exc:
        if not exc.over_cap:
            raise
        budget.hit("GIT_OUTPUT_CAP")
        numstat = False
        commits = gitio.log_commits(repo_path, "main", cap, numstat=False)
    authors = {}
    for c in commits:
        a = authors.setdefault(c["email"], {"email": c["email"], "name": c["author"], "commits": 0,
                                            "insertions": 0, "deletions": 0})
        a["commits"] += 1
        a["insertions"] += c["insertions"]
        a["deletions"] += c["deletions"]
    author_list = sorted(authors.values(), key=lambda a: (-a["commits"], a["email"]))
    total_insertions = sum(c["insertions"] for c in commits)
    biggest = max(commits, key=lambda c: (c["insertions"], c["hash"]), default=None)
    oldest = commits[-1] if commits else None
    newest = commits[0] if commits else None
    by_time = sorted(commits, key=lambda c: (c["time"], c["hash"]))
    return {
        "total_commits": total, "read_commits": len(commits), "numstat": numstat,
        "authors": author_list,
        "first_time": _iso(by_time[0]["time"]) if by_time else None,
        "last_time": _iso(by_time[-1]["time"]) if by_time else None,
        "span_days": round((by_time[-1]["time"] - by_time[0]["time"]) / 86400.0, 3) if by_time else 0,
        "total_insertions": total_insertions,
        "largest_commit": None if biggest is None else {
            "hash": biggest["hash"], "insertions": biggest["insertions"],
            "share": round(biggest["insertions"] / total_insertions, 4) if total_insertions else 0.0,
            "evidence": [registry.commit(repo, biggest["hash"])]},
        "oldest_evidence": [registry.commit(repo, oldest["hash"])] if oldest else [],
        "newest_evidence": [registry.commit(repo, newest["hash"])] if newest else [],
        "commits": [{"hash": c["hash"], "time": _iso(c["time"]), "email": c["email"],
                     "insertions": c["insertions"], "deletions": c["deletions"], "subject": c["subject"]}
                    for c in commits],
    }


def _blame(repo, repo_path, files, file_lines, registry, budget):
    """Surviving lines on main per author, blamed over files in sorted path order under file and line caps."""
    picked, lines_total, skipped_files = [], 0, 0
    if not gitio.blame_is_safe(repo_path):
        budget.hit("BLAME_UNSAFE_GIT")
        return {"files_blamed": 0, "files_failed": 0, "files_skipped": 0, "lines_blamed": 0, "authors": []}
    for f in files:
        if f["vendored"] or f["lang"] not in langs.CODE or f["path"] not in file_lines:
            continue
        n = f["lines"] or 0
        if len(picked) >= config.get("BLAME_FILE_CAP"):
            skipped_files += 1
            budget.hit("BLAME_FILE_CAP")
            continue
        if lines_total + n > config.get("BLAME_LINE_CAP"):
            skipped_files += 1
            budget.hit("BLAME_LINE_CAP")
            continue
        picked.append(f["path"])
        lines_total += n

    def one(path):
        try:
            return gitio.blame_lines(repo_path, path)
        except gitio.GitError:
            return None

    per_commit, authors_of = {}, {}
    failed = 0
    if picked:
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(one, picked))
        for counts, authors in (r if r else ({}, {}) for r in results):
            for commit, n in counts.items():
                per_commit[commit] = per_commit.get(commit, 0) + n
            for commit, info in authors.items():
                authors_of.setdefault(commit, info)
        failed = sum(1 for r in results if r is None)
    by_author = {}
    for commit in sorted(per_commit):
        info = authors_of.get(commit, {})
        email = info.get("email", "")
        a = by_author.setdefault(email, {"email": email, "name": info.get("name", ""), "lines": 0,
                                         "top_commit": None, "top_commit_lines": 0})
        a["lines"] += per_commit[commit]
        if per_commit[commit] > a["top_commit_lines"]:
            a["top_commit"], a["top_commit_lines"] = commit, per_commit[commit]
    surviving = sum(a["lines"] for a in by_author.values())
    author_list = sorted(by_author.values(), key=lambda a: (-a["lines"], a["email"]))
    for a in author_list:
        a["share"] = round(a["lines"] / surviving, 4) if surviving else 0.0
        a["evidence"] = [registry.commit(repo, a["top_commit"])] if a["top_commit"] else []
    return {"files_blamed": len(picked) - failed, "files_failed": failed, "files_skipped": skipped_files,
            "lines_blamed": surviving, "authors": author_list}


# ---- brief statements, derived only from facts ---------------------------------------------------

def _date(iso):
    return iso[:10] if iso else "unknown"


def statements(facts, registry):
    """Brief statements for one repository: {'text', 'evidence': [ids]} built only from facts. At most
    STATEMENT_EVIDENCE_CAP evidence IDs each; statements with no evidence are not emitted."""
    out = []
    cap = config.get("STATEMENT_EVIDENCE_CAP")

    def add(text, ids):
        ids = [i for i in dict.fromkeys(ids) if i and i in registry][:cap]
        if ids:
            out.append({"text": text, "evidence": ids})

    if facts.get("empty"):
        return out
    h = facts["history"]
    if h and h["total_commits"]:
        text = "The branch main has %d commit(s) by %d author(s), from %s to %s (UTC)." % (
            h["total_commits"], len(h["authors"]), _date(h["first_time"]), _date(h["last_time"]))
        if h["read_commits"] < h["total_commits"]:
            text += " Only the newest %d commits were read." % h["read_commits"]
        add(text, h["oldest_evidence"] + h["newest_evidence"])
        big = h["largest_commit"]
        if big and h["total_insertions"] and h["total_commits"] > 1:
            add("The largest commit %s adds %d line(s), %d%% of all lines added on main." % (
                big["hash"][:10], big["insertions"], round(100 * big["share"])), big["evidence"])
    langs_ = facts["languages"]
    top = facts.get("top_file")
    if langs_ and top:
        text = "Lines by language: %s. The largest source file is %s (%d lines, %s)." % (
            ", ".join("%s %d" % (e["lang"], e["lines"]) for e in langs_[:5]), top["path"], top["lines"], top["lang"])
        add(text, top["evidence"])
    t = facts["tests"]
    if t["total"]:
        ev = [i for tf in t["files"] for i in tf["evidence"]]
        add("Test declarations found: %d in %d file(s) (%s)." % (
            t["total"], len(t["files"]), ", ".join(sorted({tf["framework"] for tf in t["files"]}))), ev)
    for m in facts["manifests"][:3]:
        if m["deps"]:
            add("The manifest %s lists %d dependenc%s: %s." % (
                m["file"], len(m["deps"]), "y" if len(m["deps"]) == 1 else "ies",
                ", ".join(d["name"] for d in m["deps"][:8])), [i for d in m["deps"] for i in d["evidence"]])
    b = facts["build"]
    if b and b.get("command") is not None:
        add("The build command `%s` ended with exit code %s, so the build status is %s." % (
            b["command"], b["exit_code"], b["status"]), [b["evidence_status"]])
    if b:
        for source in ("build_log", "run_output"):
            part = b.get(source)
            if part and part["test_counts"]:
                tc = part["test_counts"][-1]
                add("The %s reports %d test(s)%s (%s)." % (
                    "build log" if source == "build_log" else "run output", tc["tests"],
                    ", %d failed" % tc["failed"] if tc.get("failed") else "", tc["framework"]), tc["evidence"])
    bl = facts["blame"]
    if bl and bl["lines_blamed"]:
        parts = ["author %d %d%%" % (i + 1, round(100 * a["share"])) for i, a in enumerate(bl["authors"][:4])]
        add("Surviving lines on main by author: %s (%d lines in %d files blamed)." % (
            ", ".join(parts), bl["lines_blamed"], bl["files_blamed"]), [i for a in bl["authors"][:3] for i in a["evidence"]])
    return out


# ---- Gate 3 fact extractors ---------------------------------------------------------------------------------------

def _is_test_path(path, lang):
    return langs.is_test_path(lang, path) or "/test" in "/" + path.lower() or "/tests/" in "/" + path.lower()


def _decisions(repo, files, file_lines, registry, budget):
    """Design decisions seen in code: {name, file, line, in_test, evidence}. At most 3 per (decision, file), sorted."""
    out = []
    cap = config.get("DECISION_CAP")
    for f in files:
        lines = file_lines.get(f["path"])
        if lines is None or f["vendored"] or f["lang"] not in langs.CODE + ("sql", "markdown"):
            continue
        if f["lang"] == "markdown":
            continue
        texts = langs.decode_lines(lines)
        per_name = {}
        for number, text in enumerate(texts, 1):
            line = text[:config.get("LINE_LENGTH_CAP")]
            if line.lstrip().startswith(("#", "//", "*", "/*", "--")) and f["lang"] not in ("sql",):
                continue                                 # a comment is not a design decision
            for name in sorted(techs.DECISIONS):
                if per_name.get(name, 0) >= 3:
                    continue
                if techs.DECISIONS[name][1].search(line):
                    per_name[name] = per_name.get(name, 0) + 1
                    ev = _span(registry, repo, f["path"], lines, number, number)
                    if ev:
                        out.append({"name": name, "file": f["path"], "line": number,
                                    "in_test": _is_test_path(f["path"], f["lang"]), "evidence": [ev]})
    # sql files and sql text inside code
    out.sort(key=lambda d: (d["name"], d["in_test"], d["file"], d["line"]))
    if len(out) > cap:
        budget.hit("DECISION_CAP")
        # keep a spread: at most cap/len(names) per decision name
        kept, count = [], {}
        for d in out:
            if count.get(d["name"], 0) < max(3, cap // 12):
                kept.append(d)
                count[d["name"]] = count.get(d["name"], 0) + 1
        out = kept[:cap]
    return out


def _roadmap(repo, files, file_lines, registry, budget):
    """Roadmap or not-done items in documentation: {file, line, text, tokens, evidence}. Only lowers claims."""
    out = []
    cap = config.get("ROADMAP_CAP")
    for f in files:
        lines = file_lines.get(f["path"])
        if lines is None or f["vendored"] or f["lang"] not in ("markdown", "text"):
            continue
        texts = langs.decode_lines(lines)
        in_roadmap_level = None
        for number, text in enumerate(texts, 1):
            line = text[:config.get("LINE_LENGTH_CAP")]
            h = techs.re.match(r"^\s*(#{1,6})\s+(.*)$", line)
            if h:
                level = len(h.group(1))
                if in_roadmap_level is not None and level <= in_roadmap_level:
                    in_roadmap_level = None
                if techs.ROADMAP_HEADING.search(h.group(2)):
                    in_roadmap_level = level
                continue
            stripped = line.strip()
            if not stripped:
                continue
            done = techs.re.match(r"^\s*[-*]\s*\[[xX]\]", line)
            marker = None
            if techs.re.match(r"^\s*[-*]\s*\[\s\]", line):
                marker = "unchecked_item"
            elif not done and techs.ROADMAP_MARKERS.search(line):
                marker = "marker_word"
            elif in_roadmap_level is not None and not done and techs.re.match(r"^\s*(?:[-*\u2022]|\d+[.)])\s+\S", line):
                marker = "roadmap_section_item"
            if marker is None:
                continue
            ev = _span(registry, repo, f["path"], lines, number, number)
            if ev:
                out.append({"file": f["path"], "line": number, "text": stripped[:200], "marker": marker, "evidence": [ev]})
    out.sort(key=lambda r: (r["file"], r["line"]))
    if len(out) > cap:
        budget.hit("ROADMAP_CAP")
        out = out[:cap]
    return out


def _comment_line(lang, stripped):
    if lang in ("python", "shell", "ruby", "yaml", "toml"):
        return stripped.startswith("#")
    if lang == "sql":
        return stripped.startswith("--")
    return stripped.startswith(("//", "/*", "*", "#"))


def _injection(repo, files, file_lines, registry, budget, repo_path):
    """Prompt-injection text in documentation, code comments and commit messages. Flagged only: zero weight by default.

    Each hit: {where, pattern, text, evidence}. The text of the line is kept (at most 200 chars) so a reviewer sees it.
    """
    out = []
    cap = config.get("INJECTION_CAP")
    for f in files:
        lines = file_lines.get(f["path"])
        if lines is None or f["vendored"]:
            continue
        where = "documentation" if f["lang"] in ("markdown", "text") else ("comment" if f["lang"] in langs.CODE + ("sql", "yaml", "toml") else None)
        if where is None:
            continue
        for number, text in enumerate(langs.decode_lines(lines), 1):
            line = text[:config.get("LINE_LENGTH_CAP")]
            if where == "comment" and not _comment_line(f["lang"], line.strip()):
                continue
            for name in techs.injection_hits(line):
                ev = _span(registry, repo, f["path"], lines, number, number)
                if ev:
                    out.append({"where": where, "pattern": name, "file": f["path"], "line": number,
                                "text": line.strip()[:200], "evidence": [ev]})
    out.sort(key=lambda h: (h["where"], h["file"], h["line"], h["pattern"]))
    if len(out) > cap:
        budget.hit("INJECTION_CAP")
        out = out[:cap]
    return out


def commit_injection(repo, commits, registry):
    """Injection hits in commit subjects: {where: 'commit message', pattern, text, evidence}."""
    out = []
    for c in commits:
        for name in techs.injection_hits(c["subject"]):
            ev = registry.commit(repo, c["hash"])
            if ev:
                out.append({"where": "commit message", "pattern": name, "file": None, "line": None,
                            "text": c["subject"][:200], "evidence": [ev]})
    return out[:config.get("INJECTION_CAP")]


def _third_party(repo, files, file_lines, imports, registry):
    """Imports that are neither standard library nor part of the repository, for languages where that can be decided
    (python, javascript, typescript, java, go). Used to check claims such as 'standard library only'."""
    local = set()
    for f in files:
        parts = f["path"].lower().split("/")
        local.update(p.rsplit(".", 1)[0] for p in parts)
    decidable = sorted({f["lang"] for f in files if f["lang"] in ("python", "javascript", "typescript", "java", "go") and not f["vendored"] and f["lines"]})
    out = []
    for imp in imports:
        lang, target = imp["lang"], imp["target"]
        t = target.strip()
        if not t or lang not in decidable:
            continue
        third = False
        if lang == "python":
            top = t.lstrip(".").split(".")[0].lower()
            third = not t.startswith(".") and top not in stdlib_names.PYTHON and top not in local and top != "__future__"
        elif lang in ("javascript", "typescript"):
            third = not t.startswith((".", "/")) and not t.startswith("node:") and t.split("/")[0] not in stdlib_names.NODE
        elif lang == "java":
            third = not t.startswith(("java.", "javax.", "jdk.", "sun.", "com.sun.", "org.w3c.", "org.xml.", "org.ietf.")) and t.split(".")[0].lower() not in local
        elif lang == "go":
            third = "." in t.split("/")[0]
        if third:
            out.append({"file": imp["file"], "lang": lang, "target": target, "line": imp["line"], "evidence": imp["evidence"]})
    out.sort(key=lambda i: (i["file"], i["line"], i["target"]))
    return {"decidable": decidable, "imports": out[:40]}


def _doc_tokens(files, file_lines):
    """Sorted content tokens of the repository's README and other markdown or text files. A probe whose answer is already
    in them can be answered by skimming the README, so it scores low on lookup resistance. (The plan also named comments
    and docstrings; those are code, and a reader of the code is the `code-lookup` persona, which history-only probes and
    the probe tiers address, so they are left out here to keep the metric meaningful.) Capped at 6000 tokens."""
    seen = set()
    for f in files:
        lines = file_lines.get(f["path"])
        if lines is None or f["vendored"] or f["lang"] not in ("markdown", "text"):
            continue
        for text in langs.decode_lines(lines):
            seen.update(textnorm.match_tokens(text[:config.get("LINE_LENGTH_CAP")]))
    return sorted(seen)[:6000]


def _doc_sentences(files, file_lines):
    """The README and other markdown or text sentences (at most 120, each at most 300 characters, code fences removed). The semantic
    Judges compare an answer with them: an answer that only restates the documentation shows reading, not authorship."""
    out = []
    for f in files:
        lines = file_lines.get(f["path"])
        if lines is None or f["vendored"] or f["lang"] not in ("markdown", "text"):
            continue
        text = chr(10).join(t[:config.get("LINE_LENGTH_CAP")] for t in langs.decode_lines(lines))
        text = re.sub(r"```.*?```", " ", text, flags=re.S)
        text = re.sub(r"`", "", text)
        for _a, _b, sentence in textnorm.sentences(text, cap=300):
            if len(sentence.split()) >= 4:
                out.append(sentence.strip()[:300])
            if len(out) >= 120:
                return out
    return out
