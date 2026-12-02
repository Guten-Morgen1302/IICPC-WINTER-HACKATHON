"""Dependency manifests: line-based, tolerant of broken files (a malformed manifest gives what could be read).

Each dependency records the exact line it was read from, so it can be cited as a code span.
"""
import re

from . import config

MANIFEST_NAMES = ("requirements.txt", "pyproject.toml", "package.json", "pom.xml", "build.gradle",
                  "build.gradle.kts", "go.mod", "cargo.toml", "cmakelists.txt", "gemfile", "composer.json",
                  "setup.py", "setup.cfg", "pipfile", "makefile")


def is_manifest(path):
    name = path.lower().rsplit("/", 1)[-1]
    return name in MANIFEST_NAMES or (name.startswith("requirements") and name.endswith(".txt"))


def parse(path, lines):
    """{'ecosystem', 'deps': [{'name', 'spec', 'line', 'scope'}]} for one manifest, or None if the file is not one
    this module reads. `lines` is a list of str."""
    name = path.lower().rsplit("/", 1)[-1]
    cap = config.get("SYMBOL_CAP_PER_FILE")
    parsers = (
        (lambda n: n.startswith("requirements") and n.endswith(".txt"), "python", _requirements),
        (lambda n: n == "pyproject.toml", "python", _pyproject),
        (lambda n: n == "package.json", "npm", _package_json),
        (lambda n: n == "composer.json", "composer", _package_json),
        (lambda n: n == "pom.xml", "maven", _pom),
        (lambda n: n in ("build.gradle", "build.gradle.kts"), "gradle", _gradle),
        (lambda n: n == "go.mod", "go", _go_mod),
        (lambda n: n == "cargo.toml", "cargo", _cargo),
        (lambda n: n == "cmakelists.txt", "cmake", _cmake),
        (lambda n: n == "gemfile", "ruby", _gemfile),
    )
    for matches, ecosystem, function in parsers:
        if matches(name):
            deps = [d for d in function([l[:config.get("LINE_LENGTH_CAP") * 2] for l in lines])][:cap]
            return {"ecosystem": ecosystem, "deps": deps}
    if name in ("setup.py", "setup.cfg", "pipfile", "makefile"):
        return {"ecosystem": {"makefile": "make"}.get(name, "python"), "deps": []}
    return None


def _dep(name, spec, line, scope="runtime"):
    return {"name": name, "spec": spec.strip(), "line": line, "scope": scope}


_REQ = re.compile(r"^([A-Za-z0-9][A-Za-z0-9_.\-]*)\s*(?:\[[^\]]*\])?\s*([<>=!~].*?)?\s*(?:;.*)?(?:#.*)?$")


def _requirements(lines):
    for index, raw in enumerate(lines):
        text = raw.strip()
        if not text or text.startswith(("#", "-", "git+", "http")):
            continue
        m = _REQ.match(text)
        if m:
            yield _dep(m.group(1).lower(), m.group(2) or "", index + 1)


def _pyproject(lines):
    section = ""
    in_list = False
    for index, raw in enumerate(lines):
        text = raw.strip()
        header = re.match(r"\[([^\]]+)\]\s*$", text)
        if header:
            section, in_list = header.group(1).strip(), False
            continue
        if section == "project":
            if re.match(r"dependencies\s*=\s*\[", text):
                in_list = True
                text = text.split("[", 1)[1]
            elif re.match(r"[\w\-]+\s*=", text) and in_list is False:
                continue
        if in_list:
            for item in re.findall(r"[\"']([^\"']+)[\"']", text):
                m = _REQ.match(item.strip())
                if m:
                    yield _dep(m.group(1).lower(), m.group(2) or "", index + 1)
            if "]" in text:
                in_list = False
        elif section in ("tool.poetry.dependencies", "tool.poetry.dev-dependencies",
                         "tool.poetry.group.dev.dependencies"):
            m = re.match(r"([A-Za-z0-9_.\-]+)\s*=\s*(.+)$", text)
            if m and m.group(1).lower() != "python":
                scope = "dev" if "dev" in section else "runtime"
                yield _dep(m.group(1).lower(), m.group(2).strip("\"' "), index + 1, scope)


