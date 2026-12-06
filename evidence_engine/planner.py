"""Interview planner: which question next, for which project, and when to stop.

Allocation of the 10 questions (P = projects with a readable repository, in relevance order): P=1: all 10; P=2: 5 and 5;
P=3: 3 each plus one shared slot; P>=4: only the 3 most relevant are probed (3, 3, 3 plus the shared slot) and the others
are reported as NOT_PROBED. The shared slot goes to the project closest to a boundary or with a conflict. Each of the four
areas is asked at least once while the budget allows. Probes are chosen by expected information gain over uncovered cells.
Nothing here reads a clock or a model.
"""
import math
import re

from . import anchors, config, probes as probegen, sprt, textnorm

WEIGHT = probegen.LEVEL_WEIGHT
GENERIC = frozenset("""explain describe walk step steps through happen happens work works worked change changes changed would suppose which what why how
parts part project code write wrote written tell show thing things between about make made does did use used uses using look looking line
lines function method class file files module modules mean means able should could might one two three first second next last
sentences overview give short main""".split())
TAU_LEX = 0.3
_FOLLOW = {
    "decision_rationale": "Can you say more about why: what would have gone wrong, or been harder, with the more obvious way of doing it?",
    "bugfix": "Can you be more specific: which file, and what exactly did you change?",
    "first_commits": "Can you be more specific: which files did you create first, and what did each one do?",
    "default": "Can you be more specific: which file or function does that, and how does it work?",
}


