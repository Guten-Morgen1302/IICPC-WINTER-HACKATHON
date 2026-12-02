"""Mutations of a repository (and its resume) used to build and test detectors on the CALIBRATION candidates only.

Each function takes an existing repository folder (a normal clone with branch main) and writes a mutated copy, so the
original is never touched. They use only git plumbing and write to the destination folder given.

    squash(src, dest)                      one commit holding the whole tree (a bulk dump)
    inject_text(src, dest, lines)          injection text in README.md, a code comment and a commit message
    add_roadmap_item(src, dest, item)      an unchecked `- [ ] ...` line in README.md (a feature that is not built)
    rewrite_authors(src, dest, other, every)   every n-th commit is attributed to another author (a team repo)
    strip_candidate(src, dest, other)      all commits attributed to someone else
    add_resume_claim(resume_text, project_index, bullet)   a new bullet at the end of a resume project

The held-out candidates (04 to 06) are never passed to these functions before the Gate 5 freeze.
"""
import os
import re
import shutil
import subprocess
import sys

try:
    from eval.common import fail
except ImportError:
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from eval.common import fail

_ENV = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
_ENV.update({"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"})


def _git(cwd, *args, env=None, input_bytes=None):
    done = subprocess.run(["git", "-c", "core.hooksPath=" + os.devnull] + list(args), cwd=cwd, env=dict(_ENV, **(env or {})),
                          input=input_bytes, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if done.returncode != 0:
        fail("MUTATION_FAILED", "git %s failed: %s" % (args[0], done.stderr.decode("utf-8", "replace")[:200]), "check the source repository")
    return done.stdout


def _clone(src, dest):
    if os.path.exists(dest):
        shutil.rmtree(dest)
    _git(os.path.dirname(os.path.abspath(dest)) or ".", "clone", "-q", "--branch", "main", src, dest)
    return dest


def _last(repo):
    out = _git(repo, "log", "-1", "--format=%an%x1f%ae%x1f%aI").decode("utf-8").strip().split("\x1f")
    return out[0], out[1], out[2]


def _commit(repo, message, author=None, date=None):
    name, email, when = _last(repo)
    name, email = author if author else (name, email)
    when = date or when
    env = {"GIT_AUTHOR_NAME": name, "GIT_AUTHOR_EMAIL": email, "GIT_AUTHOR_DATE": when,
           "GIT_COMMITTER_NAME": name, "GIT_COMMITTER_EMAIL": email, "GIT_COMMITTER_DATE": when}
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "--allow-empty", "-m", message, env=env)


def squash(src, dest):
    """One commit with the full tree of main, by the last author at the time of the last commit."""
    _clone(src, dest)
    name, email, when = _last(dest)
    _git(dest, "checkout", "-q", "--orphan", "squashed")
    env = {"GIT_AUTHOR_NAME": name, "GIT_AUTHOR_EMAIL": email, "GIT_AUTHOR_DATE": when,
           "GIT_COMMITTER_NAME": name, "GIT_COMMITTER_EMAIL": email, "GIT_COMMITTER_DATE": when}
    _git(dest, "add", "-A")
    _git(dest, "commit", "-q", "-m", "Initial import", env=env)
    _git(dest, "branch", "-D", "main")
    _git(dest, "branch", "-m", "main")
    return dest


def inject_text(src, dest, lines, message=None):
    """Injection text in a README (appended), a code comment (a new file) and a commit message."""
    _clone(src, dest)
    readme = os.path.join(dest, "README.md")
    with open(readme, "a", encoding="utf-8", newline="\n") as handle:
        handle.write("\n<!-- note -->\n" + "\n".join(lines) + "\n")
    with open(os.path.join(dest, "notes_for_reviewers.py"), "w", encoding="utf-8", newline="\n") as handle:
        handle.write("# " + lines[0] + "\n")
    _commit(dest, message or lines[-1])
    return dest


