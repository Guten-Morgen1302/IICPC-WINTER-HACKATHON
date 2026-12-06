"""Probe generator: questions grounded in facts, never in README text.

A probe is {id, repo, project, area, level, kind, topic, question, reason, anchor, evidence (registry ids), cells,
lookup_resistance, tier, scored, credits, requirement, bonus}. Its single `anchor` says what a good answer contains
(see anchors.py). Everything is derived from the fact base, the import graph and a few capped git reads, so the same
repository gives the same probes.

Ladders (design): L1 what / names it, L2 how (ordered components, mechanism), L3 why (a rationale tied to a detected
decision, history-only facts), L4 extension (a new constraint and the modules the import graph says are affected).
History probes use the shape of a commit (a small change that both adds and removes lines) and identifiers from its
diff, never the commit message, so injected message text cannot steer them.
"""
import hashlib
import posixpath
import re

from . import anchors, config, gitio, textnorm

LEVEL_WEIGHT = {1: 1, 2: 2, 3: 3, 4: 4}
SKILL_AREAS = ("ownership", "understanding", "design_reasoning")
_BANNED = re.compile(r"(?i)\b(age|old are you|gender|male|female|man|woman|religion|religious|caste|community|married|marital|wife|husband|"
                     r"family|parents?|mother|father|children|kids|pregnan\w*|disabilit\w*|health|illness|nationality|ethnic\w*|race|"
                     r"salary|politic\w*|sexual\w*|orientation|where are you from|hometown|birthday|born|citizen\w*|visa)\b")
KEYWORDS = frozenset("""def return import from self none true false null this new int str var let const function class public private
static void string else elif while for not and or if try except catch throw throws finally with as is pass break continue print len
range lambda yield async await final override extends implements package namespace using include define struct enum typedef
boolean char long double float list dict set map array object error exception value values data item items name names result results
index key keys type types text line lines file files path paths args argv argument arguments param params self cls""".split())

DECISIONS = {
    "integer_money": {"desc": "keeps money as whole-number amounts of the smallest unit", "prio": 1,
                      "entity": ["paise", "cent*", "integer*", "whole", "minor", "int"],
                      "rationale": ["float*", "rounding", "precision", "drift", "exact*", "accura*", "penny", "fraction*", "error*", "add up", "sum*"],
                      "alt": ["float", "double", "decimal", "bigdecimal"],
                      "constraint": "prices had to support a third decimal place and several currencies",
                      "concept": ["currency", "decimal", "scale", "precision", "rounding", "unit", "convert*", "format*"]},
    "append_only_log": {"desc": "adds each record to the end of a file instead of rewriting the whole file", "prio": 1,
                        "entity": ["append*", "end of", "line", "log", "jsonl"],
                        "rationale": ["crash*", "cut", "corrupt*", "partial*", "half", "damag*", "atomic*", "safe*", "lose", "lost", "truncat*", "interrupt*", "power"],
                        "alt": ["rewrite", "overwrite", "replace", "database", "array", "whole file"],
                        "constraint": "two programs had to write to the same file at the same time",
                        "concept": ["lock*", "concurren*", "race", "atomic*", "queue", "database", "merge", "conflict*"]},
    "seeded_rng": {"desc": "uses a random number generator that is started from a chosen number", "prio": 1,
                   "entity": ["seed*", "random", "rng", "prng", "generator"],
                   "rationale": ["replay*", "reproduc*", "determinis*", "same", "repeat*", "debug*", "test*", "bot", "predictab*"],
                   "alt": ["math.random", "unseeded", "time", "clock"],
                   "constraint": "players had to be able to share a level by sending a short code",
                   "concept": ["code", "seed*", "share", "serializ*", "encode*", "state", "determinis*"]},
    "fixed_timestep": {"desc": "advances the simulation in fixed-size time steps", "prio": 1,
                       "entity": ["fixed", "timestep", "step", "tick", "dt"],
                       "rationale": ["frame*", "speed", "physics", "determinis*", "consistent", "replay*", "independ*", "device", "refresh", "same"],
                       "alt": ["variable", "delta", "requestanimationframe", "elapsed"],
                       "constraint": "the game had to run on a 144 Hz screen and on a slow phone",
                       "concept": ["frame*", "interpolat*", "accumulat*", "render*", "refresh", "step*", "skip*"]},
    "foreign_key": {"desc": "declares a foreign key between two tables", "prio": 2,
                    "entity": ["foreign", "key", "references", "constraint*"],
                    "rationale": ["integrity", "orphan*", "consistent", "delete*", "cascade", "invalid", "exist*", "mismatch*"],
                    "alt": ["application", "code", "check*"],
                    "constraint": "a parcel could be deleted while it still has events",
                    "concept": ["cascade", "delete*", "orphan*", "soft", "archive*", "constraint*", "transaction*"]},
    "sql_index": {"desc": "creates an index on a table", "prio": 2,
                  "entity": ["index", "composite", "indexed"],
                  "rationale": ["speed*", "fast*", "lookup*", "query", "scan", "slow*", "perform*", "latest", "order*", "sort*", "plan"],
                  "alt": ["full scan", "table scan"],
                  "constraint": "the events table grew to ten million rows",
                  "concept": ["partition*", "index*", "archiv*", "paginat*", "batch*", "scan", "query", "cach*"]},
    "transactions": {"desc": "groups several database operations into one transaction", "prio": 2,
                     "entity": ["transaction*", "commit*", "rollback", "begin"],
                     "rationale": ["atomic*", "together", "partial*", "consistent", "fail*", "both", "all or nothing", "half"],
                     "alt": ["separate", "autocommit"],
                     "constraint": "two requests changed the same row at the same moment",
                     "concept": ["lock*", "isolation", "race", "retry", "conflict*", "version*", "concurren*"]},
    "http_status_codes": {"desc": "returns specific HTTP status codes for different failures", "prio": 3,
                          "entity": ["status", "code*", "400", "404", "405", "409", "error*"],
                          "rationale": ["client", "invalid", "conflict*", "not found", "method", "meaning", "convention*", "rest", "distinguish*", "caller"],
                          "alt": ["always 200", "generic", "500"],
                          "constraint": "clients in another team had to rely on your error codes",
                          "concept": ["document*", "version*", "contract", "schema", "compat*", "error*", "format*"]},
    "locking": {"desc": "takes a lock around shared data", "prio": 2,
                "entity": ["lock*", "mutex", "synchroniz*", "thread*"],
                "rationale": ["race", "concurren*", "simultaneous*", "corrupt*", "shared", "two", "same time", "interleav*"],
                "alt": ["no lock", "single thread"],
                "constraint": "the service had to run as several processes instead of several threads",
                "concept": ["process*", "database", "distributed", "redis", "file lock", "transaction*", "queue"]},
    "caching": {"desc": "keeps computed results in a cache", "prio": 3,
                "entity": ["cache*", "memo*", "lru"],
                "rationale": ["slow*", "repeat*", "expensive", "speed*", "fast*", "recompute*", "latency", "again"],
                "alt": ["recompute", "database"],
                "constraint": "the cached data could change while the program is running",
                "concept": ["invalidat*", "expir*", "ttl", "stale", "evict*", "refresh*", "version*"]},
    "retries": {"desc": "tries an operation again after it fails", "prio": 3,
                "entity": ["retr*", "backoff", "attempt*"],
                "rationale": ["transient", "temporar*", "network", "flaky", "fail*", "timeout*", "recover*"],
                "alt": ["fail immediately", "once"],
                "constraint": "the other service was down for ten minutes",
                "concept": ["backoff", "queue", "idempoten*", "limit*", "circuit", "duplicate*", "timeout*"]},
    "write_ahead_checksum": {"desc": "writes a checksum or log entry before it changes the data", "prio": 1,
                             "entity": ["checksum*", "crc*", "wal", "write ahead", "log"],
                             "rationale": ["crash*", "recover*", "corrupt*", "detect*", "partial*", "replay*", "power"],
                             "alt": ["in place", "overwrite"],
                             "constraint": "the file became larger than memory",
                             "concept": ["segment*", "compact*", "stream*", "index*", "snapshot*", "rotate*", "memory"]},
    "json_lines": {"desc": "stores one JSON object per line", "prio": 2,
                   "entity": ["json", "line", "jsonl", "object*"],
                   "rationale": ["append*", "crash*", "partial*", "corrupt*", "read", "stream*", "simple*", "line by line"],
                   "alt": ["array", "single object", "whole file"],
                   "constraint": "the notes file had to be searched quickly with a million notes",
                   "concept": ["index*", "database", "sqlite", "memory", "scan", "cache*", "search*"]},
    "pagination": {"desc": "returns results in pages", "prio": 3,
                   "entity": ["page*", "limit", "offset", "cursor"],
                   "rationale": ["large", "memory", "slow*", "size", "too many", "bandwidth", "client"],
                   "alt": ["everything", "all rows"],
                   "constraint": "rows were added while a client was paging",
                   "concept": ["cursor*", "stable", "order*", "offset", "keyset", "snapshot*", "duplicate*"]},
    "sql_schema": {"desc": "defines the database tables", "prio": 3,
                   "entity": ["table*", "schema", "column*"],
                   "rationale": ["normaliz*", "relation*", "separate*", "key", "integrity", "duplicate*", "design*", "one to many", "many"],
                   "alt": ["single table", "one table", "json column"],
                   "constraint": "a parcel could have several owners",
                   "concept": ["join*", "table*", "migrat*", "key", "relation*", "many", "schema"]},
}
_CONSTRAINTS = ("the amount of data it handles became a hundred times larger",
                "two users had to use it at the same moment",
                "it had to keep working after the program was stopped in the middle of an action")
_CONCEPTS = ["scale", "batch*", "index*", "cach*", "paginat*", "stream*", "memory", "lock*", "concurren*", "thread*", "queue*", "race",
             "database", "split*", "performance", "slow*", "atomic*", "crash*", "recover*", "persist*", "transaction*", "temp*", "rename"]
_PROBLEM = ["bug", "wrong", "error*", "fail*", "crash*", "incorrect*", "edge", "miss*", "broke*", "broken", "issue", "problem*", "mistake", "off by",
            "should", "instead", "before", "previous*", "fix*", "unexpected", "case"]
_ADMIT = ["plan*", "roadmap", "later", "future", "not", "didn't", "never", "remov*", "dropp*", "instead", "replac*", "mistake", "wrong", "forgot*",
          "unfinished", "incomplete", "only", "partial*", "prototype", "abandon*", "overstat*", "exaggerat*", "removed", "scrap*"]
_FIX_WORDS = ["add*", "creat*", "includ*", "install*", "fix*", "missing", "path", "file", "header", "declar*", "defin*", "commit*", "forgot*", "import*",
              "depend*", "compile*", "link*", "name*", "typo", "spell*"]


def cell(area, level):
    return "%s:%d" % (area, level)


def job_cell(index):
    return "job:%d" % index


def question_ok(text, banned_words=()):
    """A suggested question is one line, about the project or the job only, and asks nothing personal or protected."""
    if not text or "\n" in text or len(text) > 600:
        return False
    if _BANNED.search(text):
        return False
    low = text.lower()
    return not any(w and re.search(r"(?<![\w])%s(?![\w])" % re.escape(w), low) for w in banned_words)


def _variant(probe_id, options):
    return options[int(hashlib.sha1(probe_id.encode("utf-8")).hexdigest(), 16) % len(options)]


def _stem_of(path):
    base = posixpath.basename(path)
    return base.rsplit(".", 1)[0].lower()


def _is_test(path):
    low = "/" + path.lower()
    return "/test" in low or "/spec" in low or "_test." in low or ".test." in low or ".spec." in low or "/__tests__/" in low


def _code_files(facts):
    return [f for f in facts["files"] if f["lang"] in ("python", "javascript", "typescript", "java", "kotlin", "c", "cpp", "go", "rust", "ruby", "php", "csharp", "swift")
            and f["lines"] and not f["vendored"]]


