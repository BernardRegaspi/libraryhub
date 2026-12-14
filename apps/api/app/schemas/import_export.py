from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ImportMappingIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mapping: dict[str, str] = Field(min_length=1)


class ExportFiltersIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    academic_level: str | None = None
    academic_department: str | None = None
    program_code: str | None = None
    year_or_grade: str | None = None
    strand: str | None = None
    category_id: str | None = None
    library_id: str | None = None
    status: str | None = None


class ExportIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dataset: str
    format: Literal["csv", "xlsx"]
    filters: ExportFiltersIn = Field(default_factory=ExportFiltersIn)