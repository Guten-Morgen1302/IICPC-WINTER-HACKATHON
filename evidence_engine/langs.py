"""Language detection and per-language extraction of symbols, imports and test declarations.

Python is parsed with the standard library `ast` (exact line spans). Every other language uses bounded
line regular expressions, and the end of a brace-delimited symbol is found by a bounded brace scan that
skips strings and comments. When a span cannot be established it is the declaration line only, and the
symbol says so (`span`: ast, brace or decl). An unknown language still gets an inventory entry and no
symbols. Nothing here can raise on odd input: every public function returns lists, never exceptions.
"""
import ast
import re

from . import config

EXT = {
    ".py": "python", ".pyw": "python",
    ".js": "javascript", ".mjs": "javascript", ".cjs": "javascript", ".jsx": "javascript",
    ".ts": "typescript", ".tsx": "typescript", ".mts": "typescript", ".cts": "typescript",
    ".java": "java", ".kt": "kotlin", ".kts": "kotlin", ".scala": "scala",
    ".c": "c", ".h": "c", ".cc": "cpp", ".cpp": "cpp", ".cxx": "cpp", ".hpp": "cpp", ".hh": "cpp", ".hxx": "cpp",
    ".go": "go", ".rs": "rust", ".rb": "ruby", ".php": "php", ".cs": "csharp", ".swift": "swift",
    ".sh": "shell", ".bash": "shell", ".sql": "sql",
    ".html": "html", ".htm": "html", ".css": "css", ".scss": "css",
    ".md": "markdown", ".rst": "markdown", ".txt": "text",
    ".json": "json", ".yml": "yaml", ".yaml": "yaml", ".toml": "toml", ".xml": "xml", ".gradle": "gradle",
}
# languages whose files are source code (used for symbols, tests and blame)
CODE = ("python", "javascript", "typescript", "java", "kotlin", "scala", "c", "cpp", "go", "rust", "ruby",
        "php", "csharp", "swift", "shell")
BRACE = ("javascript", "typescript", "java", "kotlin", "scala", "c", "cpp", "go", "rust", "php", "csharp", "swift")
VENDORED = ("node_modules/", "vendor/", "third_party/", "dist/", "build/", "target/", ".venv/", "venv/",
            "__pycache__/", ".git/", "site-packages/", "bower_components/")
NOISE_SUFFIX = (".min.js", ".min.css", ".lock", "package-lock.json", "yarn.lock", ".map", ".snap")


def language_of(path):
    lower = path.lower()
    name = lower.rsplit("/", 1)[-1]
    if name in ("makefile", "gnumakefile"):
        return "make"
    if name == "dockerfile":
        return "docker"
    if name == "cmakelists.txt":
        return "cmake"
    dot = name.rfind(".")
    return EXT.get(name[dot:], "unknown") if dot >= 0 else "unknown"


def is_vendored(path):
    lower = "/" + path.lower()
    return any("/" + v in lower for v in VENDORED) or path.lower().endswith(NOISE_SUFFIX)


def is_binary(blob):
    return b"\0" in blob[:8000]


def decode_lines(line_bytes):
    """Lines as text for regular expressions (invalid bytes replaced). Spans are cited from bytes, not from this."""
    return [b.decode("utf-8", "replace") for b in line_bytes]


def _cap(line):
    return line[:config.get("LINE_LENGTH_CAP")]


# ---- symbols -----------------------------------------------------------------

_KEYWORDS = frozenset("if else for while switch catch return sizeof do case new delete throw try "
                      "synchronized foreach using lock when".split())

_JS_FUNC = re.compile(r"\s*(?:export\s+)?(?:default\s+)?(?:async\s+)?function\s*\*?\s*([A-Za-z_$][\w$]*)\s*[(<]")
_JS_CLASS = re.compile(r"\s*(?:export\s+)?(?:default\s+)?(?:abstract\s+)?class\s+([A-Za-z_$][\w$]*)")
_JS_ARROW = re.compile(r"\s*(?:export\s+)?(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*(?::[^=]+)?=\s*(?:async\s*)?"
                       r"(?:\([^)]*\)|[A-Za-z_$][\w$]*)\s*(?::\s*[^=>]+)?=>")
_TS_TYPE = re.compile(r"\s*(?:export\s+)?(?:declare\s+)?(interface|type|enum)\s+([A-Za-z_$][\w$]*)")
_JS_METHOD = re.compile(r"\s{2,}(?:(?:static|async|public|private|protected|readonly|override|get|set)\s+)*"
                        r"([A-Za-z_$][\w$]*)\s*(?:<[^>]*>)?\s*\([^)]*\)\s*(?::\s*[^{;=]+)?\{")
