"""Gate 6 Judges built on small offline CPU models: `encoder` (sentence encoder) and `nli` (encoder + NLI cross-encoder).

Both return the same typed signals as the lexical Judge over the same Evidence IDs; neither writes a quote, a verdict or a score.

Encoder Judge (what it adds to the lexical Judge)
  1. Soft anchor matching. An anchor group the answer does not name literally is still matched when a short window (1 to 3 content
     words) of the answer is close in meaning to one of the group's terms (cosine >= SOFT_SIM). A terse or paraphrased answer that
     says "the speed no longer depends on the screen" meets "fixed timestep" without the identifier.
  2. Restatement filter. A sentence that is near-verbatim a README sentence (cosine >= COPY_SIM) shows reading, not authorship, and is
     removed before anchors are matched. An answer made only of README sentences is `absent`, not `supports`.
  3. Relevance. With no anchor group matched, an answer unrelated to the question (best sentence cosine < REL_SIM) is `off_topic`.
NLI Judge = the encoder Judge plus
  4. Restatement by entailment: a sentence the README entails (P >= ENTAIL_P) while being close to it (cosine >= 0.6) is also removed.
  5. Contradiction: an answer sentence the README or a code fact contradicts (P >= CONTRA_P, premise within cosine 0.35) makes the
     signal `contradicts`, with the confidence bucket taken from the probability.

The thresholds are declared below (and printed in the report's heuristics). They were set once from the model cards' own
guidance and then adjusted on candidate 01 only; 02 and 03 are reported separately in docs/ablation.md.
"""
import hashlib
import re

from . import anchors, config, guards, judge as base, models, textnorm

SOFT_SIM = 0.66          # window / term cosine for a soft group match
COPY_SIM = 0.90          # a sentence this close to a README sentence is a restatement
REL_SIM = 0.25           # best answer sentence / question cosine below this is off topic
ENTAIL_P = 0.90
CONTRA_P = 0.985
CONTRA_PREMISE_SIM = 0.55
MAX_WINDOWS = 400
MAX_PREMISES = 3

_WORD = re.compile(r"[A-Za-z][A-Za-z0-9']*")
_CAMEL = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")


def term_phrase(alt):
    """A group term as plain words for the encoder: identifiers split on case and underscores, `*` dropped."""
    words = []
    for raw in _WORD.findall(alt.replace("*", "")):
        for part in _CAMEL.split(raw):
            words.extend(p.lower() for p in part.split("_") if p)
    return " ".join(words)


def windows(text):
    """Content-word windows of 1 to 3 words, in order, without duplicates (at most MAX_WINDOWS)."""
    words = [w.lower() for w in _WORD.findall(text) if w.lower() not in textnorm.STOP and len(w) > 1]
    out = []
    for n in (1, 2, 3):
        for i in range(len(words) - n + 1):
            out.append(" ".join(words[i:i + n]))
    return list(dict.fromkeys(out))[:MAX_WINDOWS]


