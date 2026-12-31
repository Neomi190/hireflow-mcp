"""Scanner tests. No internet: every site is replaced by a fake one (a mock)."""

import json
import sqlite3
from datetime import timedelta

import httpx
import pytest

from backend.models.database import Database, Job, now
from backend.models.schemas import CompanyIn, JobIn, JobSearchIn
from backend.services import providers
from backend.services.jobs import JobService, is_entry_level
from backend.services.providers import FoundJob, ProviderError, detect
from backend.services.scanner import ScanService
from backend.utils.places import is_israel

COMEET_URL = "https://www.comeet.com/jobs/demo/11.001"


def fake_site(body, status=200):
    return httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(status, text=body)))


def job(number, title="Junior Developer", location="Tel Aviv, Israel"):
    return FoundJob(title, f"https://example.com/{number}", location, "text")


@pytest.fixture
def system(tmp_path):
    db = Database(tmp_path / "test.db")
    service = JobService(db)
    service.add_company(CompanyIn(name="Demo", careers_url=COMEET_URL))
    return db, service


# ---------- adapters ----------
def test_comeet():
    data = [{"uid": "1", "name": "Dev; [TLV]", "location": {"name": "HQ", "city": "Tel Aviv", "country": "IL"},
             "url_comeet_hosted_page": "https://c/1", "custom_fields": {"details": [{"name": "About", "value": "<p>A &amp; B</p>"}]}},
            {"uid": "2", "name": "Secret", "is_internal": True}]
    page = f"<script>COMPANY_POSITIONS_DATA = {json.dumps(data)};\nother = [1];</script>"
    found = providers.fetch_jobs(fake_site(page), "comeet", "demo/11.001")
    assert found == [FoundJob("Dev; [TLV]", "https://c/1", "HQ, Tel Aviv, Israel", "About\nA & B")]


def test_greenhouse_lever_ashby_smartrecruiters():
    samples = {
        "greenhouse": {"jobs": [{"title": "Dev", "absolute_url": "https://g/1", "location": {"name": "Haifa"},
                                 "content": "&lt;p&gt;Hi&lt;/p&gt;"}]},
        "lever_eu": [{"text": "Dev", "hostedUrl": "https://l/1", "categories": {"location": "Haifa"}}],
        "ashby": {"jobs": [{"title": "Dev", "jobUrl": "https://a/1", "location": "Haifa"}]},
        "smartrecruiters": {"totalFound": 1, "content": [{"id": "1", "name": "Dev", "location": {"city": "Haifa"}}]},
    }
    for provider, sample in samples.items():
        found = providers.fetch_jobs(fake_site(json.dumps(sample)), provider, "demo")
        assert len(found) == 1 and found[0].title == "Dev" and "Haifa" in found[0].location


def test_lever_adds_israel_only_once():
    for place in ["Ramat Gan", "Ramat Gan, Israel"]:
        sample = [{"text": "Dev", "hostedUrl": "https://l/1", "country": "IL", "categories": {"location": place}}]
        [found] = providers.fetch_jobs(fake_site(json.dumps(sample)), "lever", "demo")
        assert found.location == "Ramat Gan, Israel"


def test_broken_pages_are_errors_not_empty_lists():
    for body, provider in [("<html>new design</html>", "comeet"), ("not json", "greenhouse"), ("{}", "ashby")]:
        with pytest.raises(ProviderError):
            providers.fetch_jobs(fake_site(body), provider, "demo")


def test_retries_wait_longer_each_time():
    waits = []
    with pytest.raises(ProviderError, match="429"):
        providers.download(fake_site("", 429), "https://example.com", pause=waits.append)
    assert waits == [1, 2]


def test_detect_only_accepts_known_sites():
    assert detect(COMEET_URL) == ("comeet", "demo/11.001")
    assert detect("https://jobs.eu.lever.co/mobileye") == ("lever_eu", "mobileye")
    for bad in [None, "http://localhost/admin", "https://www.comeet.com.evil.com/jobs/a/1",
                "https://www.comeet.com/jobs/../x", "https://evil.com/?u=jobs.lever.co/a"]:
        assert detect(bad) is None


# ---------- scanning ----------
def test_second_scan_finds_only_changes(system):
    db, service = system
    company = 1
    pages = [[job(1), job(2), job(3, location="New York")], [job(2), job(4)]]
    scanner = ScanService(db, fetch=lambda *_: pages.pop(0))
    first = scanner.scan(company)
    assert (first["new_jobs"], first["closed_jobs"]) == (2, 0)  # New York is not saved
    second = scanner.scan(company)
    assert (second["new_jobs"], second["closed_jobs"]) == (1, 1)
    assert service.search_jobs(JobSearchIn())["total"] == 2
    assert service.search_jobs(JobSearchIn(include_closed=True))["total"] == 3


