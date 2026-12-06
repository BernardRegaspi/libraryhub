from datetime import date, datetime

from pydantic import BaseModel


class DepartmentOut(BaseModel):
    id: str | None
    name: str
    branch_mapped: bool


class StatusOut(BaseModel):
    status: str
    checked_at: datetime | None


class SnapshotsOut(BaseModel):
    items: int | None
    active_loans: int | None
    overdue_loans: int | None
    open_holds: int | None
    patrons: int | None


class CirculationDay(BaseModel):
    date: date
    checkouts: int


class CirculationOut(BaseModel):
    total: int
    days: list[CirculationDay]


class ComparisonRow(BaseModel):
    department_id: str
    name: str
    code: str
    branch_mapped: bool
    active_loans: int | None
    overdue_loans: int | None


class ActivityRow(BaseModel):
    id: str
    action: str
    occurred_at: datetime
    actor_name: str


class DashboardOut(BaseModel):
    generated_at: datetime
    timezone: str
    range: str
    range_start: date
    range_end: date
    department: DepartmentOut
    koha: StatusOut
    postgres: StatusOut
    snapshots: SnapshotsOut
    circulation: CirculationOut | None
    comparison: list[ComparisonRow] | None
    activity: list[ActivityRow]