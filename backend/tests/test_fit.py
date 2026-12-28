"""Only jobs that suit the CV."""

from backend.database import Database
from backend.fit import suits, years_required
from backend.kits import KitService
from backend.providers import FoundJob
from backend.scanner import ScanService
from backend.schemas import BoardFilterIn, CompanyIn, CvIn, JobSearchIn
from backend.dashboard import Dashboard
from backend.services import JobService

CV = "# Demo\n## Skills\n- Languages and tools: Python, React, Git, and more things that I learned"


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
