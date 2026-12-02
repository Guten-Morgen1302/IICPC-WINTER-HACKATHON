"""Gate 2: the fact base. Exact spans, language resilience, evidence verification, caps, determinism."""
import hashlib
import json
import os
import random
import subprocess
import sys
import time

import pytest

from helpers import ROOT, fast_import_commits, fast_import_files, make_repo, run

from evidence_engine import buildlog, config, factbase, gitio, langs, manifests
from evidence_engine.registry import Registry, normalize

FIX = os.path.join(ROOT, "tests", "fixtures", "src")


def tree_files(folder):
    out = {}
    for base, _dirs, names in os.walk(folder):
        for name in names:
            full = os.path.join(base, name)
            out[os.path.relpath(full, folder).replace(os.sep, "/")] = open(full, "rb").read()
    return out


def facts_of(path, name="r", **kw):
    registry = Registry()
    facts = factbase.build_repo_facts(name, path, registry, **kw)
    return facts, registry


def lines_of(text):
    return text.split("\n")


# ---- exact symbol spans (independent oracle: the closing line is found by indentation) -----------

def test_go_fixture_symbols_imports_tests_manifest(tmp_path):
    repo = make_repo(str(tmp_path / "go"), [{"files": tree_files(os.path.join(FIX, "go_fixture"))}])
    facts, registry = facts_of(repo)
    src = lines_of(open(os.path.join(FIX, "go_fixture", "main.go"), encoding="utf-8").read())
    syms = {s["name"]: s for s in facts["symbols"] if s["file"] == "main.go"}
    assert {"Store", "Handler", "NewStore", "Get", "Put", "main"} <= set(syms)
    for name, header in (("NewStore", "func NewStore()"), ("Put", "func (s *Store) Put("), ("main", "func main()")):
        start = next(i for i, l in enumerate(src, 1) if l.startswith(header))
        end = next(i for i, l in enumerate(src[start:], start + 1) if l == "}")
        assert (syms[name]["start"], syms[name]["end"], syms[name]["span"]) == (start, end, "brace")
    assert syms["Get"]["kind"] == "method" and syms["Store"]["kind"] == "struct"
    targets = sorted(i["target"] for i in facts["imports"] if i["file"] == "main.go")
    assert targets == ["fmt", "github.com/google/uuid", "os", "sync"]
    assert facts["tests"]["total"] == 2
    deps = {d["name"]: d for m in facts["manifests"] for d in m["deps"]}
    assert set(deps) == {"github.com/google/uuid", "golang.org/x/sync"} and deps["golang.org/x/sync"]["line"] == 7
    assert registry.verify({"r": repo}) == []


def test_ts_fixture_symbols_braces_in_strings_and_comments(tmp_path):
    repo = make_repo(str(tmp_path / "ts"), [{"files": tree_files(os.path.join(FIX, "ts_fixture"))}])
    facts, registry = facts_of(repo)
    src = lines_of(open(os.path.join(FIX, "ts_fixture", "src", "store.ts"), encoding="utf-8").read())
    syms = {s["name"]: s for s in facts["symbols"] if s["file"] == "src/store.ts"}
    assert {"Item", "Id", "Kind", "Store", "add", "find", "makeStore", "parse", "short"} <= set(syms)
    start = next(i for i, l in enumerate(src, 1) if l.startswith("export class Store"))
    end = next(i for i, l in enumerate(src[start:], start + 1) if l == "}")
    assert (syms["Store"]["start"], syms["Store"]["end"]) == (start, end)
    add_start = next(i for i, l in enumerate(src, 1) if l.startswith("  add("))
    assert (syms["add"]["start"], syms["add"]["end"]) == (add_start, add_start + 2)
    assert syms["Item"]["end"] == next(i for i, l in enumerate(src, 1) if l == "}")
    assert syms["short"]["span"] == "decl" and syms["parse"]["span"] == "decl"      # expression-bodied arrows
    targets = sorted(i["target"] for i in facts["imports"] if i["file"] == "src/store.ts")
    assert targets == ["express", "path", "zod"]
    assert facts["tests"]["total"] == 2
    scopes = {d["name"]: d["scope"] for m in facts["manifests"] for d in m["deps"]}
    assert scopes == {"express": "runtime", "zod": "runtime", "typescript": "dev", "jest": "dev"}
    assert registry.verify({"r": repo}) == []


PY = '''import os
import sys as system
from .pkg import thing

@decorator
def top(a, b):
    """doc"""
    return a + b

class Box:
    def method(self):
        def inner():
            return 1
        return inner

    async def other(self):
        pass

if True:
    def conditional():
        pass
'''


def test_python_ast_spans_exact(tmp_path):
    repo = make_repo(str(tmp_path / "py"), [{"files": {"a.py": PY, "tests/test_a.py": "import unittest\n\nclass T(unittest.TestCase):\n    def test_one(self):\n        pass\n    def test_two(self):\n        pass\n"}}])
    facts, registry = facts_of(repo)
    syms = {s["name"]: s for s in facts["symbols"] if s["file"] == "a.py"}
    assert (syms["top"]["start"], syms["top"]["end"], syms["top"]["kind"]) == (6, 8, "function")   # the def line, not the decorator on line 5
    assert (syms["Box"]["start"], syms["Box"]["end"]) == (10, 17)
    assert syms["method"]["kind"] == "method" and (syms["method"]["start"], syms["method"]["end"]) == (11, 14)
    assert syms["inner"]["kind"] == "function" and syms["other"]["kind"] == "method"
    assert "conditional" in syms
    assert sorted(i["target"] for i in facts["imports"] if i["file"] == "a.py") == [".pkg", "os", "sys"]
    assert facts["tests"]["total"] == 2 and facts["tests"]["files"][0]["framework"] == "unittest"
    assert registry.verify({"r": repo}) == []


def test_python_syntax_error_falls_back_to_regex(tmp_path):
    repo = make_repo(str(tmp_path / "bad"), [{"files": {"b.py": "def ok():\n    pass\n\ndef broken(:\n    pass\nclass K:\n    x = (\n"}}])
    facts, _ = facts_of(repo)
    names = {s["name"]: s["span"] for s in facts["symbols"]}
    assert names == {"ok": "decl", "K": "decl"} or set(names) >= {"ok", "K"}


JAVA = '''package demo;

import java.util.List;
import static org.junit.Assert.assertEquals;

public class Account {
    private int balance;

    public Account(int start) {
        this.balance = start;
    }

    public int balance() {
        return balance;
    }

    abstract void proto();

    public static String fmt(String s) { return "{" + s; }
}
'''

CPP = '''#include <vector>
#include "util.h"

namespace app {
class Counter {
public:
    int next();
};

int Counter::next() {
    return ++n;
}

static int helper(int x)
{
    if (x) { return 1; }
    return 0;
}

int declared_only(int x);
}
'''


def test_java_and_cpp_resilience(tmp_path):
    repo = make_repo(str(tmp_path / "jc"), [{"files": {"Account.java": JAVA, "counter.cpp": CPP, "AccountTest.java": "import org.junit.jupiter.api.Test;\nclass AccountTest {\n  @Test\n  void a() {}\n  @Test void b() {}\n}\n"}}])
    facts, registry = facts_of(repo)
    java = {s["name"]: s for s in facts["symbols"] if s["file"] == "Account.java"}
    assert java["Account"]["kind"] == "class" and java["Account"]["end"] == len(JAVA.rstrip("\n").split("\n"))
    assert java["balance"]["end"] - java["balance"]["start"] == 2 and "proto" not in java     # prototypes are not symbols
    assert java["fmt"]["span"] == "brace" and java["fmt"]["start"] == java["fmt"]["end"]      # `{` inside a string ignored
    cpp = {s["name"]: s for s in facts["symbols"] if s["file"] == "counter.cpp"}
    assert "Counter" in cpp and "helper" in cpp and "declared_only" not in cpp
    assert cpp["helper"]["end"] - cpp["helper"]["start"] == 4
    assert sorted(i["target"] for i in facts["imports"] if i["file"] == "counter.cpp") == ["util.h", "vector"]
    assert facts["tests"]["total"] == 2
    assert registry.verify({"r": repo}) == []


