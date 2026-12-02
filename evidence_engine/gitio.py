"""Read-only git access: hook-free, filter-free, capped, never executes candidate code.

Every call has a timeout and an output cap that is enforced while the output streams
(the process is killed when the cap is passed). Blobs come from `ls-tree` and `cat-file`
only; no working-tree path is ever resolved. All results are returned in sorted order.
"""
import atexit
import os
import re
import shutil
import subprocess
import tempfile
import threading

from . import config

_BASE = [
    "git", "-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=false",
    "-c", "safe.directory=*", "-c", "core.quotepath=false", "-c", "protocol.allow=never",
]
_FILE_MODES = ("100644", "100755")
_ENV = dict(os.environ, GIT_CONFIG_NOSYSTEM="1", GIT_TERMINAL_PROMPT="0", GIT_OPTIONAL_LOCKS="0",
            GIT_PAGER="cat", LC_ALL="C")
_ENV.pop("GIT_DIR", None)
_ENV.pop("GIT_ALTERNATE_OBJECT_DIRECTORIES", None)

# A candidate repository's own `.git/config`, hooks and `info/attributes` can name programs that git runs
# (for example `git blame` runs a `textconv` program). To make that impossible, every command runs against a
# throwaway git dir that has no config of the candidate's and borrows only its objects (alternates), with
# `main` pointing at the same commit. Tested with a hostile repository in tests/test_factbase.py.
_sandboxes = {}


def _plain(repo_path, *args):
    """A read-only plumbing call that reads only a ref (used to build the sandbox)."""
    done = subprocess.run(_BASE + ["-C", repo_path] + list(args), stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=_ENV,
                          timeout=config.get("GIT_TIMEOUT_S"))
    return done.returncode, done.stdout.decode("utf-8", "replace").strip()


def _sandbox(repo_path):
    """Path of the sanitized git dir for a repository, or None when one cannot be made (read-only temp)."""
    key = os.path.abspath(repo_path)
    if key in _sandboxes:
        return _sandboxes[key]
    box = None
    try:
        code, gitdir = _plain(repo_path, "rev-parse", "--absolute-git-dir")
        if code != 0 or not gitdir:
            raise GitError("not a git repository: %s" % repo_path)
        box = tempfile.mkdtemp(prefix="ee-git-")
        atexit.register(shutil.rmtree, box, True)
        init = subprocess.run(_BASE + ["init", "-q", "--bare", "--template=", "-b", "main", box],
                              stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=_ENV)
        if init.returncode != 0:
            raise OSError("git init failed")
        code, sha = _plain(repo_path, "rev-parse", "--verify", "--quiet", "main^{commit}")
        if code == 0 and re.fullmatch(r"[0-9a-f]{40}", sha):
            with open(os.path.join(box, "refs", "heads", "main"), "w") as handle:
                handle.write(sha + "\n")
        with open(os.path.join(box, "alternate-objects"), "w") as handle:
            handle.write(os.path.join(gitdir, "objects"))
        _sandboxes[key] = box
        return box
    except (OSError, subprocess.SubprocessError):
        _sandboxes[key] = None
        return None


def has_other_commits(repo_path):
    """True when the repository has commits but none on `main` (a branch-name problem, not an empty repo)."""
    code, out = _plain(repo_path, "rev-list", "-n", "1", "--all")
    return code == 0 and bool(out)


def is_sandboxed(repo_path):
    return _sandbox(repo_path) is not None


def blame_is_safe(repo_path):
    """Blame runs only inside the sandbox: outside it a repository's own textconv program could run."""
    return is_sandboxed(repo_path)


class GitError(Exception):
    """A git call failed, timed out or went over its output cap."""

    def __init__(self, message, over_cap=False):
        super().__init__(message)
        self.over_cap = over_cap


def command(repo_path, *args):
    """The full argument list of one call (also used by tests to check the hardening flags)."""
    box = _sandbox(repo_path)
    if box is not None:
        return _BASE + ["--git-dir", box] + list(args)
    return _BASE + ["-C", repo_path] + list(args)


def _call_env(repo_path):
    box = _sandbox(repo_path)
    if box is None:
        return _ENV
    with open(os.path.join(box, "alternate-objects")) as handle:
        return dict(_ENV, GIT_ALTERNATE_OBJECT_DIRECTORIES=handle.read())


def git(repo_path, *args, cap=None, timeout=None, input_bytes=None):
    """Run one git command and return stdout bytes. Raises GitError."""
    cap = config.get("GIT_OUTPUT_CAP_BYTES") if cap is None else cap
    timeout = config.get("GIT_TIMEOUT_S") if timeout is None else timeout
    try:
        cmd = command(repo_path, *args)
        proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE if input_bytes is not None else subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=_call_env(repo_path),
        )
    except OSError as exc:
        raise GitError("git could not be started: %s" % exc)
    out = bytearray()
    err = bytearray()
    state = {"over": False}

    def read_out():
        while True:
            chunk = proc.stdout.read(65536)
            if not chunk:
                return
            if len(out) + len(chunk) > cap:
                state["over"] = True
                proc.kill()
                return
            out.extend(chunk)

    def read_err():
        while True:
            chunk = proc.stderr.read(8192)
            if not chunk:
                return
            if len(err) < 4096:
                err.extend(chunk)

    def feed():
        try:
            proc.stdin.write(input_bytes)
            proc.stdin.close()
        except (OSError, ValueError):
            pass

    threads = [threading.Thread(target=read_out, daemon=True), threading.Thread(target=read_err, daemon=True)]
    if input_bytes is not None:
        threads.append(threading.Thread(target=feed, daemon=True))
    for thread in threads:
        thread.start()
    threads[0].join(timeout)
    if threads[0].is_alive():
        proc.kill()
        proc.wait()
        raise GitError("git %s timed out after %s s" % (args[0], timeout))
    for thread in threads[1:]:
        thread.join(5)
    proc.wait()
    if state["over"]:
        raise GitError("git %s output is over the %d byte cap" % (args[0], cap), over_cap=True)
    if proc.returncode != 0:
        raise GitError("git %s failed: %s" % (args[0], err.decode("utf-8", "replace").strip()[:200]))
    return bytes(out)


