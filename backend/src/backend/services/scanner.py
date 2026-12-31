"""Scanning: reads the career pages, saves new jobs and marks jobs that disappeared."""

import logging
import os
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed

from sqlalchemy import select

from ..models.database import Company, Database, Job, now
from ..models.schemas import MAX_DESCRIPTION
from ..utils.places import is_israel
from ..utils.responses import AppError, ErrorCode
from .jobs import JobService, is_entry_level
from .providers import FoundJob, ProviderError, detect, fetch_jobs, new_client

log = logging.getLogger("hireflow")

WORKERS = 4          # companies read at the same time, to stay polite
BATCH = 12           # companies started before checking the clock again
TIME_BUDGET = float(os.environ.get("HIREFLOW_SCAN_SECONDS", 30))  # then return and let the model continue in another call


class ScanService:
    def __init__(self, db: Database, fetch: Callable = fetch_jobs, clock: Callable[[], float] = time.monotonic) -> None:
        self.db, self.fetch, self.clock = db, fetch, clock

    def scan(self, company_id: int | None = None) -> dict:
        waiting, unsupported = self._plan(company_id)
        result = {"companies_scanned": 0, "new_jobs": 0, "closed_jobs": 0, "failed": []}
        fresh: list[dict] = []
        started = self.clock()
        with new_client() as client, ThreadPoolExecutor(WORKERS) as pool:
            while waiting and self.clock() - started < TIME_BUDGET:
                batch, waiting = waiting[:BATCH], waiting[BATCH:]
                tasks = {pool.submit(self.fetch, client, provider, board): (cid, name)
                         for cid, name, provider, board in batch}
                for task in as_completed(tasks):
                    cid, name = tasks[task]
                    try:
                        new, closed = self._save(cid, task.result())
                    except ProviderError as error:
                        # One company failed: remember it and go on. Its jobs stay open.
                        self._mark_scanned(cid)
                        result["failed"].append({"company": name, "reason": str(error)})
                        continue
                    except Exception as error:
                        log.error("scan of company %s failed: %s", cid, type(error).__name__)
                        self._mark_scanned(cid)
                        result["failed"].append({"company": name, "reason": "Unexpected error"})
                        continue
                    result["companies_scanned"] += 1
                    result["new_jobs"] += len(new)
                    result["closed_jobs"] += closed
                    fresh += new
        starters = [j for j in fresh if j["entry_level"]]
        return {**result, "remaining": len(waiting), "new_entry_level_jobs": starters[:20],
                "cannot_scan": unsupported}

    def _plan(self, company_id: int | None) -> tuple[list[tuple[int, str, str, str]], list[dict]]:
        """Which companies to read, the ones not scanned for the longest time first."""
        with self.db.session() as s:
            query = select(Company).order_by(Company.last_scanned_at.asc().nulls_first(), Company.id)
            if company_id is not None:
                query = query.where(Company.id == company_id)
            companies = list(s.scalars(query))
            if company_id is not None and not companies:
                raise AppError(ErrorCode.COMPANY_NOT_FOUND, f"No company with id {company_id}.",
                               "Use list_companies to find valid ids.")
            waiting, unsupported = [], []
            today = now().replace(tzinfo=None)
            for c in companies:
                target = detect(c.careers_url)
                if target is None:
                    unsupported.append({"company": c.name, "careers_url": c.careers_url})
                elif company_id is None and c.last_scanned_at and (today - c.last_scanned_at).total_seconds() < 3600:
                    continue  # already read in the last hour
                else:
                    waiting.append((c.id, c.name, *target))
            return waiting, unsupported

    def _save(self, company_id: int, found: list[FoundJob]) -> tuple[list[dict], int]:
        in_israel = {j.url: j for j in found if j.title and j.url and is_israel(j.location or "")}
        with self.db.session() as s:
            company = s.get(Company, company_id)
            if company is None:
                return [], 0  # removed while the scan was running
            known = {job.url: job for job in company.jobs}
            new = []
            for url, item in in_israel.items():
                job = known.get(url)
                if job is None:
                    job = Job(company=company, url=url, source="scan")
                    s.add(job)
                    new.append(job)
                job.title, job.location = item.title.strip()[:200], item.location[:200]
                description = item.description[:MAX_DESCRIPTION] or job.description or ""
                if job.description and description != job.description:
                    job.brief = None  # the company changed the ad, so the old brief may be wrong
                job.description = description
                job.entry_level, job.is_open = is_entry_level(job.title), True
                job.last_seen_at = now()
            closed = 0
            for url, job in known.items():
                # We got a valid list and the job is not in it, so it really closed.
                if job.source == "scan" and job.is_open and url not in in_israel:
                    job.is_open = False
                    closed += 1
            company.last_scanned_at = now()
            s.flush()
            return [JobService.summary(job) for job in new], closed

    def _mark_scanned(self, company_id: int) -> None:
        with self.db.session() as s:
            if company := s.get(Company, company_id):
                company.last_scanned_at = now()
