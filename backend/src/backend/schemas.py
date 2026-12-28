"""Part B - validation: what a legal input looks like (Pydantic)."""

from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, HttpUrl, TypeAdapter


MAX_DESCRIPTION = 50_000


def _check_url(value: str) -> str:
    TypeAdapter(HttpUrl).validate_python(value)  # only real http/https addresses
    return value


Url = Annotated[str, Field(max_length=2000), AfterValidator(_check_url)]
Name = Annotated[str, Field(min_length=1, max_length=200)]


class Input(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)


class CompanyIn(Input):
    name: Name
    careers_url: Url | None = None


class JobIn(Input):
    company_id: int = Field(ge=1)
    title: Name
    url: Url
    location: Name | None = None
    description: str = Field(default="", max_length=MAX_DESCRIPTION)


class JobSearchIn(Input):
    text: str | None = Field(default=None, max_length=200)
    location: str | None = Field(default=None, max_length=200)
    entry_level_only: bool = False
    found_in_last_days: int | None = Field(default=None, ge=1, le=365)
    include_closed: bool = False
    company_id: int | None = Field(default=None, ge=1)
    for_me: bool = False
    limit: int = Field(default=20, ge=1, le=50)


class BoardFilterIn(Input):
    """Filters of the jobs screen."""

    text: str | None = Field(default=None, max_length=200)
    location: str | None = Field(default=None, max_length=200)
    company_id: int | None = Field(default=None, ge=1)
    for_me: bool = False
    entry_level: bool = False
    favorites: bool = False
    days: int | None = Field(default=None, ge=1, le=365)
    sort: Literal["match", "new"] = "match"
    offset: int = Field(default=0, ge=0)
    limit: int = Field(default=30, ge=1, le=100)


# ---------- applications ----------
Status = Literal["applied", "waiting", "phone_screen", "technical_interview", "home_assignment",
                 "further_interview", "offer", "accepted", "rejected", "withdrawn"]
Notes = Annotated[str, Field(max_length=5000)]


def _not_future(value: date) -> date:
    if value > date.today():
        raise ValueError("The date is in the future")
    return value


def _local_time(value: datetime) -> datetime:
    return value.astimezone().replace(tzinfo=None) if value.tzinfo else value


class ApplicationIn(Input):
    job_id: int = Field(ge=1)
    applied_on: Annotated[date, AfterValidator(_not_future)] = Field(default_factory=date.today)
    method: Name | None = None
    contact: Name | None = None
    notes: Notes | None = None


class StatusIn(Input):
    application_id: int = Field(ge=1)
    status: Status
    note: Notes | None = None


class InterviewIn(Input):
    application_id: int = Field(ge=1)
    scheduled_at: Annotated[datetime, AfterValidator(_local_time)]
    questions: Notes | None = None
    notes: Notes | None = None


class ApplicationListIn(Input):
    status: Status | None = None
    limit: int = Field(default=20, ge=1, le=50)


class FollowUpIn(Input):
    days: int = Field(default=7, ge=1, le=90)


# ---------- CV and kits ----------
class CvIn(Input):
    content: str = Field(min_length=50, max_length=30_000)


class KitIn(Input):
    job_id: int = Field(ge=1)
    resume: str = Field(min_length=50, max_length=30_000)
    recruiter_message: str = Field(min_length=20, max_length=3000)
    match_summary: str = Field(min_length=20, max_length=10_000)


# ---------- briefs ----------
Line = Annotated[str, Field(min_length=2, max_length=220)]


class BriefIn(Input):
    job_id: int = Field(ge=1)
    about: str = Field(default="", max_length=500)
    must: list[Line] = Field(max_length=8)
    advantage: list[Line] = Field(default=[], max_length=6)
    cv_changes: list[Line] = Field(default=[], max_length=6)


class BriefsIn(Input):
    briefs: list[BriefIn] = Field(min_length=1, max_length=20)


class BriefQueueIn(Input):
    limit: int = Field(default=8, ge=1, le=15)
    all_jobs: bool = False


# ---------- Chrome extension ----------
class ImportIn(Input):
    title: Name
    company: Name
    url: Url
    location: Name | None = None
    description: str = Field(default="", max_length=MAX_DESCRIPTION)
    action: Literal["inbox", "favorite", "applied"] = "inbox"
    method: Name | None = None
