"""The web page and its REST API:  uv run python -m backend.web

A second door to the same services that the MCP server uses. No rule is written twice.
"""

import hashlib
import logging
import os
import sys
import threading
import time
import webbrowser
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import uvicorn
from fastapi import Body, FastAPI, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from ..models.database import Database
from ..models.schemas import (
    ApplicationIn,
    BoardFilterIn,
    ImportIn,
    InterviewIn,
    StatusIn,
)
from ..services.applications import ApplicationService
from ..services.dashboard import Dashboard
from ..services.importer import ImportService
from ..services.jobs import JobService
from ..services.scanner import ScanService
from ..utils.responses import AppError, ErrorCode, structured

HOST, PORT = "127.0.0.1", int(os.environ.get("HIREFLOW_PORT", 8765))
ADDRESS = f"http://{HOST}:{PORT}"
IDLE_MINUTES = 60  # a page that Claude opened closes itself when nobody uses it
PAGES = Path(__file__).with_name("static")
SCREENS = {"home", "jobs", "apps", "companies", "kits"}
VISIBLE_FOR = 5  # seconds; a page that asked for news this recently is on the screen now


def code_version(db: Database) -> str:
    """Changes when the code is updated or another database is used, so an old page server can be replaced."""
    files = sorted([*PAGES.parents[1].rglob("*.py"), *PAGES.glob("*.*")])
    text = f"{db.engine.url.database}" + "".join(f"{f.name}{f.stat().st_mtime_ns}" for f in files)
    return hashlib.sha256(text.encode()).hexdigest()[:12]


