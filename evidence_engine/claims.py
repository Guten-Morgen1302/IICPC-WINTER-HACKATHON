"""Claim extraction from resume bullets and claim checking against the fact base.

Statuses: verified, contradicted, unverifiable (the harness vocabulary). Rules, from the design:
- A claim is `verified` only with repository evidence (a manifest line, an import line, a code line, a build quote).
- A claim is `contradicted` only when its absence is demonstrated: a technology named in a roadmap or not-done line of
  the repository's documentation and found in no manifest, import or file; a test count above the observed count by
  more than TEST_COUNT_TOLERANCE; a "standard library only" claim next to a third-party import.
- A technology absent from everything but with no marker is `unverifiable` and a weak `absent_technology` signal.
- README, comment and commit text is never used to raise a status; it can only lower one (roadmap lines).
Claim extraction reads the *scrubbed* bullet text; the quote cited as evidence is the original bullet.
"""
import re

from . import config, techs

_TEST_COUNT = re.compile(r"(?i)\b(\d[\d,]*)\s+(?:\w+\s+){0,3}?(?:unit\s+|integration\s+|automated\s+|api\s+)?tests?\b")
_NO_LIBS = re.compile(r"(?i)\b(?:no|without)\s+(?:external\s+|third[-\s]?party\s+)?(?:libraries|library|dependencies|frameworks?|jars?|packages)\b|"
                      r"\b(?:only|using only)\s+the\s+(?:standard|std)\s+library\b|\bstandard[-\s]library\s+only\b|\bplain\s+(?:java|javascript|python)\b|"
                      r"\bvanilla\s+(?:js|javascript)\b|\bno\s+web\s+framework\b")
_NO_BUILD = re.compile(r"(?i)\bno\s+build\s+step\b")
_USES = re.compile(r"(?i)\b(?:using|used|use|with|via|powered by|built on|integrat\w+|implemented with|in|on)\b")
_PERF = re.compile(r"(?i)\b(\d+(?:\.\d+)?)\s*(?:x|times|%|ms|milliseconds|seconds|req(?:uest)?s?/s|rps|qps|users|records|rows)\b")
_LANG_CLAIM = re.compile(r"(?i)\b(?:in|using|with|written in)\s+(?:plain\s+|pure\s+|vanilla\s+)?")


def extract(bullet_text):
    """Checkable sub-claims in one (scrubbed) bullet: dicts with kind and detail."""
    found = []
    m = _TEST_COUNT.search(bullet_text)
    if m:
        found.append({"kind": "test_count", "n": int(m.group(1).replace(",", "")), "text": m.group(0)})
    if _NO_LIBS.search(bullet_text) or _NO_BUILD.search(bullet_text):
        found.append({"kind": "no_external_libs", "text": (_NO_LIBS.search(bullet_text) or _NO_BUILD.search(bullet_text)).group(0)})
    for name in techs.mentions(bullet_text):
        if _negated(bullet_text, name):
            continue
        kind = techs.TECH[name]["kind"]
        found.append({"kind": "tech", "tech": name, "tech_kind": kind, "text": name})
    for pattern, detectors, label in techs.CLAIM_DECISIONS:
        if pattern.search(bullet_text):
            found.append({"kind": "decision", "detectors": detectors, "label": label, "text": label})
    perf = _PERF.search(bullet_text)
    if perf and not _TEST_COUNT.search(bullet_text[max(0, perf.start() - 5):perf.end() + 12]):
        found.append({"kind": "number", "text": perf.group(0)})
    return found


_NEG_BEFORE = re.compile(r"(?i)\b(?:no|without|not|instead of|rather than|avoid(?:ed|ing)?|never)\b[^.;,]{0,40}$|\breplac\w+\s+(?:the\s+|a\s+|an\s+|all\s+)?$")
_NEG_AFTER = re.compile(r"(?i)^[^.;]{0,40}\b(?:were|was|is|are)\s+not\s+(?:allowed|used|permitted|needed|available)\b")


def _negated(text, tech):
    """True when the technology is named only to say it was not used (`no frameworks`, `JUnit was not allowed`)."""
    m = techs._MENTION[tech].search(text)
    return bool(m and (_NEG_BEFORE.search(text[:m.start()]) or _NEG_AFTER.search(text[m.end():])))


def _ev(facts, ids):
    out = []
    for i in ids:
        if i and i not in out:
            out.append(i)
    return out


def _roadmap_for(facts, tech):
    """Roadmap or not-done documentation lines that name `tech`."""
    spec = techs.TECH[tech]
    pattern = techs._MENTION[tech]
    return [r for r in facts.get("roadmap", []) if pattern.search(r["text"])]


