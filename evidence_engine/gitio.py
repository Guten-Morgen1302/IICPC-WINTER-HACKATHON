"""Read-only git access: hook-free, filter-free, capped, never executes candidate code."""
import subprocess

from . import config

_BASE = ["git", "-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=false", "-c", "safe.directory=*"]


class GitError(Exception):
    pass


def git(repo_path, *args):
    """Run one git command in a repository and return stdout bytes."""
    try:
        done = subprocess.run(
            _BASE + ["-C", repo_path] + list(args),
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            timeout=config.get("GIT_TIMEOUT_S"),
        )
    except subprocess.TimeoutExpired:
        raise GitError("git %s timed out" % args[0])
    if done.returncode != 0:
        raise GitError("git %s failed: %s" % (args[0], done.stderr.decode("utf-8", "replace").strip()[:200]))
    if len(done.stdout) > config.get("GIT_OUTPUT_CAP_BYTES"):
        raise GitError("git %s output over the cap" % args[0])
    return done.stdout


def regular_files(repo_path, ref="main"):
    """Paths of regular files on `ref`, sorted."""
    paths = []
    for entry in git(repo_path, "ls-tree", "-r", "-z", ref).split(b"\0"):
        meta, _tab, name = entry.partition(b"\t")
        if meta.split(b" ")[0] in (b"100644", b"100755"):
            try:
                paths.append(name.decode("utf-8"))
            except UnicodeDecodeError:
                pass  # cannot be written in JSON, so never cited
    return sorted(paths)


def line_count(repo_path, path, ref="main"):
    """Lines end at the byte newline only, as in the harness."""
    lines = git(repo_path, "cat-file", "blob", "%s:%s" % (ref, path)).split(b"\n")
    if lines and lines[-1] == b"":
        lines.pop()
    return len(lines)


def head_commit(repo_path, ref="main"):
    return git(repo_path, "rev-parse", ref).decode("ascii").strip()


def commit_count(repo_path, ref="main"):
    return min(int(git(repo_path, "rev-list", "--count", ref).decode("ascii")), config.get("COMMIT_CAP"))
