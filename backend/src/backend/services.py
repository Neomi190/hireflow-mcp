"""Part D - business logic: the rules of the system. Knows nothing about MCP."""

from sqlalchemy import func, or_, select

from .database import Company, Database, Job
from .responses import AppError
from .schemas import CompanyIn, JobIn, JobSearchIn


class JobService:
    def __init__(self, db: Database):
        self.db = db

    # ---------- companies ----------
    def add_company(self, data: CompanyIn) -> dict:
        with self.db.session() as s:
            key = data.name.casefold()
            existing = s.scalar(select(Company).where(Company.name_key == key))
            if existing:
                raise AppError("DUPLICATE_COMPANY", f"{existing.name} already exists (id {existing.id}).",
                               "Use the existing company_id.")
            company = Company(name=data.name, name_key=key, careers_url=data.careers_url)
            s.add(company)
            s.flush()  # asks the database for the new id
            return {"id": company.id, "name": company.name, "careers_url": company.careers_url}

    def list_companies(self) -> dict:
        with self.db.session() as s:
            total = s.scalar(select(func.count(Company.id)))
            rows = s.execute(
                select(Company, func.count(Job.id)).outerjoin(Job).group_by(Company.id)
                .order_by(Company.name_key).limit(100)
            )
            items = [{"id": c.id, "name": c.name, "careers_url": c.careers_url, "jobs": n} for c, n in rows]
            return {"total": total, "companies": items}

    def remove_company(self, company_id: int) -> dict:
        with self.db.session() as s:
            company = self._company(s, company_id)
            result = {"removed": company.name, "jobs_removed": len(company.jobs)}
            s.delete(company)
            return result

    # ---------- jobs ----------
    def add_job(self, data: JobIn) -> dict:
        with self.db.session() as s:
            company = self._company(s, data.company_id)
            existing = s.scalar(select(Job).where(Job.company_id == company.id, Job.url == data.url))
            if existing:
                raise AppError("DUPLICATE_JOB", f"This job is already saved (id {existing.id}).",
                               "Use get_job with that id.")
            job = Job(**data.model_dump())
            job.company = company
            s.add(job)
            s.flush()
            return self._summary(job)

    def search_jobs(self, data: JobSearchIn) -> dict:
        query = select(Job).join(Company)
        if data.text:
            query = query.where(or_(
                Job.title.icontains(data.text, autoescape=True),
                Job.description.icontains(data.text, autoescape=True),
                Company.name.icontains(data.text, autoescape=True),
            ))
        if data.location:
            query = query.where(Job.location.icontains(data.location, autoescape=True))
        with self.db.session() as s:
            total = s.scalar(select(func.count()).select_from(query.subquery()))
            jobs = s.scalars(query.order_by(Job.id.desc()).limit(data.limit))
            return {"total": total, "jobs": [self._summary(job) for job in jobs]}

    def get_job(self, job_id: int, max_chars: int) -> dict:
        max_chars = max(200, min(max_chars, 20_000))
        with self.db.session() as s:
            job = s.get(Job, job_id)
            if job is None:
                raise AppError("JOB_NOT_FOUND", f"No job with id {job_id}.", "Use search_jobs to find valid ids.")
            return {**self._summary(job), "description": job.description[:max_chars],
                    "truncated": len(job.description) > max_chars}

    # ---------- helpers ----------
    @staticmethod
    def _company(s, company_id: int) -> Company:
        company = s.get(Company, company_id)
        if company is None:
            raise AppError("COMPANY_NOT_FOUND", f"No company with id {company_id}.",
                           "Use list_companies to find valid ids.")
        return company

    @staticmethod
    def _summary(job: Job) -> dict:
        return {"id": job.id, "title": job.title, "company": job.company.name,
                "location": job.location, "url": job.url}