_JAVA_TYPE = re.compile(r"\s*(?:(?:public|protected|private|abstract|final|static|sealed|strictfp)\s+)*"
                        r"(class|interface|enum|record|@interface)\s+(\w+)")
_JAVA_METHOD = re.compile(r"\s+(?:(?:public|protected|private|static|final|abstract|synchronized|native|default)\s+)+"
                          r"(?:<[^>]+>\s+)?[\w<>\[\],.?]+(?:\s*\[\])*\s+(\w+)\s*\(")
_CPP_TYPE = re.compile(r"\s*(?:template\s*<[^>]*>\s*)?(class|struct|union|enum(?:\s+class|\s+struct)?)\s+(\w+)\s*"
                       r"(?:final\s*)?(?::[^{;]*)?(\{)?\s*$")
_CPP_FUNC = re.compile(r"[A-Za-z_][\w:<>,*&\s~]*?[\s*&]([A-Za-z_~][\w:]*)\s*\([^;]*$")
_GO_FUNC = re.compile(r"func\s+(?:\(\s*\w*\s*\*?\s*(\w+)[^)]*\)\s*)?(\w+)\s*[(\[]")
_GO_TYPE = re.compile(r"type\s+(\w+)\s+(struct|interface)\b")
_RUST_FN = re.compile(r"\s*(?:pub(?:\([^)]*\))?\s+)?(?:async\s+)?(?:unsafe\s+)?fn\s+(\w+)")
_RUST_TYPE = re.compile(r"\s*(?:pub(?:\([^)]*\))?\s+)?(struct|enum|trait|impl)\s+(\w+)")
_RUBY = re.compile(r"\s*(def|class|module)\s+([A-Za-z_][\w.:]*)")
_PHP = re.compile(r"\s*(?:(?:public|protected|private|static|abstract|final)\s+)*(function|class|interface|trait)\s+&?(\w+)")
_KOTLIN = re.compile(r"\s*(?:(?:public|private|internal|protected|open|abstract|override|suspend|data|sealed)\s+)*"
                     r"(fun|class|interface|object)\s+(?:<[^>]+>\s*)?([\w.]+)")
_PY_FALLBACK = re.compile(r"\s*(?:async\s+)?(def|class)\s+([A-Za-z_]\w*)")
_CS = re.compile(r"\s*(?:(?:public|private|protected|internal|static|abstract|sealed|partial|override|virtual|async)\s+)*"
                 r"(class|interface|struct|enum)\s+(\w+)")


def symbols(language, path, line_bytes):
    """Symbols of one file: dicts name, kind, start, end, span ('ast', 'brace' or 'decl'). Sorted by start line."""
    try:
        if language == "python":
            found = _python_symbols(line_bytes)
            if found is not None:
                return found
        if language in CODE or language == "python":
            return _regex_symbols(language, decode_lines(line_bytes))
    except (RecursionError, MemoryError, ValueError):
        pass
    return []


def _python_symbols(line_bytes):
    source = b"\n".join(line_bytes).decode("utf-8", "replace")
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return None
    found = []
    cap = config.get("SYMBOL_CAP_PER_FILE")

    def visit(body, owner):
        for node in body:
            if len(found) >= cap:
                return
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                kind = "class" if isinstance(node, ast.ClassDef) else ("method" if owner else "function")
                end = getattr(node, "end_lineno", None) or node.lineno
                found.append({"name": node.name, "kind": kind, "start": node.lineno, "end": end, "span": "ast"})
                visit(node.body, isinstance(node, ast.ClassDef))
            elif isinstance(node, (ast.If, ast.Try, ast.With, ast.For, ast.While)):
                for attr in ("body", "orelse", "finalbody"):
                    visit(getattr(node, attr, []) or [], owner)
                for handler in getattr(node, "handlers", []) or []:
                    visit(handler.body, owner)

    visit(tree.body, False)
    found.sort(key=lambda s: (s["start"], s["name"]))
    return found


def _regex_symbols(language, lines):
    found = []
    cap = config.get("SYMBOL_CAP_PER_FILE")
    in_block_comment = False
    for index, raw in enumerate(lines):
        if len(found) >= cap:
            break
        line = _cap(raw)
        stripped = line.strip()
        if language in BRACE or language in ("php",):
            if in_block_comment:
                if "*/" in line:
                    in_block_comment = False
                continue
            if stripped.startswith("/*") and "*/" not in stripped:
                in_block_comment = True
                continue
            if stripped.startswith(("//", "*", "#include", "#define")) and not stripped.startswith("#["):
                if not stripped.startswith("#include"):
                    continue
        elif stripped.startswith("#"):
            continue
        hit = _match_symbol(language, line, lines, index)
        if hit is None:
            continue
        name, kind = hit
        if name in _KEYWORDS or not name:
            continue
        end, span = _symbol_end(language, lines, index)
        if span == "prototype":
            continue
        found.append({"name": name, "kind": kind, "start": index + 1, "end": end, "span": span})
    return found


