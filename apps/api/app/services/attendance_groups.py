import logging

from sqlalchemy.orm import Session

from app.models.attendance import AttendanceSessionLimit

logger = logging.getLogger(__name__)


def patron_group_for(client, category_id: str | None) -> str | None:
    if not category_id:
        return None
    reader = getattr(client, "list_patron_categories", None)
    if reader is None:
        return None
    try:
        rows = reader()
    except Exception:
        logger.exception("could not read Koha patron categories")
        return None
    for row in rows:
        if str(row.get("patron_category_id") or "") != category_id:
            continue
        name = row.get("name")
        if not isinstance(name, str):
            return None
        folded = name.casefold()
        if "student" in folded:
            return "student"
        if "faculty" in folded or "staff" in folded or "teacher" in folded:
            return "faculty_staff"
        return None
    return None


def limit_hours_for(db: Session, group: str | None) -> int | None:
    if group not in ("student", "faculty_staff"):
        return None
    row = db.query(AttendanceSessionLimit).filter_by(group_key=group).one_or_none()
    if row is None:
        return None
    if row.limit_hours in (4, 5):
        return row.limit_hours
    return None