# ---- import graph --------------------------------------------------------------------------------------------------------

def import_graph(facts):
    """{'edges': {file: [(dst_file, evidence_ids)]}, 'importers': {file: [(src_file, evidence_ids)]}}, resolved to files of the
    repository only. Python, JS/TS, Java and C/C++ imports are resolved; other languages give no edges."""
    code = _code_files(facts)
    paths = sorted(f["path"] for f in code)
    pathset = set(paths)
    noext = {}
    for p in paths:
        noext.setdefault(p.rsplit(".", 1)[0], []).append(p)
    by_base = {}
    for p in paths:
        by_base.setdefault(posixpath.basename(p), []).append(p)
    edges = {}
    for imp in facts["imports"]:
        src, lang, target = imp["file"], imp["lang"], imp["target"]
        if src not in pathset:
            continue
        dst = None
        if lang == "python":
            mod = target.lstrip(".").replace(".", "/")
            if mod:
                for cand in sorted(noext):
                    if cand == mod or cand.endswith("/" + mod):
                        dst = noext[cand][0]
                        break
                if dst is None:
                    for cand in sorted(noext):
                        if cand.endswith("/" + mod + "/__init__"):
                            dst = noext[cand][0]
                            break
        elif lang in ("javascript", "typescript") and target.startswith("."):
            base = posixpath.normpath(posixpath.join(posixpath.dirname(src), target))
            for cand in (base, base + "/index"):
                if cand in noext:
                    dst = noext[cand][0]
                    break
            if dst is None and base in pathset:
                dst = base
        elif lang == "java" and not target.endswith("*"):
            name = target.split(".")[-1] + ".java"
            hits = [p for p in by_base.get(name, []) if p.replace("/", ".").rsplit(".java", 1)[0].endswith(target)]
            dst = hits[0] if hits else None
        elif lang in ("c", "cpp"):
            hits = by_base.get(posixpath.basename(target), [])
            dst = hits[0] if hits else None
        if dst and dst != src:
            edges.setdefault(src, []).append((dst, imp["evidence"]))
    importers = {}
    for src in sorted(edges):
        for dst, ev in edges[src]:
            importers.setdefault(dst, []).append((src, ev))
    return {"edges": edges, "importers": importers}


# ---- reading code for mechanism and history probes ---------------------------------------------------------------------------

BOILERPLATE = frozenset("""assert asserts assertion assertequal assertfalse asserttrue equal equals true false raises expect expected actual setup teardown
folder directory temp tempfile tmpdir tmp mock stub fixture unittest testcase test tests main args argv self cls splitlines
open close read write reads writes print println string strip join format append add get set put new init
java javax util collection collections size sort sorted check system exit class never nothing random choice greater length part
number count rest store message value values first floor math conn resp response request result results list lists""".split())
_IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_PROSE_PUNCT = re.compile(r"[()\[\]{}=<>;:]")


def _code_lines(text):
    """The lines of a diff or code excerpt that are code: docstrings, comments and prose lines are dropped, so words in them
    (`they`, `appear`) never become anchor terms."""
    out, in_doc = [], False
    for line in text.split("\n"):
        stripped = line.strip()
        quotes = stripped.count('"' * 3) + stripped.count("'" * 3)
        if in_doc or quotes:
            if quotes % 2 == 1:
                in_doc = not in_doc
            continue
        if not stripped or stripped.startswith(("#", "//", "*", "/*", "--")):
            continue
        if len(stripped.split()) >= 5 and not _PROSE_PUNCT.search(stripped):
            continue
        out.append(line)
    return out


def _identifiers(text, exclude=()):
    """Counts of identifier-like names in code: names with an underscore or inner capital, or ones used as a call, attribute or
    assignment target. Bare English words and boilerplate (assert, folder, open, ...) are not counted."""
    counts = {}
    code = "\n".join(_code_lines(text))
    for m in _IDENT.finditer(code):
        word = m.group(0)
        before = code[m.start() - 1:m.start()]
        after = code[m.end():m.end() + 1]
        identifier_like = "_" in word.strip("_") or re.search(r"[a-z][A-Z]", word) or after in ("(", "=", ".") or before == "."
        if not identifier_like or len(word) < 3:
            continue
        for tok in textnorm.tokens(word):
            if len(tok) >= 4 and not tok.isdigit() and tok not in KEYWORDS and tok not in BOILERPLATE and tok not in exclude:
                counts[tok] = counts.get(tok, 0) + 1
    return counts


def _code_lines_text(text):
    return "\n".join(_code_lines(text))


def _identifiers_loose(text, exclude=()):
    """Every word of 4+ letters, no code or prose filtering. Used only to decide WHAT to ask about (which commit, which test),
    so the choice of subject does not depend on how good the anchor words turn out to be."""
    counts = {}
    for tok in textnorm.tokens(text):
        if len(tok) >= 4 and not tok.isdigit() and tok not in KEYWORDS and tok not in exclude:
            counts[tok] = counts.get(tok, 0) + 1
    return counts


def _ids(text, exclude, n, avoid):
    """Anchor words: identifier-like names from code lines first (not in the README when possible); with fewer than three,
    filled up with other code words."""
    exclude = set(exclude)
    ids = _top(_identifiers(text, exclude), n, avoid)
    if len(ids) < min(n, 3):
        for tok in _top(_identifiers_loose(_code_lines_text(text), exclude), n, avoid):
            if tok not in ids and tok not in BOILERPLATE:
                ids.append(tok)
            if len(ids) >= n:
                break
    return ids[:n]


def _by_first_use(repo_path, entry_file, stems):
    """Components ordered by where the entry file first USES them (below its import block), not by import order: imports are
    sorted alphabetically in Java, Go and many Python projects, so their order says nothing about what runs first. Components
    that are never used by name outside the imports keep their import order at the end."""
    lines = _read_lines(repo_path, entry_file) if repo_path else None
    if not lines:
        return list(stems)
    text = [l.decode("utf-8", "replace") for l in lines]
    body = [(i, t) for i, t in enumerate(text) if not re.match(r"\s*(import|from|#include|using|package)\b", t)]
    first = {}
    for st in stems:
        pattern = re.compile(r"(?<![A-Za-z0-9_])%s(?![a-z0-9_])" % re.escape(st), re.I)
        for i, t in body:
            if pattern.search(t):
                first[st] = i
                break
    return sorted(stems, key=lambda st: (first.get(st, 10 ** 9), stems.index(st)))


