import uuid

from sqlalchemy.orm import Session

from app.models.attendance import AttendanceSessionLimit
from app.models.identity import AuditLog
from app.services.attendance_clock import attendance_now

_INVALID = "Choose no limit, 4 hours, or 5 hours."


class LimitError(Exception):
    def __init__(self, status_code: int, code: str, message: str) -> None:
        self.status_code = status_code
        self.code = code
        self.message = message
        super().__init__(message)


def _valid(value: int | None) -> bool:
    return value is None or value in (4, 5)


def read_limits(db: Session) -> dict:
    student = db.query(AttendanceSessionLimit).filter_by(group_key="student").one()
    faculty = db.query(AttendanceSessionLimit).filter_by(group_key="faculty_staff").one()
    updated_at = student.updated_at.isoformat() if student.updated_at else None
    updated_by = str(student.updated_by) if student.updated_by else None
    return {
        "student_limit_hours": student.limit_hours,
        "faculty_limit_hours": faculty.limit_hours,
        "updated_at": updated_at,
        "updated_by": updated_by,
    }


def write_limits(
    db: Session,
    *,
    user_id: uuid.UUID,
    student_limit_hours: int | None,
    faculty_limit_hours: int | None,
) -> dict:
    if not _valid(student_limit_hours) or not _valid(faculty_limit_hours):
        raise LimitError(422, "invalid_limit", _INVALID)
    now = attendance_now(db)
    student = db.query(AttendanceSessionLimit).filter_by(group_key="student").one()
    faculty = db.query(AttendanceSessionLimit).filter_by(group_key="faculty_staff").one()
    student.limit_hours = student_limit_hours
    faculty.limit_hours = faculty_limit_hours
    student.updated_by = user_id
    faculty.updated_by = user_id
    student.updated_at = now
    faculty.updated_at = now
    db.add(
        AuditLog(
            user_id=user_id,
            action="attendance.session_limits.update",
            module="attendance",
            entity_type="attendance_session_limits",
            details={
                "student_limit_hours": student_limit_hours,
                "faculty_limit_hours": faculty_limit_hours,
            },
        )
    )
    db.commit()
    return read_limits(db)