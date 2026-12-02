"""PII scrubber: what reaches a scorer is the resume with the header, education, name, contact details, college,
location and gender cues removed.

Order matters and is fixed by the design: the candidate's git identity (name and email) is read from the *original*
header first (see forensics.identity), then the scrubbed text is built. The scrubbed text feeds claim extraction and
relevance ranking; its SHA-256 is the fairness canary recorded in `heuristics`. Resume *quotes* used as evidence come
from the original text (the harness checks quotes against the original), and only from project and skills bullets.

If the header cannot be parsed (no section heading at all) the first 5 lines are dropped and SCRUB_FALLBACK is recorded.
"""
import hashlib
import re

_EMAIL = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
_PHONE = re.compile(r"(?<!\d)(?:\+?\d[\d\s().\-]{7,}\d)(?!\d)")
_PROFILE_URL = re.compile(r"https?://(?:www\.)?(?:linkedin\.com|facebook\.com|instagram\.com|twitter\.com|x\.com)/\S+", re.I)
GENDER_CUES = re.compile(r"(?i)\b(he|she|him|her|his|hers|himself|herself|mr|mrs|ms|miss|sir|madam|male|female|"
                         r"man|woman|boy|girl|gentleman|lady|husband|wife|father|mother|son|daughter|"
                         r"brother|sister|sri|smt|shri)\b\.?")
_COLLEGE = re.compile(r"(?i)\b([A-Z][\w']*(?:\s+[A-Z][\w']*){0,5}\s+(?:University|Institute|Institution|College|School|Vidyapith|Academy|Polytechnic|Vidyalaya))\b")
EDU_HEADINGS = ("education", "academics", "academic background", "qualifications", "personal details",
                "personal information", "contact", "references", "declaration", "hobbies", "interests")
PLACEHOLDER = {"name": "[NAME]", "pii": "[REDACTED]"}


def _tokens(text, min_len=3):
    return [t for t in re.findall(r"[A-Za-z][A-Za-z'\-]+", text) if len(t) >= min_len]


def collect(parsed, lines):
    """The words to remove everywhere: name parts, college names, places. Read from the header and education only."""
    name = parsed["header"]["name"] or ""
    secrets = set(t.lower() for t in _tokens(name))
    places = set()
    colleges = set()
    header_text = "\n".join(lines[i - 1] for i in parsed["header"]["lines"])
    for piece in re.split(r"[|\n]", header_text):
        piece = piece.strip()
        if not piece or _EMAIL.search(piece) or piece.startswith("http") or piece == name:
            continue
        for part in piece.split(","):
            if part.strip():
                places.add(part.strip().lower())
                places.update(t.lower() for t in _tokens(part, 4))
    for h, start, end in parsed["sections"]:
        if h in EDU_HEADINGS:
            body = "\n".join(lines[start:end])
            for m in _COLLEGE.finditer(body):
                colleges.add(m.group(1).strip().lower())
                colleges.update(t.lower() for t in _tokens(m.group(1), 4))
            for m in re.finditer(r"\b(?:at|in)\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)\b", body):
                places.add(m.group(1).lower())
            for tail in re.findall(r",\s*([A-Z][a-z]+(?: [A-Z][a-z]+)?)\s*(?:\(|\d|-|$)", body, re.M):
                places.add(tail.lower())
    generic = {"institute", "technology", "engineering", "university", "college", "school", "science", "computer",
               "higher", "secondary", "class", "bachelor", "master", "the", "and", "for", "with", "memorial"}
    words = (secrets | colleges | {p for p in places if " " not in p}) - generic
    phrases = sorted({p for p in (colleges | places) if " " in p and len(p) > 6 and not all(w in generic for w in p.split())}, key=lambda s: (-len(s), s))
    return {"name": sorted(secrets), "words": sorted(words, key=lambda s: (-len(s), s)), "phrases": phrases}


_ANY_URL = re.compile(r"https?://\S+", re.I)


def scrub_line(line, secrets):
    """One line with links, emails, phones, name, college, place words and gender cues replaced.

    Every link is replaced: a repository owner's handle usually contains the candidate's name, and links are matched to
    repositories from the original text, so scorers never need them."""
    out = _ANY_URL.sub("[LINK]", line)
    out = _EMAIL.sub(PLACEHOLDER["pii"], out)
    out = _PROFILE_URL.sub(PLACEHOLDER["pii"], out)
    out = _PHONE.sub(PLACEHOLDER["pii"], out)
    for phrase in secrets["phrases"]:
        out = re.sub(re.escape(phrase), PLACEHOLDER["pii"], out, flags=re.I)
    for word in secrets["words"]:
        out = re.sub(r"(?<![\w])%s(?![\w])" % re.escape(word), PLACEHOLDER["name"] if word in secrets["name"] else PLACEHOLDER["pii"], out, flags=re.I)
    return GENDER_CUES.sub(PLACEHOLDER["pii"], out)


def scrub(text, parsed):
    """(scrubbed_text, info). Header and education sections are dropped; the rest is scrubbed line by line.

    The result keeps line numbers aligned with the original (dropped lines become empty lines).
    """
    lines = text.split("\n")
    secrets = collect(parsed, lines)
    drop = set(parsed["header"]["lines"])
    fallback = parsed["fallback"]
    if fallback:
        drop = set(range(1, min(len(lines), 5) + 1))
    for h, start, end in parsed["sections"]:
        if h in EDU_HEADINGS:
            drop.update(range(start, end + 1))
    kept = ["" if (i + 1) in drop else scrub_line(line, secrets) for i, line in enumerate(lines)]
    scrubbed = "\n".join(kept)
    return scrubbed, {"fallback": fallback, "secrets": secrets, "dropped_lines": len(drop)}


def canary(scrubbed_text):
    """SHA-256 of the text actually given to scorers, whitespace-normalised so blank-line changes do not matter."""
    norm = " ".join(scrubbed_text.split())
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()