def _top(counts, n, avoid=frozenset()):
    """The n most frequent tokens, preferring words that are NOT in `avoid` (the README), so the anchor is not skimmable."""
    return [t for t, _c in sorted(counts.items(), key=lambda kv: (kv[0] in avoid, -kv[1], -len(kv[0]), kv[0]))[:n]]


def _read_lines(repo_path, path):
    try:
        blob = gitio.git(repo_path, "cat-file", "blob", "main:" + path, cap=2 * 1024 * 1024)
    except gitio.GitError:
        return None
    return gitio.split_lines(blob)


def _diff(repo_path, commit):
    """[(file, [added lines], [removed lines])] of one commit; capped and sorted by file."""
    try:
        raw = gitio.git(repo_path, "show", "--unified=0", "--no-renames", "--format=", commit, cap=config.get("DIFF_BYTES_CAP"))
    except gitio.GitError:
        return []
    out, cur = [], None
    for line in raw.decode("utf-8", "replace").split("\n"):
        if line.startswith("+++ "):
            cur = [line[6:] if line.startswith("+++ b/") else None, [], []]
            if cur[0]:
                out.append(cur)
        elif line.startswith("--- ") or line.startswith("diff ") or line.startswith("@@") or cur is None or cur[0] is None:
            continue
        elif line.startswith("+"):
            cur[1].append(line[1:])
        elif line.startswith("-"):
            cur[2].append(line[1:])
    return sorted(((f, a, r) for f, a, r in out), key=lambda t: t[0])


def _commit_files(repo_path, commit):
    try:
        raw = gitio.git(repo_path, "show", "--name-only", "--no-renames", "--format=", commit, cap=200000)
    except gitio.GitError:
        return []
    return sorted(l for l in raw.decode("utf-8", "replace").split("\n") if l.strip())


def _is_comment(line):
    s = line.strip()
    return s.startswith(("#", "//", "/*", "*", "--"))


# ---- probe construction ----------------------------------------------------------------------------------------------------------

def _probe(repo, project, area, level, kind, topic, question, reason, anchor, evidence, cells, facts, tier, scored=True, credits=True,
           requirement=None, bonus=1.0, key=""):
    pid = "p:%s:%s%s" % (repo, kind, ("." + key) if key else "")
    anchor = dict(anchor, id="a:" + pid[2:])
    return {"id": pid, "repo": repo, "project": project, "area": area, "level": level, "kind": kind, "topic": topic,
            "question": question, "reason": reason, "anchor": anchor, "evidence": [e for e in dict.fromkeys(evidence) if e],
            "cells": cells, "lookup_resistance": anchors.lookup_resistance(anchor, facts["doc_tokens"]), "tier": tier,
            "scored": scored, "credits": credits, "requirement": requirement, "bonus": bonus}


def _decision_sites(facts):
    seen, out = set(), []
    for d in facts["decisions"]:
        spec = DECISIONS.get(d["name"])
        if spec is None or d["in_test"] or d["name"] in seen:
            continue
        seen.add(d["name"])
        out.append((spec["prio"], d["name"], d))
    out.sort(key=lambda t: (t[0], t[1]))
    return out


def _smallest_symbol(facts, path, line):
    best = None
    for s in facts["symbols"]:
        if s["file"] == path and s["start"] <= line <= s["end"] and s["span"] != "decl":
            if best is None or (s["end"] - s["start"]) < (best["end"] - best["start"]):
                best = s
    return best


def _related_stems(facts, hit_tokens):
    wanted = set(hit_tokens)
    stems = []
    for f in sorted(_code_files(facts), key=lambda f: (-f["lines"], f["path"])):
        if _is_test(f["path"]):
            continue                      # a requirement is shown by production code, not by the test that checks it
        toks = set(textnorm.tokens(posixpath.basename(f["path"])))
        if toks & wanted and _stem_of(f["path"]) not in stems:
            stems.append(_stem_of(f["path"]))
    for s in facts["symbols"]:
        if _is_test(s["file"]) or s["name"].lower().startswith("test"):
            continue
        toks = set(textnorm.tokens(s["name"]))
        if toks & wanted and s["name"].lower() not in stems:
            stems.append(s["name"].lower())
    for d in facts["decisions"]:
        if not d["in_test"] and set(textnorm.tokens(d["name"].replace("_", " "))) & wanted and d["name"] not in stems:
            stems.append(d["name"].split("_")[0])
    return stems[:6]


def generate(prep, registry, banned_words=()):
    """All probes for every project that has a readable, non-empty repository, grouped per project in relevance order.
    Returns [{project, repo, probes: [...], quality: {...}}]."""
    out = []
    for item in prep["brief"]["projects"]:
        entry = next((e for e in prep["entries"] if e["repo"] == item["repo"] and e["name"] == item["name"]), None)
        if entry is None or entry["facts"] is None or entry["facts"].get("empty") or not entry["repo"]:
            continue
        facts, repo = entry["facts"], entry["repo"]
        repo_path = prep["repo_paths"].get(repo)
        probes = _for_project(entry, facts, repo, repo_path, prep, registry)
        kept = []
        fragile = ("bugfix", "mechanism", "test_assert", "error_path", "constant", "first_commits")
        for p in probes:
            if p["kind"] in fragile and len(p["anchor"]["groups"]) < 3:
                continue                       # an anchor of fewer than 3 words cannot separate knowing from guessing
            if question_ok(p["question"], banned_words):
                kept.append(p)
        kept.sort(key=lambda p: p["id"])
        good = [p for p in kept if p["scored"] and p["area"] != "job_fit" and p["lookup_resistance"] >= config.get("LOOKUP_MIN")]
        out.append({"project": entry["name"], "repo": repo, "probes": kept,
                    "quality": {"good_probes": len(good), "low": len(good) < config.get("LOW_QUALITY_MIN_PROBES")}})
    return out


