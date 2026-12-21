"""Part A - the database: which tables exist and how to open a connection."""

import os
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import ForeignKey, UniqueConstraint, create_engine, event
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, sessionmaker

DEFAULT_DB = Path(__file__).resolve().parents[2] / "data" / "hireflow.db"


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
    description: Mapped[str] = mapped_column(default="")
    created_at: Mapped[datetime] = mapped_column(default=now)

    company: Mapped[Company] = relationship(back_populates="jobs")


class Database:
    def __init__(self, path: str | Path | None = None):
        path = Path(path or os.environ.get("HIREFLOW_DB") or DEFAULT_DB)
        path.parent.mkdir(parents=True, exist_ok=True)
        self.engine = create_engine(f"sqlite:///{path}")
        # SQLite ignores foreign keys unless we turn them on.
        event.listen(self.engine, "connect", lambda conn, _: conn.execute("PRAGMA foreign_keys=ON"))
        Base.metadata.create_all(self.engine)
        self._session = sessionmaker(self.engine)

    @contextmanager
    def session(self):
        """Everything succeeds and is saved, or nothing is saved (a transaction)."""
        with self._session.begin() as session:
            yield session