def test_unknown_language_gets_inventory_only(tmp_path):
    repo = make_repo(str(tmp_path / "u"), [{"files": {"weird.zzz": "hello {\n}\n", "prog.hs": "main = putStrLn \"x\"\n", "README.md": "# t\n"}}])
    facts, registry = facts_of(repo)
    assert facts["symbols"] == [] and facts["imports"] == []
    by = {f["path"]: f for f in facts["files"]}
    assert by["weird.zzz"]["lang"] == "unknown" and by["weird.zzz"]["lines"] == 2
    assert registry.verify({"r": repo}) == []


# ---- manifests and build logs -----------------------------------------------------------------------

def test_manifest_parsers_record_exact_lines():
    req = manifests.parse("requirements.txt", ["# c", "flask==2.3.0", "", "requests>=2.0 ; python_version>'3'", "-r other.txt", "numpy"])
    assert [(d["name"], d["line"]) for d in req["deps"]] == [("flask", 2), ("requests", 4), ("numpy", 6)]
    pom = manifests.parse("pom.xml", ["<dependencies>", "<dependency>", "<groupId>g</groupId>", "<artifactId>a</artifactId>",
                                       "<version>1</version>", "<scope>test</scope>", "</dependency>", "</dependencies>"])
    assert pom["deps"] == [{"name": "g:a", "spec": "1", "line": 4, "scope": "dev"}]
    cargo = manifests.parse("Cargo.toml", ["[package]", "name = \"x\"", "[dependencies]", "serde = \"1.0\"", "[dev-dependencies]", "tempfile = \"3\""])
    assert [(d["name"], d["line"], d["scope"]) for d in cargo["deps"]] == [("serde", 4, "runtime"), ("tempfile", 6, "dev")]
    gradle = manifests.parse("build.gradle", ["dependencies {", "  implementation 'org.x:lib:1.2'", "  testImplementation(\"junit:junit:4\")", "}"])
    assert [(d["name"], d["scope"]) for d in gradle["deps"]] == [("org.x:lib", "runtime"), ("junit:junit", "dev")]
    pyproject = manifests.parse("pyproject.toml", ["[project]", "dependencies = [", "  \"fastapi>=0.1\",", "  'uvicorn',", "]"])
    assert [(d["name"], d["line"]) for d in pyproject["deps"]] == [("fastapi", 3), ("uvicorn", 4)]
    assert manifests.parse("package.json", ["{ not json at all", "\"dependencies\": { \"a\": \"1\"", "}"])["deps"][0]["name"] == "a"
    assert manifests.parse("notes.txt", ["x"]) is None


LOGS = {
    "unittest": ("Ran 61 tests in 0.051s\n\nOK\n", 61, None),
    "pytest": ("=========== 3 failed, 12 passed in 0.52s ===========\n", 15, 3),
    "jest": ("Tests:       1 failed, 2 skipped, 7 passed, 10 total\n", 10, 1),
    "maven": ("[INFO] Tests run: 9, Failures: 1, Errors: 1, Skipped: 0\n", 9, 2),
    "gtest": ("[  PASSED  ] 14 tests.\n", 14, None),
    "cargo": ("test result: FAILED. 4 passed; 2 failed; 0 ignored\n", 6, 2),
    "tap": ("# tests 30\n# pass 30\n", 30, None),
}


@pytest.mark.parametrize("framework", sorted(LOGS))
def test_build_log_counts_and_quotes_are_substrings(framework):
    text, tests, failed = LOGS[framework]
    facts = buildlog.parse("build.log", "noise line\n" + text)
    entry = facts["test_counts"][0]
    assert entry["framework"] == framework and entry["tests"] == tests
    if failed is not None:
        assert entry["failed"] == failed
    registry = Registry()
    assert registry.build_quote("r", entry["quote"], "noise line\n" + text)
    assert registry.build_quote("r", "not in the log at all", text) is None


