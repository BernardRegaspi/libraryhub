import time
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.dependencies.session import require_dashboard_permission
from app.core.config import get_settings
from app.database.session import get_db_session
from app.integrations.koha.client import KohaClient
from app.models.identity import UserSession
from app.schemas.auth import CurrentUserOut
from app.schemas.dashboard import DashboardOut
from app.services.dashboard import DashboardError, get_dashboard

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


@router.get("", response_model=DashboardOut)
def read_dashboard(
    db: Annotated[Session, Depends(get_db_session)],
    user_and_session: Annotated[
        tuple[CurrentUserOut, UserSession], Depends(require_dashboard_permission)
    ],
    range_key: Annotated[str | None, Query(alias="range")] = None,
    refresh: bool = False,
) -> dict:
    _payload, session_row = user_and_session
    try:
        return get_dashboard(
            db,
            KohaClient(get_settings()),
            active_department_id=session_row.active_department_id,
            can_select_all=_payload.can_select_all_departments,
            range_raw=range_key,
            refresh=refresh,
            now=datetime.now(UTC),
            clock=time.monotonic,
        )
    except DashboardError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": exc.code, "message": exc.message},
        ) from exc