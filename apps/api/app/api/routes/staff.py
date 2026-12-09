from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.database.session import get_db_session
from app.schemas.staff import RoleAssignmentIn, StaffUserListOut
from app.services.auth import AuthError
from app.services.staff_roles import assign_user_role, list_staff_users, require_super_administrator

router = APIRouter(prefix="/staff", tags=["staff"])

DbSession = Annotated[Session, Depends(get_db_session)]


def _raise_auth_error(exc: AuthError) -> None:
    raise HTTPException(
        status_code=exc.status_code,
        detail={"code": exc.code, "message": exc.message},
    ) from exc


@router.get("/users", response_model=StaffUserListOut)
def list_users_route(
    request: Request,
    db: DbSession,
    q: str | None = None,
    limit: int = 25,
    offset: int = 0,
) -> StaffUserListOut:
    raw_token = request.cookies.get("libraryhub_session")
    try:
        require_super_administrator(db, raw_token, request=request)
        return list_staff_users(db, q=q, limit=limit, offset=offset)
    except AuthError as exc:
        _raise_auth_error(exc)
        raise AssertionError("unreachable") from exc


@router.put("/users/{user_id}/role", status_code=204)
def assign_role_route(
    user_id: UUID,
    body: RoleAssignmentIn,
    request: Request,
    db: DbSession,
) -> None:
    ip_address = request.client.host if request.client else None
    try:
        assign_user_role(
            db,
            raw_token=request.cookies.get("libraryhub_session"),
            csrf_header=request.headers.get("X-CSRF-Token"),
            csrf_cookie=request.cookies.get("libraryhub_csrf"),
            target_user_id=user_id,
            role_id=body.role_id,
            department_id=body.department_id,
            ip_address=ip_address,
            request=request,
        )
    except AuthError as exc:
        _raise_auth_error(exc)