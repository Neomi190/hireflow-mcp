"""Part 3: applications, history, interviews and follow-ups."""

from datetime import date, datetime, timedelta

import pytest
from pydantic import ValidationError

from backend.models.database import Database, Job
from backend.models.schemas import (
    ApplicationIn,
    ApplicationListIn,
    CompanyIn,
    FollowUpIn,
    InterviewIn,
    JobIn,
    JobSearchIn,
    StatusIn,
)
from backend.services.applications import ApplicationService
from backend.services.jobs import JobService
from backend.services.scanner import ScanService
from backend.utils.responses import AppError


@pytest.fixture
def system(tmp_path):
    db = Database(tmp_path / "test.db")
    jobs = JobService(db)
    jobs.add_company(CompanyIn(name="Demo", careers_url="https://jobs.lever.co/demo"))
    for n in (1, 2):
        jobs.add_job(JobIn(company_id=1, title=f"Dev {n}", url=f"https://example.com/{n}"))
    return db, jobs, ApplicationService(db)


def days_ago(n):
    return date.today() - timedelta(days=n)


def test_history_keeps_every_status(system):
    _, jobs, apps = system
    apps.log_application(ApplicationIn(job_id=1, applied_on=days_ago(5), method="site"))
    changed = apps.update_status(StatusIn(application_id=1, status="phone_screen", note="Dana called"))
    assert changed["previous_status"] == "applied"
    full = apps.get_application(1)
    assert [h["status"] for h in full["history"]] == ["applied", "phone_screen"]
    assert full["applied_on"] == days_ago(5).isoformat()
    assert {j["id"]: j["my_status"] for j in jobs.search_jobs(JobSearchIn())["jobs"]} == {1: "phone_screen", 2: None}
    assert apps.list_applications(ApplicationListIn(status="phone_screen"))["total"] == 1
    assert apps.list_applications(ApplicationListIn(status="offer"))["total"] == 0


def test_expected_errors(system):
    _, jobs, apps = system
    apps.log_application(ApplicationIn(job_id=1))
    for code, action in {
        "ALREADY_APPLIED": lambda: apps.log_application(ApplicationIn(job_id=1)),
        "JOB_NOT_FOUND": lambda: apps.log_application(ApplicationIn(job_id=99)),
        "SAME_STATUS": lambda: apps.update_status(StatusIn(application_id=1, status="applied")),
        "APPLICATION_NOT_FOUND": lambda: apps.get_application(99),
        "HAS_APPLICATIONS": lambda: jobs.remove_company(1),
    }.items():
        with pytest.raises(AppError) as error:
            action()
        assert error.value.code == code
    with pytest.raises(ValidationError):
        StatusIn(application_id=1, status="maybe")
    with pytest.raises(ValidationError):
        ApplicationIn(job_id=1, applied_on=date.today() + timedelta(days=2))


def test_closed_job_does_not_change_my_application(system):
    db, jobs, apps = system
    with db.session() as s:  # make job 1 look like a scanned job
        s.get(Job, 1).source = "scan"
    apps.log_application(ApplicationIn(job_id=1))
    apps.update_status(StatusIn(application_id=1, status="technical_interview"))
    assert ScanService(db, fetch=lambda *_: []).scan(1)["closed_jobs"] == 1
    mine = apps.get_application(1)
    assert mine["job_is_open"] is False and mine["status"] == "technical_interview"


def test_interview_details_can_be_added_later(system):
    _, _, apps = system
    apps.log_application(ApplicationIn(job_id=1))
    when = "2026-12-30T10:00"
    apps.log_interview(InterviewIn(application_id=1, scheduled_at=when, notes="Zoom"))
    apps.log_interview(InterviewIn(application_id=1, scheduled_at=when, questions="What is MCP?"))
    [interview] = apps.get_application(1)["interviews"]
    assert (interview["scheduled_at"], interview["notes"], interview["questions"]) == (when, "Zoom", "What is MCP?")


def test_follow_ups(system):
    _, _, apps = system
    apps.log_application(ApplicationIn(job_id=1, applied_on=days_ago(10)))
    apps.log_application(ApplicationIn(job_id=2, applied_on=days_ago(2)))
    due = apps.follow_ups(FollowUpIn(days=7))
    assert [(a["job_id"], a["days_waiting"]) for a in due["applications"]] == [(1, 10)]
    apps.log_interview(InterviewIn(application_id=1, scheduled_at=datetime.now() + timedelta(days=1)))
    assert apps.follow_ups(FollowUpIn(days=7))["total"] == 0  # an interview is coming, no need to nag
    apps.update_status(StatusIn(application_id=2, status="rejected"))
    assert apps.follow_ups(FollowUpIn(days=1))["total"] == 0
