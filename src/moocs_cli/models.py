"""Data models for Moocs CLI."""

from pydantic import BaseModel, ConfigDict


class Course(BaseModel):
    """Course data."""

    model_config = ConfigDict(frozen=True)

    id: str
    title: str
    year: int
    slug: str | None = None


class Lecture(BaseModel):
    """Lecture data."""

    model_config = ConfigDict(frozen=True)

    id: str
    title: str
    course_id: str
    order: int | None = None
    slug: str | None = None


class Page(BaseModel):
    """Page data."""

    model_config = ConfigDict(frozen=True)

    id: str
    title: str
    lecture_id: str
    order: int | None = None
    slug: str | None = None


class Slide(BaseModel):
    """Slide data."""

    model_config = ConfigDict(frozen=True)

    id: str
    title: str
    page_id: str
    url: str | None = None
    filename: str | None = None
    content_type: str | None = None
