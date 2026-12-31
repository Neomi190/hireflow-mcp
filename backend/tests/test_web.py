"""The web page's REST API, and the skills check."""

import pytest
from fastapi.testclient import TestClient

from backend.matching.match import compile_skills, matching, skills_from_cv
from backend.models.database import Database
from backend.models.schemas import CompanyIn, CvIn, JobIn, KitIn
from backend.services.jobs import JobService
from backend.services.kits import KitService
from backend.services.providers import FoundJob, ProviderError
from backend.services.scanner import ScanService
from backend.web.app import create_app

CV = "# נעמה כהן\nסטודנטית לתכנות\n## מיומנויות\n- שפות: Python, C#, Java\n- שרת: Node.js, REST API\n- עבודה עם Claude"
SITE = "https://example.com/"


@pytest.fixture
def system(tmp_path):
    db = Database(tmp_path / "test.db")
    jobs = JobService(db)
    jobs.add_company(CompanyIn(name="Demo", careers_url="https://jobs.lever.co/demo"))
    jobs.add_company(CompanyIn(name="Office"))
    KitService(db).set_master_cv(CvIn(content=CV))
    site = {"jobs": [FoundJob("Junior Python Developer", SITE + "1", "Tel Aviv", "Python and Node"),
                     FoundJob("Senior Accountant", SITE + "2", "Haifa", "Excel")]}

    def fetch(*_):
        if site["jobs"] is None:
            raise ProviderError("HTTP 503")
        return site["jobs"]
    client = TestClient(create_app(db, ScanService(db, fetch=fetch)), base_url="http://127.0.0.1",
                        headers={"X-HireFlow": "1"})
    assert client.post("/api/companies/1/scan").json()["data"]["new_jobs"] == 2
    return db, client, site


def data(response):
    body = response.json()
    assert body["ok"], body
    return body["data"]


def test_skills_are_whole_words():
    skills = skills_from_cv(CV)
    assert skills == ["Python", "C#", "Java", "Node.js", "REST API", "Claude"]
    patterns = compile_skills(skills)
    assert matching(patterns, "JavaScript, C++ and restful") == []
    assert matching(patterns, "java; C#, nodejs, REST APIs") == ["C#", "Java", "Node.js", "REST API"]


def test_best_match_comes_first_and_filters_work(system):
    _, client, _ = system
    found = data(client.get("/api/jobs"))
    assert found["total"] == 2 and found["jobs"][0]["skills"] == ["Python", "Node.js"]
    assert data(client.get("/api/jobs?entry_level=true"))["total"] == 1
    assert data(client.get("/api/jobs?location=חיפה"))["total"] == 1
    client.post("/api/jobs/2/favorite", json={"value": True})
    assert [j["id"] for j in data(client.get("/api/jobs?favorites=true"))["jobs"]] == [2]
    assert client.get("/api/jobs?limit=5000").status_code == 400


def test_companies(system):
    _, client, _ = system
    first, second = data(client.get("/api/companies"))
    assert (first["name"], first["jobs"], first["entry_level"], first["can_scan"]) == ("Demo", 2, 1, True)
    assert (second["jobs"], second["can_scan"]) == (0, False)


def test_checking_one_job_right_now(system):
    _, client, site = system
    assert data(client.post("/api/jobs/1/check"))["job"]["is_open"] is True
    site["jobs"] = None  # the site is down: not checked, and the job stays open
    down = data(client.post("/api/jobs/1/check"))
    assert down["checked"] is False and down["job"]["is_open"] is True
    site["jobs"] = []
    gone = data(client.post("/api/jobs/1/check"))
    assert gone["checked"] is True and gone["job"]["is_open"] is False


def test_job_saved_by_hand_cannot_be_checked(system):
    db, client, _ = system
    job = JobService(db).add_job(JobIn(company_id=2, title="Clerk", url=SITE + "9"))
    assert data(client.post(f"/api/jobs/{job['id']}/check"))["reason"] == "not_supported"


def test_application_flow(system):
    _, client, _ = system
    assert data(client.post("/api/applications", json={"job_id": 1, "method": "site"}))["status"] == "applied"
    assert client.post("/api/applications", json={"job_id": 1}).json()["error"]["code"] == "ALREADY_APPLIED"
    data(client.post("/api/applications/1/status", json={"status": "technical_interview"}))
    data(client.post("/api/applications/1/interviews", json={"scheduled_at": "2090-01-01T10:00"}))
    summary = data(client.get("/api/summary"))
    assert (summary["name"], summary["applications"], summary["in_process"]) == ("נעמה", 1, 1)
    assert summary["interviews"][0]["company"] == "Demo"
    data(client.delete("/api/applications/1"))
    assert data(client.get("/api/applications")) == []


def test_kits_and_download(system):
    db, client, _ = system
    KitService(db).create_kit(KitIn(job_id=1, resume=CV, recruiter_message="שלום, אשמח להגיש מועמדות",
                                    match_summary="מתאים מאוד בגלל Python"))
    [kit] = data(client.get("/api/kits"))
    assert client.get(f"/api/kits/{kit['id']}/resume").content[:2] == b"PK"
    assert client.get("/api/kits/99/resume").status_code == 404


def test_other_websites_are_blocked(system):
    _, client, _ = system
    assert client.post("/api/scan", headers={"X-HireFlow": ""}).status_code == 403
    assert client.get("/api/summary", headers={"Host": "evil.com"}).status_code == 400


def test_the_page_itself_is_served(system):
    _, client, _ = system
    page = client.get("/")
    assert "HireFlow" in page.text and "default-src 'self'" in page.headers["content-security-policy"]
    assert client.get("/app.js").status_code == 200
