"""Plays the role of Claude: starts the real server over stdio and calls its tools."""

import asyncio
import sys

from fastmcp import Client
from fastmcp.client.transports import StdioTransport

URL = "https://example.com/jobs/1"


def run(tmp_path, scenario):
    async def go():
        transport = StdioTransport(sys.executable, ["-m", "backend.server"],
                                   env={"HIREFLOW_DB": str(tmp_path / "test.db")}, keep_alive=False)
        async with Client(transport) as client:
            async def call(name, /, **arguments):
                return (await client.call_tool(name, arguments)).structured_content
            return await scenario(client, call)
    return asyncio.run(go())


def test_every_tool_has_a_useful_description(tmp_path):
    async def scenario(client, call):
        return await client.list_tools()
    tools = run(tmp_path, scenario)
    assert len(tools) == 20
    assert all("Use when" in t.description and "Returns" in t.description for t in tools)


def test_data_survives_a_restart(tmp_path):
    async def save(client, call):
        assert (await call("add_company", name="Demo Ltd"))["ok"]
        assert (await call("add_job", company_id=1, title="Junior Developer", url=URL, location="ירושלים"))["ok"]
    run(tmp_path, save)

    async def read(client, call):
        return await call("search_jobs", text="junior", location="ירושלים")
    assert run(tmp_path, read)["data"]["total"] == 1


def test_duplicates_are_blocked(tmp_path):
    async def scenario(client, call):
        await call("add_company", name="Demo")
        await call("add_job", company_id=1, title="Dev", url=URL)
        return (await call("add_company", name=" demo "),
                await call("add_job", company_id=1, title="Dev", url=URL))
    company, job = run(tmp_path, scenario)
    assert company["error"]["code"] == "DUPLICATE_COMPANY"
    assert job["error"]["code"] == "DUPLICATE_JOB"


def test_errors_are_structured(tmp_path):
    async def scenario(client, call):
        return [await call("add_company", name="  "),
                await call("add_company", name="X", careers_url="file:///secret"),
                await call("search_jobs", limit=1000),
                await call("get_job", job_id=99),
                await call("add_job", company_id=99, title="Dev", url=URL)]
    results = run(tmp_path, scenario)
    assert [r["error"]["code"] for r in results] == [
        "INVALID_INPUT", "INVALID_INPUT", "INVALID_INPUT", "JOB_NOT_FOUND", "COMPANY_NOT_FOUND"]
    assert all(r["ok"] is False and r["error"]["hint"] for r in results)


def test_long_description_is_cut(tmp_path):
    async def scenario(client, call):
        await call("add_company", name="Demo")
        await call("add_job", company_id=1, title="Dev", url=URL, description="a" * 10_000)
        return await call("get_job", job_id=1, max_chars=500)
    data = run(tmp_path, scenario)["data"]
    assert len(data["description"]) == 500 and data["truncated"] is True


def test_removing_a_company_removes_its_jobs(tmp_path):
    async def scenario(client, call):
        await call("add_company", name="Demo")
        await call("add_job", company_id=1, title="Dev", url=URL)
        return await call("remove_company", company_id=1), await call("search_jobs")
    removed, jobs = run(tmp_path, scenario)
    assert removed["data"]["jobs_removed"] == 1 and jobs["data"]["total"] == 0


def test_application_tools_over_mcp(tmp_path):
    async def scenario(client, call):
        await call("add_company", name="Demo")
        await call("add_job", company_id=1, title="Dev", url=URL)
        return [await call("log_application", job_id=1),
                await call("update_application_status", application_id=1, status="offer"),
                await call("update_application_status", application_id=1, status="maybe"),
                await call("log_interview", application_id=1, scheduled_at="2026-12-30T10:00"),
                await call("log_interview", application_id=1, scheduled_at="tomorrow"),
                await call("list_applications"), await call("get_application", application_id=1),
                await call("get_follow_ups")]
    results = run(tmp_path, scenario)
    assert [r["ok"] for r in results] == [True, True, False, True, False, True, True, True]
