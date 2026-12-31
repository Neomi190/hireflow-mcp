"""Saving a job from the Chrome extension, through the real web app."""

import pytest
from fastapi.testclient import TestClient

from backend.models.database import Database
from backend.services.importer import clean_url
from backend.web.app import create_app

JOB = {"title": "Junior Developer", "company": "Acme", "url": "https://acme.com/jobs/7?id=3&utm_source=x#top",
       "description": "Python"}


@pytest.fixture
def client(tmp_path):
    return TestClient(create_app(Database(tmp_path / "test.db")), base_url="http://127.0.0.1",
                      headers={"X-HireFlow": "1"})


def test_clean_url():
    assert clean_url(JOB["url"]) == "https://acme.com/jobs/7?id=3"
    assert clean_url("https://ACME.com/a/") == "https://acme.com/a"


def test_save_then_mark_then_apply_without_duplicates(client):
    assert client.get("/api/lookup", params={"url": JOB["url"]}).json()["data"]["job"] is None
    first = client.post("/api/import", json=JOB).json()["data"]
    assert first["is_new"] and first["job"]["entry_level"]
    again = client.post("/api/import", json={**JOB, "url": "https://acme.com/jobs/7/?id=3", "action": "favorite"}).json()["data"]
    assert not again["is_new"] and again["job"]["id"] == first["job"]["id"] and again["job"]["is_favorite"]
    applied = client.post("/api/import", json={**JOB, "action": "applied", "method": "acme.com"}).json()["data"]
    assert applied["job"]["my_status"] == "applied"
    twice = client.post("/api/import", json={**JOB, "action": "applied"}).json()
    assert twice["error"]["code"] == "ALREADY_APPLIED"
    client.post("/api/import", json={**JOB, "company": "ACME", "url": "https://acme.com/jobs/7?id=4"})
    assert [c["jobs"] for c in client.get("/api/companies").json()["data"]] == [2]


def test_bad_requests_are_refused(client):
    assert client.post("/api/import", json={**JOB, "url": "javascript:alert(1)"}).json()["ok"] is False
    assert client.post("/api/import", json={**JOB, "company": ""}).json()["ok"] is False
    assert client.post("/api/import", json=JOB, headers={"X-HireFlow": ""}).status_code == 403
