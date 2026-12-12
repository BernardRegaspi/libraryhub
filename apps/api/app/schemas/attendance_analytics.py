from typing import Literal

from pydantic import BaseModel, ConfigDict


class AnalyticsExportIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    report_id: Literal[
        "daily",
        "monthly",
        "peak_hours",
        "breakdown",
        "active",
        "stale",
        "student_history",
        "library_hours",
        "duration",
    ]
    format: Literal["csv", "xlsx"]
    preset: Literal["today", "yesterday", "this_week", "this_month", "custom"] = "today"
    start: str | None = None
    end: str | None = None
    location: str | None = None