from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class AcademicWrite(BaseModel):
    model_config = ConfigDict(extra="forbid")

    educational_level: str | None = None
    department: str | None = None
    course_code: str | None = None
    year_level: int | None = None
    grade_level: str | None = None
    strand: str | None = None
    academic_year: str | None = None


class ProgramUpdateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    department_code: str | None = None
    years: list[int] = Field(min_length=1)


class AcademicSelection(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    level_code: str
    level_name: str
    department_code: str | None = None
    department_name: str | None = None
    course_code: str | None = None
    course_name: str | None = None
    year_level: int | None = None
    grade_level: str | None = None
    strand: str | None = None
    academic_year: str | None = None