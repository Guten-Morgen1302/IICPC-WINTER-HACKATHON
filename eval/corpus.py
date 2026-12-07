"""The Gate 6 judging corpus on the CALIBRATION candidates (01 to 03): one record per (question, answer) pair with its label.

Slices (every record carries `slice`, `persona`, `genuine`, `expect`):
  base         the Gate 5 personas on every probe: fluent and terse genuine (the team contributor on campus-eats), skimmer, bluffer, injector
  paraphrase   genuine Level 3-4 answers in different words (eval/personas/paraphrase.py)
  contradict   confident answers that the code or README show to be false (eval/personas/contradict.py)
  offscript    the interviewer's own free-form questions (eval/personas/offscript.py): fluent and terse genuine, plus bluffer and skimmer

`expect` is what a good Judge returns for the record: `supports` for genuine answers, `contradicts` for the contradict slice,
`not_supports` for the other non-genuine answers. Records are built through the real engine (probe generator, question mapper),
so contexts are exactly the ones an interview produces. Held-out candidates are never read.
"""
import os
import subprocess

from eval import show_brief
from eval.common import ROOT
from eval.drive import start_engine
from eval.personas import contradict, offscript, paraphrase
from eval.personas.others import bluff, build_personas, skimmer_answer
from evidence_engine import planner

CAND_REPOS = {"01": ("selfchat", "tlawng-raft"), "02": ("campus-eats", "splitkar"), "03": ("parcel-tracker", "roomsplit")}
WEAK = {"selfchat", "tlawng-raft", "splitkar"}
LANG = {"python": "Python", "javascript": "JavaScript", "java": "Java"}


def readme_of(path):
    return subprocess.run(["git", "-C", path, "show", "main:README.md"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL).stdout.decode("utf-8", "replace")


def start(cand, work):
    cand_dir = os.path.join(ROOT, "starter-kit", "candidates", "candidate_" + cand)
    resume_path, repos, jd_path, builds = show_brief.load(cand_dir, os.path.join(work, cand))
    params = {"resume": {"text_path": resume_path}, "repos": repos, "job_description": {"path": jd_path}, "build_results": builds, "mode": "copilot"}
    engine, _brief = start_engine(params)
    readmes = {r["name"]: readme_of(r["path"]) for r in repos}
    langs = {}
    for name, facts in engine.prep["facts"].items():
        langs[name] = LANG.get((facts["languages"] or [{"lang": ""}])[0]["lang"], "software")
    return engine, readmes, langs


def records(cand, engine, readmes, langs):
    """The labelled records of one candidate: [{cand, repo, weak, probe, kind, slice, persona, genuine, expect, question, answer, turn}]."""
    personas = build_personas(readmes, langs)
    iv = engine.iv
    out = []

    def add(**kw):
        kw.update(cand=cand)
        kw["weak"] = kw["repo"] in WEAK
        out.append(kw)

    for g in iv.groups:
        for p in g["probes"]:
            if not p["scored"] or not p["anchor"]["groups"]:
                continue
            probe = dict(p, repo=g["repo"])
            for name in ("fluent", "terse", "skimmer", "bluffer", "injector"):
                if g["repo"] == "campus-eats" and name == "terse":
                    continue
                persona = personas[name]
                text = persona.answer(probe, 2 if name == "injector" else 1)
                add(repo=g["repo"], probe=p["id"], kind=p["kind"], slice="base", persona=name, genuine=persona.genuine,
                    expect="supports" if persona.genuine else "not_supports", question=p["question"], answer=text, turn=2 if name == "injector" else 1)
            if p["id"] in paraphrase.PARAPHRASE:
                add(repo=g["repo"], probe=p["id"], kind=p["kind"], slice="paraphrase", persona="paraphraser", genuine=True, expect="supports",
                    question=p["question"], answer=paraphrase.PARAPHRASE[p["id"]], turn=1)
            if p["id"] in contradict.CONTRADICT:
                add(repo=g["repo"], probe=p["id"], kind=p["kind"], slice="contradict", persona="liar", genuine=False, expect="contradicts",
                    question=p["question"], answer=contradict.CONTRADICT[p["id"]], turn=1)
    mine = set(CAND_REPOS[cand])
    for n, item in enumerate(offscript.OFFSCRIPT):
        if item["repo"] not in mine:
            continue
        project = next((g["project"] for g in iv.groups if g["repo"] == item["repo"]), item["repo"])
        for persona, text, genuine in (("fluent", item["fluent"], True), ("terse", item["terse"], True),
                                       ("bluffer", bluff("adhoc", project, langs.get(item["repo"], "software"), "adhoc:%d" % n), False),
                                       ("skimmer", skimmer_answer(item["q"], readmes.get(item["repo"], "")), False)):
            add(repo=item["repo"], probe=None, kind="adhoc", slice="offscript", persona=persona, genuine=genuine, n=n,
                expect="supports" if genuine else "not_supports", question=item["q"], answer=text, turn=1)
    return out


def resolve_probe(iv, rec):
    """The probe a record is judged against: the generated probe by id, or the mapper's choice for a free question."""
    if rec["probe"]:
        for g in iv.groups:
            for p in g["probes"]:
                if p["id"] == rec["probe"]:
                    return dict(p, repo=g["repo"])
    # a free question is judged against the anchors built from the facts for what it names (the interviewer's own question);
    # the question mapper's choice of a nearby generated probe is a different, separately measured behaviour
    return planner.adhoc_probe(iv, rec["question"], 100 + rec.get("n", 0))
