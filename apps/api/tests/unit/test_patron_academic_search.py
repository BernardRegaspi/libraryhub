from app.integrations.koha.exceptions import KohaNotFound
from app.schemas.academic import AcademicWrite
from app.schemas.patrons import PatronSearchParams
from app.services.patron_academics import save_overlay
from app.services.patrons import PatronError, search_patrons

ROW_BSN = {
    "patron_id": 901,
    "firstname": "Nina",
    "surname": "Reyes",
    "preferred_name": "",
    "cardnumber": "S-901",
    "category_id": "ST",
    "library_id": "CPL",
    "expiry_date": "2027-01-02",
    "expired": 0,
    "restricted": 0,
}

ROW_ABCOM = {
    "patron_id": 902,
    "firstname": "Omar",
    "surname": "Lopez",
    "preferred_name": "",
    "cardnumber": "S-902",
    "category_id": "ST",
    "library_id": "CPL",
    "expiry_date": "2027-01-02",
    "expired": 0,
    "restricted": 0,
}


class HydrateClient:
    def __init__(self, rows: dict[int, dict]):
        self.rows = rows
        self.get_calls: list[int] = []

    def list_patron_categories(self):
        return [{"patron_category_id": "ST", "name": "Student"}]

    def library_names(self):
        return {"CPL": "College Library"}

    def get_patron(self, patron_id: int):
        self.get_calls.append(patron_id)
        row = self.rows.get(patron_id)
        if row is None:
            raise KohaNotFound()
        return dict(row)


def _seed_bsn_and_abcom(db):
    save_overlay(
        db,
        patron_id=901,
        student_number="S-901",
        payload=AcademicWrite(
            educational_level="COLLEGE",
            department="CHE",
            course_code="BSN",
            year_level=1,
        ),
        user_id=None,
    )
    save_overlay(
        db,
        patron_id=902,
        student_number="S-902",
        payload=AcademicWrite(
            educational_level="COLLEGE",
            department="CLA",
            course_code="ABCOM",
            year_level=2,
        ),
        user_id=None,
    )
    db.commit()


def test_academic_filter_pages_hydrated_matches(db):
    _seed_bsn_and_abcom(db)
    client = HydrateClient({901: ROW_BSN, 902: ROW_ABCOM})
    params = PatronSearchParams(program_code="BSN", page=1, per_page=20)
    result = search_patrons(client, params, db=db)
    assert result["total"] == 1
    assert result["items"][0]["patron_id"] == 901
    assert result["items"][0]["academic"]["course_code"] == "BSN"
    assert "email" not in result["items"][0]
    assert client.get_calls == [901]


def test_search_without_academic_filter_attaches_overlay_or_null(db):
    save_overlay(
        db,
        patron_id=4,
        student_number="1004",
        payload=AcademicWrite(
            educational_level="COLLEGE",
            department="CHE",
            course_code="BSN",
            year_level=1,
        ),
        user_id=None,
    )
    db.commit()

    class ListClient:
        def list_patrons(self, params):
            return [
                {
                    "patron_id": 4,
                    "firstname": "Ada",
                    "surname": "Cruz",
                    "cardnumber": "1004",
                    "category_id": "ST",
                    "library_id": "CPL",
                },
                {
                    "patron_id": 99,
                    "firstname": "No",
                    "surname": "Overlay",
                    "cardnumber": "1099",
                    "category_id": "ST",
                    "library_id": "CPL",
                },
            ], {"X-Total-Count": "2"}

        def list_patron_categories(self):
            return [{"patron_category_id": "ST", "name": "Student"}]

        def library_names(self):
            return {"CPL": "College Library"}

    result = search_patrons(ListClient(), PatronSearchParams(), db=db)
    assert len(result["items"]) == 2
    by_id = {item["patron_id"]: item for item in result["items"]}
    assert by_id[4]["academic"]["course_code"] == "BSN"
    assert by_id[99]["academic"] is None


def test_unknown_program_code_raises_invalid_search(db):
    client = HydrateClient({})
    params = PatronSearchParams(program_code="NOT-A-REAL-PROGRAM")
    try:
        search_patrons(client, params, db=db)
    except PatronError as exc:
        assert exc.code == "invalid_search"
    else:
        raise AssertionError("expected invalid_search")