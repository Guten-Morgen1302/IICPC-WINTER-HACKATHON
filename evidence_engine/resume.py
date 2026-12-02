"""Resume parsing: header, sections, projects (title, dates, repository link, bullets) and skills.

Layouts handled: caps or markdown section headings; a project title line followed by a link line or with the link
on the same line; bullets with `-`, `*` or a bullet character; wrapped (indented) bullet lines; PDF-extracted text
where bullet lines may be broken at arbitrary points (a line that continues a bullet is joined to it). Nothing here
raises on odd input. Every parsed item keeps the original line numbers so its quote can be cited from the original
resume text (the harness checks quotes against the original, never against a scrubbed copy).
"""
import calendar
import re

BULLET = re.compile(r"^\s*(?:[-*•●▪–]|\d+[.)])\s+(\S.*)$")
MD_HEADING = re.compile(r"^\s*#{1,6}\s+(\S.*?)\s*#*\s*$")
CAPS_HEADING = re.compile(r"^\s*([A-Z][A-Z &/,\-]{2,40})\s*:?\s*$")
URL = re.compile(r"https?://[^\s)>\]|,;]+")
MONTHS = {m.lower(): i for i, m in enumerate(calendar.month_name) if m}
MONTHS.update({m.lower(): i for i, m in enumerate(calendar.month_abbr) if m})
MONTHS["sept"] = 9
_MONTH_RE = "(%s)" % "|".join(sorted(MONTHS, key=len, reverse=True))
_YEAR = r"(20\d\d|19\d\d)"
RANGE = re.compile(_MONTH_RE + r"\.?\s+" + _YEAR + r"\s*(?:-|–|—|to)\s*" + _MONTH_RE + r"\.?\s+" + _YEAR, re.I)
SINGLE = re.compile(_MONTH_RE + r"\.?\s+" + _YEAR, re.I)
YEAR_RANGE = re.compile(r"\b" + _YEAR + r"\s*(?:-|–|—|to)\s*" + _YEAR + r"\b")
WORDS_NUM = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
             "ten": 10, "twelve": 12, "a": 1}
LENGTH = re.compile(r"\b(\d+|one|two|three|four|five|six|seven|eight|nine|ten|twelve|a)[\s-]+(week|month|day|year)s?\b", re.I)
PROJECT_HEADINGS = ("project", "projects", "personal projects", "academic projects", "selected projects", "open source")
SKILL_HEADINGS = ("skills", "technical skills", "technologies", "tech stack", "skills and tools")
_EMAIL = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
_TEAM = re.compile(r"(?i)\b(team of|teammates?|group project|collaborat\w+|contribut\w+|pair(?:ed)?|with (?:my|a|two|three|four|\d+) (?:team|friends|classmates|colleagues)|we (?:built|made|wrote|developed))\b")


def _heading(line):
    """(heading text in lower case, level) when the line is a section heading, else None. Caps headings are level 1."""
    m = MD_HEADING.match(line)
    if m:
        return m.group(1).strip().lower(), len(re.match(r"^\s*(#+)", line).group(1))
    m = CAPS_HEADING.match(line)
    if m and not BULLET.match(line) and not URL.search(line):
        return m.group(1).strip().lower(), 1
    return None


def month_range_days(text):
    """(start_ordinal, end_ordinal, days) of the first date range or single month in `text` (month precise:
    the first day of the first month to the last day of the last month), or None."""
    import datetime
    m = RANGE.search(text)
    if m:
        y1, mo1, y2, mo2 = int(m.group(2)), MONTHS[m.group(1).lower()], int(m.group(4)), MONTHS[m.group(3).lower()]
    else:
        m = SINGLE.search(text)
        if not m:
            y = YEAR_RANGE.search(text)
            if y:
                start = datetime.date(int(y.group(1)), 1, 1)
                end = datetime.date(int(y.group(2)), 12, 31)
                return start.toordinal(), end.toordinal(), (end - start).days + 1
            return None
        y1 = y2 = int(m.group(2))
        mo1 = mo2 = MONTHS[m.group(1).lower()]
    try:
        start = datetime.date(y1, mo1, 1)
        end = datetime.date(y2, mo2, calendar.monthrange(y2, mo2)[1])
    except ValueError:
        return None
    if end < start:
        return None
    return start.toordinal(), end.toordinal(), (end - start).days + 1


