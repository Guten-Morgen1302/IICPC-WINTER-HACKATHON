"""Build log and run output facts: test counts, errors and the first line, each with a verbatim quote.

A quote is an exact line of the log (space-normalised, at most 200 characters, cut from the start of the line),
so it is an exact substring of its source and passes the harness check. Nothing here runs or re-runs anything.
"""
import re

from . import config

_COUNT_PATTERNS = (
    ("unittest", re.compile(r"^Ran (\d+) tests?\b")),
    ("jest", re.compile(r"^Tests:\s+(?:(\d+) failed,\s*)?(?:(\d+) skipped,\s*)?(?:(\d+) passed,\s*)?(\d+) total")),
    ("maven", re.compile(r"Tests run:\s*(\d+),\s*Failures:\s*(\d+),\s*Errors:\s*(\d+)")),
    ("gtest", re.compile(r"\[\s+PASSED\s+\]\s+(\d+) tests?")),
    ("cargo", re.compile(r"^test result: (?:ok|FAILED)\.\s+(\d+) passed;\s+(\d+) failed")),
    ("pytest", re.compile(r"^=+ .*?\b(\d+) (?:passed|failed)\b.* in [\d.]+s")),
    ("tap", re.compile(r"^# tests (\d+)")),
    ("generic", re.compile(r"\b(\d+) tests? (?:passed|passing|ok|run|executed)\b", re.I)),
)
_ERROR = re.compile(r"(?i)\b(error|fatal error|undefined reference|no such file or directory|cannot find|"
                    r"traceback|exception|failed|failure)\b")
_FAIL_WORD = re.compile(r"(?i)\b(FAILED|FAILURE|failures?: [1-9]|errors?: [1-9])\b")


def read_limited(path):
    """(text, truncated). Missing or unreadable files give ('', False)."""
    cap = config.get("LOG_BYTES_CAP")
    try:
        with open(path, "rb") as handle:
            data = handle.read(cap + 1)
    except (OSError, TypeError):
        return None, False
    return data[:cap].decode("utf-8", "replace"), len(data) > cap


def _quote_of(line):
    return " ".join(line.split())[:200].strip()


def parse(source_name, text):
    """Facts of one log: first_line, test_counts, errors, summary_line. Each has a `quote` cut from the log."""
    facts = {"source": source_name, "first_line": None, "test_counts": [], "errors": [], "lines": 0}
    lines = text.split("\n")
    facts["lines"] = len(lines) - (1 if lines and lines[-1] == "" else 0)
    for raw in lines:
        if raw.strip():
            facts["first_line"] = {"quote": _quote_of(raw)}
            break
    for number, raw in enumerate(lines, 1):
        line = raw.strip()
        if not line:
            continue
        for framework, pattern in _COUNT_PATTERNS:
            m = pattern.search(line)
            if not m:
                continue
            numbers = [int(g) for g in m.groups() if g is not None]
            entry = {"framework": framework, "line_number": number, "quote": _quote_of(line)}
            if framework in ("unittest", "gtest", "tap", "generic"):
                entry["tests"] = numbers[0]
            elif framework == "jest":
                entry["tests"] = numbers[-1]
                entry["failed"] = int(m.group(1)) if m.group(1) else 0
            elif framework == "maven":
                entry["tests"] = numbers[0]
                entry["failed"] = numbers[1] + numbers[2]
            elif framework == "cargo":
                entry["tests"] = numbers[0] + numbers[1]
                entry["failed"] = numbers[1]
            elif framework == "pytest":
                passed = re.search(r"(\d+) passed", line)
                failed = re.search(r"(\d+) failed", line)
                entry["tests"] = (int(passed.group(1)) if passed else 0) + (int(failed.group(1)) if failed else 0)
                entry["failed"] = int(failed.group(1)) if failed else 0
            facts["test_counts"].append(entry)
            break
        else:
            if len(facts["errors"]) < 5 and _ERROR.search(line):
                facts["errors"].append({"line_number": number, "quote": _quote_of(line)})
    facts["test_counts"] = facts["test_counts"][:10]
    return facts


def summarize(build_result, build_log, run_output):
    """The build facts of one repository from its build_results entry and the two texts (None when missing)."""
    out = {"status": build_result.get("status") if build_result else "unknown",
           "exit_code": build_result.get("build_exit_code") if build_result else None,
           "command": build_result.get("build_command") if build_result else None,
           "environment": build_result.get("environment") if build_result else None,
           "run_command": build_result.get("run_command") if build_result else None,
           "run_exit_code": build_result.get("run_exit_code") if build_result else None,
           "build_log": None, "run_output": None}
    if build_log is not None:
        out["build_log"] = parse("build.log", build_log)
    if run_output is not None:
        out["run_output"] = parse("run_output.txt", run_output)
    return out
