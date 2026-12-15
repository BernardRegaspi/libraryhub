from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, Response, UploadFile
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.api.dependencies.session import require_import_permission
from app.core.config import get_settings
from app.database.session import get_db_session
from app.integrations.koha.client import KohaClient
from app.models.identity import UserSession
from app.schemas.auth import CurrentUserOut
from app.schemas.import_export import ExportIn, ImportMappingIn
from app.services.academic_catalog import AcademicError
from app.services.auth import AuthError, assert_csrf
from app.services.import_export import (
    ImportExportError,
    apply_mapping,
    build_template,
    confirm_job,
    create_preview_job,
    error_report,
    export_dataset,
    get_import_job,
    import_summary,
    list_import_jobs,
)

router = APIRouter(prefix="/import-export", tags=["import-export"])


def _koha_client() -> KohaClient:
    return KohaClient(get_settings())


def _raise_import(exc: ImportExportError) -> None:
    raise HTTPException(
        status_code=exc.status_code,
        detail={"code": exc.code, "message": exc.message},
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


@router.get("/summary")
def get_summary(
    db: Annotated[Session, Depends(get_db_session)],
    _: Annotated[
        tuple[CurrentUserOut, UserSession],
        Depends(require_import_permission("imports.view")),
    ],
) -> dict:
    return import_summary(db)


@router.get("/jobs")
def get_jobs(
    db: Annotated[Session, Depends(get_db_session)],
    _: Annotated[
        tuple[CurrentUserOut, UserSession],
        Depends(require_import_permission("imports.view")),
    ],
) -> dict:
    return list_import_jobs(db)


@router.get("/jobs/{job_id}")
def get_job(
    job_id: uuid.UUID,
    db: Annotated[Session, Depends(get_db_session)],
    _: Annotated[
        tuple[CurrentUserOut, UserSession],
        Depends(require_import_permission("imports.view")),
    ],
) -> dict:
    try:
        result = get_import_job(db, job_id)
        db.commit()
        return result
    except ImportExportError as exc:
        _raise_import(exc)
    raise AssertionError("unreachable")


@router.post("/jobs")
async def post_job(
    request: Request,
    db: Annotated[Session, Depends(get_db_session)],
    user_and_session: Annotated[
        tuple[CurrentUserOut, UserSession],
        Depends(require_import_permission("imports.execute")),
    ],
    dataset: Annotated[str, Form()],
    file: Annotated[UploadFile, File()],
    educational_level: Annotated[str | None, Form()] = None,
    academic_year: Annotated[str | None, Form()] = None,
) -> dict:
    user, session_row = user_and_session
    _assert_write_csrf(request, session_row)
    content = await file.read()
    filename = file.filename or "upload.csv"
    try:
        result = await run_in_threadpool(
            create_preview_job,
            db,
            client=_koha_client(),
            dataset=dataset.strip(),
            educational_level=educational_level.strip() if educational_level else None,
            academic_year=academic_year.strip() if academic_year else None,
            filename=filename,
            content=content,
            user_id=user.user.id,
        )
        db.commit()
        return result
    except ImportExportError as exc:
        db.rollback()
        _raise_import(exc)
    raise AssertionError("unreachable")


@router.put("/jobs/{job_id}/mapping")
def put_job_mapping(
    job_id: uuid.UUID,
    request: Request,
    body: ImportMappingIn,
    db: Annotated[Session, Depends(get_db_session)],
    user_and_session: Annotated[
        tuple[CurrentUserOut, UserSession],
        Depends(require_import_permission("imports.execute")),
    ],
) -> dict:
    _user, session_row = user_and_session
    _assert_write_csrf(request, session_row)
    try:
        result = apply_mapping(
            db,
            job_id,
            mapping=body.mapping,
            client=_koha_client(),
        )
        db.commit()
        return result
    except ImportExportError as exc:
        if exc.code == "import_expired":
            db.commit()
        else:
            db.rollback()
        _raise_import(exc)
    raise AssertionError("unreachable")


@router.post("/jobs/{job_id}/confirm")
def post_job_confirm(
    job_id: uuid.UUID,
    request: Request,
    db: Annotated[Session, Depends(get_db_session)],
    user_and_session: Annotated[
        tuple[CurrentUserOut, UserSession],
        Depends(require_import_permission("imports.execute")),
    ],
) -> dict:
    user, session_row = user_and_session
    _assert_write_csrf(request, session_row)
    try:
        result = confirm_job(db, job_id, user_id=user.user.id)
        db.commit()
        return result
    except AcademicError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": exc.code, "message": exc.message},
        ) from exc
    except ImportExportError as exc:
        if exc.code == "import_expired":
            db.commit()
        else:
            db.rollback()
        _raise_import(exc)
    raise AssertionError("unreachable")


@router.get("/templates/{dataset}")
def get_template(
    dataset: str,
    db: Annotated[Session, Depends(get_db_session)],
    _: Annotated[
        tuple[CurrentUserOut, UserSession],
        Depends(require_import_permission("imports.execute")),
    ],
    export_format: Annotated[str, Query(alias="format")] = "csv",
) -> Response:
    try:
        content, media_type, filename = build_template(
            dataset.strip(),
            export_format,
            db,
        )
    except ImportExportError as exc:
        _raise_import(exc)
    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/exports")
def post_export(
    request: Request,
    db: Annotated[Session, Depends(get_db_session)],
    user_and_session: Annotated[
        tuple[CurrentUserOut, UserSession],
        Depends(require_import_permission("exports.execute")),
    ],
    body: ExportIn,
) -> Response:
    user, session_row = user_and_session
    _assert_write_csrf(request, session_row)
    try:
        content, media_type, filename, count = export_dataset(
            db,
            _koha_client(),
            dataset=body.dataset.strip(),
            format=body.format,
            filters=body.filters.model_dump(exclude_none=True),
            user_id=user.user.id,
        )
        db.commit()
    except ImportExportError as exc:
        db.rollback()
        _raise_import(exc)
    return Response(
        content=content,
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Export-Count": str(count),
        },
    )


@router.get("/jobs/{job_id}/errors")
def get_job_errors(
    job_id: uuid.UUID,
    db: Annotated[Session, Depends(get_db_session)],
    _: Annotated[
        tuple[CurrentUserOut, UserSession],
        Depends(require_import_permission("imports.view")),
    ],
) -> Response:
    try:
        content, media_type, filename = error_report(db, job_id)
    except ImportExportError as exc:
        if exc.code == "import_expired":
            db.commit()
        _raise_import(exc)
    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )