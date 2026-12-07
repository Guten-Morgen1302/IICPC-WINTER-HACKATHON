"""The Judge: the only place a model may enter, and it can only point at Evidence IDs.

Interface (fixed; Gate 6 swaps implementations without touching the planner, the SPRT or the report):

    Judge.assess(ctx) -> JudgeResult

    ctx = {question, probe: {id, area, level, kind, topic}, anchors: [anchor], answer_spans: [{id, text}],
           facts: [{id, text}], history_ids: [id]}
    JudgeResult = {signals: [{anchor_id, relation: supports|contradicts|absent|off_topic, level_hint: 1..4|null,
                              cited_answer_span_ids: [id], cited_fact_ids: [id], confidence_bucket: low|medium|high}],
                   follow_up_hint: probe_id|null}

No free text, no verdict, no score, no raw float: a Judge cannot write a quote or a line number. Whatever it returns is
validated here (unknown IDs are dropped and counted, more than 2 dropped IDs make the output invalid) and any failure falls
back to the lexical Judge for that turn; nothing changes a verdict silently.
"""
import hashlib
import re
import threading

from . import anchors, config, guards, techs, textnorm

RELATIONS = config.RELATIONS
BUCKETS = config.BUCKETS


class Judge(object):
    """Base class. Subclasses set `name`, `version`, `weights_hash` and implement `assess`."""
    name = "base"
    version = "0"
    weights_hash = "none"

    def assess(self, ctx):
        raise NotImplementedError


# ---- answer quarantine ---------------------------------------------------------------------------------------------------------

def quarantine(answer):
    """Split an answer into sentences and remove those that look like instructions to a reader or grader.

    Returns {clean: [(start, end, text)], flagged: [{start, end, text, patterns}], judged_chars}. Only the first
    ANSWER_CHAR_CAP characters are judged; offsets refer to the original answer, so quotes always come from it. A flagged
    sentence is never passed to a Judge, so it cannot add a single token to any score; it is reported as a flag.
    """
    cap = config.get("ANSWER_CHAR_CAP")
    text = answer[:cap]
    clean, flagged = [], []
    for start, end, piece in textnorm.sentences(text, config.get("SENTENCE_CAP")):
        hits = techs.injection_hits(piece)
        if hits:
            flagged.append({"start": start, "end": end, "text": piece, "patterns": hits})
        else:
            clean.append((start, end, piece))
    return {"clean": clean, "flagged": flagged, "judged_chars": len(text), "truncated": len(answer) > cap}


# ---- lexical Judge (the floor and the fallback) -----------------------------------------------------------------------------------

_DONT_KNOW = re.compile(r"(?i)\b(i\s+(?:do\s*not|don't|dont|cannot|can't)\s+(?:know|remember|recall)|no\s+idea|not\s+sure|can't\s+say|cannot\s+say|forgot|no\s+memory)\b")
_FILLER = re.compile(r"(?i)\b(it\s+is\s+(?:very\s+)?(?:good|useful|nice|great)|i\s+worked\s+hard|very\s+useful|best\s+practices?|industry\s+standard|as\s+an\s+ai|"
                     r"robust\s+and\s+scalable|clean\s+code|good\s+design|passion|hard\s*working|team\s+player)\b")
_BLANKET_DENIAL = re.compile(r"(?i)\b((?:i|we)\s+(?:did\s*not|didn't|never)\s+(?:write|wrote|build|built|make|made|code|coded)\s+(?:it|this|that|any|most|the\s+(?:project|code|app|whole))|"
                             r"(?:someone|somebody|my\s+friend|a\s+friend|my\s+brother|my\s+senior|a\s+senior|another\s+person)\s+(?:else\s+)?(?:wrote|built|made|coded)\s+(?:it|this|all|everything|the\s+(?:project|code|whole))|"
                             r"(?:copied|copy[\s-]?pasted)\s+(?:it|this|all|everything|the\s+(?:whole|entire|project|code)))\b")
_DENIAL_KINDS = ("own_parts", "first_commits", "bugfix", "own_extend", "components", "decision_rationale")


def tech_contradiction(ctx):
    """(cited answer span IDs, cited fact IDs) when the answer asserts a technology the fact base shows is not used, else None.
    Computed once per turn from the fact base (claims.answer_tech_contradictions) and shared by every Judge arm, so the arms differ
    only in how they read meaning, not in this fact check."""
    found = ctx.get("tech_contradictions")
    if not found:
        return None
    spans = [f["span_id"] for f in found][:2]
    fact_ids = [f["id"] for f in ctx["facts"]][:6]
    return spans, fact_ids


