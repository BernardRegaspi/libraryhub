import pytest

from app.integrations.koha.exceptions import KohaError
from app.services.attendance_lookup import AttendanceLookupError, resolve_cardnumber


class FakeKoha:
    def __init__(self, rows=None, error=None):
        self._rows = rows or []
        self._error = error

    def search_patrons(self, params, embed=None):
        if self._error:
            raise self._error
        return self._rows


def test_one_active_patron_hides_the_card_number():
    patron = resolve_cardnumber(
        FakeKoha(
            rows=[
                {
                    "patron_id": 8,
                    "preferred_name": "",
                    "firstname": "Ada",
                    "surname": "Cruz",
                    "cardnumber": "S-100",
                    "category_id": "ST",
                    "expired": False,
                    "restricted": False,
                }
            ]
        ),
        "  S-100 ",
    )
    assert patron.koha_patron_id == "8"
    assert patron.patron_label == "Ada Cruz"
    assert patron.status == "active"
    assert patron.category_id == "ST"
    assert "S-100" not in repr(patron)


def test_restricted_and_expired_status():
    restricted = resolve_cardnumber(
        FakeKoha(rows=[{"patron_id": 1, "firstname": "A", "surname": "B", "restricted": True}]),
        "R1",
    )
    expired = resolve_cardnumber(
        FakeKoha(rows=[{"patron_id": 2, "firstname": "C", "surname": "D", "expired": True}]),
        "E1",
    )
    assert restricted.status == "restricted"
    assert expired.status == "expired"


def test_unknown_ambiguous_malformed_and_koha_down():
    with pytest.raises(AttendanceLookupError) as unknown:
        resolve_cardnumber(FakeKoha(rows=[]), "NOPE")
    with pytest.raises(AttendanceLookupError) as ambiguous:
        resolve_cardnumber(FakeKoha(rows=[{"patron_id": 1}, {"patron_id": 2}]), "DUP")
    with pytest.raises(AttendanceLookupError) as malformed:
        resolve_cardnumber(FakeKoha(), "bad\nid")
    with pytest.raises(AttendanceLookupError) as down:
        resolve_cardnumber(FakeKoha(error=KohaError()), "S-100")
    assert unknown.value.reason == "unknown"
    assert ambiguous.value.reason == "ambiguous"
    assert malformed.value.reason == "malformed"
    assert down.value.reason == "unavailable"