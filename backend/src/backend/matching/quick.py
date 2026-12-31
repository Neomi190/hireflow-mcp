"""An instant Hebrew summary of an ad, made by simple word rules. No AI, so it is ready the moment a job is saved.

It reports only what is written in the ad and can miss things. Claude's brief (briefs.py) replaces it.
"""

import re

from .ads import INSTEAD, requirements_part, work_years
from .match import compile_skills, matching

TECH = compile_skills([
    "Python", "Java", "JavaScript", "TypeScript", "C#", "C++", ".NET", "Golang", "Rust", "Ruby", "PHP", "Kotlin", "Swift",
    "Scala", "Matlab", "Verilog", "React", "Angular", "Vue", "Node.js", "HTML", "CSS", "Spring", "Django", "FastAPI",
    "SQL", "MySQL", "PostgreSQL", "MongoDB", "Redis", "Kafka", "Spark", "Snowflake", "AWS", "Azure", "GCP", "Docker",
    "Kubernetes", "Terraform", "Jenkins", "Linux", "Bash", "Git", "CI/CD", "Selenium", "Playwright", "Cypress", "Excel",
    "Tableau", "Power BI", "Salesforce", "Jira", "Figma", "LLM", "PyTorch", "TensorFlow"])

FIELDS = [(re.compile(pattern, re.IGNORECASE), name) for pattern, name in [
    (r"\bqa\b|\btest|automation|quality assurance|בדיקות|בודק", "בדיקות תוכנה"),
    (r"devops|\bsre\b|site reliability", "תשתיות וענן (DevOps)"),
    (r"security|cyber|\bsoc\b|סייבר|אבטחת", "אבטחת מידע וסייבר"),
    (r"full[ -]?stack|פול ?סטאק", "פיתוח צד לקוח וצד שרת"),
    (r"front[ -]?end|\breact\b|\bangular\b|\bui developer", "פיתוח צד לקוח"),
    (r"back[ -]?end", "פיתוח צד שרת"),
    (r"machine learning|deep learning|algorithm|\bai\b|\bml\b|\bllm\b|אלגורית", "אלגוריתמים ובינה מלאכותית"),
    (r"data|\bbi\b|analyst|נתונים|אנליסט", "נתונים"),
    (r"hardware|chip|vlsi|\basic\b|fpga|verification|electrical|board design|חומרה", "חומרה ושבבים"),
    (r"product (?:manager|owner|marketing)|מנהל\S* מוצר", "ניהול מוצר"),
    (r"support|help ?desk|תמיכה", "תמיכה טכנית"),
    (r"sales|account|business development|מכירות", "מכירות"),
    (r"marketing|content|שיווק", "שיווק"), (r"design|מעצב", "עיצוב"),
    (r"\bhr\b|recruit|talent|human resources|people partner|גיוס|משאבי אנוש", "גיוס ומשאבי אנוש"),
    (r"financ|accountant|controller|payroll|כספים|חשב", "כספים"),
    (r"software|developer|programmer|engineer|מפתח|תוכנה|מתכנת", "פיתוח והנדסה"),
]]

DEGREE = re.compile(r"\b(?:bachelor|b\.?sc|m\.?sc|degree in|(?:academic|university|engineering|science) degree)|תואר",
                    re.IGNORECASE)
ADVANTAGE = re.compile(r"advantage|\ba plus\b|preferred|nice to have|bonus|יתרון", re.IGNORECASE)
STUDYING = re.compile(r"student|pursuing|currently (?:studying|enrolled)|סטודנט", re.IGNORECASE)
WORK = [(re.compile(pattern, re.IGNORECASE), name) for pattern, name in [
    (r"\bstudent (?:position|role|job)|\bintern(?:ship)?\b|משרת סטודנט", "משרת סטודנט או התמחות"),
    (r"part[ -]time|משרה חלקית|חצי משרה", "חלקית"), (r"\bhybrid\b|היברידי", "היברידית"),
    (r"remote (?:work|position|role|job)|fully remote|עבודה מהבית", "מהבית")]]


def _years(description: str) -> str | None:
    texts = [f"{first} עד {last} שנים" if last else f"{first}+ שנים" if plus else "שנה" if first == 1 else f"{first} שנים"
             for first, last, plus in work_years(description)]
    return " / ".join(list(dict.fromkeys(texts))[:2]) or None


def _degree(lines: list[str]) -> str | None:
    line = next((x for x in lines if DEGREE.search(x)), None)
    if line is None:
        return None
    if ADVANTAGE.search(line):
        return "יתרון"
    if STUDYING.search(line):
        return "מוזכרים לימודים לתואר"
    return "תואר או ניסיון מקביל" if INSTEAD.search(line) else "מוזכר תואר"


def quick_brief(title: str, description: str, cv: str) -> dict:
    """facts: what the ad says. raise_up and missing: what to do with my CV."""
    needs = requirements_part(description, 4000)
    lines = needs.splitlines()
    everything = f"{title}\n{description}"
    tech = matching(TECH, f"{title}\n{needs}")
    in_cv = set(matching(TECH, cv))
    facts = {
        "תחום": next((name for pattern, name in FIELDS if pattern.search(title)), None),
        "ניסיון": _years(description),
        "תואר": _degree(lines),
        "אנגלית": "מוזכרת" if re.search(r"\benglish\b|אנגלית", needs, re.IGNORECASE) else None,
        "טכנולוגיות": ", ".join(tech[:8]) or None,
        "צורת עבודה": ", ".join(name for pattern, name in WORK if pattern.search(everything)) or None,
    }
    return {"facts": [{"label": k, "text": v} for k, v in facts.items() if v],
            "raise_up": [x for x in tech if x in in_cv][:6] if cv else [],
            "missing": [x for x in tech if x not in in_cv][:6] if cv else []}
