from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.integrations.koha.authentication import (
    PatronAuthError,
    authenticate_patron,
    block_reason,
)
from app.integrations.koha.client import KohaClient
from app.integrations.koha.exceptions import KohaError, KohaNotFound

if TYPE_CHECKING:
    from starlette.requests import Request
from app.models.identity import (
    AppUser,
    AuditLog,
    AuthIdentity,
    LibraryDepartment,
    Permission,
    Role,
    RolePermission,
    UserRoleAssignment,
    UserSession,
)
from app.schemas.auth import (
    AssignmentOut,
    CurrentUserOut,
    DepartmentBrief,
    RoleBrief,
    UserOut,
)
from app.services.tokens import hash_secret, new_secret

GLOBAL_ROLE_NAMES = frozenset(
    {"Super Administrator", "Library Administrator", "Auditor"},
)

SESSION_MAX_AGE_SECONDS = 400 * 24 * 60 * 60
PATRON_RECHECK_SECONDS = 15 * 60


def manila_today() -> date:
    return datetime.now(ZoneInfo("Asia/Manila")).date()


def _student_categories(raw: str) -> set[str]:
    return {part.strip() for part in raw.split(",") if part.strip()}


def _grant_role_if_missing(db: Session, user: AppUser, category_id: str) -> None:
    has_roles = (
        db.query(UserRoleAssignment).filter_by(user_id=user.id).count() > 0
    )
    if has_roles:
        return
    role_name = (
        "Student"
        if category_id in _student_categories(get_settings().koha_student_categories)
        else "Library Administrator"
    )
    role = db.query(Role).filter_by(name=role_name).one()
    db.add(
        UserRoleAssignment(
            user_id=user.id,
            role_id=role.id,
            department_id=None,
            assigned_by=None,
        )
    )


def _display_name(patron: dict, fallback: str) -> str:
    preferred = str(patron.get("preferred_name") or "").strip()
    if preferred:
        return preferred
    parts = [
        str(patron.get("firstname") or "").strip(),
        str(patron.get("surname") or "").strip(),
    ]
    label = " ".join(part for part in parts if part)
    return label or fallback


def _username_taken(db: Session, username: str) -> bool:
    return (
        db.query(AppUser)
        .filter(func.lower(AppUser.username) == username.lower())
        .count()
        > 0
    )


def _email_taken(db: Session, email: str) -> bool:
    return (
        db.query(AppUser)
        .filter(func.lower(AppUser.email) == email.lower())
        .count()
        > 0
    )


def _koha_placeholder_email(patron_id: object) -> str:
    return f"koha-{patron_id}@users.libraryhub.invalid"


class AuthError(Exception):
    def __init__(self, status_code: int, code: str, message: str) -> None:
        self.status_code = status_code
        self.code = code
        self.message = message
        super().__init__(message)


def initials(display_name: str) -> str:
    parts = display_name.split()
    if len(parts) == 1:
        return parts[0][:2].upper()
    return (parts[0][0] + parts[-1][0]).upper()


def _failure_count(db: Session, identifier: str) -> int:
    since = datetime.now(UTC) - timedelta(minutes=15)
    return (
        db.query(AuditLog)
        .filter(
            AuditLog.action == "auth.login.failure",
            AuditLog.created_at >= since,
            AuditLog.details["identifier"].astext == identifier,
        )
        .count()
    )


def _record_login_failure(
    db: Session,
    *,
    identifier: str,
    reason: str,
    user_id: uuid.UUID | None,
    ip_address: str | None,
) -> None:
    db.add(
        AuditLog(
            user_id=user_id,
            action="auth.login.failure",
            module="auth",
            ip_address=ip_address,
            details={"identifier": identifier, "reason": reason},
        )
    )
    db.commit()


AssignmentRow = tuple[UserRoleAssignment, Role]


def _user_assignments(db: Session, user_id: uuid.UUID) -> list[AssignmentRow]:
    return (
        db.query(UserRoleAssignment, Role)
        .join(Role, Role.id == UserRoleAssignment.role_id)
        .filter(UserRoleAssignment.user_id == user_id)
        .all()
    )


