"""Text normalisation shared by the probe generator and the lexical Judge.

Content only: no length, grammar or fluency feature exists here. Identifiers are split at case and underscores,
everything is lower case, and a light suffix stemmer makes `appending` and `appended` the same token, so a terse or
broken-English answer that names the right things matches the same as a fluent one.

Term syntax (used in probe anchors): `word` matches the stem; `word*` matches any token that starts with the stem
(at least 4 characters); `two words` matches when every word is present anywhere in the answer (order is not required).
"""
import re

_WORD = re.compile(r"[A-Za-z][A-Za-z0-9]*|\d+")
_CAMEL = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")
STOP = frozenset("""a an and are as at be by for from has have i in is it its me my of on or our so that the their them this to
we was were with you your not no do does did am been being but if then than there these those which who what when where how
also very just can could would should will may might shall into onto over under again more most some any all each every
about up out one two three""".split())
_SUFFIXES = ("ing", "ed", "es", "s")


def stem(word):
    w = word.lower()
    for suffix in _SUFFIXES:
        if len(w) > len(suffix) + 2 and w.endswith(suffix):
            return w[:-len(suffix)]
    return w


def tokens(text, keep_stop=False):
    """Normalised tokens in order of appearance (duplicates kept)."""
    out = []
    for raw in _WORD.findall(text or ""):
        for part in _CAMEL.split(raw):
            for piece in part.split("_"):
                if not piece:
                    continue
                low = piece.lower()
                if not keep_stop and low in STOP:
                    continue
                out.append(stem(low))
    return out


def content_set(text):
    return set(tokens(text))


def compile_term(term):
    """(kind, payload): ('prefix', stem) or ('all', [stems])."""
    term = term.strip()
    if term.endswith("*"):
        base = stem(term[:-1].lower())
        return ("prefix", term[:-1].lower() if len(term) > 4 else base)
    return ("all", tokens(term, keep_stop=True) or [term.lower()])


def term_hit(compiled, token_set):
    kind, payload = compiled
    if kind == "prefix":
        return any(t.startswith(payload) for t in token_set)
    return all(p in token_set for p in payload)


def first_position(compiled, token_list):
    """Index of the first token that satisfies a single-word term, or None (used for order checks)."""
    kind, payload = compiled
    for i, t in enumerate(token_list):
        if kind == "prefix" and t.startswith(payload):
            return i
        if kind == "all" and len(payload) == 1 and t == payload[0]:
            return i
    return None


def longest_increasing(positions):
    """Length of the longest strictly increasing subsequence of a list of ints (patience sorting)."""
    import bisect
    tails = []
    for p in positions:
        i = bisect.bisect_left(tails, p)
        if i == len(tails):
            tails.append(p)
        else:
            tails[i] = p
    return len(tails)


def sentences(text, cap=60):
    """Sentence-like pieces of an answer: [(start, end, text)] with offsets into `text`, at most `cap`."""
    out = []
    for m in re.finditer(r"[^.!?\n;]+(?:[.!?;]+|\n|$)", text or ""):
        piece = m.group(0).strip()
        if piece and re.search(r"\w", piece):
            out.append((m.start(), m.end(), piece))
            if len(out) >= cap:
                break
    return out
