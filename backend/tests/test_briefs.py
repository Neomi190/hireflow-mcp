"""Short Hebrew requirements and CV advice."""

import pytest
from pydantic import ValidationError

from backend.matching.ads import requirements_part
from backend.models.database import Database
from backend.models.schemas import BriefQueueIn, BriefsIn, CompanyIn, JobSearchIn
from backend.services.briefs import BriefService
from backend.services.jobs import JobService
from backend.services.providers import FoundJob
from backend.services.scanner import ScanService
from backend.utils.responses import AppError

AD = "About us\nWe are great.\n\nRequirements:\n- 2 years of Python"


@pytest.fixture
def system(tmp_path):
    db = Database(tmp_path / "test.db")
    jobs = JobService(db)
    jobs.add_company(CompanyIn(name="Demo", careers_url="https://jobs.lever.co/demo"))
    site = [FoundJob("Junior Dev", "https://e.com/1", "Haifa", AD), FoundJob("Senior Dev", "https://e.com/2", "Haifa", AD),
            FoundJob("CFO", "https://e.com/3", "Haifa", AD)]
    scanner = ScanService(db, fetch=lambda *_: list(site))
    scanner.scan(1)
    return jobs, BriefService(db), site, scanner


def test_requirements_are_found_inside_a_long_ad():
    assert requirements_part(AD).startswith("Requirements:")
    assert requirements_part("הקדמה\nדרישות התפקיד:\n- תואר").startswith("דרישות")
    assert requirements_part("No title here") == "No title here"


def test_my_jobs_first_and_other_jobs_only_on_request(system):
    jobs, briefs, _, _ = system
    jobs.set_favorite(2, True)
    assert [j["job_id"] for j in briefs.queue(BriefQueueIn())["jobs"]] == [2, 1]
    assert briefs.queue(BriefQueueIn(all_jobs=True))["waiting"] == 3


def test_saved_brief_is_shown_and_removed_when_the_ad_changes(system):
    jobs, briefs, site, scanner = system
    item = {"job_id": 1, "must": ["שנתיים ניסיון ב-Python"], "cv_changes": ["להעלות את HireFlow לראש הרשימה"]}
    assert briefs.save(BriefsIn(briefs=[item, {**item, "job_id": 99}])) == {"saved": 1, "missing_job_ids": [99]}

    def shown():
        return next(j for j in jobs.search_jobs(JobSearchIn())["jobs"] if j["id"] == 1)["brief"]
    assert shown()["must"] == item["must"] and shown()["advantage"] == []
    assert briefs.queue(BriefQueueIn())["waiting"] == 0
    scanner.scan(1)
    assert shown() is not None  # same ad, the brief stays
    site[0] = FoundJob("Junior Dev", "https://e.com/1", "Haifa", AD + "\n- A degree")
    scanner.scan(1)
    assert shown() is None


def test_bad_briefs_are_refused(system):
    _, briefs, _, _ = system
    with pytest.raises(AppError):
        briefs.save(BriefsIn(briefs=[{"job_id": 99, "must": []}]))
    with pytest.raises(ValidationError):
        BriefsIn(briefs=[{"job_id": 1, "must": ["א" * 500]}])
