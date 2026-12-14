from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.api.dependencies.session import require_patron_permission
from app.database.session import get_db_session
from app.models.identity import UserSession
from app.schemas.academic import ProgramUpdateIn
from app.schemas.auth import CurrentUserOut
from app.services.academic_catalog import AcademicError, catalog_options, update_program
from app.services.auth import AuthError, assert_csrf

router = APIRouter(prefix="/academic", tags=["academic"])


def _raise_academic(exc: AcademicError) -> None:
    raise HTTPException(
        status_code=exc.status_code,
        detail={"code": exc.code, "message": exc.message},
    ) from exc


def _parse_program_update(raw: dict) -> ProgramUpdateIn:
    try:
        return ProgramUpdateIn.model_validate(raw)
    except ValidationError as exc:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "validation_error",
                "message": "That program update is not valid.",
            },
        ) from exc


def _assert_write_csrf(request: Request, session_row: UserSession) -> None:
    try:
        assert_csrf(
            session_row,
            request.headers.get("X-CSRF-Token"),
            request.cookies.get("libraryhub_csrf"),
        )
    except AuthError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": exc.code, "message": exc.message},
        ) from exc


@router.get("/options")
def get_academic_options(
    db: Annotated[Session, Depends(get_db_session)],
    _: Annotated[tuple[CurrentUserOut, UserSession], Depends(require_patron_permission("patrons.view"))],
    level: Annotated[str | None, Query(alias="level")] = None,
    department: Annotated[str | None, Query(alias="department")] = None,
    program: Annotated[str | None, Query(alias="program")] = None,
) -> dict:
    return catalog_options(
        db,
        level_code=level,
        department_code=department,
        program_code=program,
    )


@router.put("/programs/{program_code}")
def put_academic_program(
    program_code: str,
    request: Request,
    body: dict,
    db: Annotated[Session, Depends(get_db_session)],
    user_and_session: Annotated[
        tuple[CurrentUserOut, UserSession],
        Depends(require_patron_permission("patrons.update")),
    ],
) -> dict:
    user, session_row = user_and_session
    _assert_write_csrf(request, session_row)
    payload = _parse_program_update(body)
    try:
        return update_program(
            db,
            program_code,
            payload.department_code,
            payload.years,
            user.user.id,
        )
    except AcademicError as exc:
        _raise_academic(exc)