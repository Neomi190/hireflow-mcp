"""Everything the web page shows, read from the same database that Claude uses."""

import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import ColumnElement, func, or_, select
from sqlalchemy.orm import Session, selectinload

from ..matching.fit import best_first, common_skills, suits
from ..matching.match import compile_skills, matching, skills_from_cv
from ..matching.quick import quick_brief
from ..models.database import (
    Application,
    ApplicationKit,
    Company,
    Database,
    Interview,
    Job,
    MasterCv,
    now,
)
from ..models.schemas import BoardFilterIn, FollowUpIn
from ..utils.places import spellings
from ..utils.responses import AppError, ErrorCode
from .applications import ApplicationService
from .jobs import JobService
from .providers import detect


def utc(value: datetime | None) -> str | None:
    return value.replace(tzinfo=timezone.utc).isoformat(timespec="seconds") if value else None


class Dashboard:
    def __init__(self, db: Database) -> None:
        self.db = db

    def summary(self) -> dict:
        with self.db.session() as s:
            def count(*conditions: ColumnElement) -> int:
                return s.scalar(select(func.count(Job.id)).where(Job.is_open, *conditions))
            cv = self._cv(s)
            name = re.search(r"^#\s+(.+)$", cv, re.MULTILINE)
            coming = s.execute(select(Interview, Application).join(Application)
                               .where(Interview.scheduled_at >= datetime.now())
                               .order_by(Interview.scheduled_at).limit(5))
            in_process = ["phone_screen", "technical_interview", "home_assignment", "further_interview",
                          "offer", "accepted"]
            result = {
                "name": name.group(1).split()[0] if name else None,
                "skills": skills_from_cv(cv),
                "open_jobs": count(),
                "for_me": sum(job.is_mine or suits(job.about, cv) for job in s.scalars(
                    select(Job).where(Job.is_open).options(selectinload(Job.application)))),
                "entry_level": count(Job.entry_level), "favorites": count(Job.is_favorite),
                "new_this_week": count(Job.created_at >= now() - timedelta(days=7)),
                "applications": s.scalar(select(func.count(Application.id))),
                "in_process": s.scalar(select(func.count(Application.id)).where(Application.status.in_(in_process))),
                "last_scan": utc(s.scalar(select(func.max(Company.last_scanned_at)))),
                "interviews": [{"application_id": a.id, "title": a.job.title, "company": a.job.company.name,
                                "scheduled_at": i.scheduled_at.isoformat(timespec="minutes")} for i, a in coming],
            }
        waiting = ApplicationService(self.db).follow_ups(FollowUpIn())
        return {**result, "follow_ups": waiting["applications"][:5]}

    def jobs(self, data: BoardFilterIn) -> dict:
        query = select(Job).join(Company).where(Job.is_open)
        if data.text:
            query = query.where(or_(*(field.icontains(data.text, autoescape=True)
                                      for field in (Job.title, Job.description, Company.name))))
        if data.location:
            query = query.where(or_(*(Job.location.icontains(n, autoescape=True) for n in spellings(data.location))))
        if data.company_id:
            query = query.where(Job.company_id == data.company_id)
        if data.entry_level:
            query = query.where(Job.entry_level)
        if data.favorites:
            query = query.where(Job.is_favorite)
        if data.days:
            query = query.where(Job.created_at >= now() - timedelta(days=data.days))
        with self.db.session() as s:
            cv = self._cv(s)
            patterns = compile_skills(skills_from_cv(cv))
            found = list(s.scalars(query.options(selectinload(Job.application), selectinload(Job.company))
                                   .order_by(Job.id.desc())))
            if data.for_me:
                chosen = best_first(found, cv)
                ids = {job.id for job in chosen}
                found = chosen if data.sort == "match" else [job for job in found if job.id in ids]
            elif data.sort == "match":
                found.sort(key=lambda job: len(common_skills(job.about, cv)), reverse=True)
            return {"total": len(found), "jobs": [
                {**JobService.summary(job), "skills": matching(patterns, f"{job.title}\n{job.description}"),
                 "quick": quick_brief(job.title, job.description, cv)}
                for job in found[data.offset:data.offset + data.limit]]}

    def job(self, job_id: int) -> dict:
        with self.db.session() as s:
            job = s.get(Job, job_id)
            if job is None:
                raise AppError(ErrorCode.JOB_NOT_FOUND, f"No job with id {job_id}.", "Refresh the page.")
            cv = self._cv(s)
            patterns = compile_skills(skills_from_cv(cv))
            return {**JobService.summary(job), "description": job.description,
                    "quick": quick_brief(job.title, job.description, cv),
                    "skills": matching(patterns, f"{job.title}\n{job.description}"),
                    "can_scan": detect(job.company.careers_url) is not None and job.source == "scan",
                    "application_id": job.application.id if job.application else None,
                    "has_kit": bool(job.kits)}

    def companies(self) -> list[dict]:
        with self.db.session() as s:
            rows = s.execute(
                select(Company, func.count(Job.id), func.count(Job.id).filter(Job.entry_level))
                .outerjoin(Job, (Job.company_id == Company.id) & Job.is_open)
                .group_by(Company.id).order_by(func.count(Job.id).desc(), Company.name_key))
            return [{"id": c.id, "name": c.name, "careers_url": c.careers_url, "jobs": jobs, "entry_level": entry,
                     "can_scan": detect(c.careers_url) is not None, "last_scan": utc(c.last_scanned_at)}
                    for c, jobs, entry in rows]

    def applications(self) -> list[dict]:
        with self.db.session() as s:
            return [ApplicationService._summary(a)
                    for a in s.scalars(select(Application).order_by(Application.status_since.desc()).limit(300))]

    def kits(self) -> list[dict]:
        with self.db.session() as s:
            newest = select(func.max(ApplicationKit.id)).group_by(ApplicationKit.job_id)
            return [{"id": k.id, "job_id": k.job_id, "title": k.job.title, "company": k.job.company.name,
                     "url": k.job.url, "version": k.version, "created_at": utc(k.created_at),
                     "recruiter_message": k.recruiter_message, "match_summary": k.match_summary}
                    for k in s.scalars(select(ApplicationKit).where(ApplicationKit.id.in_(newest))
                                       .order_by(ApplicationKit.id.desc()))]

    def resume_file(self, kit_id: int) -> Path:
        with self.db.session() as s:
            kit = s.get(ApplicationKit, kit_id)
            path = Path(kit.folder, "resume.docx").resolve() if kit else None
        if path is None or not path.is_file() or not path.is_relative_to(self.db.folder / "kits"):
            raise AppError(ErrorCode.FILE_NOT_FOUND, "The resume file was not found.", "Create the kit again.")
        return path

    @staticmethod
    def _cv(s: Session) -> str:
        return s.scalar(select(MasterCv.content).order_by(MasterCv.id.desc()).limit(1)) or ""
