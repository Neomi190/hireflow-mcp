"""Which jobs suit my CV? Word rules, not AI: they remove what clearly does not suit, and Claude judges the rest."""

import re

from .match import matching
from .quick import ADVANTAGE, EXPERIENCE, FIELDS, TECH, YEARS
from .briefs import requirements_part

MAX_YEARS = 2  # a job that asks for more than this is not for a beginner
SENIOR = re.compile(
    r"\b(senior|sr|lead|leader|manager|head|director|principal|architect|staff|experienced|expert|vp|chief)\b"
    r"|בכיר|ראש צוות|מנהל|מוביל|מנוסה", re.IGNORECASE)
MY_FIELDS = {"בדיקות תוכנה", "תשתיות וענן (DevOps)", "אבטחת מידע וסייבר", "פיתוח צד לקוח וצד שרת", "פיתוח צד לקוח",
             "פיתוח צד שרת", "אלגוריתמים ובינה מלאכותית", "נתונים", "תמיכה טכנית", "פיתוח והנדסה"}


def years_required(description: str) -> int:
    """The smallest number of years the ad accepts: "1-3 years" is 1. Advantages do not count."""
    found = [int(number) for line in requirements_part(description, 4000).splitlines()
             if EXPERIENCE.search(line) and not ADVANTAGE.search(line)
             for number, _ in YEARS.findall(line)]
    return max(found, default=0)


def suits(title: str, description: str, cv: str) -> bool:
    if not cv:
        return True  # nothing to compare with
    if SENIOR.search(title):
        return False
    if next((name for pattern, name in FIELDS if pattern.search(title)), None) not in MY_FIELDS:
        return False
    if not description:
        return True  # the ad was not saved, so only its title is known
    return years_required(description) <= MAX_YEARS and bool(common_skills(title, description, cv))


def common_skills(title: str, description: str, cv: str) -> list[str]:
    mine = set(matching(TECH, cv))
    return [skill for skill in matching(TECH, f"{title}\n{description}") if skill in mine]


def best_first(jobs: list, cv: str) -> list:
    """Only the suitable jobs: beginner titles first, then the ones that share the most skills with the CV."""
    good = [job for job in jobs if suits(job.title, job.description, cv)]
    return sorted(good, key=lambda j: (j.entry_level, len(common_skills(j.title, j.description, cv)), j.id), reverse=True)
