"""The instant Hebrew summary, made without AI."""

from backend.matching.quick import quick_brief

CV = "## Skills\n- Languages: Python, React, JavaScript"


def facts(title, text):
    return {f["label"]: f["text"] for f in quick_brief(title, text, CV)["facts"]}


def test_english_ad_becomes_hebrew_facts():
    ad = ("We are a 20 years old company.\n\nRequirements:\n- 3+ years of experience with Python and Docker\n"
          "- B.Sc. in Computer Science or equivalent experience\n- Fluent English\n\nHybrid work")
    assert facts("Backend Engineer", ad) == {
        "תחום": "פיתוח צד שרת", "ניסיון": "3+ שנים", "תואר": "תואר או ניסיון מקביל", "אנגלית": "מוזכרת",
        "טכנולוגיות": "Python, Docker", "צורת עבודה": "היברידית"}
    result = quick_brief("Backend Engineer", ad, CV)
    assert result["raise_up"] == ["Python"] and result["missing"] == ["Docker"]


def test_hebrew_ad_and_ranges():
    found = facts("בודק/ת תוכנה", "דרישות:\n- ניסיון של 1-2 שנים\n- תואר במדעי המחשב - יתרון")
    assert found["תחום"] == "בדיקות תוכנה" and found["ניסיון"] == "1 עד 2 שנים" and found["תואר"] == "יתרון"


def test_nothing_is_invented():
    assert quick_brief("Something", "A high degree of care. Java", "") == {
        "facts": [{"label": "טכנולוגיות", "text": "Java"}], "raise_up": [], "missing": []}
