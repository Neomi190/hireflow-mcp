"""Part A - the database: which tables exist and how to open a connection."""

import json
import os
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import (
    ForeignKey,
    UniqueConstraint,
    create_engine,
    event,
    inspect,
    or_,
    select,
    text,
)
from sqlalchemy.orm import (
    DeclarativeBase,
    Mapped,
    Session,
    mapped_column,
    relationship,
    sessionmaker,
    undefer,
)

from ..matching.fit import RULES, analyse

DEFAULT_DB = Path(__file__).resolve().parents[3] / "data" / "hireflow.db"


def now() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class Company(Base):
    __tablename__ = "companies"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str]
    name_key: Mapped[str] = mapped_column(unique=True)  # lowercase name, blocks "Wix" + "wix"
    careers_url: Mapped[str | None]
    created_at: Mapped[datetime] = mapped_column(default=now)
    last_scanned_at: Mapped[datetime | None]

    # One company has many jobs. Deleting a company deletes its jobs.
    jobs: Mapped[list["Job"]] = relationship(back_populates="company", cascade="all, delete-orphan")


class Job(Base):
    __tablename__ = "jobs"
    __table_args__ = (UniqueConstraint("company_id", "url"),)  # the same job is saved only once

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), index=True)
    title: Mapped[str]
    url: Mapped[str]
    location: Mapped[str | None]
    description: Mapped[str] = mapped_column(default="", deferred=True)  # long, so it is read only when needed
    created_at: Mapped[datetime] = mapped_column(default=now)
    is_open: Mapped[bool] = mapped_column(default=True)
    entry_level: Mapped[bool] = mapped_column(default=False)
    source: Mapped[str] = mapped_column(default="manual")  # "manual" or "scan"
    is_favorite: Mapped[bool] = mapped_column(default=False)
    brief: Mapped[str | None]  # JSON written by Claude, see briefs.py
    facts: Mapped[str | None]  # JSON from fit.analyse, so that a search does not read the ads again
    last_seen_at: Mapped[datetime | None]  # last time the company's site really showed this job

    company: Mapped[Company] = relationship(back_populates="jobs")
    application: Mapped["Application | None"] = relationship(back_populates="job")
    kits: Mapped[list["ApplicationKit"]] = relationship(back_populates="job")

    @property
    def about(self) -> dict[str, Any]:
        facts = json.loads(self.facts) if self.facts else {}
        if facts.get("rules") != RULES:
            facts = json.loads(analyse(self.title, self.description or ""))
        return facts

    @property
    def is_mine(self) -> bool:
        """I saved, marked or applied to it myself, so no filter should hide it."""
        return self.source == "manual" or self.is_favorite or self.application is not None


@event.listens_for(Job, "before_insert")
@event.listens_for(Job, "before_update")
def _keep_facts(_mapper: Any, _connection: Any, job: Job) -> None:
    state = inspect(job).attrs
    if job.facts is None or state.title.history.has_changes() or state.description.history.has_changes():
        job.facts = analyse(job.title or "", job.description or "")


class Application(Base):
    """What I did with a job. Separate from the job, so a scan can never change it."""

    __tablename__ = "applications"

    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("jobs.id"), unique=True)  # apply to a job only once
    status: Mapped[str]
    status_since: Mapped[date]
    applied_on: Mapped[date]
    method: Mapped[str | None]
    contact: Mapped[str | None]
    notes: Mapped[str | None]
    created_at: Mapped[datetime] = mapped_column(default=now)

    job: Mapped[Job] = relationship(back_populates="application")
    history: Mapped[list["StatusChange"]] = relationship(order_by="StatusChange.id", cascade="all, delete-orphan")
    interviews: Mapped[list["Interview"]] = relationship(
        order_by="Interview.scheduled_at", cascade="all, delete-orphan")


class StatusChange(Base):
    """One line for every change, so the past is never lost."""

    __tablename__ = "application_status_history"

    id: Mapped[int] = mapped_column(primary_key=True)
    application_id: Mapped[int] = mapped_column(ForeignKey("applications.id"), index=True)
    status: Mapped[str]
    changed_on: Mapped[date]
    note: Mapped[str | None]


class Interview(Base):
    __tablename__ = "interviews"
    __table_args__ = (UniqueConstraint("application_id", "scheduled_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    application_id: Mapped[int] = mapped_column(ForeignKey("applications.id"), index=True)
    scheduled_at: Mapped[datetime]  # local time, exactly as the user said it
    questions: Mapped[str | None]
    notes: Mapped[str | None]


# Columns added after part 1. An existing database gets them without losing data.
NEW_COLUMNS = {
    "companies": {"last_scanned_at": "DATETIME"},
    "jobs": {"is_open": "BOOLEAN NOT NULL DEFAULT 1", "entry_level": "BOOLEAN NOT NULL DEFAULT 0",
             "source": "VARCHAR NOT NULL DEFAULT 'manual'", "last_seen_at": "DATETIME",
             "is_favorite": "BOOLEAN NOT NULL DEFAULT 0", "brief": "VARCHAR", "facts": "VARCHAR"},
}


class MasterCv(Base):
    """The full CV. Every save adds a row, the newest one is used."""

    __tablename__ = "master_cv"

    id: Mapped[int] = mapped_column(primary_key=True)
    content: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(default=now)


class ApplicationKit(Base):
    """The texts prepared for one job. A new version never overwrites an old one."""

    __tablename__ = "application_kits"
    __table_args__ = (UniqueConstraint("job_id", "version"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("jobs.id"))
    version: Mapped[int]
    folder: Mapped[str]
    resume: Mapped[str]
    recruiter_message: Mapped[str]
    match_summary: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(default=now)

    job: Mapped[Job] = relationship(back_populates="kits")


class Database:
    def __init__(self, path: str | Path | None = None) -> None:
        path = Path(path or os.environ.get("HIREFLOW_DB") or DEFAULT_DB)
        path.parent.mkdir(parents=True, exist_ok=True)
        self.folder = path.parent.resolve()
        self.engine = create_engine(f"sqlite:///{path}", connect_args={"timeout": 20})  # wait if another program writes
        # SQLite ignores foreign keys unless we turn them on.
        event.listen(self.engine, "connect", lambda conn, _: conn.execute("PRAGMA foreign_keys=ON"))
        Base.metadata.create_all(self.engine)
        self._upgrade()
        self._session = sessionmaker(self.engine)
        self._analyse_old_jobs()

    def _upgrade(self) -> None:
        """A small migration: add the columns that an older database is missing."""
        with self.engine.begin() as conn:
            for table, columns in NEW_COLUMNS.items():
                existing = {c["name"] for c in inspect(conn).get_columns(table)}
                for name, definition in columns.items():
                    if name not in existing:
                        conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {definition}"))

    def _analyse_old_jobs(self) -> None:
        """Once after an update: jobs without facts, or with facts from older rules."""
        with self._session.begin() as s:
            old = list(s.scalars(select(Job).options(undefer(Job.description))
                                 .where(or_(Job.facts.is_(None), Job.facts.not_like(f'{{"rules": {RULES},%')))))
            for job in old:
                job.facts = analyse(job.title, job.description or "")

    @contextmanager
    def session(self) -> Iterator[Session]:
        """Everything succeeds and is saved, or nothing is saved (a transaction)."""
        with self._session.begin() as session:
            yield session
