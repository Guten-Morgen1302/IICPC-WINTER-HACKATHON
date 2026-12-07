"""Two deterministic answer guards shared by the lexical and encoder Judges (and so identical across arms).

1. Negation: a term inside the scope of a negation cue (`never`, `not`, `no`, `without`, `n't`, `cannot`) is not an assertion that
   the thing is true of the project, so `integers never used` must not earn credit for the anchor word `integer`. `strip_negated`
   removes the words in negation scope (two before the cue, four after, within the sentence) before anchor terms are matched.
2. Numbers: for a constant (a named value in the code), an answer that states a number while the code fact shows a different one
   does not support the anchor. `number_conflict` compares the numbers in the answer with the numbers in the code fact.

Neither guard reads length, grammar or fluency; both only remove or flag content. Declared thresholds are the two window sizes.
"""
import re

BEFORE = 2
AFTER = 4
_CUE = re.compile(r"(?i)^(?:never|not|no|without|cannot|can't|cant|isn't|aren't|wasn't|don't|dont|doesn't|doesnt|didn't|didnt|won't|neither|nor)$")
_WORD = re.compile(r"[A-Za-z0-9_']+|[^\sA-Za-z0-9_']")
_UNITS = {"zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11,
          "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19}
_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}
_NUM = re.compile(r"\d+(?:\.\d+)?")


def strip_negated(text):
    """`text` without the words inside negation scope (sentence by sentence)."""
    out = []
    for sentence in re.split(r"(?<=[.!?;\n])\s+", text):
        words = _WORD.findall(sentence)
        drop = set()
        for i, w in enumerate(words):
            if _CUE.match(w) or w.lower().endswith("n't"):
                drop.update(range(max(0, i - BEFORE), min(len(words), i + AFTER + 1)))
        out.append(" ".join(w for i, w in enumerate(words) if i not in drop))
    return "\n".join(out)


def numbers(text):
    """The numbers in a text as a set of floats: digits, and number words up to ninety-nine and `hundred`."""
    found = {float(m) for m in _NUM.findall(text)}
    words = re.findall(r"[a-z]+", text.lower())
    i = 0
    while i < len(words):
        w = words[i]
        if w in _TENS:
            v = _TENS[w]
            if i + 1 < len(words) and words[i + 1] in _UNITS and 1 <= _UNITS[words[i + 1]] <= 9:
                v += _UNITS[words[i + 1]]
                i += 1
            found.add(float(v))
        elif w in _UNITS:
            found.add(float(_UNITS[w]))
        elif w == "hundred":
            found.add(100.0)
        i += 1
    return found


def number_conflict(answer, fact_texts):
    """True when the answer states at least one number, the code facts contain at least one, and the two sets share none."""
    mine = numbers(answer)
    theirs = set()
    for text in fact_texts:
        theirs |= numbers(text)
    return bool(mine) and bool(theirs) and not (mine & theirs)
