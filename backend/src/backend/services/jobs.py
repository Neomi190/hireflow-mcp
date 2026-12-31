"""Part D - business logic: the rules of the system. Knows nothing about MCP."""

import json
import re
from datetime import timedelta, timezone

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from ..matching.fit import best_first, common_skills
from ..models.database import Company, Database, Job, MasterCv, now
from ..models.schemas import CompanyIn, JobIn, JobSearchIn
from ..utils.places import spellings
from ..utils.responses import AppError, ErrorCode

ENTRY_LEVEL = re.compile(
    r"\b(junior|jr|student|students|intern|internship|graduate|entry[ -]level)\b|סטודנט|ג'וניור|ג׳וניור|מתמח|ללא ניסיון",
    re.IGNORECASE)


def is_entry_level(title: str) -> bool:
    return bool(ENTRY_LEVEL.search(title))


FRESH_FOR = timedelta(days=1)  # after this, "open" may no longer be true


def freshness(job: Job) -> dict:
    """When was the job last seen on the site, and is it time to check again?"""
    seen = job.last_seen_at
    if seen is not None and seen.tzinfo is None:
        seen = seen.replace(tzinfo=timezone.utc)  # SQLite returns UTC times without a time zone
    old = seen is None or now() - seen > FRESH_FOR
    return {"last_seen_on_site": seen.isoformat(timespec="minutes") if seen else None,
            "check_again_before_applying": job.is_open and old}


class JobService:
    def __init__(self, db: Database) -> None:
        self.db = db

    # ---------- companies ----------
    def add_company(self, data: CompanyIn) -> dict:
        with self.db.session() as s:
            key = data.name.casefold()
            existing = s.scalar(select(Company).where(Company.name_key == key))
            if existing:
                raise AppError(ErrorCode.DUPLICATE_COMPANY, f"{existing.name} already exists (id {existing.id}).",
                               "Use the existing company_id.")
            company = Company(name=data.name, name_key=key, careers_url=data.careers_url)
            s.add(company)
            s.flush()  # asks the database for the new id
            return {"id": company.id, "name": company.name, "careers_url": company.careers_url}

    def list_companies(self) -> dict:
        with self.db.session() as s:
            total = s.scalar(select(func.count(Company.id)))
            rows = s.execute(
                select(Company, func.count(Job.id)).outerjoin(Job, (Job.company_id == Company.id) & Job.is_open).group_by(Company.id)
                .order_by(Company.name_key).limit(100)
            )
            items = [{"id": c.id, "name": c.name, "careers_url": c.careers_url, "jobs": n} for c, n in rows]
            return {"total": total, "companies": items}

    def remove_company(self, company_id: int) -> dict:
        with self.db.session() as s:
            company = self._company(s, company_id)
            if any(job.application or job.kits for job in company.jobs):
                raise AppError(ErrorCode.HAS_APPLICATIONS, f"{company.name} has applications or kits, so it was not removed.",
                               "Keep the company, so the application history is not lost.")
            result = {"removed": company.name, "jobs_removed": len(company.jobs)}
            s.delete(company)
            return result

    # ---------- jobs ----------
    def add_job(self, data: JobIn) -> dict:
        with self.db.session() as s:
            company = self._company(s, data.company_id)
            existing = s.scalar(select(Job).where(Job.company_id == company.id, Job.url == data.url))
            if existing:
                raise AppError(ErrorCode.DUPLICATE_JOB, f"This job is already saved (id {existing.id}).",
                               "Use get_job with that id.")
            job = Job(**data.model_dump(), company=company, entry_level=is_entry_level(data.title))
            s.add(job)
            s.flush()
            return self.summary(job)

    def search_jobs(self, data: JobSearchIn) -> dict:
        query = select(Job).join(Company)
        if data.text:
            query = query.where(or_(
                Job.title.icontains(data.text, autoescape=True),
                Job.description.icontains(data.text, autoescape=True),
                Company.name.icontains(data.text, autoescape=True),
            ))
        if data.location:
            names = spellings(data.location)
            query = query.where(or_(*(Job.location.icontains(name, autoescape=True) for name in names)))
        if data.company_id:
            query = query.where(Job.company_id == data.company_id)
        if data.entry_level_only:
            query = query.where(Job.entry_level)
        if data.found_in_last_days:
            query = query.where(Job.created_at >= now() - timedelta(days=data.found_in_last_days))
        if not data.include_closed:
            query = query.where(Job.is_open)
        with self.db.session() as s:
            if data.for_me:
                everything = list(s.scalars(query.options(selectinload(Job.application), selectinload(Job.company))))
                cv = s.scalar(select(MasterCv.content).order_by(MasterCv.id.desc()).limit(1)) or ""
                good = best_first(everything, cv)
                return {"total": len(good), "hidden_not_suitable": len(everything) - len(good), "jobs": [
                    {**self.summary(job), "skills_in_cv": common_skills(job.about, cv),
                     "years_required": job.about["years"] if job.about["ad"] else None}
                    for job in good[:data.limit]]}
            total = s.scalar(select(func.count()).select_from(query.subquery()))
            jobs = s.scalars(query.order_by(Job.id.desc()).limit(data.limit))
            return {"total": total, "jobs": [self.summary(job) for job in jobs]}

    def get_job(self, job_id: int, max_chars: int) -> dict:
        max_chars = max(200, min(max_chars, 20_000))
        with self.db.session() as s:
            job = s.get(Job, job_id)
            if job is None:
                raise AppError(ErrorCode.JOB_NOT_FOUND, f"No job with id {job_id}.", "Use search_jobs to find valid ids.")
            return {**self.summary(job), "description": job.description[:max_chars],
                    "truncated": len(job.description) > max_chars}

    def set_favorite(self, job_id: int, value: bool) -> dict:
        with self.db.session() as s:
            job = s.get(Job, job_id)
            if job is None:
                raise AppError(ErrorCode.JOB_NOT_FOUND, f"No job with id {job_id}.", "Refresh the page.")
            job.is_favorite = value
            return self.summary(job)

    # ---------- helpers ----------
    @staticmethod
    def _company(s: Session, company_id: int) -> Company:
        company = s.get(Company, company_id)
        if company is None:
            raise AppError(ErrorCode.COMPANY_NOT_FOUND, f"No company with id {company_id}.",
                           "Use list_companies to find valid ids.")
        return company

    @staticmethod
    def summary(job: Job) -> dict:
        return {"id": job.id, "title": job.title, "company": job.company.name,
                "location": job.location, "url": job.url,
                "entry_level": job.entry_level, "is_favorite": job.is_favorite, "is_open": job.is_open, **freshness(job),
                "company_id": job.company_id, "brief": json.loads(job.brief) if job.brief else None,
                "my_status": job.application.status if job.application else None}