def test_failed_scan_never_closes_jobs(system):
    db, service = system
    ScanService(db, fetch=lambda *_: [job(1)]).scan(1)

    def broken(*_):
        raise ProviderError("HTTP 503")
    result = ScanService(db, fetch=broken).scan(1)
    assert result["failed"] == [{"company": "Demo", "reason": "HTTP 503"}]
    assert service.search_jobs(JobSearchIn())["total"] == 1


def test_one_failure_does_not_stop_the_others(system):
    db, service = system
    service.add_company(CompanyIn(name="Good", careers_url="https://jobs.lever.co/good"))
    service.add_company(CompanyIn(name="Office", careers_url="https://example.com"))

    def fetch(_, provider, __):
        if provider == "comeet":
            raise RuntimeError
        return [job(1)]
    result = ScanService(db, fetch=fetch).scan()
    assert result["companies_scanned"] == 1 and len(result["failed"]) == 1
    assert [c["company"] for c in result["cannot_scan"]] == ["Office"]


def test_long_scan_continues_in_the_next_call(system):
    db, service = system
    for n in range(19):
        service.add_company(CompanyIn(name=f"C{n}", careers_url=f"https://jobs.lever.co/c{n}"))
    ticks = iter([0, 0, 100])
    first = ScanService(db, fetch=lambda *_: [], clock=lambda: next(ticks)).scan()
    assert (first["companies_scanned"], first["remaining"]) == (12, 8)
    second = ScanService(db, fetch=lambda *_: []).scan()
    assert (second["companies_scanned"], second["remaining"]) == (8, 0)


def test_jobs_saved_by_hand_are_never_closed_by_a_scan(system):
    db, service = system
    service.add_job(JobIn(company_id=1, title="Dev", url="https://example.com/mine"))
    assert ScanService(db, fetch=lambda *_: []).scan(1)["closed_jobs"] == 0


# ---------- search ----------
def test_filters(system):
    db, service = system
    ScanService(db, fetch=lambda *_: [
        job(1), job(2, "Internal Tools Developer", "Jerusalem, Israel"), job(3, "סטודנט/ית לפיתוח", "חיפה")]).scan(1)

    def count(**filters):
        return service.search_jobs(JobSearchIn(**filters))["total"]
    assert count(location="ירושלים") == count(location="Jerusalem") == 1
    assert count(location="מרכז") == 1
    assert count(entry_level_only=True) == 2
    assert count(found_in_last_days=1) == 3


def test_words():
    assert is_entry_level("Software Engineering Intern") and not is_entry_level("International Sales")
    assert is_israel("Tel Aviv-Yafo") and is_israel("Be'er Sheva") and not is_israel("London")


def test_database_from_part_1_is_upgraded(tmp_path):
    path = tmp_path / "old.db"
    with sqlite3.connect(path) as conn:
        conn.executescript("""
            CREATE TABLE companies (id INTEGER PRIMARY KEY, name VARCHAR NOT NULL, name_key VARCHAR NOT NULL UNIQUE,
                                    careers_url VARCHAR, created_at DATETIME NOT NULL);
            CREATE TABLE jobs (id INTEGER PRIMARY KEY, company_id INTEGER NOT NULL REFERENCES companies(id),
                               title VARCHAR NOT NULL, url VARCHAR NOT NULL, location VARCHAR,
                               description VARCHAR NOT NULL, created_at DATETIME NOT NULL, UNIQUE (company_id, url));
            INSERT INTO companies VALUES (1, 'Wix', 'wix', NULL, '2026-12-21 20:00:00');
            INSERT INTO jobs VALUES (1, 1, 'Dev', 'https://x/1', 'Haifa', '', '2026-12-21 20:00:00');""")
    conn.close()
    for _ in range(2):  # opening it twice is also fine
        service = JobService(Database(path))
    assert service.search_jobs(JobSearchIn())["jobs"][0]["is_open"] is True


# ---------- is the information still fresh? ----------
def make_old(db, days):
    with db.session() as s:
        for saved in s.query(Job):
            saved.last_seen_at = now() - timedelta(days=days)


def only_job(service):
    return service.search_jobs(JobSearchIn())["jobs"][0]


def test_old_information_is_marked_until_a_successful_scan(system):
    db, service = system
    ScanService(db, fetch=lambda *_: [job(1)]).scan(1)
    assert only_job(service)["check_again_before_applying"] is False
    make_old(db, days=3)
    old = only_job(service)
    assert old["is_open"] and old["check_again_before_applying"]

    def broken(*_):
        raise ProviderError("HTTP 503")
    ScanService(db, fetch=broken).scan(1)  # the site did not answer, so the date must not change
    assert only_job(service)["last_seen_on_site"] == old["last_seen_on_site"]

    ScanService(db, fetch=lambda *_: [job(1)]).scan(1)
    assert only_job(service)["check_again_before_applying"] is False


def test_job_saved_by_hand_was_never_seen_on_the_site(system):
    _, service = system
    service.add_job(JobIn(company_id=1, title="Dev", url="https://example.com/mine"))
    saved = only_job(service)
    assert saved["last_seen_on_site"] is None and saved["check_again_before_applying"]
