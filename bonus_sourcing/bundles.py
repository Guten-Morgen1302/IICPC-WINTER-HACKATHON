"""Write a sourced candidate as a folder in the starter kit's candidate format, so the offline engine can interview them.

Nothing is run: repositories are cloned (public https git) into bundles and never built or executed, so each repository gets a
placeholder build result (status failure, log says "not built"). The engine only cites a failed build and never treats it as proof
of fakery. The resume is made from public repository facts only (handle, repository names, descriptions, languages); there is no
name, email or contact detail in it. Sized to stay small: a repository over MAX_REPO_KB is skipped.
"""
import json
import os
import re
import subprocess
import tempfile

MAX_REPO_KB = 30000


def _slug(name):
    s = re.sub(r"[^a-z0-9-]+", "-", name.lower()).strip("-")
    return s or "repo"


def _mini_pdf(lines):
    """A minimal valid one-page PDF holding `lines` as text (the harness only checks the %PDF- header; the text file is what is read)."""
    esc = lambda t: t.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    body = "BT /F1 10 Tf 40 760 Td 12 TL " + " ".join("(%s) Tj T*" % esc(l[:90]) for l in lines[:55]) + " ET"
    objs = ["<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
            "<< /Length %d >>\nstream\n%s\nendstream" % (len(body), body), "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, offsets = "%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offsets.append(len(out.encode("latin-1", "replace")))
        out += "%d 0 obj\n%s\nendobj\n" % (i, o)
    xref = len(out.encode("latin-1", "replace"))
    out += "xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1) + "".join("%010d 00000 n \n" % o for o in offsets)
    out += "trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref)
    return out.encode("latin-1", "replace")


def _git(args, cwd=None):
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GIT_CONFIG_NOSYSTEM="1")
    return subprocess.run(["git"] + args, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=180)


def make_bundle(url, dest_bundle):
    """Clone `url` bare, make `main` the branch, write a one-branch bundle. Returns True on success."""
    work = tempfile.mkdtemp(prefix="sourcing-clone-")
    bare = os.path.join(work, "r.git")
    if _git(["clone", "--bare", "--quiet", url, bare]).returncode != 0:
        return False
    head = _git(["symbolic-ref", "--short", "HEAD"], cwd=bare).stdout.decode().strip()
    if head and head != "main":
        if _git(["branch", "-m", head, "main"], cwd=bare).returncode != 0:
            return False
    return _git(["bundle", "create", os.path.abspath(dest_bundle), "HEAD", "main"], cwd=bare).returncode == 0


def write_candidate(folder, cand, jd_text, repo_meta, clone_url=lambda full: "https://github.com/%s.git" % full):
    """Create `folder` (candidate.json, resume.txt/.pdf, job_description.md, repos/, build_results/). repo_meta: {full_name: {description, language, size, html_url}}."""
    os.makedirs(os.path.join(folder, "repos"), exist_ok=True)
    repos, builds, projects = [], [], []
    for full in cand["repos_checked"]:
        meta = repo_meta.get(full, {})
        if meta.get("size", 0) > MAX_REPO_KB:
            continue
        name = _slug(full.split("/")[1])
        if name in [r["name"] for r in repos]:
            continue
        if not make_bundle(clone_url(full), os.path.join(folder, "repos", name + ".bundle")):
            continue
        repos.append({"name": name, "url": meta.get("html_url") or "https://github.com/" + full, "bundle": "repos/%s.bundle" % name})
        logdir = os.path.join(folder, "build_results", name)
        os.makedirs(logdir, exist_ok=True)
        with open(os.path.join(logdir, "build.log"), "w", encoding="utf-8", newline="\n") as handle:
            handle.write("NOT BUILT. The sourcing pipeline never builds or runs a candidate's code; this is a placeholder, not a build failure of the repository.\n")
        builds.append({"repo": name, "status": "failure", "environment": "none (not built)", "build_command": "not run", "build_exit_code": 1,
                       "build_log": "build_results/%s/build.log" % name, "run_command": None, "run_exit_code": None, "run_output": None})
        projects.append((meta.get("html_url") or full, name, meta.get("description") or "", meta.get("language") or ""))
    lines = [cand["login"], cand["profile_url"] or "", "", "SKILLS", "Languages: " + ", ".join(sorted({p[3] for p in projects if p[3]})), "", "PROJECTS"]
    for url, name, desc, lang in projects:
        lines += ["%s (%s)" % (name, url), "- " + (desc[:160] or "Public repository."), ""]
    text = "\n".join(lines) + "\n"
    with open(os.path.join(folder, "resume.txt"), "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    with open(os.path.join(folder, "resume.pdf"), "wb") as handle:
        handle.write(_mini_pdf(lines))
    with open(os.path.join(folder, "job_description.md"), "w", encoding="utf-8", newline="\n") as handle:
        handle.write(jd_text)
    meta_json = {"id": "src-" + _slug(cand["login"]), "resume": {"pdf": "resume.pdf", "text": "resume.txt"}, "job_description": "job_description.md",
                 "repos": repos, "build_results": builds}
    with open(os.path.join(folder, "candidate.json"), "w", encoding="utf-8", newline="\n") as handle:
        json.dump(meta_json, handle, indent=2)
    return meta_json