def _match_symbol(language, line, lines, index):
    if language in ("javascript", "typescript"):
        for pattern, kind in ((_JS_FUNC, "function"), (_JS_CLASS, "class")):
            m = pattern.match(line)
            if m:
                return m.group(1), kind
        m = _JS_ARROW.match(line)
        if m:
            return m.group(1), "function"
        if language == "typescript":
            m = _TS_TYPE.match(line)
            if m:
                return m.group(2), m.group(1)
        m = _JS_METHOD.match(line)
        if m and not line.lstrip().startswith(("if", "for", "while", "switch", "catch", "return")):
            return m.group(1), "method"
        return None
    if language in ("java",):
        m = _JAVA_TYPE.match(line)
        if m:
            return m.group(2), m.group(1)
        m = _JAVA_METHOD.match(line)
        if m and "=" not in line.split("(")[0]:
            return m.group(1), "method"
        return None
    if language in ("c", "cpp"):
        m = _CPP_TYPE.match(line)
        if m and (m.group(3) or _next_has_brace(lines, index)):
            return m.group(2), m.group(1).split()[0]
        if line[:1] not in (" ", "\t", "#", "}") and not line.rstrip().endswith(";") and "=" not in line.split("(")[0]:
            m = _CPP_FUNC.match(line)
            if m and ("{" in line or _next_has_brace(lines, index)):
                name = m.group(1).split("::")[-1]
                if name not in _KEYWORDS:
                    return m.group(1), "function"
        return None
    if language == "go":
        m = _GO_TYPE.match(line)
        if m:
            return m.group(1), m.group(2)
        m = _GO_FUNC.match(line)
        if m:
            return m.group(2), "method" if m.group(1) else "function"
        return None
    if language == "rust":
        m = _RUST_FN.match(line)
        if m:
            return m.group(1), "function"
        m = _RUST_TYPE.match(line)
        if m:
            return m.group(2), m.group(1)
        return None
    if language == "ruby":
        m = _RUBY.match(line)
        return (m.group(2), "function" if m.group(1) == "def" else m.group(1)) if m else None
    if language == "php":
        m = _PHP.match(line)
        return (m.group(2), m.group(1)) if m else None
    if language in ("kotlin", "scala"):
        m = _KOTLIN.match(line)
        return (m.group(2), "function" if m.group(1) == "fun" else m.group(1)) if m else None
    if language == "python":
        m = _PY_FALLBACK.match(line)
        return (m.group(2), "class" if m.group(1) == "class" else "function") if m else None
    if language == "csharp":
        m = _CS.match(line)
        return (m.group(2), m.group(1)) if m else None
    return None


def _next_has_brace(lines, index):
    for nxt in lines[index + 1:index + 3]:
        text = nxt.strip()
        if text.startswith("{"):
            return True
        if text:
            return False
    return False


_CHAR_LITERAL = re.compile(r"'(?:\\.|[^'\\])'")


def _symbol_end(language, lines, start):
    """End line (1-based) of the brace block that starts at/after `start`, and how it was found.

    Returns (end, 'brace'); (start+1, 'decl') when no balanced block is found within the scan limit (also
    for expression-bodied arrows and one-line declarations); (_, 'prototype') when a `;` ends the
    declaration before any `{`. Non-brace languages return the declaration line only.
    """
    decl = start + 1
    if language not in BRACE:
        return decl, "decl"
    depth = 0
    opened = False
    block_comment = False
    limit = min(len(lines), start + config.get("BRACE_SCAN_LINES"))
    for index in range(start, limit):
        text = lines[index]
        i = 0
        n = len(text)
        while i < n:
            if block_comment:
                close = text.find("*/", i)
                if close < 0:
                    break
                block_comment = False
                i = close + 2
                continue
            ch = text[i]
            two = text[i:i + 2]
            if two == "//":
                break
            if two == "/*":
                block_comment = True
                i += 2
                continue
            if ch in "\"`":
                close = i + 1
                while close < n and text[close] != ch:
                    close += 2 if text[close] == "\\" else 1
                i = close + 1
                continue
            if ch == "'":
                m = _CHAR_LITERAL.match(text, i)
                i = m.end() if m else i + 1
                continue
            if ch == "{":
                depth += 1
                opened = True
            elif ch == "}":
                depth -= 1
                if opened and depth <= 0:
                    return index + 1, "brace"
            elif ch == ";" and not opened and depth == 0:
                return decl, "prototype" if language in ("java", "c", "cpp", "csharp", "kotlin", "scala") else "decl"
            elif two == "=>" and not opened and language in ("javascript", "typescript"):
                rest = text[i + 2:].lstrip()
                if rest and not rest.startswith("{"):
                    return decl, "decl"
            i += 1
    return decl, "decl"


