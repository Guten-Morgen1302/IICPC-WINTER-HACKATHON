"""Evidence ID Registry.

Every citable object gets an immutable ID. The registry stores the exact text behind it and turns an ID
into a harness evidence object. Reports, notes and feedback are assembled from IDs only, so a quote or a
line range that does not exist cannot appear in a reply.

IDs:  code:<repo>:<path>:<start>-<end>   commit:<repo>:<40 hex>   build:<repo>:<quote hash | status>
      resume:<hash>   jd:<hash>   answer:<turn>:<hash>
"""
import hashlib
import re

from . import config, gitio

_SPACE_RUN = re.compile(r"[ \t\r\n]+")


def normalize(text):
    """The harness's rule: runs of spaces, tabs and line breaks are one space; the ends are trimmed."""
    return _SPACE_RUN.sub(" ", text).strip(" ")


def short_hash(text):
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:12]


class Registry(object):
    def __init__(self):
        self._items = {}
        self.dropped = []        # (id-like text, reason) for things refused at registration
        self.span_cap_hit = False

    def __len__(self):
        return len(self._items)

    def __contains__(self, evidence_id):
        return evidence_id in self._items

    def ids(self):
        return sorted(self._items)

    # -- registration -------------------------------------------------------
    def code(self, repo, path, start, end, line_bytes):
        """Register lines start..end (1-based, inclusive) of `path` on main, given the exact line bytes.

        Returns the ID, or None when the span cannot be cited: bad range, line bytes that are not valid
        UTF-8 (they would not round-trip), a path the harness rejects, or the span cap is reached.
        """
        if not (isinstance(start, int) and isinstance(end, int) and 1 <= start <= end):
            self.dropped.append(("code:%s:%s" % (repo, path), "bad range"))
            return None
        if len(line_bytes) != end - start + 1:
            self.dropped.append(("code:%s:%s:%d-%d" % (repo, path, start, end), "line count mismatch"))
            return None
        if _path_problem(path):
            self.dropped.append(("code:%s:%s" % (repo, path), "path not citable"))
            return None
        evidence_id = "code:%s:%s:%d-%d" % (repo, path, start, end)
        if evidence_id in self._items:
            return evidence_id
        if len(self._items) >= config.get("SPAN_CAP"):
            self.span_cap_hit = True
            return None
        try:
            text = b"\n".join(line_bytes).decode("utf-8")
        except UnicodeDecodeError:
            self.dropped.append((evidence_id, "bytes are not valid UTF-8"))
            return None
        item = {"type": "code", "repo": repo, "path": path, "start_line": start, "end_line": end,
                "digest": hashlib.sha1(text.encode("utf-8")).hexdigest()}
        if end - start < 40:
            item["text"] = text   # long spans keep only the digest; verify() compares it
        self._items[evidence_id] = item
        return evidence_id

    def commit(self, repo, commit):
        if not re.fullmatch(r"[0-9a-f]{40}", commit or ""):
            self.dropped.append(("commit:%s:%s" % (repo, commit), "not a full commit id"))
            return None
        evidence_id = "commit:%s:%s" % (repo, commit)
        self._items.setdefault(evidence_id, {"type": "commit", "repo": repo, "commit": commit})
        return evidence_id

    def build_status(self, repo):
        evidence_id = "build:%s:status" % repo
        self._items.setdefault(evidence_id, {"type": "build", "repo": repo})
        return evidence_id

    def build_quote(self, repo, quote, source_text):
        """Register a quote of a build log or run output. `source_text` is the text it was cut from; the quote
        must be an exact substring of it after the harness's space normalisation."""
        quote = normalize(quote)
        if not quote or quote not in normalize(source_text):
            self.dropped.append(("build:%s" % repo, "quote is not in the source"))
            return None
        evidence_id = "build:%s:%s" % (repo, short_hash(quote))
        self._items.setdefault(evidence_id, {"type": "build", "repo": repo, "quote": quote})
        return evidence_id

    def quote(self, kind, quote, source_text, turn=None):
        """Register a resume, job description or answer quote (kind: resume, job_description, answer)."""
        quote = normalize(quote)
        if not quote or quote not in normalize(source_text):
            self.dropped.append((kind, "quote is not in the source"))
            return None
        if kind == "answer":
            evidence_id = "answer:%d:%s" % (turn, short_hash(quote))
            item = {"type": "answer", "turn": turn, "quote": quote}
        else:
            evidence_id = "%s:%s" % ("jd" if kind == "job_description" else "resume", short_hash(quote))
            item = {"type": kind, "quote": quote}
        self._items.setdefault(evidence_id, item)
        return evidence_id

    # -- resolution ----------------------------------------------------------
    def evidence(self, evidence_id):
        """The harness evidence object for an ID (no stored text), or None for an unknown ID."""
        item = self._items.get(evidence_id)
        if item is None:
            return None
        return {k: v for k, v in item.items() if k not in ("text", "digest")}

    def resolve(self, ids, limit=None):
        """Evidence objects for IDs, unknown IDs dropped (and returned), duplicates removed, order kept."""
        out, unknown, seen = [], [], set()
        for evidence_id in ids:
            if evidence_id in seen:
                continue
            seen.add(evidence_id)
            item = self.evidence(evidence_id)
            if item is None:
                unknown.append(evidence_id)
            else:
                out.append(item)
        return (out if limit is None else out[:limit]), unknown

    def text(self, evidence_id):
        item = self._items.get(evidence_id)
        return None if item is None else item.get("text")

    # -- verification ----------------------------------------------------------
    def verify(self, repo_paths, only_repo=None):
        """Check every code and commit item against the repositories by an independent path. Returns problems.

        `repo_paths` maps repository name to its folder. Code spans are re-read with `cat-file` and must have
        the stored text; commits must be reachable from main.
        """
        problems = []
        by_file = {}
        for evidence_id in sorted(self._items):
            item = self._items[evidence_id]
            if only_repo is not None and item.get("repo") != only_repo:
                continue
            if item["type"] == "code":
                by_file.setdefault((item["repo"], item["path"]), []).append((evidence_id, item))
            elif item["type"] == "commit":
                path = repo_paths.get(item["repo"])
                if path is None:
                    problems.append((evidence_id, "unknown repository"))
                    continue
                try:
                    gitio.git(path, "merge-base", "--is-ancestor", item["commit"], "main")
                except gitio.GitError:
                    problems.append((evidence_id, "commit is not on main"))
        for (repo, file_path), spans in sorted(by_file.items()):
            path = repo_paths.get(repo)
            if path is None:
                problems.extend((i, "unknown repository") for i, _ in spans)
                continue
            try:
                blob = gitio.git(path, "cat-file", "blob", "main:" + file_path)
            except gitio.GitError:
                problems.extend((i, "file is not on main") for i, _ in spans)
                continue
            lines = gitio.split_lines(blob)
            for evidence_id, item in spans:
                if item["end_line"] > len(lines):
                    problems.append((evidence_id, "range is past the end of the file (%d lines)" % len(lines)))
                    continue
                try:
                    actual = b"\n".join(lines[item["start_line"] - 1:item["end_line"]]).decode("utf-8")
                except UnicodeDecodeError:
                    problems.append((evidence_id, "bytes are not valid UTF-8"))
                    continue
                if hashlib.sha1(actual.encode("utf-8")).hexdigest() != item["digest"]:
                    problems.append((evidence_id, "stored text differs from the file"))
        return problems


def _path_problem(path):
    """The harness's path rules (relative, no empty or dot segments, no NUL, at most 4096 bytes)."""
    try:
        encoded = path.encode("utf-8")
    except UnicodeError:
        return "not unicode"
    if len(encoded) > 4096 or "\0" in path or path.startswith("/"):
        return "bad"
    return "bad" if any(seg in ("", ".", "..") for seg in path.split("/")) else None
