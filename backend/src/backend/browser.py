"""Opens the HireFlow page for Claude, and starts its server if it is not running yet."""

import os
import subprocess
import sys
import time
import webbrowser
from urllib.parse import urlencode

import httpx

from .database import Database
from .responses import AppError, ErrorCode
from .web import ADDRESS

PAGES = {"home", "jobs", "apps", "companies", "kits"}


def is_running() -> bool:
    try:
        answer = httpx.get(f"{ADDRESS}/api/version", timeout=1, trust_env=False)
        return answer.status_code == 200 and answer.json().get("ok") is True
    except (httpx.HTTPError, ValueError, AttributeError):
        return False


def start(db: Database) -> None:
    """Runs the page in a separate process, with no window and no connection to Claude's stdin/stdout."""
    subprocess.Popen(
        [sys.executable, "-m", "backend.web", "--background"],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        env={**os.environ, "HIREFLOW_DB": str(db.engine.url.database)},
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    for _ in range(40):
        time.sleep(0.5)
        if is_running():
            return
    raise AppError(ErrorCode.PAGE_NOT_STARTED, "The HireFlow page did not start.",
                   "Ask the user to run in the terminal: uv run python -m backend.web")


def main() -> None:
    """For HireFlow.cmd: a double click opens the page, without a terminal."""
    try:
        open_page(Database(), "home", None)
    except AppError as error:
        sys.exit(f"{error.message} {error.hint}")


def open_page(db: Database, page: str, job_id: int | None = None, application_id: int | None = None,
              filters: dict | None = None) -> dict:
    """filters: what to show on the jobs screen, with the names the page itself uses, such as company_id."""
    if page not in PAGES:
        raise AppError(ErrorCode.INVALID_INPUT, f"Unknown page {page}.", f"Use one of: {', '.join(sorted(PAGES))}.")
    if not is_running():
        start(db)
    chosen = {key: "true" if value is True else value for key, value in (filters or {}).items() if value}
    if page == "jobs" and not chosen:
        chosen = {"for_me": "false"}  # every job, on purpose
    if job_id:
        place = f"jobs/{job_id}"
    elif application_id:
        place = f"apps/{application_id}"
    else:
        place = f"jobs?{urlencode(chosen)}" if chosen else page
    url = f"{ADDRESS}/#{place}"
    webbrowser.open(url)
    return {"opened": url}


if __name__ == "__main__":
    main()
