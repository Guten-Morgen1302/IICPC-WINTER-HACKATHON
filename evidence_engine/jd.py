"""Job description parsing: Must and Nice requirement items, with fallbacks that never raise.

Rules (from the design): bullets under `Must have` count as Must (weight 2), under `Nice to have` as Nice (weight 1).
Without those headings every bullet under a `Requirements` heading counts as Must (weight 1 each), else every bullet in
the job description does; with no bullets the requirement list is empty. Each item keeps its original line so it can be
cited as a `job_description` quote.
"""
import re

BULLET = re.compile(r"^\s*(?:[-*•●]|\d+[.)])\s+(\S.*)$")
HEADING = re.compile(r"^\s*(#{1,6})\s+(\S.*?)\s*$")
MUST = re.compile(r"(?i)^\s*(?:\*\*|__)?\s*(must[\s-]*have|required|essential|minimum qualifications?)\b[^:]*:?\s*(?:\*\*|__)?\s*:?\s*$")
NICE = re.compile(r"(?i)^\s*(?:\*\*|__)?\s*(nice[\s-]*to[\s-]*have|nice[\s-]*have|preferred|bonus|good to have|plus)\b[^:]*:?\s*(?:\*\*|__)?\s*:?\s*$")
STOP = frozenset("""a an and are as at be by can for from has have how in into is it its of on or our that the their them
this to we what when which who will with you your would should could than then there these those not no do does did any all
each every more most one two three also use used using write written writes reads read make makes take takes able ease
including include includes such like etc good clear knows know about own your against between per""".split())
WEIGHT = {"must": 2, "nice": 1}


def parse(text):
    """List of requirement dicts: {text, line, level ('must'|'nice'), weight, tokens}. Sorted as they appear."""
    lines = text.split("\n")
    items = []
    section = None          # None, 'must', 'nice', 'requirements', 'other'
    saw_labels = any(MUST.match(l) or NICE.match(l) for l in lines)
    for i, line in enumerate(lines, 1):
        if MUST.match(line):
            section = "must"
            continue
        if NICE.match(line):
            section = "nice"
            continue
        h = HEADING.match(line)
        if h:
            title = h.group(2).strip().lower()
            if title.startswith("requirements") or title.startswith("qualifications") or title.startswith("what you"):
                section = "requirements"
            elif section in ("must", "nice") and not saw_labels:
                section = "other"
            else:
                section = "other" if section != "must" and section != "nice" else section
                if not re.match(r"(?i)requirements|qualifications", title) and section in ("must", "nice"):
                    section = "other"
            continue
        b = BULLET.match(line)
        if not b:
            if items and section in ("must", "nice", "requirements") and line[:1] in (" ", "\t") and line.strip():
                items[-1]["text"] += " " + line.strip()          # wrapped bullet
            continue
        if section in ("must", "nice"):
            items.append(_item(b.group(1), i, section, WEIGHT[section]))
        elif section == "requirements" and not saw_labels:
            items.append(_item(b.group(1), i, "must", 1))
    if not items and not saw_labels:
        for i, line in enumerate(lines, 1):
            b = BULLET.match(line)
            if b:
                items.append(_item(b.group(1), i, "must", 1))
    return items


def _item(text, line, level, weight):
    text = text.strip()
    return {"text": text, "line": line, "level": level, "weight": weight, "tokens": tokens(text)}


def tokens(text):
    """Distinct content words (lower case, 3+ letters, no stop words), identifiers split at case and punctuation."""
    found = []
    for word in re.findall(r"[A-Za-z][A-Za-z0-9+#.\-]*[A-Za-z0-9+#]|[A-Za-z]", text):
        for part in re.split(r"[.\-_/]", re.sub(r"([a-z])([A-Z])", r"\1 \2", word)):
            part = part.lower()
            if len(part) >= 3 and part not in STOP and part not in found:
                found.append(part)
        low = word.lower()
        if low in ("c++", "c#", "node.js") and low not in found:
            found.append(low)
    return found
