from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.database.session import get_db_session
from app.models.identity import UserSession
from app.schemas.auth import CurrentUserOut
from app.services.auth import AuthError, load_session

_PERMISSION_DENIED = HTTPException(
    status_code=403,
    detail={
        "code": "permission_denied",
        "message": "You do not have access to the catalog.",
    },
)


def get_catalog_user(
    request: Request,
    db: Annotated[Session, Depends(get_db_session)],
) -> tuple[CurrentUserOut, UserSession]:
    raw_token = request.cookies.get("libraryhub_session")
    try:
        payload, session_row = load_session(db, raw_token, request=request)
    except AuthError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": exc.code, "message": exc.message},
        ) from exc
    if "catalog.view" not in payload.permissions:
        raise _PERMISSION_DENIED
    return payload, session_row


_PATRON_PERMISSION_DENIED = HTTPException(
    status_code=403,
    detail={
        "code": "permission_denied",
        "message": "You do not have access to patron records.",
    },
)


def require_patron_permission(
    code: str,
) -> Callable[..., tuple[CurrentUserOut, UserSession]]:
    def _dependency(
        request: Request,
        db: Annotated[Session, Depends(get_db_session)],
    ) -> tuple[CurrentUserOut, UserSession]:
        raw_token = request.cookies.get("libraryhub_session")
        try:
            payload, session_row = load_session(db, raw_token, request=request)
        except AuthError as exc:
            raise HTTPException(
                status_code=exc.status_code,
                detail={"code": exc.code, "message": exc.message},
            ) from exc
        if code not in payload.permissions:
            raise _PATRON_PERMISSION_DENIED
        return payload, session_row

    return _dependency


_CIRCULATION_PERMISSION_DENIED = HTTPException(
    status_code=403,
    detail={
        "code": "permission_denied",
        "message": "You do not have permission for this action.",
    },
)


def require_circulation_permission(
    code: str,
) -> Callable[..., tuple[CurrentUserOut, UserSession]]:
    def _dependency(
        request: Request,
        db: Annotated[Session, Depends(get_db_session)],
    ) -> tuple[CurrentUserOut, UserSession]:
        raw_token = request.cookies.get("libraryhub_session")
        try:
            payload, session_row = load_session(db, raw_token, request=request)
        except AuthError as exc:
            raise HTTPException(
                status_code=exc.status_code,
                detail={"code": exc.code, "message": exc.message},
            ) from exc
        if code not in payload.permissions:
            raise _CIRCULATION_PERMISSION_DENIED
        return payload, session_row

    return _dependency


_INVENTORY_PERMISSION_DENIED = HTTPException(
    status_code=403,
    detail={
        "code": "permission_denied",
        "message": "You do not have permission for this action.",
    },
)


_DASHBOARD_PERMISSION_DENIED = HTTPException(
    status_code=403,
    detail={
        "code": "permission_denied",
        "message": "You do not have permission for this action.",
    },
)


def require_dashboard_permission(
    request: Request,
    db: Annotated[Session, Depends(get_db_session)],
) -> tuple[CurrentUserOut, UserSession]:
    raw_token = request.cookies.get("libraryhub_session")
    try:
        payload, session_row = load_session(db, raw_token, request=request)
    except AuthError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": exc.code, "message": exc.message},
        ) from exc
    if "dashboard.view" not in payload.permissions:
        raise _DASHBOARD_PERMISSION_DENIED
    return payload, session_row


_LABELS_PERMISSION_DENIED = HTTPException(
    status_code=403,
    detail={
        "code": "permission_denied",
        "message": "You do not have permission for this action.",
    },
)


def require_labels_permission(
    code: str,
) -> Callable[..., tuple[CurrentUserOut, UserSession]]:
    def _dependency(
        request: Request,
        db: Annotated[Session, Depends(get_db_session)],
    ) -> tuple[CurrentUserOut, UserSession]:
        raw_token = request.cookies.get("libraryhub_session")
        try:
            payload, session_row = load_session(db, raw_token, request=request)
        except AuthError as exc:
            raise HTTPException(
                status_code=exc.status_code,
                detail={"code": exc.code, "message": exc.message},
            ) from exc
        if code not in payload.permissions:
            raise _LABELS_PERMISSION_DENIED
        return payload, session_row

    return _dependency


_IMPORT_PERMISSION_DENIED = HTTPException(
    status_code=403,
    detail={
        "code": "permission_denied",
        "message": "You do not have access to import and export.",
    },
)


def require_import_permission(
    code: str,
) -> Callable[..., tuple[CurrentUserOut, UserSession]]:
    def _dependency(
        request: Request,
        db: Annotated[Session, Depends(get_db_session)],
    ) -> tuple[CurrentUserOut, UserSession]:
        raw_token = request.cookies.get("libraryhub_session")
        try:
            payload, session_row = load_session(db, raw_token, request=request)
        except AuthError as exc:
            raise HTTPException(
                status_code=exc.status_code,
                detail={"code": exc.code, "message": exc.message},
            ) from exc
        if code not in payload.permissions:
            raise _IMPORT_PERMISSION_DENIED
        return payload, session_row

    return _dependency


def require_inventory_permission(
    code: str,
) -> Callable[..., tuple[CurrentUserOut, UserSession]]:
    def _dependency(
        request: Request,
        db: Annotated[Session, Depends(get_db_session)],
    ) -> tuple[CurrentUserOut, UserSession]:
        raw_token = request.cookies.get("libraryhub_session")
        try:
            payload, session_row = load_session(db, raw_token, request=request)
        except AuthError as exc:
            raise HTTPException(
                status_code=exc.status_code,
                detail={"code": exc.code, "message": exc.message},
            ) from exc
        if code not in payload.permissions:
            raise _INVENTORY_PERMISSION_DENIED
        return payload, session_row

    return _dependency