def length_days(text):
    """Claimed length in days from a phrase such as 'three months' or '6 weeks', or None."""
    m = LENGTH.search(text)
    if not m:
        return None
    raw = m.group(1).lower()
    n = int(raw) if raw.isdigit() else WORDS_NUM.get(raw)
    if n is None:
        return None
    return n * {"day": 1, "week": 7, "month": 30, "year": 365}[m.group(2).lower()]


def parse(text):
    """Parse resume text. Returns a dict (all keys always present):

    header: {name, name_line, emails, lines}   lines = line numbers before the first section heading
    sections: list of (heading, first_line, last_line) 1-based
    skills: [{label, items, line, text}]
    projects: [{title, name, dates_text, window, claimed_days, url, line, link_line, bullets:[{text, line, lines}], team_words}]
    fallback: True when no section heading was found (the PII scrubber then drops the first 5 lines)
    """
    lines = text.split("\n")
    heads = []
    first_text = next((i for i, l in enumerate(lines) if l.strip()), None)
    for i, line in enumerate(lines):
        h = _heading(line)
        if h and not (i == first_text and re.match(r"^\s*#\s+\S", line)):      # a leading `# Name` is the name, not a section
            heads.append((h[0], i + 1, h[1]))
    if heads:
        base = min(level for _t, _l, level in heads)
        heads = [(t, l) for t, l, level in heads if level == base]            # deeper headings (### Project) stay inside their section
    else:
        heads = []
    sections = []
    for k, (h, start) in enumerate(heads):
        end = (heads[k + 1][1] - 1) if k + 1 < len(heads) else len(lines)
        sections.append((h, start, end))
    first = heads[0][1] if heads else None
    header_lines = list(range(1, (first if first else min(len(lines), 5) + 1)))
    name = None
    name_line = None
    for i in header_lines:
        t = lines[i - 1].strip().strip("#").strip()
        if t and not _EMAIL.search(t) and not URL.search(t) and "|" not in t and len(t.split()) <= 6:
            name, name_line = t, i
            break
    emails = sorted({e.lower() for i in header_lines for e in _EMAIL.findall(lines[i - 1])})
    if not emails:
        emails = sorted({e.lower() for e in _EMAIL.findall(text)})
    out = {"header": {"name": name, "name_line": name_line, "emails": emails, "lines": header_lines},
           "sections": sections, "skills": [], "projects": [], "fallback": not heads}
    for h, start, end in sections:
        body = range(start + 1, end + 1)
        if h in SKILL_HEADINGS:
            for i in body:
                m = re.match(r"^\s*([A-Za-z][A-Za-z /&+.\-]{1,30}):\s*(\S.*)$", lines[i - 1])
                if m:
                    items = [x.strip(" .") for x in re.split(r"[,;]", re.sub(r"\([^)]*\)", "", m.group(2))) if x.strip(" .")]
                    out["skills"].append({"label": m.group(1).strip(), "items": items, "line": i, "text": lines[i - 1].strip()})
        elif h in PROJECT_HEADINGS or h.startswith("project"):
            out["projects"].extend(_projects(lines, start + 1, end))
    if not out["projects"]:
        out["projects"] = _projects_by_links(lines)
    return out


def _projects(lines, first, last):
    """Projects inside a PROJECTS section: a non-bullet title line, an optional link line, then bullets."""
    projects = []
    current = None
    i = first
    while i <= last:
        line = lines[i - 1]
        stripped = line.strip()
        if not stripped:
            i += 1
            continue
        b = BULLET.match(line)
        if b:
            if current is None:
                current = _new_project("Project", i)
                projects.append(current)
            current["bullets"].append({"text": b.group(1).strip(), "line": i, "lines": [i]})
        elif current is not None and current["bullets"] and line[:1] in (" ", "\t"):
            current["bullets"][-1]["text"] += " " + stripped
            current["bullets"][-1]["lines"].append(i)
        elif URL.fullmatch(stripped) and current is not None and not current["bullets"] and current["url"] is None:
            current["url"], current["link_line"] = URL.search(stripped).group(0), i
        elif current is not None and current["bullets"] and not URL.search(stripped) and len(stripped.split()) > 0 \
                and _looks_wrapped(lines, i):
            current["bullets"][-1]["text"] += " " + stripped          # PDF-style broken line
            current["bullets"][-1]["lines"].append(i)
        else:
            stripped = re.sub(r"^#+\s*", "", stripped)
            current = _new_project(stripped, i)
            m = URL.search(stripped)
            if m:
                current["url"], current["link_line"] = m.group(0), i
            projects.append(current)
        i += 1
    for p in projects:
        _finish_project(p)
    return [p for p in projects if p["bullets"] or p["url"]]


