from sqlalchemy.orm import Session

from app.models.attendance import AttendanceEvent, AttendanceVisit
from app.models.identity import AuditLog
from app.services.attendance_clock import attendance_now, scheduled_visit_end
from app.services.attendance_scans import lock_patron


def close_due_visits(db: Session) -> int:
    now = attendance_now(db)
    open_ids = [
        row.id
        for row in db.query(AttendanceVisit.id)
        .filter(AttendanceVisit.visit_status.in_(("active", "needs_review")))
        .all()
    ]
    closed = 0
    for visit_id in open_ids:
        visit = db.query(AttendanceVisit).filter_by(id=visit_id).one_or_none()
        if visit is None:
            continue
        lock_patron(db, visit.koha_patron_id)
        visit = (
            db.query(AttendanceVisit)
            .filter_by(id=visit_id)
            .populate_existing()
            .with_for_update()
            .one()
        )
        if visit.visit_status not in ("active", "needs_review"):
            db.commit()
            continue
        end, reason = scheduled_visit_end(visit.check_in_at, visit.session_limit_hours)
        if now < end:
            db.commit()
            continue
        visit.check_out_at = end
        visit.visit_status = "completed"
        db.add(
            AttendanceEvent(
                visit_id=visit.id,
                koha_patron_id=visit.koha_patron_id,
                device_id=visit.check_in_device_id,
                department_id=visit.department_id,
                event_type="check_out",
                event_at=end,
            )
        )
        db.add(
            AuditLog(
                action="attendance.auto_logout",
                module="attendance",
                entity_type="attendance_visit",
                entity_id=str(visit.id),
                details={
                    "visit_id": str(visit.id),
                    "koha_patron_id": visit.koha_patron_id,
                    "department_id": str(visit.department_id),
                    "reason": reason,
                },
            )
        )
        db.commit()
        closed += 1
    return closed