def head_commit(repo_path, ref="main"):
    """Full id of `ref`, or GitError (an empty repository has no main)."""
    return git(repo_path, "rev-parse", "--verify", "--quiet", ref + "^{commit}").decode("ascii").strip()


def commit_count(repo_path, ref="main"):
    return int(git(repo_path, "rev-list", "--count", ref).decode("ascii"))


def list_tree(repo_path, ref="main"):
    """Entries of the tree on `ref`: dicts with path, mode, type, sha, size (None for non-blobs).

    Sorted by path. Paths that are not valid UTF-8 are left out because they cannot be written in JSON
    (the second value counts them).
    """
    entries = []
    skipped = 0
    raw = git(repo_path, "ls-tree", "-r", "-l", "-z", ref)
    for item in raw.split(b"\0"):
        if not item:
            continue
        meta, _tab, name = item.partition(b"\t")
        parts = meta.split()
        if len(parts) < 4:
            continue
        mode, kind, sha, size = (p.decode("ascii", "replace") for p in parts[:4])
        try:
            path = name.decode("utf-8")
        except UnicodeDecodeError:
            skipped += 1
            continue
        entries.append({"path": path, "mode": mode, "type": kind, "sha": sha,
                        "size": int(size) if size.isdigit() else None})
    entries.sort(key=lambda e: e["path"])
    return entries, skipped


def read_blobs(repo_path, shas, total_cap):
    """Read blobs by id with one `cat-file --batch` process.

    Returns (dict sha -> bytes, list of shas not read because the total byte cap would be passed).
    `shas` should be unique and in a stable order; each blob is read in that order.
    """
    shas = list(shas)
    if not shas:
        return {}, []
    data = git(repo_path, "cat-file", "--batch", cap=total_cap + 64 * len(shas) + 4096,
               timeout=config.get("GIT_REPO_TIMEOUT_S"), input_bytes=("\n".join(shas) + "\n").encode("ascii"))
    blobs = {}
    pos = 0
    for sha in shas:
        end = data.find(b"\n", pos)
        if end < 0:
            break
        header = data[pos:end].split()
        if len(header) < 3 or header[1] != b"blob":
            pos = end + 1
            continue
        size = int(header[2])
        blobs[sha] = data[end + 1:end + 1 + size]
        pos = end + 1 + size + 1
    return blobs, [s for s in shas if s not in blobs]


def split_lines(blob):
    """Lines of a blob as the harness counts them: split at the byte newline only; a final empty piece is dropped."""
    lines = blob.split(b"\n")
    if lines and lines[-1] == b"":
        lines.pop()
    return lines


def log_commits(repo_path, ref, cap, numstat=True):
    """Newest-first commits of `ref`, at most `cap`. Each: hash, author name/email, author time, subject, ins, dels.

    `numstat` adds per-commit inserted/deleted line counts (binary files count 0). Renames are not followed
    so the output does not depend on rename detection.
    """
    fmt = "--format=%x01%H%x1f%an%x1f%ae%x1f%at%x1f%s"
    args = ["log", "--no-renames", "--topo-order", "-n", str(cap), fmt]
    if numstat:
        args.append("--numstat")
    args.append(ref)
    raw = git(repo_path, *args, timeout=config.get("GIT_REPO_TIMEOUT_S")).decode("utf-8", "replace")
    commits = []
    for block in raw.split("\x01")[1:]:
        head, _nl, stats = block.partition("\n")
        fields = head.split("\x1f")
        if len(fields) != 5:
            fields = (fields + [""] * 5)[:5]
        insertions = deletions = 0
        for line in stats.splitlines():
            cols = line.split("\t")
            if len(cols) >= 3 and cols[0].isdigit() and cols[1].isdigit():
                insertions += int(cols[0])
                deletions += int(cols[1])
        commits.append({
            "hash": fields[0], "author": fields[1], "email": fields[2].lower(),
            "time": int(fields[3]) if fields[3].isdigit() else 0, "subject": fields[4][:200],
            "insertions": insertions, "deletions": deletions,
        })
    return commits


def blame_lines(repo_path, path, ref="main"):
    """Surviving-line counts per commit for one file: dict commit -> lines, plus author info per commit.

    Uses `blame --porcelain`: a commit header appears once, every content line starts with a tab.
    """
    raw = git(repo_path, "blame", "--porcelain", ref, "--", path,
              timeout=config.get("GIT_TIMEOUT_S")).decode("utf-8", "replace")
    counts = {}
    authors = {}
    current = None
    for line in raw.split("\n"):
        if line.startswith("\t"):
            counts[current] = counts.get(current, 0) + 1
        elif len(line) >= 40 and all(c in "0123456789abcdef" for c in line[:40]) and (len(line) == 40 or line[40] == " "):
            current = line[:40]
        elif current is not None and line.startswith("author "):
            authors.setdefault(current, {})["name"] = line[7:]
        elif current is not None and line.startswith("author-mail "):
            authors.setdefault(current, {})["email"] = line[12:].strip("<>").lower()
    return counts, authors


def is_regular(entry):
    return entry["type"] == "blob" and entry["mode"] in _FILE_MODES
