"""Applications: what I did with each job, its history, interviews and follow-ups."""

from datetime import date, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models.database import Application, Database, Interview, Job, StatusChange
from ..models.schemas import (
    ApplicationIn,
    ApplicationListIn,
    FollowUpIn,
    InterviewIn,
    StatusIn,
)
from ..utils.responses import AppError, ErrorCode

# In these statuses I am still waiting for the company.
IN_PROGRESS = ["applied", "waiting", "phone_screen", "technical_interview", "home_assignment", "further_interview"]


class ApplicationService:
    def __init__(self, db: Database) -> None:
        self.db = db

    def log_application(self, data: ApplicationIn) -> dict:
        with self.db.session() as s:
            job = s.get(Job, data.job_id)
            if job is None:
                raise AppError(ErrorCode.JOB_NOT_FOUND, f"No job with id {data.job_id}.",
                               "Use search_jobs to find it, or add_job to save it first.")
            if job.application:
                raise AppError(ErrorCode.ALREADY_APPLIED,
                               f"Already applied on {job.application.applied_on} (application {job.application.id}).",
                               "Use update_application_status if something changed.")
            application = Application(**data.model_dump(exclude={"job_id"}), job=job,
                                      status="applied", status_since=data.applied_on)
            application.history.append(StatusChange(status="applied", changed_on=data.applied_on))
            s.add(application)
            s.flush()
            return self._summary(application)

    def update_status(self, data: StatusIn) -> dict:
        with self.db.session() as s:
            application = self._get(s, data.application_id)
            if application.status == data.status:
                raise AppError(ErrorCode.SAME_STATUS, f"The status is already {data.status}.", "Nothing to change.")
            previous = application.status
            application.status, application.status_since = data.status, date.today()
            application.history.append(StatusChange(status=data.status, changed_on=date.today(), note=data.note))
            return {**self._summary(application), "previous_status": previous}

    def log_interview(self, data: InterviewIn) -> dict:
        with self.db.session() as s:
            application = self._get(s, data.application_id)
            interview = next((i for i in application.interviews if i.scheduled_at == data.scheduled_at), None)
            if interview is None:
                interview = Interview(scheduled_at=data.scheduled_at)
                application.interviews.append(interview)
            # Same time again = adding details to the same interview.
            interview.questions = data.questions or interview.questions
            interview.notes = data.notes or interview.notes
            s.flush()
            return {**self._summary(application), "interview": self._interview(interview)}

    def list_applications(self, data: ApplicationListIn) -> dict:
        query = select(Application)
        if data.status:
            query = query.where(Application.status == data.status)
        with self.db.session() as s:
            total = s.scalar(select(func.count()).select_from(query.subquery()))
            rows = s.scalars(query.order_by(Application.applied_on.desc(), Application.id.desc()).limit(data.limit))
            return {"total": total, "applications": [self._summary(a) for a in rows]}

    def get_application(self, application_id: int) -> dict:
        with self.db.session() as s:
            a = self._get(s, application_id)
            return {**self._summary(a), "method": a.method, "contact": a.contact, "notes": a.notes,
                    "history": [{"status": h.status, "changed_on": h.changed_on.isoformat(), "note": h.note}
                                for h in a.history],
                    "interviews": [self._interview(i) for i in a.interviews]}

    def follow_ups(self, data: FollowUpIn) -> dict:
        """In progress, nothing changed for a while, and no interview is coming up."""
        limit = date.today() - timedelta(days=data.days)
        coming = select(Interview.application_id).where(Interview.scheduled_at >= datetime.now())
        query = (select(Application)
                 .where(Application.status.in_(IN_PROGRESS), Application.status_since <= limit,
                        Application.id.not_in(coming))
                 .order_by(Application.status_since))
        with self.db.session() as s:
            total = s.scalar(select(func.count()).select_from(query.subquery()))
            return {"total": total, "applications": [
                {**self._summary(a), "days_waiting": (date.today() - a.status_since).days}
                for a in s.scalars(query.limit(50))]}

    def remove_application(self, application_id: int) -> dict:
        """Undo a record that was made by mistake. Available only in the web page, not to Claude."""
        with self.db.session() as s:
            application = self._get(s, application_id)
            s.delete(application)
            return {"removed": application_id}

    # ---------- helpers ----------
    @staticmethod
    def _get(s: Session, application_id: int) -> Application:
        application = s.get(Application, application_id)
        if application is None:
            raise AppError(ErrorCode.APPLICATION_NOT_FOUND, f"No application with id {application_id}.",
                           "Use list_applications to find valid ids.")
        return application

    @staticmethod
    def _summary(a: Application) -> dict:
        return {"id": a.id, "job_id": a.job_id, "title": a.job.title, "company": a.job.company.name,
                "url": a.job.url, "job_is_open": a.job.is_open, "status": a.status,
                "status_since": a.status_since.isoformat(), "applied_on": a.applied_on.isoformat()}

    @staticmethod
    def _interview(i: Interview) -> dict:
        return {"id": i.id, "scheduled_at": i.scheduled_at.isoformat(timespec="minutes"),
                "questions": i.questions, "notes": i.notes}