# ---- imports ---------------------------------------------------------------------

_JS_IMPORT = re.compile(r"\s*import\s+(?:[^'\"]*?\s+from\s+)?['\"]([^'\"]+)['\"]")
_JS_REQUIRE = re.compile(r"\brequire\(\s*['\"]([^'\"]+)['\"]\s*\)")
_JS_EXPORT_FROM = re.compile(r"\s*export\s+[^'\"]*?\s+from\s+['\"]([^'\"]+)['\"]")
_JAVA_IMPORT = re.compile(r"\s*import\s+(?:static\s+)?([\w.*]+)\s*;")
_C_INCLUDE = re.compile(r"\s*#\s*include\s*[<\"]([^>\"]+)[>\"]")
_GO_IMPORT_ONE = re.compile(r"\s*import\s+(?:\w+\s+)?\"([^\"]+)\"")
_GO_IMPORT_ITEM = re.compile(r"\s*(?:[\w.]+\s+)?\"([^\"]+)\"")
_RUST_USE = re.compile(r"\s*(?:pub\s+)?use\s+([\w:]+)")
_RUBY_REQUIRE = re.compile(r"\s*require(?:_relative)?\s+['\"]([^'\"]+)['\"]")
_PHP_USE = re.compile(r"\s*use\s+([\w\\]+)")
_CS_USING = re.compile(r"\s*using\s+(?:static\s+)?([\w.]+)\s*;")


