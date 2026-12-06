from __future__ import annotations

import uuid

from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from starlette.requests import Request

from app.models.identity import (
    AppUser,
    AuditLog,
    LibraryDepartment,
    Role,
    UserRoleAssignment,
    UserSession,
)
from app.schemas.auth import CurrentUserOut
from app.schemas.staff import (
    StaffAssignmentOut,
    StaffDepartmentOut,
    StaffRoleOut,
    StaffUserListOut,
    StaffUserOut,
)
from app.services.auth import AuthError, assert_csrf, load_session

_DEPARTMENT_ROLES = frozenset({"Department Head", "Librarian"})
_GLOBAL_ROLES = frozenset(
    {"Super Administrator", "Library Administrator", "Auditor", "Student"},
)

_PERMISSION_DENIED = AuthError(
    403,
    "permission_denied",
    "You do not have permission for this action.",
)
_INVALID_QUERY = AuthError(
    422,
    "invalid_query",
    "Those list settings are not valid.",
)
_OWN_ROLE = AuthError(
    403,
    "own_role_forbidden",
    "You cannot change your own role.",
)
_VALIDATION = AuthError(422, "validation_error", "That request is not valid.")
_NOT_FOUND = AuthError(404, "not_found", "That user was not found.")


def _is_super_administrator(db: Session, user_id: uuid.UUID) -> bool:
    rows = (
        db.query(UserRoleAssignment, Role)
        .join(Role, Role.id == UserRoleAssignment.role_id)
        .filter(UserRoleAssignment.user_id == user_id)
        .all()
    )
    return any(
        role.name == "Super Administrator" and assignment.department_id is None
        for assignment, role in rows
    )


def require_super_administrator(
    db: Session,
    raw_token: str | None,
    request: Request | None = None,
) -> tuple[CurrentUserOut, UserSession]:
    payload, session_row = load_session(db, raw_token, request=request)
    if not _is_super_administrator(db, payload.user.id):
        raise _PERMISSION_DENIED
    return payload, session_row


def _assignment_rows(
    db: Session, user_ids: list[uuid.UUID]
) -> dict[uuid.UUID, list[StaffAssignmentOut]]:
    if not user_ids:
        return {}
    rows = (
        db.query(UserRoleAssignment, Role, LibraryDepartment)
        .join(Role, Role.id == UserRoleAssignment.role_id)
        .outerjoin(
            LibraryDepartment,
            LibraryDepartment.id == UserRoleAssignment.department_id,
        )
        .filter(UserRoleAssignment.user_id.in_(user_ids))
        .all()
    )
    grouped: dict[uuid.UUID, list[StaffAssignmentOut]] = {uid: [] for uid in user_ids}
    for assignment, role, department in rows:
        grouped[assignment.user_id].append(
            StaffAssignmentOut(
                role_name=role.name,
                department_id=assignment.department_id,
                department_code=department.code if department is not None else None,
                department_name=department.name if department is not None else None,
            )
        )
    return grouped


def list_staff_users(
    db: Session,
    *,
    q: str | None,
    limit: int,
    offset: int,
) -> StaffUserListOut:
    if limit < 1 or limit > 100 or offset < 0:
        raise _INVALID_QUERY

    base = db.query(AppUser)
    term = (q or "").strip()
    if term:
        lowered = term.lower()
        base = base.filter(
            or_(
                func.lower(AppUser.display_name).contains(lowered),
                func.lower(AppUser.username).contains(lowered),
            )
        )

    total = base.count()
    users = (
        base.order_by(AppUser.display_name, AppUser.username)
        .offset(offset)
        .limit(limit)
        .all()
    )
    assignments = _assignment_rows(db, [user.id for user in users])
    items = [
        StaffUserOut(
            id=user.id,
            display_name=user.display_name,
            username=user.username,
            status=user.status,
            assignments=assignments.get(user.id, []),
        )
        for user in users
    ]
    role_rows = db.query(Role).order_by(Role.name).all()
    department_rows = (
        db.query(LibraryDepartment)
        .filter_by(is_active=True)
        .order_by(LibraryDepartment.name)
        .all()
    )
    return StaffUserListOut(
        items=items,
        total=total,
        roles=[StaffRoleOut(id=role.id, name=role.name) for role in role_rows],
        departments=[
            StaffDepartmentOut(
                id=department.id,
                code=department.code,
                name=department.name,
            )
            for department in department_rows
        ],
    )


def _validate_role_department(
    db: Session,
    role: Role,
    department_id: uuid.UUID | None,
) -> None:
    if role.name in _DEPARTMENT_ROLES:
        if department_id is None:
            raise _VALIDATION
        department = (
            db.query(LibraryDepartment)
            .filter_by(id=department_id, is_active=True)
            .one_or_none()
        )
        if department is None:
            raise _VALIDATION
        return
    if role.name in _GLOBAL_ROLES:
        if department_id is not None:
            raise _VALIDATION
        return
    raise _VALIDATION


def replace_user_role(
    db: Session,
    *,
    actor_id: uuid.UUID,
    target_user_id: uuid.UUID,
    role_id: uuid.UUID,
    department_id: uuid.UUID | None,
    ip_address: str | None,
) -> None:
    if actor_id == target_user_id:
        raise _OWN_ROLE

    target = db.query(AppUser).filter_by(id=target_user_id).one_or_none()
    if target is None:
        raise _NOT_FOUND

    role = db.query(Role).filter_by(id=role_id).one_or_none()
    if role is None:
        raise _VALIDATION

    _validate_role_department(db, role, department_id)

    db.query(UserRoleAssignment).filter_by(user_id=target_user_id).delete(
        synchronize_session=False
    )
    db.add(
        UserRoleAssignment(
            user_id=target_user_id,
            role_id=role.id,
            department_id=department_id,
            assigned_by=actor_id,
        )
    )
    db.add(
        AuditLog(
            user_id=actor_id,
            action="auth.role_change",
            module="auth",
            entity_type="app_user",
            entity_id=str(target_user_id),
            ip_address=ip_address,
            details={
                "role_name": role.name,
                "department_id": str(department_id)
                if department_id is not None
                else None,
            },
        )
    )
    db.commit()


def assign_user_role(
    db: Session,
    *,
    raw_token: str | None,
    csrf_header: str | None,
    csrf_cookie: str | None,
    target_user_id: uuid.UUID,
    role_id: uuid.UUID,
    department_id: uuid.UUID | None,
    ip_address: str | None,
    request: Request | None = None,
) -> None:
    payload, session_row = require_super_administrator(db, raw_token, request=request)
    assert_csrf(session_row, csrf_header, csrf_cookie)
    replace_user_role(
        db,
        actor_id=payload.user.id,
        target_user_id=target_user_id,
        role_id=role_id,
        department_id=department_id,
        ip_address=ip_address,
    )