_NPM_BLOCK = re.compile(r"\"(dependencies|devDependencies|peerDependencies|optionalDependencies|require|require-dev)\"\s*:\s*\{")
_NPM_ITEM = re.compile(r"\"([^\"]+)\"\s*:\s*\"([^\"]*)\"")


def _package_json(lines):
    scope = None
    for index, raw in enumerate(lines):
        m = _NPM_BLOCK.search(raw)
        if m:
            scope = "dev" if "dev" in m.group(1).lower() else "runtime"
            rest = raw[m.end():]
            for item in _NPM_ITEM.finditer(rest):
                yield _dep(item.group(1), item.group(2), index + 1, scope)
            if "}" in rest:
                scope = None
            continue
        if scope:
            for item in _NPM_ITEM.finditer(raw):
                yield _dep(item.group(1), item.group(2), index + 1, scope)
            if "}" in raw:
                scope = None


def _pom(lines):
    in_dep = False
    group = artifact = version = None
    artifact_line = 0
    scope = "runtime"
    for index, raw in enumerate(lines):
        if "<dependency>" in raw:
            in_dep, group, artifact, version, artifact_line, scope = True, None, None, "", 0, "runtime"
        if in_dep:
            for tag, setter in (("groupId", "g"), ("artifactId", "a"), ("version", "v"), ("scope", "s")):
                m = re.search(r"<%s>\s*([^<]*?)\s*</%s>" % (tag, tag), raw)
                if m:
                    if setter == "g":
                        group = m.group(1)
                    elif setter == "a":
                        artifact, artifact_line = m.group(1), index + 1
                    elif setter == "v":
                        version = m.group(1)
                    else:
                        scope = "dev" if m.group(1) == "test" else "runtime"
        if "</dependency>" in raw and in_dep:
            in_dep = False
            if artifact:
                yield _dep("%s:%s" % (group, artifact) if group else artifact, version or "", artifact_line, scope)


_GRADLE = re.compile(r"^\s*(implementation|api|compile|compileOnly|runtimeOnly|testImplementation|testCompile|"
                     r"kapt|annotationProcessor|classpath)\s*\(?\s*['\"]([^'\"]+)['\"]")


def _gradle(lines):
    for index, raw in enumerate(lines):
        m = _GRADLE.match(raw)
        if m:
            parts = m.group(2).split(":")
            name = ":".join(parts[:2])
            yield _dep(name, parts[2] if len(parts) > 2 else "", index + 1,
                       "dev" if m.group(1).startswith("test") else "runtime")


def _go_mod(lines):
    in_block = False
    for index, raw in enumerate(lines):
        text = raw.strip()
        if re.match(r"require\s*\(", text):
            in_block = True
            continue
        if in_block and text.startswith(")"):
            in_block = False
            continue
        m = re.match(r"(?:require\s+)?([\w.\-/~]+\.[\w.\-/~]+)\s+(v[\w.\-+]+)", text) if (in_block or text.startswith("require")) else None
        if m:
            yield _dep(m.group(1), m.group(2), index + 1)


def _cargo(lines):
    section = ""
    for index, raw in enumerate(lines):
        text = raw.strip()
        header = re.match(r"\[([^\]]+)\]\s*$", text)
        if header:
            section = header.group(1).strip()
            continue
        if section in ("dependencies", "dev-dependencies", "build-dependencies"):
            m = re.match(r"([A-Za-z0-9_\-]+)\s*=\s*(.+)$", text)
            if m:
                yield _dep(m.group(1), m.group(2).strip("\"' "), index + 1, "dev" if section == "dev-dependencies" else "runtime")


def _cmake(lines):
    for index, raw in enumerate(lines):
        m = re.match(r"\s*find_package\s*\(\s*([A-Za-z0-9_\-]+)", raw, re.I)
        if m:
            yield _dep(m.group(1), "", index + 1)


def _gemfile(lines):
    for index, raw in enumerate(lines):
        m = re.match(r"\s*gem\s+['\"]([^'\"]+)['\"](?:\s*,\s*['\"]([^'\"]+)['\"])?", raw)
        if m:
            yield _dep(m.group(1), m.group(2) or "", index + 1)