def allocation(groups):
    """{'quota': {repo: n}, 'shared': k, 'probed': [repo], 'not_probed': [repo]} for the given project groups."""
    repos = [g["repo"] for g in groups if g["probes"]]
    budget = config.get("QUESTION_LIMIT")
    if not repos:
        return {"quota": {}, "shared": 0, "probed": [], "not_probed": []}
    if len(repos) == 1:
        quota = {repos[0]: budget}
    elif len(repos) == 2:
        quota = {repos[0]: budget // 2, repos[1]: budget - budget // 2}
    else:
        quota = {r: 3 for r in repos[:3]}
    return {"quota": quota, "shared": budget - sum(quota.values()), "probed": list(quota), "not_probed": repos[len(quota):]}


def used(iv, repo):
    return sum(1 for a in iv.asked_log if a["repo"] == repo)


def cells_covered(iv, repo=None):
    out = set()
    for a in iv.asked_log:
        if a["followup_of"] is None and (repo is None or a["repo"] == repo):
            out.update(iv.probe_of(a).get("cells", []))
    return out


def areas_asked(iv):
    return {iv.probe_of(a)["area"] for a in iv.asked_log if a["followup_of"] is None}


def _gain(iv, probe, covered, repo):
    total = max(1, len(iv.state_for(repo)["anchors"]) + len(probe["cells"]))
    fresh = [c for c in probe["cells"] if c not in covered]
    uncertainty = max(0.2, 1.0 - len(iv.state_for(repo)["anchors"]) / float(total + 4))
    if not probe["cells"]:
        return round(2.5 * probe["bonus"] * uncertainty, 6)
    per_cell = lambda c: WEIGHT.get(probe["level"], 2) if not c.startswith("job:") else 2
    level_weight = sum(per_cell(c) for c in fresh) + sum(per_cell(c) for c in probe["cells"] if c in covered) * config.get("COVERED_CELL_WEIGHT_PCT") / 100.0
    return round(level_weight * max(probe["lookup_resistance"], 0.15) * uncertainty * probe["bonus"], 6)


def _closeness(iv, repo):
    st = iv.state_for(repo)
    a = sprt.boundary_a(iv.low_quality(repo))
    return (0 if st["conflicts"] else 1, min(abs(a - st["sum"]), abs(st["sum"] - sprt.boundary_b())))


def budget_left(iv):
    return config.get("QUESTION_LIMIT") - len(iv.asked_log)


def project_done(iv, repo):
    """A project is done when it crossed a boundary after enough answered probes. A project that reached the Author boundary
    without a credited understanding level of 2 or more is not done while an understanding probe remains to be asked,
    because Author needs that level."""
    st = iv.state_for(repo)
    if not sprt.crossed(st, iv.low_quality(repo)):
        return False
    if st["sum"] >= sprt.boundary_a(iv.low_quality(repo)) and st["levels"].get("understanding", 0) < 2:
        asked_ids = {a["probe_id"] for a in iv.asked_log if a["followup_of"] is None}
        g = iv.group(repo)
        if any(p["id"] not in asked_ids and any(c.startswith("understanding:") and int(c.split(":")[1]) >= 2 for c in p["cells"]) for p in g["probes"]):
            return False
    return True


def choose_probe(iv, exclude_repos=()):
    """(probe, reason) for the next probe, or (None, reason) when nothing useful remains."""
    probed = [g for g in iv.groups if g["repo"] in iv.alloc["probed"]]
    open_ = [g for g in probed if g["repo"] not in exclude_repos and not project_done(iv, g["repo"])]
    if not open_:
        return None, "Every probed project has crossed an SPRT boundary after enough answered probes." if probed else "No project has a readable repository to ask about."
    remaining = []
    for g in open_:
        rem = iv.alloc["quota"][g["repo"]] - used(iv, g["repo"])
        if rem > 0:
            remaining.append((used(iv, g["repo"]) / float(iv.alloc["quota"][g["repo"]]), iv.groups.index(g), g))
    shared_left = iv.alloc["shared"] - sum(max(0, used(iv, r) - iv.alloc["quota"][r]) for r in iv.alloc["probed"])
    if remaining:
        order = [g for _r, _i, g in sorted(remaining, key=lambda t: (t[0], t[1]))]
    elif shared_left > 0:
        order = sorted(open_, key=lambda g: (_closeness(iv, g["repo"]), iv.groups.index(g)))
    else:
        return None, "The question budget of each project is spent."
    covered_all = areas_asked(iv)
    uncovered_areas = {"ownership", "understanding", "design_reasoning", "job_fit"} - covered_all
    for g in order:
        repo = g["repo"]
        asked_ids = {a["probe_id"] for a in iv.asked_log if a["followup_of"] is None}
        pool = [p for p in g["probes"] if p["id"] not in asked_ids]
        if not pool:
            continue
        covered = cells_covered(iv, repo)
        answered = iv.state_for(repo)["answered"]
        if used(iv, repo) == 0 or answered == 0:
            opener = [p for p in pool if p["kind"] in ("purpose", "own_parts", "how")]
            pool = opener or [p for p in pool if p["level"] <= 2] or pool
        elif uncovered_areas and len(uncovered_areas) >= budget_left(iv):
            reserve = [p for p in pool if p["area"] in uncovered_areas]
            pool = reserve or pool
        scored = [(_gain(iv, p, covered, repo), p) for p in pool]
        scored = [(g_, p) for g_, p in scored if g_ > 0]
        if not scored:
            continue
        scored.sort(key=lambda t: (-t[0], t[1]["id"]))
        best = scored[0][1]
        return best, best["reason"]
    return None, "Nothing useful remains to ask: every cell with a probe is covered."


def followup(iv):
    """A follow-up probe for the last recorded turn, or None. Spent from the same budget; at most FOLLOWUPS_PER_ANCHOR per
    anchor and, with two or more probed projects, FOLLOWUPS_PER_PROJECT per project."""
    if not iv.turns or budget_left(iv) <= 0 or len(iv.asked_log) != len(iv.turns):
        return None
    turn = iv.turns[-1]
    probe = turn["probe"]
    if turn["unjudged"] or not probe["anchor"]["groups"] or probe["kind"] == "claim_check" or not turn["signals"]:
        return None
    sig = turn["signals"][0]
    anchor_id = probe["anchor"]["id"]
    vague = sig["relation"] in ("absent", "off_topic") and sig["confidence_bucket"] != "high"
    st = iv.state_for(turn["repo"]) if turn["repo"] else None
    conflict = bool(st and anchor_id in st["conflicts"])
    if not (vague or conflict):
        return None
    spent = sum(1 for a in iv.asked_log if a["followup_of"] and iv.probe_of(a)["anchor"]["id"] == anchor_id)
    if spent >= config.get("FOLLOWUPS_PER_ANCHOR"):
        return None
    if len(iv.alloc["probed"]) >= 2:
        in_project = sum(1 for a in iv.asked_log if a["followup_of"] and a["repo"] == turn["repo"])
        if in_project >= config.get("FOLLOWUPS_PER_PROJECT"):
            return None
    base = probe.get("followup_of_probe") or probe
    text = _FOLLOW.get(base["anchor"]["kind"]) or _FOLLOW.get(base["kind"]) or _FOLLOW["default"]
    if base["anchor"]["kind"] not in _FOLLOW and base["kind"] == "bugfix":
        text = _FOLLOW["bugfix"]
    fu = dict(base, id="%s/f%d" % (base["id"], spent + 1), question=text, cells=[], followup_of_probe=base,
              reason="Follow-up: the last answer did not yet cover what the code shows for this question.")
    return fu


def should_stop(iv):
    """(stop, reason): the AI-only stop rule. In copilot mode a null suggestion is allowed for the same reasons."""
    if budget_left(iv) <= 0:
        return True, "The limit of %d questions is reached." % config.get("QUESTION_LIMIT")
    return False, ""


# ---- off-script questions ----------------------------------------------------------------------------------------------------------

def _norm_question(text):
    return re.sub(r"\s+", " ", text.strip().lower())


def _vocab(probe):
    stems = set()
    for g in probe["anchor"]["groups"]:
        for alt in g["alts"]:
            kind, payload = anchors._compiled(alt)
            stems.update([payload] if kind == "prefix" else payload)
    return (stems | set(textnorm.tokens(probe["question"]))) - GENERIC - textnorm.STOP


def map_question(iv, question):
    """The probe that `question` corresponds to: an exact (normalised) match, or the nearest probe by shared entities
    (identifiers) or lexical cosine >= TAU_LEX; else an ad-hoc probe built from the facts for the entities in the question."""
    qn = _norm_question(question)
    if iv.suggested and _norm_question(iv.suggested["question"]) == qn:
        return iv.suggested
    for g in iv.groups:
        for p in g["probes"]:
            if _norm_question(p["question"]) == qn:
                return p
    qtok = set(textnorm.tokens(question)) - GENERIC - textnorm.STOP
    best = None
    for g in iv.groups:
        if g["repo"] not in iv.alloc["probed"] and iv.alloc["probed"]:
            continue
        for p in g["probes"]:
            vocab = _vocab(p)
            shared = len(qtok & vocab)
            cos = shared / math.sqrt(len(qtok) * len(vocab)) if qtok and vocab else 0.0
            if shared >= 2 or cos >= TAU_LEX:
                key = (shared, round(cos, 6), p["id"])
                if best is None or key[:2] > best[0][:2] or (key[:2] == best[0][:2] and key[2] < best[0][2]):
                    best = (key, p)
    if best is not None:
        return best[1]
    return adhoc_probe(iv, question, len(iv.asked_log) + 1)


def _infer(question):
    q = question.lower()
    if re.search(r"\b(why|trade-?off|instead|alternative|chose|choose|reason)\b", q):
        return "design_reasoning", 2
    if re.search(r"\b(commit|history|bug|fix|first|started|earlier|changed)\b", q) or re.search(r"\b(did you|you wrote|your part|who wrote)\b", q):
        return "ownership", 2
    if re.search(r"\b(how|walk|step|flow|order|work)\b", q):
        return "understanding", 2
    return "understanding", 1


def adhoc_probe(iv, question, number):
    """A probe built from the facts for the identifiers in an interviewer's own question. If the question names nothing in
    any repository the probe is unanchored: the answer is recorded but not scored (never guessed)."""
    qtok = set(textnorm.tokens(question)) - GENERIC - textnorm.STOP
    best, best_score = None, 0
    for g in iv.groups:
        facts = iv.prep["facts"].get(g["repo"])
        if not facts:
            continue
        score = len(qtok & iv.vocabulary(g["repo"]))
        if score > best_score or (score == best_score and score > 0 and best is None):
            best, best_score = g, score
    area, level = _infer(question)
    pid = "p:adhoc:%d" % number
    base = {"id": pid, "repo": best["repo"] if best else None, "project": best["project"] if best else None, "area": area, "level": level,
            "kind": "adhoc", "topic": "adhoc", "question": question, "reason": "The interviewer's own question, judged against facts for the names it mentions.",
            "evidence": [], "cells": [probegen.cell(area, level)], "lookup_resistance": 1.0, "tier": 2, "scored": True, "credits": True,
            "requirement": None, "bonus": 1.0}
    groups = []
    if best is not None:
        facts = iv.prep["facts"][best["repo"]]
        path = iv.prep["repo_paths"].get(best["repo"])
        docs = set(facts["doc_tokens"])
        syms = sorted((s for s in facts["symbols"] if set(textnorm.tokens(s["name"])) & qtok and s["span"] != "decl"),
                      key=lambda s: (-len(set(textnorm.tokens(s["name"])) & qtok), s["file"], s["start"]))[:2]
        ids, evidence = {}, []
        for s in syms:
            lines = probegen._read_lines(path, s["file"]) if path else None
            if lines:
                body = "\n".join(l.decode("utf-8", "replace") for l in lines[s["start"] - 1:min(s["end"], s["start"] + 79)])
                for tok in probegen._ids(body, set(textnorm.tokens(s["name"])) | qtok, 8, docs):
                    ids[tok] = ids.get(tok, 0) + 1
            evidence.extend(s["evidence"])
        top = probegen._top(ids, 5, docs)
        if len(top) >= 3:
            groups = [anchors.group("identifier", [t], specific=True) for t in top]
            base["evidence"] = evidence[:3]
    anchor = anchors.make("a:adhoc:%d" % number, "adhoc", groups, min_cover_pct=40, topic="adhoc")
    base["anchor"] = anchor
    if not groups:
        base.update(scored=False, credits=False, cells=[])
    return base
