"""Saves a job from any website, for the Chrome extension. The user clicks, nothing is collected automatically."""

from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models.database import Company, Database, Job
from ..models.schemas import ApplicationIn, ImportIn
from .applications import ApplicationService
from .jobs import JobService, is_entry_level

TRACKING = {"fbclid", "gclid", "trk", "refid", "trackingid", "coref"}


def clean_url(url: str) -> str:
    """The same job should always have the same address, without tracking details."""
    parts = urlsplit(url.strip())
    query = [(k, v) for k, v in parse_qsl(parts.query)
             if k.lower() not in TRACKING and not k.lower().startswith("utm_")]
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), parts.path.rstrip("/"), urlencode(query), ""))


class ImportService:
    def __init__(self, db: Database) -> None:
        self.db = db

    @staticmethod
    def _find(s: Session, url: str) -> Job | None:
        wanted = clean_url(url)
        host = urlsplit(wanted).netloc
        same_site = s.scalars(select(Job).where(Job.url.icontains(host, autoescape=True)))
        return next((job for job in same_site if clean_url(job.url) == wanted), None)

    def lookup(self, url: str) -> dict:
        with self.db.session() as s:
            job = self._find(s, url)
            return {"job": JobService.summary(job) if job else None}

    def save(self, data: ImportIn) -> dict:
        with self.db.session() as s:
            job = self._find(s, data.url)
            is_new = job is None
            if is_new:
                key = data.company.casefold()
                company = s.scalar(select(Company).where(Company.name_key == key))
                if company is None:
                    company = Company(name=data.company, name_key=key)
                    s.add(company)
                job = Job(company=company, url=clean_url(data.url), title=data.title, location=data.location,
                          description=data.description, entry_level=is_entry_level(data.title))
                s.add(job)
            if data.action == "favorite":
                job.is_favorite = True
            s.flush()
            job_id = job.id
        if data.action == "applied":
            ApplicationService(self.db).log_application(ApplicationIn(job_id=job_id, method=data.method))
        with self.db.session() as s:
            return {"is_new": is_new, "job": JobService.summary(s.get(Job, job_id))}
