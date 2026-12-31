"""Only jobs that suit the CV."""

import json

import pytest

from backend.matching import fit
from backend.matching.ads import years_required
from backend.models import database
from backend.models.database import Database, Job
from backend.models.schemas import BoardFilterIn, CompanyIn, CvIn, JobIn, JobSearchIn
from backend.services.dashboard import Dashboard
from backend.services.jobs import JobService
from backend.services.kits import KitService
from backend.services.providers import FoundJob
from backend.services.scanner import ScanService

CV = "# Demo\n## Skills\n- Languages and tools: Python, React, Git, and more things that I learned"


def suits(title, description, cv):
    return fit.suits(json.loads(fit.analyse(title, description)), cv)


def ad(line):
    return f"About\n\nRequirements:\n- {line}"


def test_what_suits_a_beginner_developer():
    assert suits("Backend Developer", ad("1-3 years of experience with Python"), CV)
    assert suits("Backend Developer", ad("Python\n- 5 years of experience - advantage"), CV)
    assert suits("QA Engineer", "", CV)  # the ad was not saved: do not hide it
    assert not suits("Senior Backend Developer", ad("Python"), CV)
    assert not suits("Backend Developer", ad("5+ years of experience with Python"), CV)
    assert not suits("Backend Developer", ad("Ruby"), CV)
    assert not suits("Brand Designer", ad("React"), CV)
    assert suits("Brand Designer", ad("React"), "")  # no CV, nothing to compare
    assert years_required(ad("ניסיון של 3 שנים")) == 3


def test_search_and_page_agree(tmp_path):
    db = Database(tmp_path / "test.db")
    jobs = JobService(db)
    jobs.add_company(CompanyIn(name="Demo", careers_url="https://jobs.lever.co/demo"))
    site = [FoundJob("Junior React Developer", "https://e.com/1", "Haifa, Israel", ad("React")),
            FoundJob("Python Developer", "https://e.com/2", "Haifa, Israel", ad("Python, React, Git")),
            FoundJob("Enterprise Account Executive", "https://e.com/3", "Haifa, Israel", ad("Python"))]
    ScanService(db, fetch=lambda *_: site).scan(1)
    KitService(db).set_master_cv(CvIn(content=CV))
    found = jobs.search_jobs(JobSearchIn(for_me=True))
    assert [j["title"] for j in found["jobs"]] == ["Junior React Developer", "Python Developer"]
    assert found["hidden_not_suitable"] == 1 and found["jobs"][1]["skills_in_cv"] == ["Python", "React", "Git"]
    assert jobs.search_jobs(JobSearchIn())["total"] == 3
    page = Dashboard(db).jobs(BoardFilterIn(for_me=True))
    assert [j["id"] for j in page["jobs"]] == [j["id"] for j in found["jobs"]]
    assert Dashboard(db).summary()["for_me"] == 2


def test_years_are_found_without_the_word_experience():
    assert years_required(ad("5+ years building backend systems")) == 5
    assert years_required(ad("Approximately three years of algorithm work")) == 3
    assert years_required(ad("At least 2 years in product testing. Python is a big advantage")) == 2
    assert years_required(ad("0–2 years of experience in testing - MUST")) == 0
    assert years_required(ad("Student with at least 2 years remaining until graduation")) == 0
    assert years_required("We are a 20 years old company") == 0


def test_a_second_degree_and_other_professions_do_not_suit():
    assert not suits("Data Scientist", ad("M.Sc. in Computer Science\n- Python"), CV)
    assert suits("Data Engineer", ad("B.Sc. or M.Sc. in Computer Science\n- Python"), CV)
    assert not suits("Full Stack Growth Marketer", "", CV)


def test_what_i_saved_or_marked_is_never_hidden(tmp_path):
    db = Database(tmp_path / "test.db")
    jobs = JobService(db)
    jobs.add_company(CompanyIn(name="Office"))
    jobs.add_job(JobIn(company_id=1, title="Student in a public office", url="https://e.com/9"))
    KitService(db).set_master_cv(CvIn(content=CV))
    assert jobs.search_jobs(JobSearchIn(for_me=True))["total"] == 1
    assert Dashboard(db).jobs(BoardFilterIn(for_me=True))["total"] == 1


def test_ads_are_analysed_when_saved_and_after_new_rules(tmp_path, monkeypatch):
    path = tmp_path / "test.db"
    jobs = JobService(Database(path))
    jobs.add_company(CompanyIn(name="Demo"))
    jobs.add_job(JobIn(company_id=1, title="Dev", url="https://e.com/1", description=ad("Python")))

    def saved():
        with Database(path).session() as s:
            return json.loads(s.get(Job, 1).facts)
    assert saved()["tech"] == ["Python"]
    monkeypatch.setattr(fit, "RULES", 99)
    monkeypatch.setattr(database, "RULES", 99)
    assert saved()["rules"] == 99


def test_a_search_does_not_read_the_ads_again(tmp_path, monkeypatch):
    db = Database(tmp_path / "test.db")
    jobs = JobService(db)
    jobs.add_company(CompanyIn(name="Demo"))
    jobs.add_job(JobIn(company_id=1, title="Python Developer", url="https://e.com/1", description=ad("Python")))
    KitService(db).set_master_cv(CvIn(content=CV))
    monkeypatch.setattr(database, "analyse", lambda *_: pytest.fail("the ad was analysed during a search"))
    assert jobs.search_jobs(JobSearchIn(for_me=True))["total"] == 1
