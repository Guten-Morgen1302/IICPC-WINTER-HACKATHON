"""Test helpers: build real git repositories (normal commits and `fast-import` for large ones)."""
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (ROOT, os.path.join(ROOT, "starter-kit")):
    if p not in sys.path:
        sys.path.insert(0, p)

BASE_ENV = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
BASE_ENV.update({"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"})


def run(cwd, *args, env=None, input_bytes=None):
    merged = dict(BASE_ENV, **(env or {}))
    done = subprocess.run(["git"] + list(args), cwd=cwd, env=merged, input=input_bytes,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if done.returncode != 0:
        raise RuntimeError("git %s failed: %s" % (args, done.stderr.decode("utf-8", "replace")))
    return done.stdout


def make_repo(path, commits):
    """Create a repo at `path` on branch main. `commits`: list of dicts with files {relpath: str|bytes|None (delete)},
    author 'Name <email>', date ISO string, message."""
    os.makedirs(path, exist_ok=True)
    run(path, "init", "-q", "-b", "main")
    for number, c in enumerate(commits):
        for rel, content in c["files"].items():
            full = os.path.join(path, rel)
            if content is None:
                if os.path.exists(full):
                    os.remove(full)
                continue
            os.makedirs(os.path.dirname(full) or path, exist_ok=True)
            with open(full, "wb") as handle:
                handle.write(content if isinstance(content, bytes) else content.encode("utf-8"))
        name, _, email = c.get("author", "Dev One <dev1@example.com>").partition(" <")
        email = email.rstrip(">")
        date = c.get("date", "2026-01-%02dT10:00:00Z" % (number + 1))
        env = {"GIT_AUTHOR_NAME": name, "GIT_AUTHOR_EMAIL": email, "GIT_AUTHOR_DATE": date,
               "GIT_COMMITTER_NAME": name, "GIT_COMMITTER_EMAIL": email, "GIT_COMMITTER_DATE": date}
        run(path, "add", "-A", env=env)
        run(path, "commit", "-q", "--allow-empty", "-m", c.get("message", "commit %d" % number), env=env)
    return path


def fast_import_commits(path, count, files_each=1):
    """A repo with `count` tiny commits made by `git fast-import` (fast enough for 50,000)."""
    os.makedirs(path, exist_ok=True)
    run(path, "init", "-q", "-b", "main")
    out = []
    for i in range(1, count + 1):
        data = b"line %d\n" % i
        out.append(b"commit refs/heads/main\nmark :%d\ncommitter Bot <bot@example.com> %d +0000\ndata 3\nc%d\n"
                   % (i, 1700000000 + i, i % 10))
        if i > 1:
            out.append(b"from :%d\n" % (i - 1))
        out.append(b"M 100644 inline f.txt\ndata %d\n%s\n" % (len(data), data))
    run(path, "fast-import", "--quiet", input_bytes=b"".join(out))
    run(path, "checkout", "-q", "-f", "main")
    return path


def fast_import_files(path, files, message="import", when=1700000000):
    """A one-commit repo with raw byte paths (allows non-UTF-8 names, symlinks 'L:', submodules 'S:')."""
    os.makedirs(path, exist_ok=True)
    run(path, "init", "-q", "-b", "main")
    out = [b"commit refs/heads/main\ncommitter Bot <bot@example.com> %d +0000\ndata %d\n%s\n"
           % (when, len(message), message.encode())]
    for name, content in files:
        if isinstance(content, tuple) and content[0] == "symlink":
            out.append(b"M 120000 inline " + name + b"\ndata %d\n%s\n" % (len(content[1]), content[1]))
        elif isinstance(content, tuple) and content[0] == "submodule":
            out.append(b"M 160000 " + content[1] + b" " + name + b"\n")
        else:
            out.append(b"M 100644 inline " + name + b"\ndata %d\n%s\n" % (len(content), content))
    run(path, "fast-import", "--quiet", input_bytes=b"".join(out))
    return path
