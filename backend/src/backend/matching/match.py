"""Which skills from my CV appear in a job? A simple word check, not AI: Claude does the real matching."""

import re

SKILLS_TITLE = re.compile(r"^##\s*(מיומנויות|כישורים|skills|technical skills)", re.IGNORECASE)
WORD = re.compile(r"[A-Za-z][A-Za-z0-9+#.]*[A-Za-z0-9+#]")


def skills_from_cv(cv: str) -> list[str]:
    """Reads lines such as "- Languages: Python, C#" from the skills section."""
    found: dict[str, str] = {}
    inside = False
    for line in cv.splitlines():
        if line.startswith("## "):
            inside = bool(SKILLS_TITLE.match(line))
        elif inside and line.strip():
            for item in line.lstrip("- ").split(":", 1)[-1].split(","):
                item = item.strip()
                names = WORD.findall(item) if re.search(r"[א-ת]", item) else [item] if WORD.search(item) else []
                for name in names:
                    found.setdefault(name.casefold(), name)
    return list(found.values())


def compile_skills(skills: list[str]) -> list[tuple[str, re.Pattern]]:
    patterns = []
    for skill in skills:
        body = re.escape(skill)
        if skill.lower().endswith(".js"):
            body = re.escape(skill[:-3]) + r"(?:\.?js)?"
        patterns.append((skill, re.compile(rf"(?<![\w+#.]){body}s?(?![\w+#])", re.IGNORECASE)))
    return patterns


def matching(patterns: list[tuple[str, re.Pattern]], text: str) -> list[str]:
    return [skill for skill, pattern in patterns if pattern.search(text)]
