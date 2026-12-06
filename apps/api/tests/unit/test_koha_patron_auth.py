import json
from datetime import date
from urllib.parse import parse_qs

import httpx
import pytest

from app.integrations.koha.authentication import PatronAuthError, authenticate_patron
from app.integrations.koha.client import KohaClient


class Settings:
    koha_base_url = "http://koha.test/"
    koha_client_id = "client-id"
    koha_client_secret = "client-secret"
    koha_api_timeout = 15


PATRON = {
    "patron_id": 8,
    "userid": "ada",
    "cardnumber": "S-100",
    "firstname": "Ada",
    "surname": "Cruz",
    "preferred_name": "",
    "email": "ada@usant.edu.ph",
    "category_id": "ST",
    "expiry_date": "2099-01-01",
    "debarred": None,
}

TODAY = date(2026, 12, 6)


def _staff_token_handler(
    validation_status: int = 204,
    grant_calls: dict | None = None,
    patron_searches: dict | None = None,
    *,
    timeout_on: str | None = None,
):
    grant_calls = grant_calls if grant_calls is not None else {"count": 0}
    patron_searches = patron_searches if patron_searches is not None else {}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/oauth/token"):
            if request.content and b"grant_type=client_credentials" in request.content:
                return httpx.Response(
                    200,
                    json={"access_token": "staff-token", "expires_in": 3600},
                )
            grant_calls["count"] += 1
            return httpx.Response(
                200,
                json={"access_token": "grant-token-should-not-stick", "expires_in": 3600},
            )
        if request.url.path.endswith("/auth/password/validation"):
            if timeout_on == "validation":
                raise httpx.ReadTimeout("slow")
            return httpx.Response(validation_status)
        if request.url.path.endswith("/patrons") and request.method == "GET":
            if timeout_on == "patrons":
                raise httpx.ReadTimeout("slow")
            q_raw = dict(request.url.params).get("q")
            if q_raw is None:
                raise AssertionError("missing q param")
            q = json.loads(q_raw)
            if "userid" in q:
                key = ("userid", q["userid"])
            elif "cardnumber" in q:
                key = ("cardnumber", q["cardnumber"])
            else:
                raise AssertionError(f"unexpected q {q}")
            rows = patron_searches.get(key, [])
            return httpx.Response(200, json=rows)
        raise AssertionError(f"unexpected {request.method} {request.url.path}")

    return handler


def test_validation_204_one_userid_row_returns_patron_no_grant():
    grant_calls = {"count": 0}
    searches = {("userid", "ada"): [PATRON]}
    client = KohaClient(
        Settings(),
        transport=httpx.MockTransport(
            _staff_token_handler(grant_calls=grant_calls, patron_searches=searches)
        ),
    )
    result = authenticate_patron(client, "ada", "secret", TODAY)
    assert result == PATRON
    assert grant_calls["count"] == 0


def test_validation_204_no_patron_rows_raises_unknown_patron():
    grant_calls = {"count": 0}
    searches = {("userid", "ada"): [], ("cardnumber", "ada"): []}
    client = KohaClient(
        Settings(),
        transport=httpx.MockTransport(
            _staff_token_handler(grant_calls=grant_calls, patron_searches=searches)
        ),
    )
    with pytest.raises(PatronAuthError) as exc:
        authenticate_patron(client, "ada", "secret", TODAY)
    assert exc.value.reason == "unknown_patron"
    assert grant_calls["count"] == 0


def test_validation_204_duplicate_userid_rows_raises_ambiguous_patron():
    grant_calls = {"count": 0}
    other = {**PATRON, "patron_id": 9, "cardnumber": "S-101"}
    searches = {("userid", "ada"): [PATRON, other]}
    client = KohaClient(
        Settings(),
        transport=httpx.MockTransport(
            _staff_token_handler(grant_calls=grant_calls, patron_searches=searches)
        ),
    )
    with pytest.raises(PatronAuthError) as exc:
        authenticate_patron(client, "ada", "secret", TODAY)
    assert exc.value.reason == "ambiguous_patron"
    assert grant_calls["count"] == 0


