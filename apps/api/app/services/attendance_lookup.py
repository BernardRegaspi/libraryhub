from __future__ import annotations

import json
from dataclasses import dataclass

from app.integrations.koha.exceptions import KohaError
from app.services.circulation_errors import CirculationError
from app.services.circulation_lookup import validate_scan_value


class AttendanceLookupError(Exception):
    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(reason)


@dataclass
class ResolvedPatron:
    koha_patron_id: str
    patron_label: str | None
    status: str
    category_id: str | None


def _patron_label(row: dict) -> str | None:
    preferred = row.get("preferred_name")
    if isinstance(preferred, str) and preferred:
        return preferred
    parts: list[str] = []
    firstname = row.get("firstname")
    if isinstance(firstname, str) and firstname:
        parts.append(firstname)
    surname = row.get("surname")
    if isinstance(surname, str) and surname:
        parts.append(surname)
    if not parts:
        return None
    return " ".join(parts)


def _patron_status(row: dict) -> str:
    if row.get("restricted") is True:
        return "restricted"
    if row.get("expired") is True:
        return "expired"
    return "active"


def resolve_cardnumber(client, cardnumber: str) -> ResolvedPatron:
    try:
        trimmed = validate_scan_value(cardnumber)
    except CirculationError:
        raise AttendanceLookupError("malformed") from None

    try:
        rows = client.search_patrons(
            {"q": json.dumps({"cardnumber": trimmed}), "_per_page": 5},
        )
    except KohaError:
        raise AttendanceLookupError("unavailable") from None

    if not rows:
        raise AttendanceLookupError("unknown")
    if len(rows) > 1:
        raise AttendanceLookupError("ambiguous")

    row = rows[0]
    category = row.get("category_id")
    category_id = str(category).strip() if category is not None and str(category).strip() else None
    return ResolvedPatron(
        koha_patron_id=str(row["patron_id"]),
        patron_label=_patron_label(row),
        status=_patron_status(row),
        category_id=category_id,
    )