def _looks_wrapped(lines, i):
    """A line that is not a title: the previous non-blank line does not end a sentence, or this line is lower case."""
    previous = lines[i - 2].strip() if i >= 2 else ""
    here = lines[i - 1].strip()
    if not previous:
        return False
    return (not re.search(r"[.!?:]$", previous)) or here[:1].islower()


def _new_project(title, line):
    return {"title": title, "name": title, "dates_text": "", "window": None, "claimed_days": None, "url": None,
            "line": line, "link_line": None, "bullets": [], "team_words": False}


_TITLE_SPLIT = re.compile(r"\s+[-|–—]+(?:\s+|$)")


def _finish_project(p):
    title = p["title"]
    url = URL.search(title)
    head = title[:url.start()].strip() if url else title
    p["name"] = _TITLE_SPLIT.split(head)[0].strip(" \t:(|") or head.strip() or "Project"
    p["dates_text"] = title
    rng = month_range_days(title)
    if rng:
        p["window"] = (rng[0], rng[1])
        p["claimed_days"] = rng[2]
    else:
        p["claimed_days"] = length_days(title)
    if p["claimed_days"] is None:
        for b in p["bullets"]:
            days = length_days(b["text"])
            if days:
                p["claimed_days"] = days
                break
    body = " ".join([title] + [b["text"] for b in p["bullets"]])
    p["team_words"] = bool(_TEAM.search(body))


def _projects_by_links(lines):
    """Fallback when there is no PROJECTS heading: every line with a link that is not the header link starts a project."""
    projects = []
    for i, line in enumerate(lines, 1):
        m = URL.search(line)
        if not m or "github.com/" not in m.group(0) and "gitforge" not in m.group(0) and "gitlab" not in m.group(0):
            continue
        if re.fullmatch(r"https?://[^/\s]+/[^/\s]+/?", m.group(0).split("?")[0]):
            continue                    # a profile link, not a repository
        title = lines[i - 2].strip() if not line[:m.start()].strip() and i >= 2 else line[:m.start()].strip()
        p = _new_project(title or "Project", i)
        p["url"], p["link_line"] = m.group(0), i
        j = i + 1
        while j <= len(lines) and (BULLET.match(lines[j - 1]) or lines[j - 1][:1] in (" ", "\t")):
            b = BULLET.match(lines[j - 1])
            if b:
                p["bullets"].append({"text": b.group(1).strip(), "line": j, "lines": [j]})
            elif p["bullets"] and lines[j - 1].strip():
                p["bullets"][-1]["text"] += " " + lines[j - 1].strip()
                p["bullets"][-1]["lines"].append(j)
            j += 1
        _finish_project(p)
        projects.append(p)
    return projects


def match_repo(project, repos):
    """The repo dict a project belongs to: link equality first, then the repo name as a word in the title."""
    link = (project.get("url") or "").rstrip("/").lower()
    for repo in repos:
        if link and link == (repo.get("url") or "").rstrip("/").lower():
            return repo
    for repo in repos:
        if link and (repo.get("url") or "").rstrip("/").lower() and link.startswith((repo["url"]).rstrip("/").lower()):
            return repo
    for repo in repos:
        pattern = r"(?<![\w-])%s(?![\w-])" % re.escape(repo["name"]).replace(r"\-", "[-_ ]?")
        if re.search(pattern, project["title"], re.I):
            return repo
    slug = re.sub(r"[^a-z0-9]", "", project["name"].lower())
    for repo in repos:
        if slug and slug == re.sub(r"[^a-z0-9]", "", repo["name"].lower()):
            return repo
    return None