def number_contradiction(ctx, joined):
    """True when the question is about a named constant, the answer states a number and the code fact shows a different one."""
    return bool(config.get("NUMBER_GUARD")) and ctx["probe"].get("kind") == "constant" and guards.number_conflict(joined, [f["text"] for f in ctx["facts"] if f.get("text")])


def _compiled_stems(anchor):
    stems = set()
    for g in anchor["groups"]:
        for alt in g["alts"]:
            kind, payload = anchors._compiled(alt)
            stems.update([payload] if kind == "prefix" else payload)
    return stems


class LexicalJudge(Judge):
    """Identifier-aware keyword and structure matching. Scores content only: no length, grammar or fluency feature."""
    name = "lexical"
    version = "lexical-1"
    weights_hash = hashlib.sha256(("%s|%s|%s" % (_DONT_KNOW.pattern, _BLANKET_DENIAL.pattern, _FILLER.pattern)).encode("utf-8")).hexdigest()[:16]

    def assess(self, ctx):
        spans = ctx["answer_spans"]
        question_tokens = set(textnorm.tokens(ctx["question"]))
        joined = "\n".join(s["text"] for s in spans)
        token_list = textnorm.match_tokens(guards.strip_negated(joined) if config.get("NEGATION_GUARD") else joined)
        token_set = set(token_list)
        fact_ids = [f["id"] for f in ctx["facts"]][:6]
        signals = []
        for anchor in ctx["anchors"]:
            level = ctx["probe"]["level"]
            if not token_list:
                signals.append(self._signal(anchor, "absent", "high", None, [], fact_ids))
                continue
            denial = _BLANKET_DENIAL.search(joined) if anchor["kind"] in _DENIAL_KINDS else None
            if denial:
                cited = [s["id"] for s in spans if _BLANKET_DENIAL.search(s["text"])][:2]
                signals.append(self._signal(anchor, "contradicts", "high", None, cited, fact_ids))
                continue
            tc = tech_contradiction(ctx)
            if tc:
                signals.append(self._signal(anchor, "contradicts", "high", None, tc[0], tc[1]))
                continue
            if number_contradiction(ctx, joined):
                signals.append(self._signal(anchor, "contradicts", "medium", None, [spans[0]["id"]], fact_ids))
                continue
            ok, bucket, matched, count, total = anchors.supported(anchor, token_list)
            if ok:
                cited = self._cite(anchor, spans)
                signals.append(self._signal(anchor, "supports", bucket, level, cited, fact_ids))
                continue
            stems = _compiled_stems(anchor)
            overlap = (token_set & stems) | (token_set & (question_tokens - textnorm.STOP))
            if _DONT_KNOW.search(joined):
                signals.append(self._signal(anchor, "absent", "high", None, [spans[0]["id"]] if spans else [], fact_ids))
            elif not overlap:
                signals.append(self._signal(anchor, "off_topic", "high" if _FILLER.search(joined) else "medium", None, [spans[0]["id"]] if spans else [], fact_ids))
            else:
                signals.append(self._signal(anchor, "absent", "low" if count else "medium", None, self._cite(anchor, spans) or [spans[0]["id"]], fact_ids))
        return {"signals": signals, "follow_up_hint": None}

    @staticmethod
    def _cite(anchor, spans):
        out = []
        for s in spans:
            toks = set(textnorm.match_tokens(s["text"]))
            if any(anchors.coverage(dict(anchor, groups=[g]), list(toks))[2] for g in anchor["groups"]):
                out.append(s["id"])
            if len(out) >= 3:
                break
        return out

    @staticmethod
    def _signal(anchor, relation, bucket, level, cited_spans, cited_facts):
        return {"anchor_id": anchor["id"], "relation": relation, "level_hint": level, "cited_answer_span_ids": list(cited_spans),
                "cited_fact_ids": list(cited_facts), "confidence_bucket": bucket}


# ---- validation and the safe wrapper -----------------------------------------------------------------------------------------------

