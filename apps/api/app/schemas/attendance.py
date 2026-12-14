from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class ScanIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cardnumber: str
    idempotency_key: UUID


class ScanOut(BaseModel):
    result: Literal["checked_in", "checked_out", "unable", "library_closed"]
    patron_label: str | None = None


class DeviceIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=160)
    device_code: str = Field(min_length=1, max_length=64)
    location: str = Field(min_length=1, max_length=255)


class ActivateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    device_id: UUID


class CorrectionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    correction_type: Literal["flag_review", "close", "adjust_time"]
    reason: str
    check_out_at: datetime | None = None


class UnlockIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    username: str
    password: str


class VisitExportIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: str | None = None
    device_id: UUID | None = None
    patron_id: str | None = None
    check_in_from: datetime | None = None
    check_in_to: datetime | None = None


class SessionLimitsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    student_limit_hours: int | None
    faculty_limit_hours: int | None


class SessionLimitsOut(BaseModel):
    student_limit_hours: int | None
    faculty_limit_hours: int | None
    updated_at: datetime | None
    updated_by: UUID | None
