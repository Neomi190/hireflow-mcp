"""The page follows Claude: one tab, always up to date, also after an update of the code."""

import time

import pytest
from fastapi.testclient import TestClient

from backend import server
from backend.models.database import Database
from backend.web import app as web
from backend.web import browser


@pytest.fixture
def page(tmp_path):
    return TestClient(web.create_app(Database(tmp_path / "test.db")), base_url="http://127.0.0.1",
                      headers={"X-HireFlow": "1"})


def show(page, place):
    return page.post("/api/show", json={"place": place}).json()


def test_a_page_on_the_screen_moves_instead_of_a_new_tab(page):
    page.get("/api/state?visible=1")
    assert show(page, "jobs?company_id=5")["data"]["shown"]
    state = page.get("/api/state?visible=1").json()["data"]
    assert state["seq"] == 1 and state["place"] == "jobs?company_id=5" and state["just_now"]


def test_a_new_tab_opens_once_when_no_page_is_on_the_screen(page):
    page.get("/api/state?visible=0")  # a hidden tab does not count
    assert not show(page, "jobs")["data"]["shown"]
    assert show(page, "jobs")["data"]["shown"]  # the same request again
    assert show(page, "companies")["data"]["shown"]  # the first tab is still opening and will follow


def test_only_real_screens_can_be_shown(page):
    assert show(page, "//evil.com")["ok"] is False


def test_an_old_page_server_is_replaced(tmp_path, monkeypatch):
    calls = []
    running = iter([True, False])

    def ask(method, path, body=None):
        calls.append(path)
        if path == "version":
            return {"ok": True} if next(running) else None
        return {"ok": True, "data": {"code": "old"}}
    monkeypatch.setattr(browser, "ask", ask)
    monkeypatch.setattr(browser.time, "sleep", lambda _: None)
    browser.stop_old_version(Database(tmp_path / "test.db"))
    assert calls == ["state", "stop", "version", "version"]


def test_search_shows_itself_and_never_waits_for_the_page(monkeypatch):
    places = []
    monkeypatch.setenv("HIREFLOW_AUTO_OPEN", "1")

    def slow(_db, page, **where):
        time.sleep(1)
        places.append((page, where.get("filters", {}).get("location")))
        raise RuntimeError("no browser")
    monkeypatch.setattr(browser, "open_page", slow)
    started = time.monotonic()
    assert server.search_jobs(location="חיפה")["ok"]
    assert time.monotonic() - started < 0.9
    server.search_jobs(location="אילת", show_page=False)
    time.sleep(1.5)
    assert places == [("jobs", "חיפה")]
