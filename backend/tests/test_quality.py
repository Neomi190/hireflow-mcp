"""Rules that every tool must follow, timeouts, and a server that stays awake during a scan."""

import asyncio
import json
import time
from pathlib import Path

import httpx
import pytest
from fastmcp import Client

from backend import server
from backend.models.database import Database
from backend.models.schemas import BriefQueueIn, CompanyIn, JobIn
from backend.services import providers
from backend.services.briefs import BriefService
from backend.services.jobs import JobService
from backend.utils.responses import AppError, ErrorCode, structured


def test_every_tool_says_when_to_use_it_and_what_it_returns():
    async def go():
        async with Client(server.mcp) as client:
            return await client.list_tools()
    for tool in asyncio.run(go()):
        assert "Use when" in tool.description and "Returns" in tool.description, tool.name


def test_a_site_that_never_answers_is_reported():
    def silent(request):
        raise httpx.ReadTimeout("too slow", request=request)
    client = httpx.Client(transport=httpx.MockTransport(silent))
    waits = []
    with pytest.raises(providers.ProviderError, match="ReadTimeout"):
        providers.download(client, "https://example.com", pause=waits.append)
    assert waits == [1, 2]  # it tried three times


def test_async_tools_return_the_same_shape():
    @structured
    async def bad():
        raise AppError(ErrorCode.JOB_NOT_FOUND, "No job", "Search first")
    assert asyncio.run(bad()) == {"ok": False, "error": {
        "code": "JOB_NOT_FOUND", "message": "No job", "hint": "Search first"}}


def test_server_answers_while_a_scan_is_running(monkeypatch):
    monkeypatch.setattr(server.scanner, "scan", lambda _: time.sleep(1) or {})
    monkeypatch.setattr(server.service, "list_companies", lambda: {"total": 0})

    async def go():
        async with Client(server.mcp) as client:
            scan = asyncio.create_task(client.call_tool("scan_jobs", {}))
            await asyncio.sleep(0.2)
            await client.call_tool("list_companies", {})
            still_scanning = not scan.done()
            await scan
            return still_scanning
    assert asyncio.run(go())


def test_long_text_is_cut_and_marked(tmp_path):
    db = Database(tmp_path / "test.db")
    jobs = JobService(db)
    jobs.add_company(CompanyIn(name="Demo"))
    for number, text in enumerate(["short", "x" * 9000]):
        jobs.add_job(JobIn(company_id=1, title="Junior Dev", url=f"https://e.com/{number}", description=text))
    assert jobs.get_job(2, 500)["truncated"] and not jobs.get_job(1, 500)["truncated"]
    marks = {j["job_id"]: j["truncated"] for j in BriefService(db).queue(BriefQueueIn())["jobs"]}
    assert marks == {1: False, 2: True}


def test_example_config_is_valid_json():
    file = Path(__file__).parents[1] / "examples" / "claude_desktop_config.example.json"
    assert "hireflow" in json.loads(file.read_text(encoding="utf-8"))["mcpServers"]
