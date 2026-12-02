"""Anchors: what a good answer to a probe must contain, and how much of it an answer (or any text) covers.

An anchor is a list of term groups. A group is matched when any of its alternative terms is present (see textnorm for the
term syntax). `required` groups must all be matched for support. `order` anchors score the longest in-order run of their
single-term groups. Coverage is integer arithmetic only, so no floating point can flip a verdict.
"""
from . import config, textnorm

_CACHE = {}


def group(label, alts, required=False, specific=False):
    return {"label": label, "alts": list(dict.fromkeys(a for a in alts if a)), "required": bool(required), "specific": bool(specific)}


def make(anchor_id, kind, groups, min_cover_pct=None, order=False, topic=None):
    groups = [g for g in groups if g["alts"]]
    return {"id": anchor_id, "kind": kind, "groups": groups, "order": bool(order), "topic": topic or kind,
            "min_cover_pct": config.get("SUPPORT_MIN_PCT") if min_cover_pct is None else min_cover_pct}


def _compiled(term):
    c = _CACHE.get(term)
    if c is None:
        c = _CACHE[term] = textnorm.compile_term(term)
    return c


def coverage(anchor, token_list):
    """(matched_group_indexes, total_groups, matched_count, required_ok) for a token list (order anchors: the matched
    count is the longest run of components that appear in the listed order)."""
    token_set = set(token_list)
    groups = anchor["groups"]
    matched = [i for i, g in enumerate(groups) if any(textnorm.term_hit(_compiled(a), token_set) for a in g["alts"])]
    required_ok = all(i in matched for i, g in enumerate(groups) if g["required"])
    count = len(matched)
    if anchor["order"] and matched:
        positions = []
        for i in matched:
            pos = [textnorm.first_position(_compiled(a), token_list) for a in groups[i]["alts"]]
            pos = [p for p in pos if p is not None]
            if pos:
                positions.append((i, min(pos)))
        positions.sort()
        count = textnorm.longest_increasing([p for _i, p in positions])
    return matched, len(groups), count, required_ok


def pct(count, total):
    return (100 * count) // total if total else 0


def supported(anchor, token_list):
    """(is_supported, bucket, matched indexes, count, total) under the declared thresholds."""
    matched, total, count, required_ok = coverage(anchor, token_list)
    p = pct(count, total)
    ok = bool(total) and required_ok and count * 100 >= anchor["min_cover_pct"] * total
    bucket = "high" if p >= config.get("HIGH_PCT") else ("medium" if p >= config.get("MEDIUM_PCT") else "low")
    return ok, bucket, matched, count, total


def lookup_resistance(anchor, doc_tokens):
    """How hard the probe is to answer by reading the README, comments and docstrings. 0.0 when those words alone would
    already earn support (every required group and the minimum coverage matched); otherwise 1 minus the share of groups
    they match. Rounded to 2 decimals."""
    if not doc_tokens:
        return 1.0
    ok, _bucket, _matched, count, total = supported(anchor, list(doc_tokens))
    if ok:
        return 0.0
    return round(1.0 - (count / total if total else 0.0), 2)
