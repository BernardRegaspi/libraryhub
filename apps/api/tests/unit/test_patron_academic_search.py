from app.integrations.koha.exceptions import KohaNotFound
from app.schemas.academic import AcademicWrite
from app.schemas.patrons import PatronSearchParams
from app.services.patron_academics import save_overlay
from app.services.patrons import PatronError, patron_summary, search_patrons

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
    "checkouts_count": 3,
    "overdues_count": 1,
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
    "checkouts_count": 0,
    "overdues_count": 0,
}


class HydrateClient:
    def __init__(self, rows: dict[int, dict]):
        self.rows = rows
        self.get_calls: list[int] = []

    def list_patron_categories(self):
        return [{"patron_category_id": "ST", "name": "Student"}]

    def library_names(self):
        return {"CPL": "College Library"}

    def get_patron(self, patron_id: int, *, embed=None):
        self.get_calls.append(patron_id)
        assert embed == "checkouts+count,overdues+count"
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
    assert result["items"][0]["checkouts_count"] == 3
    assert result["items"][0]["overdues_count"] == 1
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


def test_academic_filter_q_total_and_paging_combined(db):
    _seed_bsn_and_abcom(db)
    client = HydrateClient({901: ROW_BSN, 902: ROW_ABCOM})

    page_one = search_patrons(
        client,
        PatronSearchParams(
            academic_level="COLLEGE",
            q="e",
            page=1,
            per_page=1,
            sort="surname",
            direction="asc",
        ),
        db=db,
    )
    assert page_one["total"] == 2
    assert page_one["items"][0]["patron_id"] == 902
    assert page_one["has_next"] is True

    page_two = search_patrons(
        client,
        PatronSearchParams(
            academic_level="COLLEGE",
            q="e",
            page=2,
            per_page=1,
            sort="surname",
            direction="asc",
        ),
        db=db,
    )
    assert page_two["total"] == 2
    assert page_two["items"][0]["patron_id"] == 901
    assert page_two["has_next"] is False


def test_numeric_year_without_program_must_exist_in_catalog(db):
    client = HydrateClient({})
    params = PatronSearchParams(year_or_grade="999")
    try:
        search_patrons(client, params, db=db)
    except PatronError as exc:
        assert exc.code == "invalid_search"
    else:
        raise AssertionError("expected invalid_search")
    assert client.get_calls == []


def test_academic_summary_counts_when_categories_load(db):
    _seed_bsn_and_abcom(db)
    client = HydrateClient({901: ROW_BSN, 902: ROW_ABCOM})

    result = patron_summary(
        client,
        PatronSearchParams(academic_level="COLLEGE"),
        db=db,
    )
    assert result["total"] == 2
    assert isinstance(result["students"], int)
    assert isinstance(result["faculty_staff"], int)
    assert result["students"] == 2
    assert result["faculty_staff"] == 0


def test_academic_summary_unavailable_when_categories_fail(db):
    _seed_bsn_and_abcom(db)

    class BrokenCategoriesClient(HydrateClient):
        def list_patron_categories(self):
            from app.integrations.koha.exceptions import KohaError

            raise KohaError()

    result = patron_summary(
        BrokenCategoriesClient({901: ROW_BSN, 902: ROW_ABCOM}),
        PatronSearchParams(academic_level="COLLEGE"),
        db=db,
    )
    assert result["total"] == 2
    assert result["students"] is None
    assert result["faculty_staff"] is None


def test_unknown_program_code_raises_invalid_search(db):
    client = HydrateClient({})
    params = PatronSearchParams(program_code="NOT-A-REAL-PROGRAM")
    try:
        search_patrons(client, params, db=db)
    except PatronError as exc:
        assert exc.code == "invalid_search"
    else:
        raise AssertionError("expected invalid_search")