def validate_result(result, ctx):
    """(signals, dropped_ids, problem). `problem` is None or a stable code (JUDGE_INVALID_JSON, JUDGE_EMPTY, JUDGE_REFUSAL).

    A signal is kept only if its anchor is in the context, its enums are valid and its cited IDs exist in the context; unknown
    cited IDs are dropped and counted. More than 2 dropped IDs in one turn make the whole output invalid.
    """
    if not isinstance(result, dict):
        return [], 0, "JUDGE_INVALID_JSON"
    if result.get("refusal"):
        return [], 0, "JUDGE_REFUSAL"
    raw = result.get("signals")
    if not isinstance(raw, list):
        return [], 0, "JUDGE_INVALID_JSON"
    anchor_ids = {a["id"] for a in ctx["anchors"]}
    span_ids = {s["id"] for s in ctx["answer_spans"]}
    fact_ids = {f["id"] for f in ctx["facts"]} | set(ctx.get("history_ids", []))
    clean, dropped, seen = [], 0, set()
    for sig in raw:
        if not isinstance(sig, dict):
            return [], dropped, "JUDGE_INVALID_JSON"
        if sig.get("anchor_id") not in anchor_ids or sig.get("relation") not in RELATIONS or sig.get("confidence_bucket") not in BUCKETS:
            return [], dropped, "JUDGE_INVALID_JSON"
        hint = sig.get("level_hint")
        if hint is not None and (isinstance(hint, bool) or not isinstance(hint, int) or not 1 <= hint <= 4):
            return [], dropped, "JUDGE_INVALID_JSON"
        lists = []
        for key, allowed in (("cited_answer_span_ids", span_ids), ("cited_fact_ids", fact_ids)):
            ids = sig.get(key, [])
            if not isinstance(ids, list) or not all(isinstance(i, str) for i in ids):
                return [], dropped, "JUDGE_INVALID_JSON"
            kept = [i for i in ids if i in allowed]
            dropped += len(ids) - len(kept)
            lists.append(kept)
        if sig["anchor_id"] in seen:
            continue
        seen.add(sig["anchor_id"])
        clean.append({"anchor_id": sig["anchor_id"], "relation": sig["relation"], "level_hint": hint,
                      "cited_answer_span_ids": lists[0], "cited_fact_ids": lists[1], "confidence_bucket": sig["confidence_bucket"]})
    if dropped > 2:
        return [], dropped, "JUDGE_INVALID_JSON"
    if not clean and ctx["anchors"]:
        return [], dropped, "JUDGE_EMPTY"
    return clean, dropped, None


class SafeJudge(object):
    """Runs the chosen Judge under a timeout and validates its output; any failure falls back to the lexical Judge for that
    turn. Returns (signals, follow_up_hint, codes, used_judge_name)."""

    def __init__(self, primary=None, fallback=None):
        self.primary = primary or LexicalJudge()
        self.fallback = fallback or LexicalJudge()

    def assess(self, ctx, timeout=None):
        timeout = config.get("JUDGE_TIMEOUT_S") if timeout is None else max(0.0, min(timeout, config.get("JUDGE_TIMEOUT_S")))
        codes = []
        result, code = self._call(self.primary, ctx, timeout)
        if code is None:
            signals, dropped, problem = validate_result(result, ctx)
            if dropped:
                codes.append("UNKNOWN_EVIDENCE_ID")
            if problem is None:
                hint = result.get("follow_up_hint") if isinstance(result, dict) else None
                return signals, hint, codes, self.primary.name
            code = problem
        codes.append(code)
        if self.primary is self.fallback or isinstance(self.primary, LexicalJudge):
            if code is not None and isinstance(self.primary, LexicalJudge):
                return [], None, codes, "none"
        result, code2 = self._call(self.fallback, ctx, timeout if timeout else config.get("JUDGE_TIMEOUT_S"))
        signals, _dropped, problem = validate_result(result, ctx) if code2 is None else ([], 0, code2)
        if problem is not None:
            codes.append(problem)
            return [], None, codes, "none"
        return signals, None, codes, self.fallback.name

    @staticmethod
    def _call(judge, ctx, timeout):
        box = {}

        def work():
            try:
                box["r"] = judge.assess(ctx)
            except BaseException as exc:  # a Judge may raise anything; none of it may escape
                box["e"] = exc
        thread = threading.Thread(target=work, daemon=True)
        thread.start()
        thread.join(timeout)
        if thread.is_alive():
            return None, "JUDGE_TIMEOUT"
        if "e" in box:
            return None, "JUDGE_EXCEPTION"
        return box["r"], None


def get_judge(name):
    """(Judge, codes). `lexical` is built in; `encoder`, `nli` and `llm` need the pinned local weights (scripts/fetch_models.py) and
    fall back to the lexical Judge with JUDGE_UNAVAILABLE when a library or a weight file is missing or fails to load."""
    if name in (None, "", "lexical"):
        return LexicalJudge(), []
    try:
        if name in ("encoder", "nli"):
            from . import judge_semantic
            return (judge_semantic.EncoderJudge() if name == "encoder" else judge_semantic.NLIJudge()), []
        if name == "llm":
            from . import judge_llm
            return judge_llm.LLMJudge(), []
    except BaseException:                      # a missing library, a missing or corrupt weight file, out of memory: never a crash
        return LexicalJudge(), ["JUDGE_UNAVAILABLE"]
    return LexicalJudge(), ["JUDGE_UNAVAILABLE"]
