"""Briefs: the short Hebrew requirements of a job, and what to change in my CV for it.

The server has no AI, so it cannot translate or advise. It hands Claude the relevant text, checks the answer and saves it.
"""

import json

from sqlalchemy import case, func, or_, select

from ..matching.ads import requirements_part
from ..models.database import Application, Database, Job, MasterCv
from ..models.schemas import BriefQueueIn, BriefsIn
from ..utils.responses import AppError, ErrorCode


class BriefService:
    def __init__(self, db: Database) -> None:
        self.db = db

    def queue(self, data: BriefQueueIn) -> dict:
        """Jobs without a brief: my own first, then entry level. Others only when asked for."""
        mine = or_(Job.is_favorite, Application.id.is_not(None))
        query = (select(Job).outerjoin(Application)
                 .where(Job.is_open, Job.brief.is_(None), Job.description != ""))
        if not data.all_jobs:
            query = query.where(or_(mine, Job.entry_level))
        with self.db.session() as s:
            total = s.scalar(select(func.count()).select_from(query.subquery()))
            jobs = s.scalars(query.order_by(case((mine, 0), (Job.entry_level, 1), else_=2), Job.id.desc())
                             .limit(data.limit))
            cv = s.scalar(select(MasterCv.content).order_by(MasterCv.id.desc()).limit(1))
            return {"waiting": total, "cv": cv, "jobs": [
                {"job_id": j.id, "title": j.title, "company": j.company.name,
                 "requirements_text": requirements_part(j.description),
                 "truncated": len(requirements_part(j.description, len(j.description))) > len(requirements_part(j.description))}
                for j in jobs]}

    def save(self, data: BriefsIn) -> dict:
        with self.db.session() as s:
            missing = []
            for item in data.briefs:
                job = s.get(Job, item.job_id)
                if job is None:
                    missing.append(item.job_id)
                else:
                    job.brief = json.dumps(item.model_dump(exclude={"job_id"}), ensure_ascii=False)
            if len(missing) == len(data.briefs):
                raise AppError(ErrorCode.JOB_NOT_FOUND, "None of these jobs exist.", "Use the job ids from get_jobs_to_brief.")
            return {"saved": len(data.briefs) - len(missing), "missing_job_ids": missing}