def imports(language, line_bytes):
    """Imports of one file: dicts target, line (1-based). Sorted by line then target."""
    found = []
    try:
        if language == "python":
            tree = ast.parse(b"\n".join(line_bytes).decode("utf-8", "replace"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    found.extend({"target": alias.name, "line": node.lineno} for alias in node.names)
                elif isinstance(node, ast.ImportFrom):
                    found.append({"target": ("." * node.level) + (node.module or ""), "line": node.lineno})
            found.sort(key=lambda i: (i["line"], i["target"]))
            return found[:config.get("SYMBOL_CAP_PER_FILE")]
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        pass
    if language not in CODE:
        return []
    lines = decode_lines(line_bytes)
    in_go_block = False
    for index, raw in enumerate(lines):
        line = _cap(raw)
        targets = []
        if language in ("javascript", "typescript"):
            m = _JS_IMPORT.match(line) or _JS_EXPORT_FROM.match(line)
            if m:
                targets.append(m.group(1))
            targets.extend(_JS_REQUIRE.findall(line))
        elif language in ("java", "kotlin", "scala"):
            m = _JAVA_IMPORT.match(line)
            targets = [m.group(1)] if m else []
        elif language in ("c", "cpp"):
            m = _C_INCLUDE.match(line)
            targets = [m.group(1)] if m else []
        elif language == "go":
            if in_go_block:
                if line.strip().startswith(")"):
                    in_go_block = False
                else:
                    m = _GO_IMPORT_ITEM.match(line)
                    targets = [m.group(1)] if m else []
            elif re.match(r"\s*import\s*\(", line):
                in_go_block = True
            else:
                m = _GO_IMPORT_ONE.match(line)
                targets = [m.group(1)] if m else []
        elif language == "rust":
            m = _RUST_USE.match(line)
            targets = [m.group(1)] if m else []
        elif language == "ruby":
            m = _RUBY_REQUIRE.match(line)
            targets = [m.group(1)] if m else []
        elif language == "php":
            m = _PHP_USE.match(line)
            targets = [m.group(1)] if m else []
        elif language == "csharp":
            m = _CS_USING.match(line)
            targets = [m.group(1)] if m else []
        found.extend({"target": t, "line": index + 1} for t in targets)
        if len(found) >= config.get("SYMBOL_CAP_PER_FILE"):
            break
    found.sort(key=lambda i: (i["line"], i["target"]))
    return found


# ---- tests -----------------------------------------------------------------------

_TEST_PATH = {
    "python": re.compile(r"(^|/)(test_[^/]*|[^/]*_test|conftest)\.py$|(^|/)tests?/[^/]*\.py$"),
    "javascript": re.compile(r"\.(test|spec)\.[cm]?jsx?$|(^|/)(__tests__|tests?)/"),
    "typescript": re.compile(r"\.(test|spec)\.[cm]?tsx?$|(^|/)(__tests__|tests?)/"),
    "java": re.compile(r"Tests?\.java$|(^|/)src/test/|Test[A-Z]\w*\.java$"),
    "kotlin": re.compile(r"Tests?\.kt$|(^|/)src/test/"),
    "go": re.compile(r"_test\.go$"),
    "cpp": re.compile(r"(^|/)tests?/|_test\.(cc|cpp|cxx)$|(^|/)test_[^/]*\.(cc|cpp|cxx)$"),
    "c": re.compile(r"(^|/)tests?/|_test\.c$|(^|/)test_[^/]*\.c$"),
    "rust": re.compile(r"(^|/)tests/"),
    "ruby": re.compile(r"_spec\.rb$|(^|/)(spec|test)/"),
    "php": re.compile(r"Test\.php$|(^|/)tests?/"),
    "csharp": re.compile(r"Tests?\.cs$"),
}
_TEST_DECL = {
    "python": re.compile(r"\s*(?:async\s+)?def\s+(test\w*)\s*\("),
    "javascript": re.compile(r"\s*(?:it|test)(?:\.(?:only|skip|concurrent))?\s*\(\s*['\"`]"),
    "typescript": re.compile(r"\s*(?:it|test)(?:\.(?:only|skip|concurrent))?\s*\(\s*['\"`]"),
    "java": re.compile(r"\s*@(?:Test|ParameterizedTest)\b"),
    "kotlin": re.compile(r"\s*@(?:Test|ParameterizedTest)\b"),
    "go": re.compile(r"func\s+(Test\w+)\s*\("),
    "cpp": re.compile(r"\s*(?:TEST|TEST_F|TEST_P|TYPED_TEST|TEST_CASE|SCENARIO)\s*\("),
    "c": re.compile(r"\s*(?:TEST|TEST_F|TEST_CASE|START_TEST)\s*\("),
    "rust": re.compile(r"\s*#\[(?:tokio::)?test\]"),
    "ruby": re.compile(r"\s*(?:it|test|specify)\s+['\"]"),
    "php": re.compile(r"\s*(?:public\s+)?function\s+(test\w+)\s*\("),
    "csharp": re.compile(r"\s*\[(?:Test|Fact|Theory|TestMethod)\b"),
}


_JUNIT3_METHOD = re.compile(r"\s*(?:(?:public|static|final)\s+)*void\s+test\w*\s*\(")


def framework_of(language, text_lines):
    joined = "\n".join(text_lines[:200])
    if language == "python":
        return "pytest" if re.search(r"\bpytest\b", joined) else ("unittest" if "unittest" in joined else "python")
    if language in ("javascript", "typescript"):
        for name in ("jest", "mocha", "vitest", "jasmine", "node:test", "ava"):
            if name in joined:
                return name
        return "js-test"
    if language == "java":
        return "junit5" if "org.junit.jupiter" in joined else ("junit4" if "org.junit" in joined else "custom-runner")
    return {"go": "go test", "cpp": "gtest/catch", "c": "c-test", "rust": "cargo test",
            "ruby": "rspec/minitest", "php": "phpunit", "csharp": "nunit/xunit", "kotlin": "junit"}.get(language, language)


def is_test_path(language, path):
    pattern = _TEST_PATH.get(language)
    return bool(pattern and pattern.search(path))


def test_declarations(language, line_bytes, in_test_file):
    """Lines (1-based) that declare a test. Rust and Go declare tests inline, so they are scanned in any file."""
    pattern = _TEST_DECL.get(language)
    if pattern is None or not (in_test_file or language in ("rust", "go")):
        return []
    found = []
    lines = decode_lines(line_bytes)
    for index, raw in enumerate(lines):
        if pattern.match(_cap(raw)):
            found.append(index + 1)
    if language in ("java", "kotlin") and in_test_file:
        # custom runners (no annotations): `void testX(` methods, not counted again when an annotation precedes them
        annotated = set()
        for number in found:
            annotated.add(number)
            if "void" not in lines[number - 1]:      # the annotation stands alone: the method is on a following line
                annotated.add(number + 1)
                annotated.add(number + 2)
        for index, raw in enumerate(lines):
            if (index + 1) not in annotated and _JUNIT3_METHOD.match(_cap(raw)):
                found.append(index + 1)
        found.sort()
    return found
