import json

from app.integrations.koha.exceptions import KohaError, KohaNotFound
from app.models.academic import PatronAcademicRecord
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

_COUNT_EMBED = "checkouts+count,overdues+count"


def _query_patron_ids(clause) -> set[int] | None:
    if not isinstance(clause, dict):
        return None
    if "patron_id" in clause and not isinstance(clause["patron_id"], dict):
        return {int(clause["patron_id"])}
    ids: set[int] = set()
    found = False
    for key in ("-or", "-and"):
        parts = clause.get(key)
        if not isinstance(parts, list):
            continue
        for part in parts:
            nested = _query_patron_ids(part)
            if nested is None:
                continue
            found = True
            ids.update(nested)
    return ids if found else None


class HydrateClient:
    def __init__(self, rows: dict[int, dict]):
        self.rows = rows
        self.list_calls: list[dict] = []

    def list_patrons(self, params):
        self.list_calls.append(dict(params))
        q_raw = params.get("q")
        if not q_raw:
            listed = [dict(row) for row in self.rows.values()]
        else:
            query = json.loads(q_raw)
            patron_ids = _query_patron_ids(query)
            if patron_ids is None:
                listed = [dict(row) for row in self.rows.values()]
            else:
                listed = [
                    dict(self.rows[patron_id])
                    for patron_id in patron_ids
                    if patron_id in self.rows
                ]
        per_page = params.get("_per_page")
        page = params.get("_page")
        if per_page is not None:
            size = int(per_page)
            index = int(page or "1")
            start = (index - 1) * size
            listed = listed[start : start + size]
        return listed, {"X-Total-Count": str(len(listed))}

    def list_patron_categories(self):
        return [{"patron_category_id": "ST", "name": "Student"}]

    def library_names(self):
        return {"CPL": "College Library"}

    def get_patron(self, patron_id: int, *, embed=None):
        if embed == _COUNT_EMBED:
            raise KohaError()
        row = self.rows.get(patron_id)
        if row is None:
            raise KohaNotFound()
        return dict(row)


def _clear_academic_overlays(db) -> None:
    """Hide committed overlays for this test; db fixture rollback restores them."""
    db.query(PatronAcademicRecord).delete()
    db.flush()


def _seed_bsn_and_abcom(db):
    _clear_academic_overlays(db)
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
    assert client.list_calls
    assert all("q" in call for call in client.list_calls)


def _seed_extra_bsn(db, patron_id: int, student_number: str) -> None:
    save_overlay(
        db,
        patron_id=patron_id,
        student_number=student_number,
        payload=AcademicWrite(
            educational_level="COLLEGE",
            department="CHE",
            course_code="BSN",
            year_level=1,
        ),
        user_id=None,
    )


def _listed_patron_ids(calls: list[dict]) -> set[int]:
    ids: set[int] = set()
    for call in calls:
        if not call.get("q"):
            continue
        found = _query_patron_ids(json.loads(call["q"]))
        if found:
            ids.update(found)
    return ids


def _three_bsn_rows() -> dict[int, dict]:
    return {
        901: ROW_BSN,
        902: ROW_ABCOM,
        903: {**ROW_BSN, "patron_id": 903, "cardnumber": "S-903", "surname": "Santos"},
        904: {**ROW_BSN, "patron_id": 904, "cardnumber": "S-904", "surname": "Tan"},
    }


def test_academic_filter_page_does_not_call_koha_once_per_overlay_id(db):
    _seed_bsn_and_abcom(db)
    _seed_extra_bsn(db, 903, "S-903")
    _seed_extra_bsn(db, 904, "S-904")
    db.commit()
    client = HydrateClient(_three_bsn_rows())
    result = search_patrons(
        client,
        PatronSearchParams(program_code="BSN", page=1, per_page=1),
        db=db,
    )
    assert result["total"] == 3
    assert len(result["items"]) == 1
    single_id_calls = 0
    for call in client.list_calls:
        query = json.loads(call["q"]) if call.get("q") else {}
        if query.get("patron_id") is not None and "-or" not in query:
            single_id_calls += 1
    assert single_id_calls < 3
    assert len(client.list_calls) < 3


def test_bsn_page_does_not_hydrate_every_matching_overlay_patron(db):
    _seed_bsn_and_abcom(db)
    _seed_extra_bsn(db, 903, "S-903")
    _seed_extra_bsn(db, 904, "S-904")
    db.commit()
    client = HydrateClient(_three_bsn_rows())
    result = search_patrons(
        client,
        PatronSearchParams(program_code="BSN", page=1, per_page=1),
        db=db,
    )
    assert result["total"] == 3
    assert len(result["items"]) == 1
    hydrated = _listed_patron_ids(client.list_calls)
    assert 902 not in hydrated
    assert len(hydrated) < 3
    assert len(hydrated) <= 1
    requested_rows = 0
    for call in client.list_calls:
        requested_rows += int(call.get("_per_page") or 0)
    assert requested_rows <= 1


def test_academic_filter_hydrates_via_list_when_get_patron_embed_fails(db):
    _seed_bsn_and_abcom(db)
    client = HydrateClient({901: ROW_BSN, 902: ROW_ABCOM})
    params = PatronSearchParams(
        academic_level="COLLEGE",
        academic_department="CHE",
        program_code="BSN",
    )
    result = search_patrons(client, params, db=db)
    assert result["total"] == 1
    assert result["items"][0]["patron_id"] == 901
    assert result["items"][0]["checkouts_count"] == 3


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
    assert client.list_calls == []


def test_academic_summary_total_matches_filtered_directory_total(db):
    _seed_bsn_and_abcom(db)
    _seed_extra_bsn(db, 903, "S-903")
    _seed_extra_bsn(db, 904, "S-904")
    db.commit()
    client = HydrateClient(_three_bsn_rows())
    params = PatronSearchParams(program_code="BSN", page=1, per_page=1)
    directory = search_patrons(client, params, db=db)
    summary = patron_summary(
        HydrateClient(_three_bsn_rows()),
        PatronSearchParams(program_code="BSN"),
        db=db,
    )
    assert directory["total"] == 3
    assert summary["total"] == directory["total"]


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