def create_app(db: Database, scanner: ScanService | None = None) -> FastAPI:
    app = FastAPI(title="HireFlow", docs_url=None, redoc_url=None, openapi_url=None)
    # Only this computer: refuse requests that arrive under another host name.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
    jobs, applications, dashboard = JobService(db), ApplicationService(db), Dashboard(db)
    scanner = scanner or ScanService(db)
    scanning = threading.Lock()
    app.state.last_used = time.monotonic()
    app.state.stop = lambda: None  # main() connects it to the real server
    started_with = code_version(db)
    screen = {"seq": 0, "place": "", "at": 0.0, "seen": -99.0}

    @app.middleware("http")
    async def protect(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        app.state.last_used = time.monotonic()
        # Another website cannot add this header, so it cannot change my data behind my back.
        if request.method != "GET" and request.headers.get("x-hireflow") != "1":
            return JSONResponse({"ok": False, "error": {"code": "FORBIDDEN", "message": "Missing header",
                                                        "hint": "Use the HireFlow page."}}, 403)
        response = await call_next(request)
        response.headers["Content-Security-Policy"] = "default-src 'self'; frame-ancestors 'none'"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = "no-cache"
        return response

    def answer(func: Callable[..., Any], *args: Any, **kwargs: Any) -> JSONResponse:
        result = structured(func)(*args, **kwargs)
        return JSONResponse(result, 200 if result["ok"] else 400)

    def scan(company_id: int | None) -> dict:
        if not scanning.acquire(blocking=False):
            raise AppError(ErrorCode.SCAN_RUNNING, "Another scan is running.", "Wait for it to finish.")
        try:
            return scanner.scan(company_id)
        finally:
            scanning.release()

    # ---------- reading ----------
    @app.get("/api/version")
    def version() -> dict:
        """Changes whenever the database changes, so the page knows when Claude saved something."""
        path = Path(db.engine.url.database)
        return {"ok": True, "data": path.stat().st_mtime_ns}

    @app.get("/api/state")
    def state(visible: int = 0) -> dict:
        """The page asks this every two seconds: is there anything new, and should I show something else?"""
        clock = time.monotonic()
        if visible:
            screen["seen"] = clock
        return {"ok": True, "data": {"version": Path(db.engine.url.database).stat().st_mtime_ns, "code": started_with,
                                     "seq": screen["seq"], "place": screen["place"],
                                     "just_now": clock - screen["at"] < 10}}

    @app.post("/api/show")
    def show(body: dict = Body()) -> dict:
        """Claude wants to show a place. shown=False means that no page is on the screen, so open a new tab."""
        clock, place = time.monotonic(), str(body.get("place"))
        if place.split("/")[0].split("?")[0] not in SCREENS:
            return {"ok": False}
        repeated = place == screen["place"] and clock - screen["at"] < 15
        on_screen = clock - screen["seen"] < VISIBLE_FOR
        tab_is_opening = screen["seq"] > 0 and clock - screen["at"] < 8
        if not repeated:
            screen.update(seq=screen["seq"] + 1, place=place, at=clock)
        return {"ok": True, "data": {"shown": repeated or on_screen or tab_is_opening}}

    @app.post("/api/stop")
    def stop() -> dict:
        app.state.stop()
        return {"ok": True}

    @app.get("/api/summary")
    def summary() -> Response:
        return answer(dashboard.summary)

    @app.get("/api/jobs")
    def list_jobs(request: Request) -> Response:
        return answer(lambda: dashboard.jobs(BoardFilterIn(**request.query_params)))

    @app.get("/api/jobs/{job_id}")
    def get_job(job_id: int) -> Response:
        return answer(dashboard.job, job_id)

    @app.get("/api/companies")
    def companies() -> Response:
        return answer(dashboard.companies)

    @app.get("/api/applications")
    def list_applications() -> Response:
        return answer(dashboard.applications)

    @app.get("/api/applications/{application_id}")
    def get_application(application_id: int) -> Response:
        return answer(applications.get_application, application_id)

    @app.get("/api/kits")
    def kits() -> Response:
        return answer(dashboard.kits)

    @app.get("/api/kits/{kit_id}/resume")
    def resume(kit_id: int) -> Response:
        try:
            return FileResponse(dashboard.resume_file(kit_id), filename="resume.docx")
        except AppError as error:
            return JSONResponse({"ok": False, "error": {"code": error.code, "message": error.message}}, 404)

    # ---------- the Chrome extension ----------
    @app.get("/api/lookup")
    def lookup(url: str) -> Response:
        return answer(ImportService(db).lookup, url)

    @app.post("/api/import")
    def import_job(body: dict = Body()) -> Response:
        return answer(lambda: ImportService(db).save(ImportIn(**body)))

    # ---------- checking the real sites ----------
    @app.post("/api/scan")
    def scan_all() -> Response:
        return answer(scan, None)

    @app.post("/api/companies/{company_id}/scan")
    def scan_company(company_id: int) -> Response:
        return answer(scan, company_id)

    @app.post("/api/jobs/{job_id}/check")
    def check_job(job_id: int) -> Response:
        """Is this job open right now? Reads its company's site and then looks at the job again."""
        def check() -> dict:
            job = dashboard.job(job_id)
            if not job["can_scan"]:
                return {"checked": False, "reason": "not_supported", "job": job}
            result = scan(job["company_id"])
            return {"checked": not result["failed"], "reason": "site_failed" if result["failed"] else None,
                    "job": dashboard.job(job_id)}
        return answer(check)

    # ---------- changing ----------
    @app.post("/api/jobs/{job_id}/favorite")
    def favorite(job_id: int, body: dict = Body()) -> Response:
        return answer(jobs.set_favorite, job_id, body.get("value") is True)

    @app.post("/api/applications")
    def apply(body: dict = Body()) -> Response:
        return answer(lambda: applications.log_application(ApplicationIn(**body)))

    @app.post("/api/applications/{application_id}/status")
    def status(application_id: int, body: dict = Body()) -> Response:
        return answer(lambda: applications.update_status(StatusIn(**{**body, "application_id": application_id})))

    @app.post("/api/applications/{application_id}/interviews")
    def interview(application_id: int, body: dict = Body()) -> Response:
        return answer(lambda: applications.log_interview(InterviewIn(**{**body, "application_id": application_id})))

    @app.delete("/api/applications/{application_id}")
    def remove(application_id: int) -> Response:
        return answer(applications.remove_application, application_id)

    app.mount("/", StaticFiles(directory=PAGES, html=True))
    return app


def main() -> None:
    logging.basicConfig(level=logging.WARNING)
    app = create_app(Database())
    server = uvicorn.Server(uvicorn.Config(app, host=HOST, port=PORT, log_level="warning"))
    app.state.stop = lambda: setattr(server, "should_exit", True)
    if "--background" in sys.argv:  # started by Claude, see browser.py
        def close_when_idle() -> None:
            while time.monotonic() - app.state.last_used < IDLE_MINUTES * 60:
                time.sleep(30)
            server.should_exit = True
        threading.Thread(target=close_when_idle, daemon=True).start()
    else:
        def open_when_ready() -> None:
            while not server.started:  # a slow computer may need a few seconds
                time.sleep(0.2)
            print(f"HireFlow is open at {ADDRESS}\nKeep this window open. To stop, press Ctrl+C here.", flush=True)
            webbrowser.open(ADDRESS)
        print("Starting HireFlow...", flush=True)
        threading.Thread(target=open_when_ready, daemon=True).start()
    server.run()


if __name__ == "__main__":
    main()