def test_validation_400_raises_invalid_password():
    client = KohaClient(
        Settings(),
        transport=httpx.MockTransport(_staff_token_handler(validation_status=400)),
    )
    with pytest.raises(PatronAuthError) as exc:
        authenticate_patron(client, "ada", "wrong", TODAY)
    assert exc.value.reason == "invalid_password"


def test_validation_404_grant_200_one_cardnumber_row_grant_token_not_stored():
    grant_calls = {"count": 0}
    searches = {("userid", "S-100"): [], ("cardnumber", "S-100"): [PATRON]}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/oauth/token"):
            if request.content and b"grant_type=client_credentials" in request.content:
                return httpx.Response(
                    200,
                    json={"access_token": "staff-token", "expires_in": 3600},
                )
            grant_calls["count"] += 1
            form = parse_qs(request.content.decode())
            assert form.get("grant_type") == ["password"]
            return httpx.Response(
                200,
                json={"access_token": "grant-token-should-not-stick", "expires_in": 3600},
            )
        if request.url.path.endswith("/auth/password/validation"):
            return httpx.Response(404)
        if request.url.path.endswith("/patrons"):
            q = json.loads(dict(request.url.params)["q"])
            if "userid" in q:
                key = ("userid", q["userid"])
            else:
                key = ("cardnumber", q["cardnumber"])
            return httpx.Response(200, json=searches.get(key, []))
        raise AssertionError(f"unexpected {request.url.path}")

    client = KohaClient(Settings(), transport=httpx.MockTransport(handler))
    client._token = "staff-token"
    client._token_deadline = 10**9

    result = authenticate_patron(client, "S-100", "secret", TODAY)
    assert result == PATRON
    assert grant_calls["count"] == 1
    assert client._token == "staff-token"


def test_mismatched_patron_ids_raises_ambiguous():
    other = {**PATRON, "patron_id": 9}
    searches = {
        ("userid", "ada"): [PATRON],
        ("cardnumber", "ada"): [other],
    }
    client = KohaClient(
        Settings(),
        transport=httpx.MockTransport(
            _staff_token_handler(patron_searches=searches)
        ),
    )
    with pytest.raises(PatronAuthError) as exc:
        authenticate_patron(client, "ada", "secret", TODAY)
    assert exc.value.reason == "ambiguous_patron"


def test_expiry_before_today_raises_expired():
    expired = {**PATRON, "expiry_date": "2020-01-01"}
    searches = {("userid", "ada"): [expired]}
    client = KohaClient(
        Settings(),
        transport=httpx.MockTransport(
            _staff_token_handler(patron_searches=searches)
        ),
    )
    with pytest.raises(PatronAuthError) as exc:
        authenticate_patron(client, "ada", "secret", TODAY)
    assert exc.value.reason == "expired"


def test_debarred_today_raises_restricted():
    restricted = {**PATRON, "debarred": TODAY.isoformat()}
    searches = {("userid", "ada"): [restricted]}
    client = KohaClient(
        Settings(),
        transport=httpx.MockTransport(
            _staff_token_handler(patron_searches=searches)
        ),
    )
    with pytest.raises(PatronAuthError) as exc:
        authenticate_patron(client, "ada", "secret", TODAY)
    assert exc.value.reason == "restricted"


def test_validation_201_sends_identifier_and_returns_patron():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/oauth/token"):
            return httpx.Response(200, json={"access_token": "staff-token", "expires_in": 3600})
        if request.url.path.endswith("/auth/password/validation"):
            seen["body"] = json.loads(request.content)
            return httpx.Response(
                201,
                json={"patron_id": 8, "userid": "ada", "cardnumber": "S-100"},
            )
        if request.url.path.endswith("/patrons"):
            return httpx.Response(200, json=[PATRON])
        raise AssertionError(f"unexpected {request.method} {request.url.path}")

    client = KohaClient(Settings(), transport=httpx.MockTransport(handler))
    result = authenticate_patron(client, "ada", "secret", TODAY)
    assert seen["body"] == {"identifier": "ada", "password": "secret"}
    assert result["patron_id"] == 8


def test_timeout_raises_unavailable():
    client = KohaClient(
        Settings(),
        transport=httpx.MockTransport(_staff_token_handler(timeout_on="validation")),
    )
    with pytest.raises(PatronAuthError) as exc:
        authenticate_patron(client, "ada", "secret", TODAY)
    assert exc.value.reason == "unavailable"