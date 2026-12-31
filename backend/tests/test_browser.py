"""Claude opens the page: the real tool, a real server process and a pretend browser."""

import asyncio
import os
import socket
import sys

import httpx
import pytest
from fastmcp import Client
from fastmcp.client.transports import StdioTransport

from backend.models.database import Database
from backend.utils.responses import AppError
from backend.web import browser


def test_running_page_is_used_and_opened_on_the_job(tmp_path, monkeypatch):
    opened = []
    db = Database(tmp_path / "test.db")
    monkeypatch.setattr(browser, "ask", lambda method, path, body=None: {"ok": True, "data": {
        "shown": False, "code": browser.code_version(db)}})
    monkeypatch.setattr(browser.webbrowser, "open", opened.append)
    browser.open_page(db, "home", 7)
    browser.open_page(db, "apps", None)
    browser.open_page(db, "home", application_id=3)
    browser.open_page(db, "home", filters={"company_id": 5, "entry_level": True, "text": None, "location": "חיפה"})
    assert [url.split("/#")[1] for url in opened] == [
        "jobs/7", "apps", "apps/3", "jobs?company_id=5&entry_level=true&location=%D7%97%D7%99%D7%A4%D7%94"]
    with pytest.raises(AppError):
        browser.open_page(db, "http://evil.com", None)


@pytest.mark.skipif(os.name == "nt", reason="would open the real browser")
def test_page_is_started_when_needed(tmp_path):
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = str(free.getsockname()[1])
    env = {**os.environ, "HIREFLOW_DB": str(tmp_path / "test.db"), "HIREFLOW_PORT": port, "BROWSER": "true"}

    async def go():
        async with Client(StdioTransport(sys.executable, ["-m", "backend.server"], env=env, keep_alive=False)) as client:
            missing = await client.call_tool("open_hireflow_page", {"job_id": 5})
            return missing.structured_content, (await client.call_tool("open_hireflow_page", {})).structured_content
    missing, opened = asyncio.run(go())
    assert missing["error"]["code"] == "JOB_NOT_FOUND"
    assert opened == {"ok": True, "data": {"opened": f"http://127.0.0.1:{port}/#home", "in_open_tab": False}}
    page = httpx.get(f"http://127.0.0.1:{port}/", trust_env=False)
    assert "HireFlow" in page.text
    os.system("pkill -f 'backend.web --background'")