class EncoderJudge(base.Judge):
    name = "encoder"
    version = "encoder-1"
    use_nli = False

    def __init__(self):
        self.enc = models.get_encoder()
        self.weights_hash = models.weights_hash("encoder")

    def warm(self, texts):
        """Embed `texts` (the repositories' documentation sentences) and run one dummy pass, at `start`, so no turn pays the first-call and
        cache-fill cost. Purely a speed-up: it changes no score (the same texts are embedded either way)."""
        self.enc.embed(["warm up"] + [t for t in texts][:600])

    # -- helpers -----------------------------------------------------------------------------------------------------------------
    def _restated(self, spans, lookup):
        """Indexes of answer spans that restate the README (near-verbatim, or entailed by it when the NLI arm is on)."""
        if not lookup or not spans:
            return set(), {}
        sims = self.enc.sim_matrix([s["text"] for s in spans], lookup)
        out, nearest = set(), {}
        for i, row in enumerate(sims):
            j = max(range(len(row)), key=lambda k: row[k])
            nearest[i] = (j, row[j])
            if row[j] >= COPY_SIM:
                out.add(i)
        return out, nearest

    def _soft_groups(self, anchor, spans, matched):
        """Indexes of anchor groups matched by meaning (not literally) in the given spans."""
        text = " ".join(s["text"] for s in spans)
        wins = windows(text)
        todo = [i for i in range(len(anchor["groups"])) if i not in matched and anchor["groups"][i].get("specific")]
        if not wins or not todo:
            return {}
        out = {}
        for i in todo:
            phrases = [p for p in dict.fromkeys(term_phrase(a) for a in anchor["groups"][i]["alts"][:6]) if p]
            if not phrases:
                continue
            mat = self.enc.sim_matrix(phrases, wins)
            best = max(max(row) for row in mat)
            if best >= SOFT_SIM:
                out[i] = best
        return out

    def assess(self, ctx):
        spans_all = ctx["answer_spans"]
        lookup = ctx.get("lookup") or []
        fact_ids = [f["id"] for f in ctx["facts"]][:6]
        restated, nearest = self._restated(spans_all, lookup)
        restated |= self._entailed(spans_all, lookup, nearest, restated)
        spans = [s for i, s in enumerate(spans_all) if i not in restated]
        signals = []
        for anchor in ctx["anchors"]:
            level = ctx["probe"]["level"]
            if not spans_all:
                signals.append(self._signal(anchor, "absent", "high", None, [], fact_ids))
                continue
            if not spans:                                   # every sentence restates the documentation
                signals.append(self._signal(anchor, "absent", "medium", None, [spans_all[0]["id"]], fact_ids))
                continue
            joined = "\n".join(s["text"] for s in spans)
            tc = base.tech_contradiction(ctx)
            if tc:
                signals.append(self._signal(anchor, "contradicts", "high", None, tc[0], tc[1]))
                continue
            if base.number_contradiction(ctx, joined):
                signals.append(self._signal(anchor, "contradicts", "medium", None, [spans[0]["id"]], fact_ids))
                continue
            contra = self._contradiction(ctx, spans)
            if contra:
                signals.append(self._signal(anchor, "contradicts", contra[0], None, contra[1], fact_ids))
                continue
            tokens = textnorm.match_tokens(guards.strip_negated(joined) if config.get("NEGATION_GUARD") else joined)
            denial = base._BLANKET_DENIAL.search(joined) if anchor["kind"] in base._DENIAL_KINDS else None
            if denial:
                cited = [s["id"] for s in spans if base._BLANKET_DENIAL.search(s["text"])][:2]
                signals.append(self._signal(anchor, "contradicts", "high", None, cited, fact_ids))
                continue
            matched, total, count, required_ok = anchors.coverage(anchor, tokens)
            soft = self._soft_groups(anchor, spans, set(matched))
            if not count and len(soft) < 2:
                soft = {}                                   # a single soft match with no literal one is too weak to credit
            count_all = count + len(soft)
            groups = anchor["groups"]
            req_ok = all((i in matched or i in soft) for i, g in enumerate(groups) if g["required"])
            ok = bool(total) and req_ok and count_all * 100 >= anchor["min_cover_pct"] * total
            if ok:
                p = anchors.pct(count_all, total)
                bucket = "high" if p >= 67 else ("medium" if p >= 40 else "low")
                if soft:
                    bucket = {"high": "medium", "medium": "low", "low": "low"}[bucket]
                signals.append(self._signal(anchor, "supports", bucket, level, self._cite(anchor, spans, soft), fact_ids))
                continue
            if base._DONT_KNOW.search(joined):
                signals.append(self._signal(anchor, "absent", "high", None, [spans[0]["id"]], fact_ids))
            elif not count_all and self._off_topic(ctx, spans):
                signals.append(self._signal(anchor, "off_topic", "high" if base._FILLER.search(joined) else "medium", None, [spans[0]["id"]], fact_ids))
            else:
                signals.append(self._signal(anchor, "absent", "low" if count_all else "medium", None, [spans[0]["id"]], fact_ids))
        return {"signals": signals, "follow_up_hint": None}

    def _entailed(self, spans, lookup, nearest, already):
        return set()

    def _contradiction(self, ctx, spans):
        return None

    def _off_topic(self, ctx, spans):
        sims = self.enc.sim_matrix([ctx["question"]], [s["text"] for s in spans])[0]
        question_tokens = set(textnorm.tokens(ctx["question"])) - textnorm.STOP
        overlap = question_tokens & set(textnorm.match_tokens(" ".join(s["text"] for s in spans)))
        return max(sims) < REL_SIM and not overlap

    def _cite(self, anchor, spans, soft):
        ids = base.LexicalJudge._cite(anchor, spans)
        if len(ids) < 3 and soft:
            for s in spans:
                if s["id"] not in ids:
                    ids.append(s["id"])
                if len(ids) >= 3:
                    break
        return ids or [spans[0]["id"]]

    @staticmethod
    def _signal(anchor, relation, bucket, level, cited_spans, cited_facts):
        return base.LexicalJudge._signal(anchor, relation, bucket, level, cited_spans, cited_facts)


class NLIJudge(EncoderJudge):
    name = "nli"
    version = "nli-1"

    def __init__(self):
        super().__init__()
        self.nli = models.get_nli()
        self.weights_hash = hashlib.sha256((models.weights_hash("encoder") + models.weights_hash("nli")).encode("utf-8")).hexdigest()[:16]

    def _entailed(self, spans, lookup, nearest, already):
        """Spans the README entails: the nearest README sentence entails the span (P >= ENTAIL_P) and is close to it."""
        pairs, index = [], []
        for i, s in enumerate(spans):
            if i in already or i not in nearest:
                continue
            j, sim = nearest[i]
            if sim >= 0.6:
                pairs.append((lookup[j], s["text"]))
                index.append(i)
        out = set()
        for i, p in zip(index, self.nli.probs(pairs)):
            if p[1] >= ENTAIL_P:
                out.add(i)
        return out

    def _contradiction(self, ctx, spans):
        """(bucket, cited span ids) when a README sentence or a code fact contradicts an answer sentence, else None."""
        premises = list(ctx.get("lookup") or [])             # documentation only: code snippets as premises give junk contradictions
        if not premises:
            return None
        sims = self.enc.sim_matrix([s["text"] for s in spans], premises)
        pairs, owner = [], []
        for i, row in enumerate(sims):
            order = sorted(range(len(row)), key=lambda k: -row[k])[:MAX_PREMISES]
            for k in order:
                if row[k] >= CONTRA_PREMISE_SIM:
                    pairs.append((premises[k][:600], spans[i]["text"]))
                    owner.append(i)
        best, cited = 0.0, []
        for i, p in zip(owner, self.nli.probs(pairs)):
            if p[0] >= CONTRA_P:
                if p[0] > best:
                    best = p[0]
                if spans[i]["id"] not in cited:
                    cited.append(spans[i]["id"])
        if not cited:
            return None
        return ("high" if best >= 0.995 else "medium"), cited[:2]