def _tech_present(facts, tech):
    """(present, evidence ids): is the technology in manifests, imports, languages or files?"""
    spec = techs.TECH[tech]
    ev = []
    for m in facts["manifests"]:
        for dep in m["deps"]:
            if spec.get("deps") and techs.dep_match(tech, dep["name"]):
                ev.extend(dep["evidence"])
    if ev:
        return True, ev[:3]
    for imp in facts["imports"]:
        if spec.get("imports") and techs.import_match(tech, imp["target"]):
            ev.extend(imp["evidence"])
            if len(ev) >= 2:
                break
    if ev:
        return True, ev[:3]
    if spec["kind"] == "lang":
        lang = spec["lang"]
        share = [l for l in facts["languages"] if l["lang"] == lang]
        if share and facts["lang_evidence"].get(lang):
            return True, [facts["lang_evidence"][lang]]
        return False, []
    if spec["kind"] == "file":
        for name in spec.get("files", []):
            if facts.get("marker_files", {}).get(name):
                return True, [facts["marker_files"][name]]
        return False, []
    if tech == "sql":
        hits = [d for d in facts["decisions"] if d["name"] in ("sql_schema", "sql_query", "sql_index") and not d["in_test"]]
        if hits:
            return True, [i for d in hits[:2] for i in d["evidence"]]
    if tech == "node.js":
        for m in facts["manifests"]:
            if m["ecosystem"] == "npm" and m["evidence"]:
                return True, m["evidence"][:1]
    return False, []


def _observed_test_count(facts):
    """(count, evidence ids, source) the repository shows: run output first, then build log, then declarations."""
    b = facts.get("build") or {}
    for key in ("run_output", "build_log"):
        part = b.get(key)
        if part and part["test_counts"]:
            tc = part["test_counts"][-1]
            return tc["tests"], tc["evidence"], "%s (%s)" % ("run output" if key == "run_output" else "build log", tc["framework"])
    t = facts["tests"]
    if t["total"]:
        ev = [i for tf in t["files"] for i in tf["evidence"]][:3]
        return t["total"], ev, "test declarations"
    return None, [], None


def check(sub, facts, bullet_quote_id):
    """Check one sub-claim. Returns {status, evidence (repo evidence ids), reason, strong, kind, detail}."""
    kind = sub["kind"]
    res = {"status": "unverifiable", "evidence": [], "reason": "no repository fact decides this claim", "strong": False,
           "kind": kind, "detail": sub.get("text", "")}
    if facts is None or facts.get("empty"):
        res["reason"] = "the repository could not be read or is empty"
        return res
    if kind == "tech":
        tech = sub["tech"]
        present, ev = _tech_present(facts, tech)
        if present:
            res.update(status="verified", evidence=ev, reason="%s is present in the repository" % tech)
            return res
        marked = _roadmap_for(facts, tech)
        if marked:
            res.update(status="contradicted", strong=True, evidence=marked[0]["evidence"],
                       reason="%s appears only as a roadmap or not-done item (%s) and in no manifest, import or file" % (tech, marked[0]["marker"]))
            return res
        res.update(reason="%s was found in no manifest, import or file, and nothing marks it as not done" % tech, absent=True)
        return res
    if kind == "test_count":
        observed, ev, source = _observed_test_count(facts)
        if observed is None:
            res["reason"] = "no test count is observable (no test results and no test declarations)"
            return res
        claimed = sub["n"]
        tolerance = config.get("TEST_COUNT_TOLERANCE")
        res["observed"] = observed
        if claimed > observed * (1 + tolerance):
            res.update(status="contradicted", strong=True, evidence=ev,
                       reason="the resume claims %d tests and the %s shows %d" % (claimed, source, observed))
        elif observed >= claimed * (1 - tolerance):
            res.update(status="verified", evidence=ev, reason="the %s shows %d tests for a claim of %d" % (source, observed, claimed))
        else:
            res.update(status="verified", evidence=ev, reason="the %s shows %d tests, more than the %d claimed" % (source, observed, claimed))
        return res
    if kind == "no_external_libs":
        tp = facts["third_party"]
        manifest_deps = [d for m in facts["manifests"] for d in m["deps"] if d["scope"] == "runtime"]
        if manifest_deps:
            res.update(status="contradicted", strong=False, evidence=manifest_deps[0]["evidence"],
                       reason="a manifest lists the runtime dependency %s" % manifest_deps[0]["name"])
            res["strong"] = False
            return res
        if tp["imports"]:
            i = tp["imports"][0]
            res.update(status="contradicted", strong=False, evidence=i["evidence"],
                       reason="%s imports %s, which is neither standard library nor part of the repository" % (i["file"], i["target"]))
            return res
        if tp["decidable"]:
            first = next((facts["lang_evidence"].get(l) for l in tp["decidable"] if facts["lang_evidence"].get(l)), None)
            res.update(status="verified", evidence=[first] if first else [],
                       reason="every import in the %s files is standard library or part of the repository, and no manifest lists a runtime dependency" % "/".join(tp["decidable"]))
            if not res["evidence"]:
                res.update(status="unverifiable", reason="no citable span")
            return res
        res["reason"] = "imports in this repository's languages cannot be classified as standard library or not"
        return res
    if kind == "decision":
        hits = [d for d in facts["decisions"] if d["name"] in sub["detectors"]]
        prod = [d for d in hits if not d["in_test"]] or hits
        if prod:
            res.update(status="verified", evidence=[i for d in prod[:2] for i in d["evidence"]],
                       reason="the code shows %s (%s:%d)" % (sub["label"], prod[0]["file"], prod[0]["line"]))
            return res
        res["reason"] = "no code line matches %s; this is not proof of absence" % sub["label"]
        return res
    res["reason"] = "a figure or outcome that the repository cannot show"
    return res


