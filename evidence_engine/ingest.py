"""Resume and job-description parsing (Gate 1 skeleton level)."""
import re

BULLET = re.compile(r"[-*•][ \t]+(\S.*)")
HEADING = re.compile(r"(#+)[ \t]+(\S.*)")
TITLE_END = re.compile(r"\s+[-|–—]+(?:\s+|$)")


def read_text(path):
    with open(path, "rb") as handle:
        return handle.read().decode("utf-8", "replace")


def has_text(value):
    return re.search(r"\S", value) is not None


def bullet_text(line):
    match = BULLET.fullmatch(line.strip())
    return match.group(1) if match else None


def bullet_items(lines):
    """Bulleted items; an indented continuation line is joined with one space."""
    items = []
    wrapped = False
    for line in lines:
        if bullet_text(line) is not None:
            items.append(line.strip())
            wrapped = True
        elif wrapped and line[:1] in (" ", "\t") and has_text(line):
            items[-1] += " " + line.strip()
        else:
            wrapped = False
    return items


def requirement_lines(job_lines):
    """Bullets under a Requirements heading, else every bullet in the job description."""
    section = []
    level = None
    has_section = False
    for line in job_lines:
        heading = HEADING.fullmatch(line.strip())
        if heading is not None:
            if level is not None and len(heading.group(1)) <= level:
                level = None
            if level is None and heading.group(2).lower().startswith("requirements"):
                level = len(heading.group(1))
                has_section = True
            section.append("")
        elif level is not None:
            section.append(line)
    return bullet_items(section if has_section else job_lines)


def find_in_resume(resume_lines, repo):
    """Project name and claim bullets for a repository, found through its link."""
    link = re.compile(re.escape(repo["url"]) + r"(?![\w-])")
    for index, line in enumerate(resume_lines):
        match = link.search(line)
        if match is None:
            continue
        title = line[:match.start()].strip()
        if not title and index > 0:
            title = resume_lines[index - 1].strip()
        name = TITLE_END.split(title)[0].strip(" \t:(")
        below = []
        for following in resume_lines[index + 1:]:
            wrapped = below and following[:1] in (" ", "\t") and has_text(following)
            if bullet_text(following) is None and not wrapped:
                break
            below.append(following)
        return name or repo["name"], bullet_items(below)
    return repo["name"], []


def first_words(answer, count=8):
    """A quote from an answer: its first words, split as the harness splits quotes."""
    words = [word for word in re.split(r"[ \t\r\n]+", answer) if word]
    quote = " ".join(words[:count])
    return len(words), (quote if has_text(quote) else None)