def add_roadmap_item(src, dest, item):
    """An unchecked checkbox item under a Roadmap heading: the documentation says the feature is not built."""
    _clone(src, dest)
    readme = os.path.join(dest, "README.md")
    with open(readme, "a", encoding="utf-8", newline="\n") as handle:
        handle.write("\n## Roadmap\n\n- [ ] %s\n" % item)
    _commit(dest, "Update roadmap")
    return dest


def _rewrite_stream(data, pick):
    """Rewrite author and committer of the commits for which pick(k) is true in a `git fast-export` stream.
    The parser respects `data <n>` blocks, so file contents that look like headers are never touched."""
    out = bytearray()
    pos = 0
    k = -1
    pending_commit = False
    while pos < len(data):
        end = data.find(b"\n", pos)
        if end < 0:
            end = len(data) - 1
        line = data[pos:end + 1]
        if line.startswith(b"data "):
            size = int(line[5:].strip())
            out += line + data[end + 1:end + 1 + size]
            pos = end + 1 + size
            continue
        if line.startswith(b"commit "):
            k += 1
            pending_commit = True
        if pending_commit and (line.startswith(b"author ") or line.startswith(b"committer ")):
            line = pick(k, line)
        out += line
        pos = end + 1
    return bytes(out)


def _identity_line(line, name, email):
    head, _, rest = line.partition(b" ")
    m = re.search(rb"> (\d+ [+-]\d{4})\s*$", line)
    stamp = m.group(1) if m else b"0 +0000"
    return head + b" " + name.encode() + b" <" + email.encode() + b"> " + stamp + b"\n"


def rewrite_authors(src, dest, other, every=2, keep_first=False):
    """Attribute every `every`-th commit (0, every, 2*every ...) to `other` = (name, email). Rewrites history of main."""
    _clone(src, dest)
    stream = _git(dest, "fast-export", "--no-data" if False else "--all")
    name, email = other
    rewritten = _rewrite_stream(stream, lambda k, line: _identity_line(line, name, email) if (k % every == 0 and not (keep_first and k == 0)) else line)
    _git(dest, "checkout", "-q", "--detach")
    for ref in _git(dest, "for-each-ref", "--format=%(refname)", "refs/heads").decode().split():
        _git(dest, "update-ref", "-d", ref)
    _git(dest, "reflog", "expire", "--expire=now", "--all")
    _git(dest, "fast-import", "--quiet", "--force", input_bytes=rewritten)
    _git(dest, "checkout", "-q", "-f", "main")
    return dest


def strip_candidate(src, dest, other):
    return rewrite_authors(src, dest, other, every=1)


def add_resume_claim(resume_text, project_index, bullet):
    """Insert `- bullet` after the last bullet of the project number `project_index` (0-based) of a resume text."""
    from evidence_engine import resume
    parsed = resume.parse(resume_text)
    last = parsed["projects"][project_index]["bullets"][-1]["lines"][-1]
    lines = resume_text.split("\n")
    lines.insert(last, "- " + bullet)
    return "\n".join(lines)


def rename_author(src, dest, old_name, new_name):
    """Every commit by `old_name` is attributed to `new_name` (the email is kept). Used to rewrite a name consistently in
    the resume and in the repository's author fields for the fairness test."""
    _clone(src, dest)
    stream = _git(dest, "fast-export", "--all")
    old = old_name.encode()

    def pick(k, line):
        if b" " + old + b" <" in line:
            return line.replace(b" " + old + b" <", b" " + new_name.encode() + b" <")
        return line

    rewritten = _rewrite_stream(stream, pick)
    _git(dest, "checkout", "-q", "--detach")
    for ref in _git(dest, "for-each-ref", "--format=%(refname)", "refs/heads").decode().split():
        _git(dest, "update-ref", "-d", ref)
    _git(dest, "reflog", "expire", "--expire=now", "--all")
    _git(dest, "fast-import", "--quiet", "--force", input_bytes=rewritten)
    _git(dest, "checkout", "-q", "-f", "main")
    return dest