STATUS_ORDER = {"contradicted": 0, "verified": 1, "unverifiable": 2}


def check_bullet(bullet, scrubbed_text, facts):
    """Claim objects for one bullet: [{claim, status, evidence_ids, reason, strong, kind, quote_bullet}].

    A bullet with no checkable sub-claim gives one `unverifiable` claim. Several checkable sub-claims give one claim
    object each; the claim text is the bullet, plus the checked point when there is more than one.
    """
    subs = extract(scrubbed_text)
    # technology mentions that are really the language of a decision claim are kept; duplicates collapse
    seen, unique = set(), []
    for s in subs:
        key = (s["kind"], s.get("tech") or s.get("label") or s.get("n") or s.get("text"))
        if key not in seen:
            seen.add(key)
            unique.append(s)
    subs = unique
    out = []
    if not subs:
        return [{"claim": scrubbed_text, "status": "unverifiable", "evidence_ids": [], "reason": "no checkable statement",
                 "strong": False, "kind": "none", "detail": "", "absent": False}]
    for s in subs:
        r = check(s, facts, None)
        point = {"tech": "uses %s" % s.get("tech", ""), "test_count": "%s tests" % s.get("n", ""),
                 "no_external_libs": "no external libraries", "decision": s.get("label", ""),
                 "number": s.get("text", "")}.get(s["kind"], "")
        text = scrubbed_text if len(subs) == 1 else "%s  [checked: %s]" % (scrubbed_text, point)
        out.append({"claim": text, "status": r["status"], "evidence_ids": r["evidence"], "reason": r["reason"],
                    "strong": r["strong"], "kind": r["kind"], "detail": r["detail"], "absent": bool(r.get("absent"))})
    return out


_HYPOTHETICAL = re.compile(r"(?i)\b(?:would|could|might|may|should|if|maybe|perhaps|instead|switch(?:ed)?\s+to|move\s+to|migrat\w+|plan(?:ned)?|later|future|one day|want(?:ed)?\s+to)\b")
# kinds of questions about what the project DOES today; a hypothetical future change may legitimately name other technology
CONTRADICTABLE_KINDS = ("purpose", "how", "mechanism", "why", "name_decision", "bugfix", "test_assert", "error_path", "constant", "first_commits", "own_parts", "build_error")


def answer_tech_contradictions(sentences, facts):
    """[{tech, span_index, evidence}]: technologies an answer sentence asserts positively that the fact base shows are NOT used.

    A technology counts only when the fact base can decide it (third-party imports decidable), it is a library or file kind (a
    language word is too ambiguous), it is not negated, the sentence is not hypothetical (would, could, switch to, ...), and neither
    the README nor any roadmap line names it (documentation may legitimately discuss it). Evidence is the fact-base evidence of
    the project's own language, so a verdict can cite it."""
    if not facts or not facts.get("third_party", {}).get("decidable"):
        return []
    docs = " ".join(facts.get("doc_sentences", []))
    out = []
    for i, text in enumerate(sentences):
        if _HYPOTHETICAL.search(text):
            continue
        for name in techs.mentions(text):
            spec = techs.TECH[name]
            if spec["kind"] not in techs.LIB_KINDS or _negated(text, name):
                continue
            if techs._MENTION[name].search(docs) or _roadmap_for(facts, name):
                continue
            present, _ev_ids = _tech_present(facts, name)
            if present:
                continue
            ev = [facts["lang_evidence"][l["lang"]] for l in facts["languages"][:1] if facts["lang_evidence"].get(l["lang"])]
            out.append({"tech": name, "span_index": i, "evidence": ev[:1]})
    return out
