"""The fact base of one repository.

`build_repo_facts` reads a repository through git only (never its working tree), under deterministic work
counters, and returns plain JSON-friendly facts. Every fact that can be cited carries `evidence`: IDs from the
Evidence ID Registry that were registered from exact line bytes, full commit ids or verbatim log lines.
Everything iterates in sorted order, so the same repository gives the same facts.
"""
import os
import time
from concurrent.futures import ThreadPoolExecutor

from . import buildlog, config, gitio, langs, manifests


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
            "top_file": None, "build": None, "history": None, "blame": None, "skipped": {}}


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
                manifest_facts.append({"file": path, "ecosystem": parsed_manifest["ecosystem"], "deps": deps})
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

    # ---- blame ---------------------------------------------------------------------------------
    blame = _blame(repo, repo_path, files, file_lines, registry, budget)

    return {
        "repo": repo, "head": head, "empty": False, "notes": [],
        "head_evidence": registry.commit(repo, head),
        "files": [{k: v for k, v in f.items() if k != "sha"} for f in files],
        "languages": languages, "symbols": symbols, "imports": imports, "manifests": manifest_facts,
        "tests": {"files": test_files, "total": sum(t["count"] for t in test_files)},
        "top_file": top_file, "build": build, "history": history, "blame": blame, "skipped": skipped,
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
