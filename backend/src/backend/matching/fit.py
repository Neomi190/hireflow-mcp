"""Which jobs suit my CV? Word rules, not AI: they remove what clearly does not suit, and Claude judges the rest.

Reading an ad is slow and searching must be fast, so each ad is analysed once, when it is saved (see database.py).
A search only compares the saved facts with the CV.
"""

import json
import re
from functools import lru_cache

from .ads import needs_master, years_required
from .match import matching
from .quick import FIELDS, TECH

RULES = 1  # raise it after changing a rule, and every saved ad is analysed again
MAX_YEARS = 2  # a job that asks for more than this is not for a beginner
SENIOR = re.compile(
    r"\b(senior|sr|lead|leader|manager|head|director|principal|architect|staff|experienced|expert|vp|chief|founding"
    r"|mid[- ]level)\b|בכיר|ראש צוות|מנהל|מוביל|מנוסה", re.IGNORECASE)
OTHER_WORK = re.compile(r"market|designer|sales|account executive|technician|financial|legal|מכירות|שיווק", re.IGNORECASE)
MY_FIELDS = {"בדיקות תוכנה", "תשתיות וענן (DevOps)", "אבטחת מידע וסייבר", "פיתוח צד לקוח וצד שרת", "פיתוח צד לקוח",
             "פיתוח צד שרת", "אלגוריתמים ובינה מלאכותית", "נתונים", "תמיכה טכנית", "פיתוח והנדסה"}


def analyse(title: str, description: str) -> str:
    """Everything a search needs to know about one ad, as JSON."""
    field = next((name for pattern, name in FIELDS if pattern.search(title)), None)
    return json.dumps({
        "rules": RULES, "ad": bool(description),
        "role": field in MY_FIELDS and not SENIOR.search(title) and not OTHER_WORK.search(title),
        "years": years_required(description), "master": needs_master(description),
        "tech": matching(TECH, f"{title}\n{description}")}, ensure_ascii=False)


@lru_cache(maxsize=8)
def my_tech(cv: str) -> frozenset[str]:
    return frozenset(matching(TECH, cv))


def common_skills(facts: dict, cv: str) -> list[str]:
    mine = my_tech(cv)
    return [skill for skill in facts["tech"] if skill in mine]


def suits(facts: dict, cv: str) -> bool:
    if not cv:
        return True  # nothing to compare with
    if not facts["role"]:
        return False
    if not facts["ad"]:
        return True  # the ad was not saved, so only its title is known
    return facts["years"] <= MAX_YEARS and not facts["master"] and bool(common_skills(facts, cv))


def best_first(jobs: list, cv: str) -> list:
    """My own jobs always, and the suitable ones: beginner titles first, then the most skills shared with the CV."""
    good = [job for job in jobs if job.is_mine or suits(job.about, cv)]
    return sorted(good, key=lambda j: (j.is_favorite, j.source == "manual", j.entry_level,
                                       len(common_skills(j.about, cv)), j.id), reverse=True)