def _permission_codes(db: Session, user_id: uuid.UUID) -> list[str]:
    rows = (
        db.query(Permission.code)
        .join(RolePermission, RolePermission.permission_id == Permission.id)
        .join(Role, Role.id == RolePermission.role_id)
        .join(UserRoleAssignment, UserRoleAssignment.role_id == Role.id)
        .filter(UserRoleAssignment.user_id == user_id)
        .distinct()
        .all()
    )
    return sorted({code for (code,) in rows})


def _departments_for_user(db: Session, assignments: list[AssignmentRow]) -> list[LibraryDepartment]:
    has_global_scope = any(
        a.department_id is None and role.name in GLOBAL_ROLE_NAMES for a, role in assignments
    )
    if has_global_scope:
        return (
            db.query(LibraryDepartment)
            .filter(LibraryDepartment.is_active.is_(True))
            .order_by(LibraryDepartment.name)
            .all()
        )
    dept_ids = {a.department_id for a, _ in assignments if a.department_id is not None}
    if not dept_ids:
        return []
    return (
        db.query(LibraryDepartment)
        .filter(LibraryDepartment.id.in_(dept_ids))
        .order_by(LibraryDepartment.name)
        .all()
    )


def _can_select_all_departments(assignments: list[AssignmentRow]) -> bool:
    return any(
        a.department_id is None and role.name in GLOBAL_ROLE_NAMES for a, role in assignments
    )


def _initial_active_department_id(
    db: Session,
    assignments: list[AssignmentRow],
) -> uuid.UUID | None:
    if any(a.department_id is None and role.name in GLOBAL_ROLE_NAMES for a, role in assignments):
        return None
    dept_ids = {a.department_id for a, _ in assignments if a.department_id is not None}
    if not dept_ids:
        return None
    first = (
        db.query(LibraryDepartment)
        .filter(LibraryDepartment.id.in_(dept_ids))
        .order_by(LibraryDepartment.name)
        .first()
    )
    return first.id if first else None


def build_current_user(db: Session, user: AppUser, session_row: UserSession) -> CurrentUserOut:
    assignments = _user_assignments(db, user.id)
    departments = _departments_for_user(db, assignments)
    return CurrentUserOut(
        user=UserOut(
            id=user.id,
            username=user.username,
            display_name=user.display_name,
            email=user.email,
            initials=initials(user.display_name),
            status=user.status,
        ),
        assignments=[
            AssignmentOut(
                role=RoleBrief(id=role.id, name=role.name),
                department_id=a.department_id,
            )
            for a, role in assignments
        ],
        permissions=_permission_codes(db, user.id),
        departments=[
            DepartmentBrief(id=d.id, code=d.code, name=d.name) for d in departments
        ],
        active_department_id=session_row.active_department_id,
        can_select_all_departments=_can_select_all_departments(assignments),
        koha_configured=bool(get_settings().koha_base_url),
    )


