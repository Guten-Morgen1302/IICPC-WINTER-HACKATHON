"""Interview state: probes, asked questions, judged turns, and everything derived from them (notes, feedback, report).

The state is a plain log (`asked_log`, `turns`). Observations, SPRT sums, levels and verdicts are recomputed from that log by the
pure functions in sprt.py, so the same log always gives the same report (no hidden accumulators, no clock).
"""
from . import claims, config, judge as judgemod, planner, probes as probegen, sprt, textnorm
from .ingest import first_words

AREAS = ("ownership", "understanding", "design_reasoning", "job_fit")
LEVEL_LABEL = {1: "what", 2: "how", 3: "why", 4: "extend"}


class Interview(object):
    def __init__(self, prep, registry, mode, judge=None, banned_words=()):
        self.prep, self.registry, self.mode = prep, registry, mode
        self.judge = judge or judgemod.SafeJudge()
        self.groups = probegen.generate(prep, registry, banned_words)
        self.alloc = planner.allocation(self.groups)
        self.probe_by_id = {p["id"]: p for g in self.groups for p in g["probes"]}
        self.asked_log, self.turns = [], []
        self.pending = None
        self.suggested = None
        self.codes = []
        self.watchdog_fires = 0
        self._vocab, self._states = {}, {}

    # ---- lookups used by the planner -----------------------------------------------------------------------------------
    def probe_of(self, entry):
        return entry["probe"]

    def group(self, repo):
        return next((g for g in self.groups if g["repo"] == repo), None)

    def low_quality(self, repo):
        g = self.group(repo)
        return bool(g and g["quality"]["low"])

    def vocabulary(self, repo):
        if repo not in self._vocab:
            facts = self.prep["facts"].get(repo) or {}
            vocab = set()
            for f in facts.get("files", []):
                vocab.update(textnorm.tokens(f["path"].rsplit(".", 1)[0].replace("/", " ")))
            for s in facts.get("symbols", []):
                vocab.update(textnorm.tokens(s["name"]))
            self._vocab[repo] = vocab - planner.GENERIC - textnorm.STOP
        return self._vocab[repo]

    def signals_of(self, repo):
        return [s for s in self.prep["signals"] if s["repo"] == repo]

    def observations(self, repo):
        out = []
        for t in self.turns:
            if t["repo"] != repo or t["unjudged"]:
                continue
            p = t["probe"]
            base = p.get("followup_of_probe") or p
            for s in t["signals"]:
                out.append({"turn": t["n"], "probe_id": base["id"], "anchor_id": s["anchor_id"], "area": base["area"], "level": base["level"],
                            "level_hint": s["level_hint"], "kind": base["kind"], "topic": base["topic"], "cells": list(base["cells"]), "relation": s["relation"],
                            "bucket": s["confidence_bucket"], "scored": base["scored"], "credits": base["credits"],
                            "requirement": base["requirement"], "followup": bool(p.get("followup_of_probe"))})
        return out

    def state_for(self, repo):
        key = (repo, len(self.turns), len(self.asked_log))
        if key not in self._states:
            self._states[key] = sprt.project_state(self.observations(repo), self.signals_of(repo))
        return self._states[key]

    def verdicts(self):
        out = {}
        for g in self.groups:
            repo = g["repo"]
            inj = any(t["flagged"] for t in self.turns if t["repo"] == repo)
            out[repo] = sprt.project_verdict(self.state_for(repo), self.signals_of(repo), self.low_quality(repo), inj)
            if repo not in self.alloc["probed"]:
                out[repo] = {"verdict": "Inconclusive", "reasons": ["NOT_PROBED: only the 3 most relevant projects are probed"], "structural": False,
                             "a": sprt.boundary_a(False), "b": sprt.boundary_b()}
        return out

    # ---- suggest / asked -------------------------------------------------------------------------------------------------------
    def suggest_plan(self):
        """(reply, probe). Pure: the caller records `probe` as the current suggestion (see Engine, under the lock)."""
        if planner.budget_left(self) <= 0:
            return {"question": None, "reason": "The limit of %d questions is reached." % config.get("QUESTION_LIMIT")}, None
        probe = planner.followup(self)
        reason = None
        if probe is None:
            probe, reason = planner.choose_probe(self)
        if probe is None:
            return {"question": None, "reason": reason}, None
        base = probe.get("followup_of_probe") or probe
        evidence, _unknown = self.registry.resolve(base["evidence"][:config.get("STATEMENT_EVIDENCE_CAP")])
        out = {"question": probe["question"], "reason": probe["reason"], "area": base["area"], "project": base["project"]}
        if evidence:
            out["evidence"] = evidence
        return out, probe

    def plan_asked(self, question):
        """The log entry for a question that was actually asked, or None past the budget (defensive, nothing is counted)."""
        if planner.budget_left(self) <= 0:
            return None
        probe = planner.map_question(self, question)
        base = probe.get("followup_of_probe") or probe
        return {"n": len(self.asked_log) + 1, "probe_id": probe["id"], "repo": probe.get("repo"),
                "followup_of": base["id"] if probe.get("followup_of_probe") else None, "probe": probe, "question": question}

    def commit_asked(self, entry):
        entry["n"] = len(self.asked_log) + 1
        self.asked_log.append(entry)
        self.pending = entry

    def minimal_asked(self, question):
        """A counted but unanchored entry, used when mapping did not finish in time."""
        probe = {"id": "p:unmapped:%d" % (len(self.asked_log) + 1), "repo": None, "project": None, "area": "understanding", "level": 1, "kind": "adhoc",
                 "topic": "adhoc", "question": question, "reason": "Not mapped in time.", "evidence": [], "cells": [], "lookup_resistance": 1.0,
                 "tier": 2, "scored": False, "credits": False, "requirement": None, "bonus": 1.0,
                 "anchor": {"id": "a:unmapped", "kind": "adhoc", "groups": [], "order": False, "topic": "adhoc", "min_cover_pct": 50}}
        return {"n": len(self.asked_log) + 1, "probe_id": probe["id"], "repo": None, "followup_of": None, "probe": probe, "question": question}

    # ---- record ----------------------------------------------------------------------------------------------------------------
    def _fact_texts(self, probe):
        out = []
        for i in probe["evidence"][:6]:
            text = self.registry.text(i)
            if text is None:
                item = self.registry.evidence(i) or {}
                text = ("commit %s" % item.get("commit", "")[:10]) if item.get("type") == "commit" else item.get("quote", item.get("type", ""))
            out.append({"id": i, "text": text})
        return out

    def prepare_turn(self, answer, time_left=None):
        """Judge one answer against the question actually asked. Does not change the interview log (see commit)."""
        n = len(self.turns) + 1
        entry = self.pending
        probe = entry["probe"] if entry else None
        q = judgemod.quarantine(answer)
        spans = []
        for start, end, piece in q["clean"]:
            sid = self.registry.quote("answer", piece, answer, turn=n)
            if sid:
                spans.append({"id": sid, "text": piece})
        flagged = []
        for f in q["flagged"]:
            fid = self.registry.quote("answer", f["text"], answer, turn=n)
            flagged.append({"id": fid, "patterns": f["patterns"]})
        turn = {"n": n, "probe": probe, "repo": probe.get("repo") if probe else None, "question": entry["question"] if entry else None,
                "answer": answer, "spans": spans, "flagged": flagged, "signals": [], "judge": "none", "codes": [], "unjudged": False,
                "truncated": q["truncated"], "pending_entry": entry}
        if probe is None:
            turn["unjudged"] = True
            turn["codes"] = []
            return turn
        if not probe["anchor"]["groups"]:
            turn["unjudged"] = True                        # unanchored question: recorded and cited in notes, never scored
            return turn
        ctx = {"question": turn["question"], "probe": {k: probe[k] for k in ("id", "area", "level", "kind", "topic")},
               "anchors": [probe["anchor"]], "answer_spans": spans, "facts": self._fact_texts(probe),
               "lookup": (self.prep["facts"].get(probe.get("repo")) or {}).get("doc_sentences", []),
               "history_ids": [i for i in probe["evidence"] if i.startswith("commit:")]}
        base_probe = probe.get("followup_of_probe") or probe
        if base_probe["kind"] in claims.CONTRADICTABLE_KINDS and spans:
            found = claims.answer_tech_contradictions([sp["text"] for sp in spans], self.prep["facts"].get(probe.get("repo")))
            if found:
                ctx["tech_contradictions"] = [{"tech": f["tech"], "span_id": spans[f["span_index"]]["id"]} for f in found]
                for f in found:
                    for ev in f["evidence"]:
                        if ev not in [x["id"] for x in ctx["facts"]]:
                            ctx["facts"].append({"id": ev, "text": "the project's own language (fact base)"})
        signals, hint, codes, used = self.judge.assess(ctx, time_left)
        turn.update(signals=signals, codes=codes, judge=used, follow_up_hint=hint)
        if not signals:
            turn["unjudged"] = True
        return turn

    def commit(self, turn):
        entry = turn.pop("pending_entry", None)
        self.turns.append(turn)
        self.pending = None
        for c in turn["codes"]:
            if c not in self.codes:
                self.codes.append(c)

    def mark_unjudged(self, answer, code):
        """Record an answer that could not be judged in time: the turn exists (notes cite it) but moves no sum."""
        n = len(self.turns) + 1
        entry = self.pending
        probe = entry["probe"] if entry else None
        words, quote = first_words(answer)
        spans = []
        if quote:
            sid = self.registry.quote("answer", quote, answer, turn=n)
            if sid:
                spans.append({"id": sid, "text": quote})
        turn = {"n": n, "probe": probe, "repo": probe.get("repo") if probe else None, "question": entry["question"] if entry else None,
                "answer": answer, "spans": spans, "flagged": [], "signals": [], "judge": "none", "codes": [code], "unjudged": True,
                "truncated": False, "pending_entry": entry}
        self.commit(turn)
        return turn

    def feedback(self, turn):
        probe = turn["probe"]
        words, _quote = first_words(turn["answer"])
        evidence_ids = [s["id"] for s in turn["spans"][:1]]
        if probe is None:
            return {"assessment": "No question is pending, so this answer is recorded but not scored.", "follow_up": None,
                    "evidence": self.registry.resolve(evidence_ids)[0]} if evidence_ids else {"assessment": "No question is pending, so this answer is recorded but not scored.", "follow_up": None}
        base = probe.get("followup_of_probe") or probe
        tag = "%s, %s level %d" % (base["kind"].replace("_", " "), base["area"].replace("_", " "), base["level"])
        notes = []
        if turn["flagged"]:
            notes.append("Injection-like text in the answer (%d sentence(s)) was set aside and carries no weight." % len(turn["flagged"]))
        if turn["codes"]:
            notes.append("Recorded: %s." % ", ".join(turn["codes"]))
        if turn["unjudged"] and not turn["signals"]:
            text = ("This answer was recorded but could not be scored (%s)." % ("no anchored question" if not probe["anchor"]["groups"] else "judging failed")) if not turn["codes"] \
                else "This answer was recorded but not scored because judging did not finish in time."
            assessment = text
        else:
            s = turn["signals"][0]
            judged = "Judged against the question actually asked (%s)." % tag
            verdict = {"supports": "The answer supports it (%s confidence): it names what the code shows." % s["confidence_bucket"],
                       "contradicts": "The answer contradicts what the repository shows (%s confidence)." % s["confidence_bucket"],
                       "absent": "The answer does not yet cover what the code or history shows for this question.",
                       "off_topic": "The answer does not address the question."}[s["relation"]]
            if not base["scored"]:
                verdict += " This question is a clarification and carries no weight."
            assessment = "%s %s" % (judged, verdict)
            evidence_ids = s["cited_answer_span_ids"][:1] or evidence_ids
        assessment = " ".join([assessment] + notes)
        fu = planner.followup(self)
        out = {"assessment": assessment, "follow_up": fu["question"] if fu else None}
        ev_ids = evidence_ids + [i for i in base["evidence"][:2]]
        evidence, _u = self.registry.resolve(ev_ids)
        if evidence:
            out["evidence"] = evidence
        return out

    # ---- notes --------------------------------------------------------------------------------------------------------------------
    def _answer_ids(self, turn, signal=None):
        ids = list(signal["cited_answer_span_ids"]) if signal else []
        return ids or [s["id"] for s in turn["spans"][:1]]

    def _cell_outcomes(self):
        out = {}
        for t in self.turns:
            if t["unjudged"] or not t["signals"]:
                continue
            base = t["probe"].get("followup_of_probe") or t["probe"]
            rel = t["signals"][0]["relation"]
            for c in base["cells"]:
                cur = out.setdefault(c, {"supports": None, "contradicts": None, "missed": None})
                slot = "missed" if rel in ("absent", "off_topic") else rel
                if cur[slot] is None:
                    cur[slot] = (t, base)
        return out

    def notes(self):
        verified, contradicted, unclear = [], [], list(self.prep["notes"]["unclear"])
        reachable = {c for p in self.probe_by_id.values() for c in p["cells"]}
        for t in self.turns:
            base = (t["probe"].get("followup_of_probe") or t["probe"]) if t["probe"] else None
            for f in t["flagged"]:
                ev, _ = self.registry.resolve([f["id"]] if f["id"] else [])
                unclear.append({"text": "[injection] turn %d: the answer contained injection-like text (%s); it was set aside and carries zero weight." % (t["n"], ", ".join(f["patterns"])), "evidence": ev})
            for code in t["codes"]:
                ev, _ = self.registry.resolve(self._answer_ids(t))
                unclear.append({"text": "[code] turn %d: %s%s." % (t["n"], code, " (the lexical Judge was used for this turn)" if code.startswith("JUDGE_") else " (the answer was recorded but not judged)"), "evidence": ev})
            if t["unjudged"] and not t["signals"] and base is not None and base["anchor"]["groups"]:
                ev, _ = self.registry.resolve(self._answer_ids(t))
                unclear.append({"text": "[unjudged] turn %d: the answer to a %s question was not scored." % (t["n"], base["kind"]), "evidence": ev})
            if t["signals"] and base is not None:
                s = t["signals"][0]
                ev_ids = self._answer_ids(t, s) + base["evidence"][:2]
                ev, _ = self.registry.resolve(ev_ids)
                name = "%s (%s level %d)" % (base["kind"].replace("_", " "), base["area"].replace("_", " "), base["level"])
                if base["kind"] == "claim_check":
                    unclear.append({"text": "[claim] turn %d: the candidate answered a question about a claim the repository does not support; no weight, the claim stays flagged." % t["n"], "evidence": ev})
                elif s["relation"] == "supports":
                    verified.append({"text": "[answer] turn %d: the answer supports the %s probe on %s." % (t["n"], name, base["project"]), "evidence": ev})
                elif s["relation"] == "contradicts":
                    contradicted.append({"text": "[answer] turn %d: the answer contradicts the repository on the %s probe for %s." % (t["n"], name, base["project"]), "evidence": ev})
                else:
                    ev_missed, _ = self.registry.resolve(self._answer_ids(t, s))
                    unclear.append({"text": "[answer] turn %d: the %s probe for %s was not answered (%s)." % (t["n"], name, base["project"], s["relation"]), "evidence": ev_missed})
        for g in self.groups:
            st = self.state_for(g["repo"])
            for anchor_id in st["conflicts"]:
                turns = [t for t in self.turns if t["signals"] and t["signals"][0]["anchor_id"] == anchor_id]
                ev, _ = self.registry.resolve([i for t in turns for i in self._answer_ids(t, t["signals"][0])][:3])
                unclear.append({"text": "[conflict] %s: answers on one anchor point in opposite directions; it contributes 0 and one follow-up is allowed if budget remains." % g["project"], "evidence": ev})
        outcomes = self._cell_outcomes()
        for area in config.SKILL_AREAS:
            for level in config.LEVELS:
                key = probegen.cell(area, level)
                self._cell_note(key, "%s level %d" % (area, level), outcomes.get(key), key in reachable, verified, contradicted, unclear)
        for i, req in enumerate(self.prep["requirements"]):
            key = probegen.job_cell(i)
            self._cell_note(key, "job requirement", outcomes.get(key), key in reachable, verified, contradicted, unclear, suffix=req["text"])
        return {"verified": verified, "contradicted": contradicted, "unclear": unclear}

    def _cell_note(self, key, label, outcome, reachable, verified, contradicted, unclear, suffix=None):
        tail = (" " + suffix) if suffix else ""
        if outcome and outcome["supports"]:
            t, base = outcome["supports"]
            ev, _ = self.registry.resolve(self._answer_ids(t, t["signals"][0]) + base["evidence"][:2])
            verified.append({"text": "[coverage] %s: covered-supported (turn %d).%s" % (label, t["n"], tail), "evidence": ev})
        elif outcome and outcome["contradicts"]:
            t, base = outcome["contradicts"]
            ev, _ = self.registry.resolve(self._answer_ids(t, t["signals"][0]) + base["evidence"][:2])
            contradicted.append({"text": "[coverage] %s: covered-contradicted (turn %d).%s" % (label, t["n"], tail), "evidence": ev})
        elif outcome and outcome["missed"]:
            t, base = outcome["missed"]
            ev, _ = self.registry.resolve(self._answer_ids(t, t["signals"][0]))
            unclear.append({"text": "[coverage] %s: covered-missed (turn %d, the answer did not support it; the level is not credited).%s" % (label, t["n"], tail), "evidence": ev})
        else:
            why = "no answered question targeted it" if reachable else "no probe can be grounded for it in these repositories"
            unclear.append({"text": "[coverage] %s: uncovered, %s.%s" % (label, why, tail), "evidence": []})

    # ---- report --------------------------------------------------------------------------------------------------------------------
    def _supporting(self, repo=None, area=None, requirement=None):
        """The turn and signal that earned the highest credited level for an area (or for a job requirement)."""
        best = None
        for t in self.turns:
            if t["unjudged"] or not t["signals"] or (repo is not None and t["repo"] != repo):
                continue
            base = t["probe"].get("followup_of_probe") or t["probe"]
            s = t["signals"][0]
            if s["relation"] != "supports" or not base["credits"]:
                continue
            for key in base["cells"]:
                kind, _, rest = key.partition(":")
                if requirement is not None:
                    if kind != "job" or int(rest) != requirement:
                        continue
                    lvl = base["level"]
                elif kind != area:
                    continue
                else:
                    lvl = int(rest)
                if s["level_hint"] is not None:
                    lvl = min(lvl, s["level_hint"])
                if best is None or lvl > best[0]:
                    best = (lvl, t, base, s)
        return best

    def _evidence_for(self, found):
        if not found:
            return []
        _lvl, t, base, s = found
        ev, _ = self.registry.resolve(self._answer_ids(t, s) + base["evidence"][:2])
        return ev

    def report(self):
        verdicts = self.verdicts()
        top = sprt.overall_verdict(v["verdict"] for v in verdicts.values()) if self.groups else "Inconclusive"
        states = {g["repo"]: self.state_for(g["repo"]) for g in self.groups}
        judged = [t for t in self.turns if not t["unjudged"] and t["signals"]]
        judged_areas = {(t["probe"].get("followup_of_probe") or t["probe"])["area"] for t in judged if (t["probe"].get("followup_of_probe") or t["probe"])["credits"]}
        levels = {}
        for a in config.SKILL_AREAS:
            best = max((st["levels"].get(a, 0) for st in states.values()), default=0)
            levels[a] = best
        answered_by_area = {a: sum(1 for t in judged if (t["probe"].get("followup_of_probe") or t["probe"])["area"] == a) for a in AREAS}
        skills, null_text = {}, []
        for a in config.SKILL_AREAS:
            if levels[a]:
                skills[a] = {"level": levels[a], "evidence": self._evidence_for(self._supporting(area=a))}
            else:
                skills[a] = {"level": None, "evidence": []}
                if a in judged_areas:
                    null_text.append("%s: null, asked but below level 1 (%d answered question(s), none supported it)" % (a, answered_by_area[a]))
                else:
                    null_text.append("%s: null, not covered (no answered question targeted it)" % a)
        job_fit, job_null = [], 0
        for i, req in enumerate(self.prep["requirements"]):
            lv = max((st["requirement_levels"].get(i, 0) for st in states.values()), default=0)
            ev = [{"type": "job_description", "quote": req["text"]}]
            if lv:
                ev = ev + self._evidence_for(self._supporting(requirement=i))
            else:
                job_null += 1
            job_fit.append({"requirement": req["text"], "level": lv or None, "evidence": ev})
        if job_null:
            asked_job = sum(1 for t in judged if (t["probe"].get("followup_of_probe") or t["probe"])["area"] == "job_fit")
            null_text.append("job_fit: %d of %d requirement(s) null, %s" % (job_null, len(job_fit), "asked but below level 1 for some" if asked_job else "not covered (no answered question targeted them)"))
        projects = []
        for g in self.groups:
            repo = g["repo"]
            ev_ids = []
            for t in judged:
                if t["repo"] == repo:
                    ev_ids.extend(self._answer_ids(t, t["signals"][0])[:1])
            base_ids = [i for p in g["probes"][:2] for i in p["evidence"][:1]]
            ev, _ = self.registry.resolve(ev_ids[:3] + base_ids[:2])
            projects.append({"name": g["project"], "repo": repo, "verdict": verdicts[repo]["verdict"], "evidence": ev})
        for item in self.prep["brief"]["projects"]:
            if not any(p["name"] == item["name"] for p in projects):
                head = [e for st in item["statements"][:1] for e in st["evidence"]]
                projects.append({"name": item["name"], "repo": item["repo"], "verdict": "Inconclusive", "evidence": head})
        order = {p["name"]: i for i, p in enumerate(self.prep["brief"]["projects"])}
        projects.sort(key=lambda p: order.get(p["name"], 99))
        evidence = self._report_evidence(top, verdicts)
        verdict_lines = ["%s %s" % (g["project"], verdicts[g["repo"]]["verdict"]) for g in self.groups]
        if not self.turns:
            summary = "No answer was recorded, so the verdict is Inconclusive and every level is null: every area is not covered. "
        else:
            summary = "Verdict %s after %d answered question(s). " % (top, len(self.turns))
        if self.groups:
            summary += "Projects: %s. " % "; ".join("%s (%s)" % (g["project"], verdicts[g["repo"]]["reasons"][0]) for g in self.groups)
        if null_text:
            summary += "Levels not given: %s. " % "; ".join(null_text)
        flagged = sum(1 for t in self.turns if t["flagged"])
        if flagged:
            summary += "%d answer(s) contained injection-like text that was set aside (policy %s). " % (flagged, config.injection_policy())
        if self.codes:
            summary += "Recorded: %s. " % ", ".join(self.codes)
        return {"verdict": top, "evidence": evidence, "summary": summary.strip(), "projects": projects, "skills": skills, "job_fit": job_fit,
                "heuristics": self._heuristics(verdicts, states)}

    def _report_evidence(self, top, verdicts):
        ids = []
        if top == "Not Author":
            for g in self.groups:
                for f in self.state_for(g["repo"])["failed"]:
                    for t in self.turns:
                        if t["signals"] and t["signals"][0]["anchor_id"] == f["anchor_id"]:
                            ids.extend(self._answer_ids(t, t["signals"][0])[:1])
            for s in self.prep["signals"]:
                if s["strong"]:
                    ids.extend(s["evidence"][:2])
        elif top == "Author":
            for g in self.groups:
                if verdicts[g["repo"]]["verdict"] == "Author":
                    found = self._supporting(repo=g["repo"], area="understanding") or self._supporting(repo=g["repo"])
                    if found:
                        _l, t, base, s = found
                        ids.extend(self._answer_ids(t, s)[:1] + base["evidence"][:2])
        else:
            for t in self.turns:
                ids.extend(self._answer_ids(t)[:1])
        ev, _ = self.registry.resolve(ids[:8])
        return ev

    def _heuristics(self, verdicts, states):
        out = [h for h in config.heuristics() if True] + list(self.prep["heuristics"])
        j = self.judge.primary
        out += [{"name": "judge", "raw_value": j.name, "threshold": "none", "verdict": "Judge used for scoring answers (fallback: lexical)", "source": "evidence_engine/judge.py"},
                {"name": "judge_version", "raw_value": j.version, "threshold": "none", "verdict": "version of the Judge's rules", "source": "evidence_engine/judge.py"},
                {"name": "judge_weights_hash", "raw_value": j.weights_hash, "threshold": "none", "verdict": "hash of the Judge's rules and weights", "source": "evidence_engine/judge.py"}]
        best = None
        for g in self.groups:
            repo, st, v = g["repo"], states[g["repo"]], verdicts[g["repo"]]
            out += [
                {"name": "sprt_sum[%s]" % repo, "raw_value": round(st["sum"], 4), "threshold": "Author >= %.3f, Not Author <= %.3f" % (v["a"], v["b"]),
                 "verdict": v["verdict"], "source": "Wald 1945 SPRT over answered probes; provisional LLR table (Gate 5 recalibrates)"},
                {"name": "prior[%s]" % repo, "raw_value": round(st["prior"], 4), "threshold": "clipped to +/- %s" % config.get("PRIOR_CAP"),
                 "verdict": "repository prior from the Gate 3 signals", "source": "declared defaults PRIOR_*; not part of the LLR calibration"},
                {"name": "answered_probes[%s]" % repo, "raw_value": st["answered"], "threshold": "stop needs >= %d, verdict needs >= %d" % (config.get("MIN_ANSWERED_FOR_STOP"), config.get("MIN_ANSWERED_FOR_VERDICT")),
                 "verdict": "scored probes answered for this project", "source": "interview log"},
                {"name": "probe_quality[%s]" % repo, "raw_value": g["quality"]["good_probes"], "threshold": "LOW_PROBE_QUALITY when fewer than %d probes have lookup resistance >= %s" % (config.get("LOW_QUALITY_MIN_PROBES"), config.get("LOOKUP_MIN")),
                 "verdict": ("LOW_PROBE_QUALITY: the Author boundary is raised to %.3f" % sprt.boundary_a(True)) if g["quality"]["low"] else "enough probes that a README alone cannot answer",
                 "source": "probe table (anchors.lookup_resistance over README text)"}]
            if best is None or st["sum"] > best:
                best = st["sum"]
        for repo in self.alloc["not_probed"]:
            out.append({"name": "NOT_PROBED[%s]" % repo, "raw_value": repo, "threshold": "only the 3 most relevant projects are probed",
                        "verdict": "this project was not asked about; it stays Inconclusive", "source": "evidence_engine/planner.py"})
        out.append({"name": "sprt_sum", "raw_value": round(best if best is not None else 0.0, 4), "threshold": "none",
                    "verdict": "highest per-project sum, used by rank for its tie note", "source": "Wald 1945 SPRT over answered probes"})
        out.append({"name": "answer_injection_flags", "raw_value": sum(len(t["flagged"]) for t in self.turns), "threshold": "any pattern match in an answer sentence",
                    "verdict": "sentences set aside before judging (zero weight under policy %s)" % config.injection_policy(), "source": "evidence_engine/judge.py quarantine"})
        out.append({"name": "watchdog_fires", "raw_value": self.watchdog_fires, "threshold": "a fire invalidates a repro run",
                    "verdict": "number of methods that hit the %s s watchdog" % config.get("WATCHDOG_S"), "source": "evidence_engine/adapter.py"})
        return out
