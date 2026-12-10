from __future__ import annotations

from sqlalchemy.orm import Session

from app.models.identity import LibraryDepartment
from app.schemas.auth import CurrentUserOut
from app.services.label_config import LabelConfigError

_BRANCH_UNMAPPED = LabelConfigError(
    422,
    "branch_unmapped",
    "This department has no Koha library.",
)


def branch_ids(db: Session, user: CurrentUserOut) -> list[str]:
    if user.active_department_id is None:
        if not user.can_select_all_departments:
            raise LabelConfigError(
                403,
                "department_required",
                "Select a department to print labels.",
            )
        dept_ids = [department.id for department in user.departments]
        if not dept_ids:
            return []
        rows = (
            db.query(LibraryDepartment)
            .filter(
                LibraryDepartment.id.in_(dept_ids),
                LibraryDepartment.is_active.is_(True),
            )
            .all()
        )
        branches: list[str] = []
        for row in rows:
            branch = (row.koha_branchcode or "").strip()
            if branch:
                branches.append(branch)
        return branches

    row = db.get(LibraryDepartment, user.active_department_id)
    if row is None or not row.is_active:
        return []
    branch = (row.koha_branchcode or "").strip()
    if not branch:
        return []
    return [branch]


def label_branches(db: Session, user: CurrentUserOut) -> list[str]:
    branches = branch_ids(db, user)
    if user.active_department_id is not None and not branches:
        raise _BRANCH_UNMAPPED
    return branches