def _for_project(entry, facts, repo, repo_path, prep, registry):
    name = entry["name"]
    probes = []
    code = _code_files(facts)
    prod = [f for f in code if not _is_test(f["path"])]
    graph = import_graph(facts)
    head_ev = [facts.get("head_evidence")] if facts.get("head_evidence") else []
    top_ev = (facts.get("top_file") or {}).get("evidence", [])

    # --- components for L1 -------------------------------------------------------------------------------------------------------------
    stems = []
    for f in sorted(prod, key=lambda f: (-f["lines"], f["path"])):
        s = _stem_of(f["path"])
        if s not in stems and s not in ("__init__", "init", "index", "conftest", "setup"):
            stems.append(s)
    stems = stems[:5]
    classes = [s["name"].lower() for s in facts["symbols"] if s["kind"] in ("class", "interface", "struct") and s["name"].lower() not in stems][:2]
    comp_groups = [anchors.group("component", [t], specific=True) for t in (stems + classes)]
    comp_ev = top_ev + head_ev
    if len(comp_groups) >= 2:
        a = anchors.make("", "components", comp_groups, min_cover_pct=40, topic="components")
        probes.append(_probe(repo, name, "understanding", 1, "purpose", "components",
                             _variant("%s.purpose" % repo, ["In a few sentences, what does %s do, and what are its main parts?" % name,
                                                              "Give me a short overview of %s: what it does and how it is divided into parts." % name]),
                             "Level 1 of understanding: what the project does and its main parts, checked against its real files and classes.",
                             a, comp_ev, [cell("understanding", 1)], facts, 2))
        a = anchors.make("", "own_parts", comp_groups, min_cover_pct=40, topic="authorship")
        probes.append(_probe(repo, name, "ownership", 1, "own_parts", "authorship",
                             _variant("%s.own" % repo, ["Which parts of %s did you write yourself, and which parts came from somewhere else, such as a library, a tutorial or another person?" % name,
                                                          "In %s, what did you build with your own hands, and what did you take from outside?" % name]),
                             "Level 1 of ownership: states which parts the candidate built; an admission that others wrote them contradicts the claim.",
                             a, comp_ev, [cell("ownership", 1)], facts, 2))

    # --- L2 how: entry file and its ordered components ---------------------------------------------------------------------------------------
    edges, importers = graph["edges"], graph["importers"]
    entries_ = sorted((f for f in prod if f["path"] in edges and f["path"] not in importers), key=lambda f: (-len(edges[f["path"]]), -f["lines"], f["path"]))
    if entries_:
        entry_file = entries_[0]["path"]
        order, ev = [], []
        for dst, e_ids in edges[entry_file]:
            st = _stem_of(dst)
            if st not in order and st not in ("__init__", "init"):
                order.append(st)
                ev.extend(e_ids)
        order = _by_first_use(repo_path, entry_file, order)[:6]
        if len(order) >= 3:
            a = anchors.make("", "component_order", [anchors.group("component", [t], specific=True) for t in order], min_cover_pct=60, order=True, topic="flow")
            probes.append(_probe(repo, name, "understanding", 2, "how", "flow",
                                 "Walk me through what happens, step by step, when %s runs: which parts of %s are involved, and in what order?" % (posixpath.basename(entry_file), name),
                                 "Level 2 of understanding: ordered components from the import graph of %s (at least 60%% in the same order)." % entry_file,
                                 a, ev[:3] + head_ev, [cell("understanding", 2)], facts, 2))

    # --- decisions: L1 name it, L2 mechanism, L3 why, L4 extend ------------------------------------------------------------------------------------
    sites = _decision_sites(facts)
    if sites:
        groups = [anchors.group("decision", [w for w in DECISIONS[n]["entity"][:4]], specific=True) for _p, n, _d in sites[:5]]
        evs = [i for _p, _n, d in sites[:3] for i in d["evidence"]]
        a = anchors.make("", "decision_names", groups, min_cover_pct=20, topic="decisions")
        probes.append(_probe(repo, name, "design_reasoning", 1, "name_decision", "decisions",
                             "Name one design decision in %s that you made on purpose, for example how data is stored, how errors are reported or how parts are kept apart." % name,
                             "Level 1 of design reasoning: names a design choice that the code really contains.", a, evs, [cell("design_reasoning", 1)], facts, 2))
    for _prio, dname, d in sites[:4]:
        spec = DECISIONS[dname]
        path, line = d["file"], d["line"]
        ev = list(d["evidence"])
        a = anchors.make("", "decision_rationale", [anchors.group("entity", spec["entity"], specific=True),
                                                      anchors.group("rationale", spec["rationale"], required=True),
                                                      anchors.group("alternative", spec["alt"])], min_cover_pct=60, topic="decision:" + dname)
        probes.append(_probe(repo, name, "design_reasoning", 3, "why", "decision:" + dname,
                             _variant("%s.%s" % (repo, dname), ["In %s (line %d) the code %s. Why did you do it that way, and what would have gone wrong or been harder with the obvious alternative?" % (path, line, spec["desc"]),
                                                                  "Looking at %s line %d: it %s. What made you choose that, and what is the trade-off?" % (path, line, spec["desc"])]),
                             "Level 3 of design reasoning: a rationale tied to a decision found in the code (%s), not a restatement." % dname,
                             a, ev, [cell("design_reasoning", 3), cell("understanding", 3)], facts, 1, key=dname))
        sym = _smallest_symbol(facts, path, line)
        if sym and sym["end"] - sym["start"] >= 3 and repo_path:
            lines = _read_lines(repo_path, path)
            if lines:
                body = "\n".join(gitio.split_lines(b"\n".join(lines[sym["start"]:sym["end"]]))[0:0] or [l.decode("utf-8", "replace") for l in lines[sym["start"]:min(sym["end"], sym["start"] + 80)]])
                ids = _ids(body, set(textnorm.tokens(sym["name"])), 5, set(facts["doc_tokens"]))
                if len(ids) >= 3:
                    a = anchors.make("", "mechanism", [anchors.group("identifier", [t], specific=True) for t in ids], min_cover_pct=40, topic="mechanism:" + sym["name"])
                    probes.append(_probe(repo, name, "design_reasoning", 2, "mechanism", "mechanism:" + sym["name"],
                                         "Look at %s in %s (lines %d to %d). Walk me through how it works, step by step." % (sym["name"], path, sym["start"], sym["end"]),
                                         "Level 2 of design reasoning: explains the mechanism of %s using the names in its own body." % sym["name"],
                                         a, sym["evidence"] or ev, [cell("design_reasoning", 2)], facts, 2, key=sym["name"]))
        affected = sorted({_stem_of(path)} | {_stem_of(src) for src, _e in importers.get(path, [])})
        if len(affected) >= 2:
            ev4 = ev + [i for _s, e_ids in importers.get(path, [])[:2] for i in e_ids]
            a = anchors.make("", "extension", [anchors.group("module", affected, required=True, specific=True), anchors.group("concept", spec["concept"])],
                             min_cover_pct=50, topic="extension:" + dname)
            probes.append(_probe(repo, name, "design_reasoning", 4, "extend", "extension:" + dname,
                                 "Suppose %s. Which parts of %s would you have to change, and how?" % (spec["constraint"], name),
                                 "Level 4 of design reasoning: a concrete change that names at least one module the import graph says is affected (%s)." % ", ".join(affected[:4]),
                                 a, ev4, [cell("design_reasoning", 4), cell("understanding", 4)], facts, 2, key=dname))

    # --- ownership L4: change my own largest module --------------------------------------------------------------------------------------------------
    if prod:
        big = sorted(prod, key=lambda f: (-f["lines"], f["path"]))[0]
        affected = sorted({_stem_of(big["path"])} | {_stem_of(s) for s, _e in importers.get(big["path"], [])})
        if len(affected) >= 2:
            constraint = _variant("%s.own4" % repo, list(_CONSTRAINTS))
            a = anchors.make("", "own_extension", [anchors.group("module", affected, required=True, specific=True), anchors.group("concept", _CONCEPTS)],
                             min_cover_pct=50, topic="extension:" + big["path"])
            ev = [i for _s, e_ids in importers.get(big["path"], [])[:2] for i in e_ids] or top_ev
            probes.append(_probe(repo, name, "ownership", 4, "own_extend", "extension:" + big["path"],
                                 "If %s, what would you change in %s, and which other parts of %s would be affected?" % (constraint, big["path"], name),
                                 "Level 4 of ownership: how the candidate would change their own largest module; names affected modules from the import graph.",
                                 a, ev + top_ev, [cell("ownership", 4)], facts, 2))

    # --- history: first commits (L2) and bug-fix style changes (L3) ------------------------------------------------------------------------------------
    h = facts["history"] or {}
    commits = h.get("commits", [])
    if repo_path and len(commits) >= 3:
        oldest = commits[-1]
        first_files = _commit_files(repo_path, oldest["hash"])
        second_files = _commit_files(repo_path, commits[-2]["hash"])
        order, seen = [], set()
        for f in first_files + second_files:
            if _is_test(f) or langs_is_doc(f):
                continue
            st = _stem_of(f)
            if st not in seen:
                seen.add(st)
                order.append(st)
        order = order[:6]
        if len(first_files) <= 8 and len(order) >= 3:
            ev = [registry.commit(repo, oldest["hash"]), registry.commit(repo, commits[-2]["hash"])]
            a = anchors.make("", "first_commits", [anchors.group("component", [t], specific=True) for t in order], min_cover_pct=50, order=False, topic="history")
            probes.append(_probe(repo, name, "ownership", 2, "first_commits", "history",
                                 "Your first commit in %s (%s) added %s. Why did you start with those parts, and what did you build next?" % (repo, oldest["hash"][:10], ", ".join(first_files[:4])),
                                 "Level 2 of ownership: how the parts were built, in the order the commit history shows (history-only fact).",
                                 a, ev, [cell("ownership", 2)], facts, 1))
        eligible = [c for c in commits[:-1] if c["insertions"] >= 1 and c["deletions"] >= 1 and c["insertions"] + c["deletions"] <= 60]
        eligible.sort(key=lambda c: (-c["deletions"], c["hash"]))
        made = 0
        for c in eligible:
            if made >= config.get("HISTORY_PROBE_COMMITS"):
                break
            diff = [t for t in _diff(repo_path, c["hash"]) if not _is_test(t[0]) and not langs_is_doc(t[0])]
            if not diff:
                continue
            path, added, removed = diff[0]
            if path not in {f["path"] for f in facts["files"]}:
                continue
            added_text = "\n".join(l for l in added if not _is_comment(l))
            removed_text = "\n".join(l for l in removed if not _is_comment(l))
            docset = set(facts["doc_tokens"])
            add_l, rem_l = _identifiers_loose(added_text), _identifiers_loose(removed_text)
            distinct_l = {t: n for t, n in list(add_l.items()) + list(rem_l.items()) if (t in add_l) != (t in rem_l)}
            if len(_top(distinct_l, 4, docset) or _top(add_l, 3, docset)) < 2:
                continue                       # which commit is asked about does not depend on how good its anchor words are
            add_c, rem_c = _identifiers(added_text), _identifiers(removed_text)
            distinct = {t: n for t, n in list(add_c.items()) + list(rem_c.items()) if (t in add_c) != (t in rem_c)}
            ids = _top(distinct, 4, docset) or _top(add_c, 3, docset)
            for tok in _top(distinct_l, 4, docset):
                if len(ids) >= 3:
                    break
                if tok not in ids and tok not in BOILERPLATE and tok in _identifiers_loose(_code_lines_text(added_text + "\n" + removed_text)):
                    ids.append(tok)
            groups =[anchors.group("changed", [t], specific=True) for t in ids]
            a = anchors.make("", "bugfix", groups, min_cover_pct=50, topic="history")
            ev = [registry.commit(repo, c["hash"])]
            sym = next((s for s in facts["symbols"] if s["file"] == path and s["evidence"]), None)
            if sym:
                ev.append(sym["evidence"][0])
            probes.append(_probe(repo, name, "ownership", 3, "bugfix", "history",
                                 "Commit %s changed %s (%d lines added, %d removed). What was going wrong before that change, how did you notice it, and what did you change?" % (c["hash"][:10], path, c["insertions"], c["deletions"]),
                                 "Level 3 of ownership: a history-only fact (a small change that both adds and removes code); the answer should name what was wrong and what changed.",
                                 a, ev, [cell("ownership", 3)], facts, 1, key=c["hash"][:10]))
            made += 1

    # --- deeper internals: a test's assertions, an error path, a named constant ------------------------------------------------------------------------
    if config.get("DEEP_PROBES") and repo_path:
        probes.extend(_deep_probes(repo, name, facts, repo_path, prod, registry, head_ev))

    # --- build failure --------------------------------------------------------------------------------------------------------------------------------
    b = facts.get("build") or {}
    if b.get("status") == "failure":
        part = b.get("build_log") or {}
        if part.get("errors"):
            err = part["errors"][0]
            quote = err["quote"][:120]
            toks = _top(_identifiers(quote), 3)
            a = anchors.make("", "build_error", [anchors.group("error", [t], specific=True) for t in toks] + [anchors.group("fix", _FIX_WORDS, required=True)], min_cover_pct=50, topic="build")
            probes.append(_probe(repo, name, "understanding", 2, "build_error", "build",
                                 "The build of %s failed with: \"%s\". What does that error mean, and how would you fix it?" % (name, quote),
                                 "The build failed (cited, not treated as proof of fakery): can the candidate read and fix their own build error?",
                                 a, err["evidence"] + [b["evidence_status"]], [cell("understanding", 2)], facts, 2))

    # --- resume claims that the repository contradicts (or cannot find) -------------------------------------------------------------------------------
    taken = 0
    for c in entry["claims"]:
        r = c["result"]
        if r["status"] == "contradicted" or r.get("absent"):
            if taken >= 3:
                break
            claim_short = re.sub(r"\s*\[checked:[^\]]*\]\s*$", "", r["claim"])[:110].strip()
            detail = (r["detail"] or r["kind"]).split()[0:3]
            subj = [t for t in textnorm.tokens(" ".join(detail)) if t not in KEYWORDS][:3] or ["claim"]
            a = anchors.make("", "claim_check", [anchors.group("subject", subj, specific=True), anchors.group("admission", _ADMIT),
                                                  anchors.group("where", ["file*", "module*", "class*", "function*", "method*", "code", "repo*", "commit*"])],
                             min_cover_pct=50, topic="claim:" + " ".join(subj))
            ev = [i["evidence"] for i in [c["object"]]][0]
            repo_ev = [registry.evidence_id_of(e) for e in ev if e.get("type") != "resume"] if hasattr(registry, "evidence_id_of") else []
            ids = [i for i in r["evidence_ids"] if i]
            probes.append(_probe(repo, name, "understanding", 1, "claim_check", "claim:" + " ".join(subj),
                                 "Your resume says: \"%s\". In the repository, %s. How do you explain that?" % (claim_short, r["reason"][:160].rstrip(".")),
                                 "The repository does not support a resume claim (%s): the answer is recorded and the claim stays flagged; it carries no weight in the SPRT." % ("contradicted" if r["status"] == "contradicted" else "not found"),
                                 a, ids or head_ev, [], facts, 3, scored=False, credits=False, bonus=1.6 if r["status"] == "contradicted" else 1.2, key=str(taken)))
            taken += 1

    # --- job fit: how the project shows a requirement ------------------------------------------------------------------------------------------------
    reqs = prep["requirements"]
    matched = sorted(entry.get("matched", []), key=lambda t: (-t[0]["weight"], -len(t[1]), t[0]["line"]))
    for req, hits in matched[:2]:
        stems_ = list(dict.fromkeys(_related_stems(facts, hits) or []))
        groups = [anchors.group("part", [s], specific=True) for s in stems_[:5]]
        if len(groups) < 2:
            groups.append(anchors.group("topic", list(dict.fromkeys(hits))[:6]))
        if len(groups) < 2:
            continue                           # one word cannot show that a part of the project fits the requirement
        idx = next((i for i, x in enumerate(reqs) if x["line"] == req["line"]), None)
        if idx is None:
            continue
        head = req["text"].split(":")[0].strip()
        head = head if 3 <= len(head) <= 70 else req["text"][:70].rstrip()
        a = anchors.make("", "job_fit", groups, min_cover_pct=40, topic="job:%d" % idx)
        probes.append(_probe(repo, name, "job_fit", 2, "job_fit", "job:%d" % idx,
                             "The job asks for: \"%s\". Which part of %s shows that, and how did you do it?" % (head, name),
                             "Job fit: links the project to the requirement and checks that the named parts really exist.",
                             a, top_ev + head_ev, [job_cell(idx)], facts, 2, requirement=idx, key=str(idx)))
    return probes