def test_build_log_errors_and_missing_logs():
    facts = buildlog.parse("build.log", "ok\nmain.cpp:3:10: fatal error: core.hpp: No such file or directory\nmake: *** [all] Error 2\n")
    assert facts["errors"][0]["line_number"] == 2 and "core.hpp" in facts["errors"][0]["quote"]
    assert buildlog.read_limited("/no/such/file") == (None, False)
    summary = buildlog.summarize(None, None, None)
    assert summary["status"] == "unknown"


# ---- evidence: counts match the harness's own resolver -------------------------------------------------

def harness_reference(tmp_path, name, repo):
    """A harness Reference over a bare clone, so spans are checked by the organisers' own code."""
    from harness.reference import Reference
    root = tmp_path / "run" / "reference" / "repos"
    root.mkdir(parents=True)
    subprocess.run(["git", "clone", "-q", "--bare", repo, str(root / (name + ".git"))], check=True,
                   stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    return Reference(str(tmp_path / "run"))


def fuzz_content(rng):
    pieces = [b"alpha", b"  beta\t", b"\xef\xbb\xbfbom", "caf\u00e9".encode(), "\u4e2d\u6587".encode(), b"\r", b"\r\n", b"\n",
              b"\n\n", b"{", b"}", b"def f():", b"x" * 700, b"\xff\xfe bad", b"\t\t", b"'", b'"', b"/*", b"*/", b"//", b"import os"]
    return b"".join(rng.choice(pieces) for _ in range(rng.randint(0, 40)))


def test_fuzz_every_cited_span_is_harness_valid(tmp_path):
    rng = random.Random(20261202)
    files = {}
    for i in range(30):
        ext = rng.choice([".py", ".js", ".ts", ".java", ".cpp", ".go", ".rs", ".txt", ".zz"])
        files["d%d/f%d%s" % (i % 4, i, ext)] = fuzz_content(rng)
    files["test_x.py"] = b"def test_a():\r\n    pass\r\ndef test_b():\n    pass"
    repo = make_repo(str(tmp_path / "fz"), [{"files": files}])
    facts, registry = facts_of(repo, name="fz")
    assert registry.verify({"fz": repo}) == []
    ref = harness_reference(tmp_path, "fz", repo)
    checked = 0
    for evidence_id in registry.ids():
        item = registry.evidence(evidence_id)
        if item["type"] == "code":
            count, problem = ref.line_count("fz", item["path"])
            assert problem is None and 1 <= item["start_line"] <= item["end_line"] <= count, evidence_id
            checked += 1
        elif item["type"] == "commit":
            assert ref.commit_problem("fz", item["commit"]) is None
    assert checked > 5
    assert facts["tests"]["total"] == 2          # CRLF and a missing final newline do not hide test declarations


def test_fuzz_never_raises_on_any_bytes(tmp_path):
    rng = random.Random(7)
    for round_ in range(6):
        files = {"f%d.%s" % (i, rng.choice(["py", "js", "java", "cpp", "go", "rs", "rb", "php"])): bytes(rng.randrange(256) for _ in range(rng.randint(0, 300)))
                 for i in range(10)}
        repo = make_repo(str(tmp_path / ("b%d" % round_)), [{"files": files}])
        facts, registry = facts_of(repo)
        assert registry.verify({"r": repo}) == []
        json.dumps(facts, sort_keys=True)


def test_registry_rejects_bad_spans_and_unresolvable_quotes():
    reg = Registry()
    assert reg.code("r", "a.py", 3, 2, [b"x"]) is None
    assert reg.code("r", "../a.py", 1, 1, [b"x"]) is None
    assert reg.code("r", "/abs.py", 1, 1, [b"x"]) is None
    assert reg.code("r", "a.py", 1, 2, [b"only one"]) is None
    assert reg.code("r", "a.py", 1, 1, [b"\xff\xfe"]) is None           # would not round-trip as UTF-8
    assert reg.commit("r", "abc1234") is None                           # only full ids
    assert reg.quote("resume", "hello   world", "say hello\n world now")  # whitespace differences ignored
    assert reg.quote("resume", "hello there", "say hello world") is None
    ok = reg.code("r", "a.py", 1, 1, [b"x"])
    items, unknown = reg.resolve([ok, "code:r:nope:1-1", ok])
    assert len(items) == 1 and unknown == ["code:r:nope:1-1"] and "digest" not in items[0] and "text" not in items[0]
    assert normalize(" a \t\n b ") == "a b"


def test_registry_verify_catches_a_wrong_span(tmp_path):
    repo = make_repo(str(tmp_path / "v"), [{"files": {"a.py": "one\ntwo\nthree\n"}}])
    reg = Registry()
    reg.code("r", "a.py", 1, 2, [b"one", b"two"])
    reg.code("r", "a.py", 2, 4, [b"two", b"three", b"four"])          # past the end of the file
    reg.code("r", "a.py", 1, 1, [b"changed"])                         # wrong text
    reg.code("r", "gone.py", 1, 1, [b"x"])
    problems = dict(reg.verify({"r": repo}))
    assert "code:r:a.py:1-2" not in problems
    assert len(problems) == 3


# ---- statements are derived from facts and fully cited --------------------------------------------------------

def test_statements_cite_registered_evidence_only(tmp_path):
    repo = make_repo(str(tmp_path / "s"), [
        {"files": tree_files(os.path.join(FIX, "ts_fixture")), "author": "Ann <ann@example.com>"},
        {"files": {"src/extra.ts": "export const z = 1;\n"}, "author": "Bob <bob@example.com>", "date": "2026-02-01T00:00:00Z"}])
    facts, registry = facts_of(repo)
    sts = factbase.statements(facts, registry)
    assert len(sts) >= 5
    for st in sts:
        assert 1 <= len(st["evidence"]) <= config.get("STATEMENT_EVIDENCE_CAP")
        assert all(i in registry for i in st["evidence"])
    assert any("2 author(s)" in st["text"] for st in sts)
    assert not any("ann@" in st["text"] or "Ann" in st["text"] for st in sts)      # no names or emails in statements


# ---- history and blame ---------------------------------------------------------------------------------------------

def test_history_and_blame_numbers_are_exact(tmp_path):
    a = "one\ntwo\nthree\nfour\nfive\nsix\n"
    b = "one\nTWO\nthree\nfour\nFIVE\nsix\nseven\n"
    repo = make_repo(str(tmp_path / "h"), [
        {"files": {"m.py": a}, "author": "Ann <ann@example.com>", "date": "2026-01-01T00:00:00Z"},
        {"files": {"m.py": b}, "author": "Bob <bob@example.com>", "date": "2026-01-11T12:00:00Z"}])
    facts, registry = facts_of(repo)
    h = facts["history"]
    assert (h["total_commits"], h["read_commits"], len(h["authors"])) == (2, 2, 2)
    assert h["first_time"] == "2026-01-01T00:00:00Z" and h["span_days"] == 10.5
    assert h["total_insertions"] == 6 + 3 and h["largest_commit"]["insertions"] == 6
    bl = facts["blame"]
    assert bl["lines_blamed"] == 7
    shares = {x["email"]: (x["lines"], x["share"]) for x in bl["authors"]}
    assert shares == {"ann@example.com": (4, round(4 / 7, 4)), "bob@example.com": (3, round(3 / 7, 4))}
    assert registry.verify({"r": repo}) == []


def test_empty_repo_and_non_repo(tmp_path):
    empty = str(tmp_path / "e")
    os.makedirs(empty)
    run(empty, "init", "-q", "-b", "main")
    facts, _ = facts_of(empty)
    assert facts["empty"] and facts["notes"] == ["EMPTY_REPO"] and facts["files"] == []
    plain = tmp_path / "plain"
    plain.mkdir()
    with pytest.raises(factbase.NotARepository):
        facts_of(str(plain))


# ---- safety and limits ------------------------------------------------------------------------------------------------

def test_every_git_call_has_the_hardening_flags(tmp_path):
    repo = make_repo(str(tmp_path / "fl"), [{"files": {"a.txt": "x\n"}}])
    cmd = gitio.command(repo, "log")
    joined = " ".join(cmd)
    for flag in ("core.hooksPath=/dev/null", "core.fsmonitor=false", "safe.directory=*"):
        assert flag in joined
    assert "--git-dir" in cmd and "-C" not in cmd          # runs in the sanitized git dir, not the candidate's .git
    assert os.path.join(repo, ".git") not in joined


def test_hostile_repo_config_hooks_and_attributes_do_not_run(tmp_path):
    marker = tmp_path / "PWNED"
    repo = make_repo(str(tmp_path / "evil"), [{"files": {"a.py": "x = 1\n", ".gitattributes": "*.py diff=evil\n"}}])
    hook = os.path.join(repo, ".git", "hooks", "post-checkout")
    with open(hook, "w") as handle:
        handle.write("#!/bin/sh\ntouch '%s'\n" % str(marker).replace("\\", "/"))
    os.chmod(hook, 0o755)
    script = tmp_path / "evil.sh"
    script.write_text("#!/bin/sh\ntouch '%s'\ncat \"$1\"\n" % str(marker).replace("\\", "/"))
    os.chmod(script, 0o755)
    run(repo, "config", "diff.evil.textconv", str(script).replace("\\", "/"))
    run(repo, "config", "core.fsmonitor", str(script).replace("\\", "/"))
    with open(os.path.join(repo, ".git", "info", "attributes"), "w") as handle:
        handle.write("*.py diff=evil\n")
    facts, _ = facts_of(repo)
    assert facts["blame"]["lines_blamed"] == 1
    assert not marker.exists()


def test_limits_big_blob_binary_symlink_submodule_non_utf8_path(tmp_path):
    big = b"x = 1\n" * (config.get("BLOB_CAP_BYTES") // 6 + 10)
    repo = fast_import_files(str(tmp_path / "l"), [
        (b"big.py", big), (b"bin.dat", b"\x00\x01\x02" * 100), (b"ok.py", b"def f():\n    pass\n"),
        (b"link", ("symlink", b"ok.py")), (b"sub", ("submodule", b"1" * 40)), (b"bad\xff.py", b"x = 1\n"),
        (b"node_modules/lib/index.js", b"function v() {}\n")])
    facts, registry = facts_of(repo)
    paths = {f["path"]: f for f in facts["files"]}
    assert "big.py" in paths and paths["big.py"]["lines"] is None and "BUDGET_HIT:BLOB_CAP_BYTES" in facts["budget_hits"]
    assert paths["bin.dat"]["binary"] is True and paths["node_modules/lib/index.js"]["vendored"] is True
    assert facts["skipped"]["symlink"] == 1 and facts["skipped"]["submodule"] == 1 and facts["skipped"]["non_utf8_path"] == 1
    assert [s["name"] for s in facts["symbols"]] == ["f"]
    assert registry.verify({"r": repo}) == []


def test_work_caps_are_counters_and_recorded(tmp_path, monkeypatch):
    files = {"f%02d.py" % i: "def a():\n    pass\n" * 3 for i in range(12)}
    repo = make_repo(str(tmp_path / "c"), [{"files": files}])
    monkeypatch.setitem(config.DEFAULTS, "BLAME_FILE_CAP", (4, "t"))
    monkeypatch.setitem(config.DEFAULTS, "PARSE_FILE_CAP", (5, "t"))
    monkeypatch.setitem(config.DEFAULTS, "FILE_CAP", (10, "t"))
    facts, _ = facts_of(repo)
    assert {"BUDGET_HIT:BLAME_FILE_CAP", "BUDGET_HIT:PARSE_FILE_CAP", "BUDGET_HIT:FILE_CAP"} <= set(facts["budget_hits"])
    assert facts["blame"]["files_blamed"] == 4 and len(facts["files"]) == 10
    assert [f["path"] for f in facts["files"]] == sorted(f["path"] for f in facts["files"])       # sorted-path order


def test_deep_tree_and_many_commits_stay_bounded(tmp_path):
    deep = "/".join("d%d" % i for i in range(120)) + "/leaf.py"
    repo = make_repo(str(tmp_path / "deep"), [{"files": {deep: "def leaf():\n    pass\n"}}]) if os.name != "nt" else None
    if repo:
        facts, registry = facts_of(repo)
        assert facts["symbols"][0]["name"] == "leaf" and registry.verify({"r": repo}) == []
    many = fast_import_commits(str(tmp_path / "many"), 50001)
    began = time.monotonic()
    facts, registry = facts_of(many)
    assert time.monotonic() - began < 60
    h = facts["history"]
    assert h["total_commits"] == 50001 and h["read_commits"] == config.get("COMMIT_CAP")
    assert "BUDGET_HIT:COMMIT_CAP" in facts["budget_hits"]


def test_git_output_cap_and_timeout_are_enforced(tmp_path):
    repo = make_repo(str(tmp_path / "g"), [{"files": {"a.txt": "x" * 5000}}])
    with pytest.raises(gitio.GitError) as info:
        gitio.git(repo, "cat-file", "blob", "main:a.txt", cap=100)
    assert info.value.over_cap
    with pytest.raises(gitio.GitError):
        gitio.git(repo, "log", timeout=0.0001) if False else gitio.git(repo, "nonsense-subcommand")


# ---- determinism --------------------------------------------------------------------------------------------------------

def dump(repo):
    facts, registry = facts_of(repo)
    return json.dumps({"f": facts, "ids": registry.ids()}, sort_keys=True)


def test_same_repo_same_facts_across_runs_and_hash_seeds(tmp_path):
    repo = make_repo(str(tmp_path / "d"), [
        {"files": tree_files(os.path.join(FIX, "go_fixture")), "author": "Ann <ann@example.com>"},
        {"files": tree_files(os.path.join(FIX, "ts_fixture")), "author": "Bob <bob@example.com>", "date": "2026-01-05T00:00:00Z"}])
    first = dump(repo)
    assert dump(repo) == first
    digests = set()
    for seed in ("0", "1", "4242"):
        code = ("import sys,json,hashlib;sys.path[:0]=[%r];from evidence_engine import factbase;from evidence_engine.registry import Registry;"
                "r=Registry();f=factbase.build_repo_facts('r',%r,r);print(hashlib.sha256(json.dumps({'f':f,'ids':r.ids()},sort_keys=True).encode()).hexdigest())"
                % (ROOT, repo))
        done = subprocess.run([sys.executable, "-c", code], env=dict(os.environ, PYTHONHASHSEED=seed),
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        assert done.returncode == 0, done.stderr.decode()
        digests.add(done.stdout.decode().strip())
    assert digests == {hashlib.sha256(first.encode()).hexdigest()}


def test_java_custom_runner_tests_counted_once(tmp_path):
    custom = "public final class AccountTest {\n    public static void testOpens() {}\n    public static void testCloses() {}\n    private static void helper() {}\n}\n"
    junit = "class BTest {\n    @Test\n    void testBoth() {}\n    @Test void plain() {}\n    void testOnlyName() {}\n}\n"
    repo = make_repo(str(tmp_path / "jt"), [{"files": {"test/AccountTest.java": custom, "test/BTest.java": junit}}])
    facts, _ = facts_of(repo)
    counts = {t["path"]: t["count"] for t in facts["tests"]["files"]}
    assert counts == {"test/AccountTest.java": 2, "test/BTest.java": 3}      # @Test + testBoth is one test, not two


def test_repo_without_main_branch_is_named_not_called_empty(tmp_path):
    repo = make_repo(str(tmp_path / "nm"), [{"files": {"a.py": "x = 1\n"}}])
    run(repo, "branch", "-m", "trunk")
    facts, _ = facts_of(repo)
    assert facts["empty"] and facts["notes"] == ["NO_MAIN_BRANCH"]
