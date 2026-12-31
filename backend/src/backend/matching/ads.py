"""Reading a job ad with simple rules: where are the requirements, and what do they ask for?"""

import re

REQUIREMENTS = re.compile(
    r"(?im)^\W*(requirements?|qualifications?|what (?:you['’]?ll|we|you) (?:need|bring|have)|who you are|must[- ]haves?|"
    r"about you|what we['’]?re looking for|you have|דרישות|כישורים|מה אנחנו מחפשים)\b[^\n]{0,40}$")


def requirements_part(description: str, size: int = 2200) -> str:
    """The part of a long description that starts at its requirements title."""
    found = REQUIREMENTS.search(description)
    return description[found.start() if found else 0:][:size].strip()


WORDS = {word: str(number) for number, word in enumerate(
    ["one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"], 1)}
NUMBER_WORD = re.compile(rf"\b({'|'.join(WORDS)})\b(?=\+?\s+years)", re.IGNORECASE)
YEARS = re.compile(r"(\d{1,2})\s*(\+)?\s*(?:(?:-|–|—|to)\s*(\d{1,2})\s*\+?)?\s*(?:years?|yrs?|שנים|שנות)(?![\w-])", re.IGNORECASE)
ASKS = re.compile(r"at least|minimum|must|required|approximately|לפחות|חובה", re.IGNORECASE)
EXPERIENCE = re.compile(r"experience|ניסיון|נסיון", re.IGNORECASE)
INSTEAD = re.compile(r"equivalent|or relevant|ניסיון מקביל", re.IGNORECASE)
NOT_WORK = re.compile(r"remaining|until|years old|founded|studies|semester|לסיום|שנותרו", re.IGNORECASE)
ONLY_PLUS = re.compile(r"advantage|\ba plus\b|nice to have|bonus|preferred\W*$|יתרון", re.IGNORECASE)
MASTER = re.compile(r"\bM\.?Sc\b|\bmaster['’]s\b|\bPh\.?D\b|תואר שני", re.IGNORECASE)
BACHELOR = re.compile(r"\bB\.?Sc|\bB\.?A\b|bachelor|תואר ראשון|alternatively", re.IGNORECASE)


def sentences(description: str) -> list[str]:
    return [part for line in requirements_part(description, 6000).splitlines() for part in re.split(r"(?<=[a-z]{3})\.\s+|(?<=[א-ת]{2})\.\s+|;\s+", line)]


def work_years(description: str) -> list[tuple[int, int | None, bool]]:
    """Every demand for years of work, as (from, to, has a plus). "1-3 years" is (1, 3, False)."""
    found = []
    for line in sentences(NUMBER_WORD.sub(lambda m: WORDS[m[1].lower()], description).replace("שנתיים", "2 שנים")):
        if ONLY_PLUS.search(line) or NOT_WORK.search(line):
            continue
        for match in YEARS.finditer(line):
            starts_the_line = not re.search(r"\w", line[:match.start()])
            if int(match[1]) <= 15 and (match[2] or starts_the_line or EXPERIENCE.search(line) or ASKS.search(line)):
                found.append((int(match[1]), int(match[3]) if match[3] else None, bool(match[2])))
    return found


def years_required(description: str) -> int:
    """The smallest number of years the ad accepts. Advantages do not count."""
    return max((first for first, _, _ in work_years(description)), default=0)


def needs_master(description: str) -> bool:
    return any(MASTER.search(line) and not (BACHELOR.search(line) or INSTEAD.search(line) or ONLY_PLUS.search(line))
               for line in sentences(description))