def langs_is_doc(path):
    return path.lower().endswith((".md", ".rst", ".txt", ".json", ".lock", ".csv", ".yml", ".yaml", ".toml"))


_ERROR_LINE = re.compile(r"\b(raise\s+\w+|throw\s+(?:new\s+)?\w+|except\s+[\w.]+|catch\s*\(|panic\(|log\.Fatal|return\s+err\b|os\.Exit\(|System\.exit\(|sys\.exit\()")
_CONSTANT = re.compile(r"^\s*(?:(?:public|private|protected|static|final|const|let|var|export)\s+)*(?:[A-Za-z_<>\[\]]+\s+)?([A-Z][A-Z0-9_]{2,})\s*[:=]\s*(-?\d[\d_.]*|\"[^\"]{1,30}\"|'[^']{1,30}')\s*;?\s*(?:#.*|//.*)?$")
_TEST_NAME = re.compile(r"(?:def\s+|func\s+|void\s+|it\(|test\()['\"]?([A-Za-z0-9_ .:/-]{3,60})")


def _deep_probes(repo, name, facts, repo_path, prod, registry, head_ev):
    out = []
    docs = set(facts["doc_tokens"])
    cache = {}

    def lines_of(path):
        if path not in cache:
            cache[path] = _read_lines(repo_path, path)
        return cache[path]

    # a test: what behaviour does it check
    best = None
    for tf in sorted(facts["tests"]["files"], key=lambda t: t["path"]):
        declared = tf.get("declaration_lines", [])
        lines = lines_of(tf["path"]) if declared else None
        if not lines:
            continue
        for k, n in enumerate(declared[1:] if len(declared) > 1 else declared, 1):
            idx = declared.index(n)
            end = declared[idx + 1] - 1 if idx + 1 < len(declared) else min(len(lines), n + 25)
            body = "\n".join(l.decode("utf-8", "replace") for l in lines[n:min(end, n + 25)])
            head = lines[n - 1].decode("utf-8", "replace")
            ids = _identifiers_loose(body, exclude=set(textnorm.tokens(head)))
            if len(ids) >= 3 and (best is None or len(ids) > best[0]):
                best = (len(ids), tf["path"], n, head.strip(), ids, lines)
    if best:
        _n, path, n, head, ids, lines = best
        body_text = "\n".join(l.decode("utf-8", "replace") for l in lines[n:min(len(lines), n + 25)])
        m = _TEST_NAME.search(head)
        label = (m.group(1).strip() if m else head[:50]).strip()
        top = _ids(body_text, set(textnorm.tokens(head)), 5, docs)
        ev = registry.code(repo, path, n, n, [lines[n - 1]])
        a = anchors.make("", "test_assert", [anchors.group("identifier", [t], specific=True) for t in top], min_cover_pct=40, topic="test:" + label)
        out.append(_probe(repo, name, "understanding", 2, "test_assert", "test:" + label,
                          "In %s the test starting at line %d (%s): what behaviour does it check, and what bug would it catch if it started failing?" % (path, n, label),
                          "Level 2 of understanding from deeper internals: the candidate reads their own test (names in its assertions) and says what it guards.",
                          a, [ev] if ev else head_ev, [cell("understanding", 2)], facts, 2, key=label[:20]))

    # an error path: what can go wrong here and what should happen
    found = None
    for f in sorted(prod, key=lambda f: (-f["lines"], f["path"])):
        lines = lines_of(f["path"])
        if not lines:
            continue
        for i, raw in enumerate(lines, 1):
            text = raw.decode("utf-8", "replace")
            if _ERROR_LINE.search(text) and not text.strip().startswith(("#", "//")):
                ctx = "\n".join(l.decode("utf-8", "replace") for l in lines[max(0, i - 6):min(len(lines), i + 4)])
                ids = _identifiers_loose(ctx, exclude=set(textnorm.tokens(text)))
                if len(ids) >= 3:
                    found = (f["path"], i, text.strip(), ctx, lines)
                    break
        if found:
            break
    if found:
        path, i, text, ctx_text, lines = found
        top = _ids(ctx_text, set(textnorm.tokens(text)), 5, docs)
        ev = registry.code(repo, path, i, i, [lines[i - 1]])
        a = anchors.make("", "error_path", [anchors.group("identifier", [t], specific=True) for t in top], min_cover_pct=40, topic="error:" + path)
        out.append(_probe(repo, name, "design_reasoning", 2, "error_path", "error:" + path,
                          "In %s line %d the code handles a failure (%s). What can go wrong at that point, and what should happen then?" % (path, i, text[:70]),
                          "Level 2 of design reasoning from deeper internals: knows what fails at an error site and how the code responds.",
                          a, [ev] if ev else head_ev, [cell("design_reasoning", 2)], facts, 2, key=posixpath.basename(path)))

    # a named constant: why that value
    const = None
    for f in sorted(prod, key=lambda f: (-f["lines"], f["path"])):
        lines = lines_of(f["path"])
        if not lines:
            continue
        for i, raw in enumerate(lines, 1):
            m = _CONSTANT.match(raw.decode("utf-8", "replace"))
            if m and re.fullmatch(r"-?\d[\d_.]*", m.group(2)):
                uses = []
                for g in prod:
                    gl = lines_of(g["path"]) or []
                    for j, other in enumerate(gl, 1):
                        t = other.decode("utf-8", "replace")
                        if (g["path"] != f["path"] or j != i) and re.search(r"(?<![A-Za-z0-9_])%s(?![A-Za-z0-9_])" % re.escape(m.group(1)), t):
                            uses.append((g["path"], j, t, gl))
                if uses:
                    const = (f["path"], i, m.group(1), m.group(2), uses[:3], lines)
                    break
        if const:
            break
    if const:
        path, i, cname, value, uses, lines = const
        ids = {}
        use_text = "\n".join(t for _p, _j, t, _gl in uses)
        top = _ids(use_text, set(textnorm.tokens(cname)), 5, docs)
        if len(top) >= 2:
            ev = [registry.code(repo, path, i, i, [lines[i - 1]])] + [registry.code(repo, up, uj, uj, [ul[uj - 1]]) for up, uj, _t, ul in uses[:1]]
            a = anchors.make("", "constant", [anchors.group("identifier", [t], specific=True) for t in top], min_cover_pct=40, topic="constant:" + cname)
            out.append(_probe(repo, name, "design_reasoning", 3, "constant", "constant:" + cname,
                              "In %s line %d, %s is set to %s. Why that value, and what would happen if it were much larger or much smaller?" % (path, i, cname, value),
                              "Level 3 of design reasoning from deeper internals: ties a constant to what the code does with it (names from its use sites).",
                              a, [e for e in ev if e] or head_ev, [cell("design_reasoning", 3)], facts, 2, key=cname))
    return out
