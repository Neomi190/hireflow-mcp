"""Part B - validation: what a legal input looks like (Pydantic)."""

from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, HttpUrl, TypeAdapter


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
    description: str = Field(default="", max_length=50_000)


class JobSearchIn(Input):
    text: str | None = Field(default=None, max_length=200)
    location: str | None = Field(default=None, max_length=200)
    limit: int = Field(default=20, ge=1, le=50)