def login(
    db: Session,
    username: str,
    password: str,
    ip_address: str | None,
    koha_client,
    today: date,
) -> tuple[CurrentUserOut, str, str]:
    identifier = username.strip().lower()

    if _failure_count(db, identifier) >= 5:
        raise AuthError(
            429,
            "rate_limited",
            "Sign-in is temporarily paused. Try again later.",
        )

    try:
        patron = authenticate_patron(koha_client, username, password, today)
    except PatronAuthError as exc:
        reason = exc.reason
        if reason == "unavailable":
            raise AuthError(
                503,
                "koha_unavailable",
                "The sign-in service is unavailable.",
            ) from exc
        user_id = None
        if reason in ("invalid_password", "unknown_patron", "ambiguous_patron"):
            _record_login_failure(
                db,
                identifier=identifier,
                reason=reason,
                user_id=user_id,
                ip_address=ip_address,
            )
            raise AuthError(
                401,
                "invalid_credentials",
                "Those credentials are not valid.",
            ) from exc
        if reason in ("expired", "restricted"):
            _record_login_failure(
                db,
                identifier=identifier,
                reason=reason,
                user_id=user_id,
                ip_address=ip_address,
            )
            raise AuthError(
                401,
                "account_blocked",
                "This library account cannot sign in. Ask the library for help.",
            ) from exc
        raise

    patron_id = patron["patron_id"]
    provider_subject = str(patron_id)
    identity = (
        db.query(AuthIdentity)
        .filter_by(provider="koha", provider_subject=provider_subject)
        .one_or_none()
    )

    if identity is not None:
        user = db.query(AppUser).filter_by(id=identity.user_id).one()
        if user.status != "active":
            _record_login_failure(
                db,
                identifier=identifier,
                reason="suspended",
                user_id=user.id,
                ip_address=ip_address,
            )
            raise AuthError(
                401,
                "account_blocked",
                "This library account cannot sign in. Ask the library for help.",
            )
        koha_label = _display_name(patron, "")
        if koha_label:
            user.display_name = koha_label
        koha_email = str(patron.get("email") or "").strip()
        placeholder = _koha_placeholder_email(patron_id)
        if (
            user.email == placeholder
            and "@" in koha_email
            and not _email_taken(db, koha_email)
        ):
            user.email = koha_email
    else:
        userid = str(patron.get("userid") or "").strip()[:64]
        if userid and not _username_taken(db, userid):
            new_username = userid
        else:
            new_username = f"koha-{patron_id}"[:64]
        koha_email = str(patron.get("email") or "").strip()
        if "@" in koha_email and not _email_taken(db, koha_email):
            new_email = koha_email
        else:
            new_email = _koha_placeholder_email(patron_id)
        user = AppUser(
            username=new_username,
            email=new_email,
            display_name=_display_name(patron, new_username),
            status="active",
        )
        db.add(user)
        db.flush()
        db.add(
            AuthIdentity(
                user_id=user.id,
                provider="koha",
                provider_subject=provider_subject,
                koha_borrowernumber=provider_subject,
            )
        )

    category_id = str(patron.get("category_id") or "").strip()
    _grant_role_if_missing(db, user, category_id)

    assignments = _user_assignments(db, user.id)
    active_department_id = _initial_active_department_id(db, assignments)
    raw_token = new_secret()
    raw_csrf = new_secret()
    now = datetime.now(UTC)

    session = UserSession(
        user_id=user.id,
        token_hash=hash_secret(raw_token),
        csrf_token_hash=hash_secret(raw_csrf),
        active_department_id=active_department_id,
        expires_at=now + timedelta(seconds=SESSION_MAX_AGE_SECONDS),
        idle_expires_at=now + timedelta(seconds=SESSION_MAX_AGE_SECONDS),
        last_seen_at=now,
        patron_checked_at=now,
    )
    db.add(session)
    db.flush()

    db.add(
        AuditLog(
            user_id=user.id,
            action="auth.login.success",
            module="auth",
            entity_type="user_session",
            entity_id=str(session.id),
            ip_address=ip_address,
        )
    )
    db.commit()
    db.refresh(session)

    payload = build_current_user(db, user, session)
    return payload, raw_token, raw_csrf


_UNAUTHENTICATED = AuthError(401, "unauthenticated", "Sign in required.")


