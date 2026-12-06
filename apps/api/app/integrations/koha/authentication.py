import json
from datetime import date

from app.integrations.koha.exceptions import KohaConnectionError, KohaError, KohaTimeoutError


class PatronAuthError(Exception):
    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(reason)


def _rows(client, field: str, identifier: str) -> list[dict]:
    return client.search_patrons({"q": json.dumps({field: identifier}), "_per_page": 2})


def block_reason(patron: dict, today: date) -> str | None:
    expiry = patron.get("expiry_date")
    if isinstance(expiry, str) and expiry < today.isoformat():
        return "expired"
    debarred = patron.get("debarred")
    if isinstance(debarred, str) and debarred >= today.isoformat():
        return "restricted"
    return None


def _one_patron(client, identifier: str) -> dict:
    by_user = _rows(client, "userid", identifier)
    by_card = _rows(client, "cardnumber", identifier)
    if len(by_user) > 1 or len(by_card) > 1:
        raise PatronAuthError("ambiguous_patron")
    ids = {row.get("patron_id") for row in by_user + by_card}
    ids.discard(None)
    if len(ids) != 1:
        raise PatronAuthError("ambiguous_patron" if ids else "unknown_patron")
    chosen = by_user[0] if by_user else by_card[0]
    if not isinstance(chosen, dict):
        raise PatronAuthError("unknown_patron")
    return chosen


def authenticate_patron(client, identifier: str, password: str, today: date) -> dict:
    trimmed = identifier.strip()
    try:
        outcome = client.validate_patron_password(trimmed, password)
        if outcome == "route_unavailable":
            outcome = client.password_grant(trimmed, password)
    except (KohaConnectionError, KohaTimeoutError, KohaError):
        raise PatronAuthError("unavailable") from None
    if outcome != "valid":
        raise PatronAuthError("invalid_password")
    patron = _one_patron(client, trimmed)
    reason = block_reason(patron, today)
    if reason is not None:
        raise PatronAuthError(reason)
    return patron
