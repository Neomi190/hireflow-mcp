"""Opens the HireFlow page for Claude, and starts its server if it is not running yet."""

import logging
import os
import subprocess
import sys
import threading
import time
import webbrowser
from typing import Any
from urllib.parse import urlencode

import httpx

from ..models.database import Database
from ..utils.responses import AppError, ErrorCode
from .app import ADDRESS, SCREENS, code_version

log = logging.getLogger("hireflow")
HEADERS = {"X-HireFlow": "1"}


def ask(method: str, path: str, body: dict | None = None) -> dict | None:
    """Talks to the page server. None when it is not running."""
    try:
        answer = httpx.request(method, f"{ADDRESS}/api/{path}", json=body, headers=HEADERS, timeout=3, trust_env=False)
        result = answer.json()
        return result if answer.status_code == 200 and result.get("ok") is True else None
    except (httpx.HTTPError, ValueError, AttributeError):
        return None


def is_running() -> bool:
    return ask("GET", "version") is not None


def stop_old_version(db: Database) -> None:
    """After an update, a page server that still runs the old code is closed, and a new one starts."""
    state = ask("GET", "state")
    if state is None or state["data"]["code"] == code_version(db):
        return
    ask("POST", "stop")
    for _ in range(20):
        time.sleep(0.25)
        if not is_running():
            return


def start(db: Database) -> None:
    """Runs the page in a separate process, with no window and no connection to Claude's stdin/stdout."""
    subprocess.Popen(
        [sys.executable, "-m", "backend.web", "--background"],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        env={**os.environ, "HIREFLOW_DB": str(db.engine.url.database)},
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    for _ in range(60):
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
    if page not in SCREENS:
        raise AppError(ErrorCode.INVALID_INPUT, f"Unknown page {page}.", f"Use one of: {', '.join(sorted(SCREENS))}.")
    stop_old_version(db)
    if not is_running():
        start(db)
    chosen = {key: "true" if value is True else value for key, value in (filters or {}).items() if value}
    if page == "jobs" and filters is not None and not chosen:
        chosen = {"for_me": "false"}  # every job, on purpose
    if job_id:
        place = f"jobs/{job_id}"
    elif application_id:
        place = f"apps/{application_id}"
    else:
        place = f"jobs?{urlencode(chosen)}" if chosen else page
    url = f"{ADDRESS}/#{place}"
    answer = ask("POST", "show", {"place": place})
    if answer and answer["data"]["shown"]:
        return {"opened": url, "in_open_tab": True}  # the page that is already on the screen moves there
    if webbrowser.open(url) is False:
        raise AppError(ErrorCode.PAGE_NOT_STARTED, "The browser did not open.", f"Ask the user to open {url}")
    return {"opened": url, "in_open_tab": False}


def show(db: Database, page: str, **where: Any) -> None:
    """Shows a tool's answer on the page too, by itself. Never delays or breaks the answer."""
    if os.environ.get("HIREFLOW_AUTO_OPEN", "1") == "0":
        return

    def work() -> None:
        try:
            open_page(db, page, **where)
        except Exception as error:
            log.warning("the page was not opened: %s", type(error).__name__)
    threading.Thread(target=work, daemon=True).start()


if __name__ == "__main__":
    main()