def load_session(
    db: Session,
    raw_token: str | None,
    request: Request | None = None,
    koha_client=None,
    today: date | None = None,
) -> tuple[CurrentUserOut, UserSession]:
    if not raw_token:
        raise _UNAUTHENTICATED

    session_row = (
        db.query(UserSession)
        .filter_by(token_hash=hash_secret(raw_token))
        .one_or_none()
    )
    if session_row is None:
        raise _UNAUTHENTICATED

    now = datetime.now(UTC)

    if session_row.revoked_at is not None:
        raise _UNAUTHENTICATED
    if session_row.expires_at <= now:
        session_row.revoked_at = now
        db.commit()
        raise _UNAUTHENTICATED

    user = db.query(AppUser).filter_by(id=session_row.user_id).one()
    if user.status != "active":
        session_row.revoked_at = now
        db.commit()
        raise _UNAUTHENTICATED

    session_row.expires_at = now + timedelta(seconds=SESSION_MAX_AGE_SECONDS)
    session_row.idle_expires_at = session_row.expires_at
    session_row.last_seen_at = now
    identity = (
        db.query(AuthIdentity)
        .filter_by(user_id=session_row.user_id, provider="koha")
        .one_or_none()
    )
    if identity is not None and (
        session_row.patron_checked_at is None
        or session_row.patron_checked_at <= now - timedelta(seconds=PATRON_RECHECK_SECONDS)
    ):
        client = koha_client if koha_client is not None else KohaClient(get_settings())
        check_day = today if today is not None else manila_today()
        try:
            patron = client.get_patron(int(identity.provider_subject))
        except KohaNotFound:
            patron = None
            unreachable = False
        except KohaError:
            patron = None
            unreachable = True
        else:
            unreachable = False
        if unreachable:
            db.commit()
        else:
            reason = None if patron is None else block_reason(patron, check_day)
            if patron is None or reason is not None:
                session_row.revoked_at = now
                db.commit()
                raise AuthError(
                    401,
                    "account_blocked",
                    "This library account cannot sign in. Ask the library for help.",
                )
            session_row.patron_checked_at = now
            db.commit()
    else:
        db.commit()
    if request is not None:
        request.state.renew_libraryhub_session = True

    db.refresh(session_row)
    payload = build_current_user(db, user, session_row)
    return payload, session_row


_CSRF_FAILED = AuthError(
    403,
    "csrf_failed",
    "The sign-in check failed. Refresh the page and try again.",
)
_DEPARTMENT_FORBIDDEN = AuthError(
    403,
    "department_forbidden",
    "That department is outside your assignment.",
)


def _verify_csrf(
    session_row: UserSession,
    csrf_header: str | None,
    csrf_cookie: str | None,
) -> None:
    if not csrf_header or not csrf_cookie or csrf_header != csrf_cookie:
        raise _CSRF_FAILED
    if hash_secret(csrf_header) != session_row.csrf_token_hash:
        raise _CSRF_FAILED


def assert_csrf(
    session_row: UserSession,
    csrf_header: str | None,
    csrf_cookie: str | None,
) -> None:
    _verify_csrf(session_row, csrf_header, csrf_cookie)


def _validate_active_department_change(
    db: Session,
    assignments: list[AssignmentRow],
    department_id: uuid.UUID | None,
) -> None:
    if department_id is None:
        if not _can_select_all_departments(assignments):
            raise _DEPARTMENT_FORBIDDEN
        return
    allowed_ids = {d.id for d in _departments_for_user(db, assignments)}
    if department_id not in allowed_ids:
        raise _DEPARTMENT_FORBIDDEN


def logout(
    db: Session,
    raw_token: str | None,
    csrf_header: str | None,
    csrf_cookie: str | None,
    ip_address: str | None,
    request: Request | None = None,
) -> None:
    payload, session_row = load_session(db, raw_token, request=request)
    if request is not None:
        request.state.renew_libraryhub_session = False
    _verify_csrf(session_row, csrf_header, csrf_cookie)

    now = datetime.now(UTC)
    session_row.revoked_at = now
    db.add(
        AuditLog(
            user_id=payload.user.id,
            action="auth.logout",
            module="auth",
            entity_type="user_session",
            entity_id=str(session_row.id),
            ip_address=ip_address,
        )
    )
    db.commit()


def set_active_department(
    db: Session,
    raw_token: str | None,
    csrf_header: str | None,
    csrf_cookie: str | None,
    department_id: uuid.UUID | None,
    ip_address: str | None,
    request: Request | None = None,
) -> CurrentUserOut:
    payload, session_row = load_session(db, raw_token, request=request)
    _verify_csrf(session_row, csrf_header, csrf_cookie)

    user = db.query(AppUser).filter_by(id=payload.user.id).one()
    assignments = _user_assignments(db, user.id)
    _validate_active_department_change(db, assignments, department_id)

    session_row.active_department_id = department_id
    db.add(
        AuditLog(
            user_id=user.id,
            action="auth.department_change",
            module="auth",
            entity_type="user_session",
            entity_id=str(session_row.id),
            ip_address=ip_address,
            details={
                "active_department_id": str(department_id)
                if department_id is not None
                else None
            },
        )
    )
    db.commit()
    db.refresh(session_row)
    return build_current_user(db, user, session_row)