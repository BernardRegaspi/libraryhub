import json
import uuid
from datetime import datetime
from zoneinfo import ZoneInfo

import httpx
import pytest

from app.integrations.koha.exceptions import KohaError
from app.models.attendance import AttendanceDevice, AttendanceVisit
from app.models.identity import LibraryDepartment
from tests.api.test_auth import add_user, establish_session

PASSWORD = "local-secret"
MANILA = ZoneInfo("Asia/Manila")
FROZEN_NOW = datetime(2026, 12, 12, 15, 0, tzinfo=MANILA)


@pytest.fixture(autouse=True)
def _freeze_analytics_clock(monkeypatch):
    monkeypatch.setattr(
        "app.services.attendance_analytics.attendance_now",
        lambda _db: FROZEN_NOW,
    )


def _login(auth_client, db, *, username, role_name, department_code):
    add_user(
        db,
        username=username,
        email=f"{username}@usant.edu.ph",
        display_name=username,
        password=PASSWORD,
        role_name=role_name,
        department_code=department_code,
    )
    establish_session(auth_client, db, username)


def _device(db, department_code, location):
    department = db.query(LibraryDepartment).filter_by(code=department_code).one()
    device = AttendanceDevice(
        name=f"{department_code} desk",
        device_code=f"{department_code.lower()}-{uuid.uuid4().hex[:8]}",
        department_id=department.id,
        location=location,
        status="active",
        registered_at=datetime(2026, 12, 12, 8, 0, tzinfo=MANILA),
    )
    db.add(device)
    db.flush()
    return device


def _visit(db, device, **overrides):
    values = {
        "koha_patron_id": "9",
        "patron_label": "Bea Santos",
        "department_id": device.department_id,
        "location": device.location,
        "check_in_device_id": device.id,
        "check_in_at": datetime(2026, 12, 12, 9, 0, tzinfo=MANILA),
        "check_out_at": datetime(2026, 12, 12, 10, 30, tzinfo=MANILA),
        "visit_status": "completed",
        "patron_group": "student",
    }
    values.update(overrides)
    visit = AttendanceVisit(**values)
    db.add(visit)
    db.flush()
    return visit


def test_librarian_cannot_read_summary(auth_client, db):
    _login(auth_client, db, username="ada", role_name="Librarian", department_code="COLLEGE")
    response = auth_client.get("/api/v1/attendance/analytics/summary?preset=today")
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "permission_denied"


def test_department_head_summary_ignores_department_query(auth_client, db):
    college = _device(db, "COLLEGE", "Entrance")
    shs = _device(db, "SHS", "Gate")
    _visit(db, college)
    _visit(db, shs, koha_patron_id="11", patron_label="Other")
    db.commit()
    _login(
        auth_client,
        db,
        username="head",
        role_name="Department Head",
        department_code="COLLEGE",
    )
    response = auth_client.get(
        "/api/v1/attendance/analytics/summary",
        params={"preset": "today", "department_id": str(shs.department_id)},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["total_visits"] == 1
    assert body["unique_visitors"] == 1
    assert body["completed_hours"] == 1.5


def test_active_students_ignore_the_selected_range(auth_client, db):
    college = _device(db, "COLLEGE", "Entrance")
    _visit(
        db,
        college,
        check_in_at=datetime(2026, 12, 1, 9, 0, tzinfo=MANILA),
        check_out_at=None,
        visit_status="needs_review",
    )
    db.commit()
    _login(
        auth_client,
        db,
        username="head",
        role_name="Department Head",
        department_code="COLLEGE",
    )
    response = auth_client.get(
        "/api/v1/attendance/analytics/summary",
        params={"preset": "today"},
    )
    assert response.status_code == 200
    assert response.json()["active_students"] == 1
    assert response.json()["total_visits"] == 0


def test_invalid_custom_range_returns_422(auth_client, db):
    _login(
        auth_client,
        db,
        username="head",
        role_name="Department Head",
        department_code="COLLEGE",
    )
    response = auth_client.get(
        "/api/v1/attendance/analytics/summary",
        params={"preset": "custom", "start": "2026-12-12", "end": "2026-12-01"},
    )
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "invalid_range"
    assert response.json()["detail"]["message"] == (
        "Choose a start date and an end date within 366 days."
    )


def test_active_report_rejects_invalid_custom_range(auth_client, db):
    _login(
        auth_client,
        db,
        username="head",
        role_name="Department Head",
        department_code="COLLEGE",
    )
    response = auth_client.get(
        "/api/v1/attendance/analytics/reports/active",
        params={"preset": "custom", "start": "2026-12-12", "end": "2026-12-01"},
    )
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "invalid_range"
    assert response.json()["detail"]["message"] == (
        "Choose a start date and an end date within 366 days."
    )


class FakeKoha:
    def __init__(self, patrons, categories, error=None):
        self.patrons = patrons
        self.categories = categories
        self.error = error
        self.patron_calls = 0
        self.category_calls = 0

    def get_patron(self, patron_id, *, embed=None):
        self.patron_calls += 1
        if self.error:
            raise self.error
        return self.patrons[patron_id]

    def list_patron_categories(self):
        self.category_calls += 1
        if self.error:
            raise self.error
        return self.categories


def test_ranking_uses_stored_group_without_koha(auth_client, db, monkeypatch):
    college = _device(db, "COLLEGE", "Entrance")
    _visit(db, college, patron_group="student")
    db.commit()
    client = FakeKoha({}, [], error=KohaError())
    monkeypatch.setattr(
        "app.api.routes.attendance_analytics.get_koha_client",
        lambda: client,
    )
    _login(
        auth_client,
        db,
        username="head",
        role_name="Department Head",
        department_code="COLLEGE",
    )
    response = auth_client.get(
        "/api/v1/attendance/analytics/rankings",
        params={"preset": "today", "group": "student"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["omitted_older_visits"] is False
    assert body["most_visits"][0]["koha_patron_id"] == "9"
    assert client.patron_calls == 0


def test_ranking_classifies_null_group_from_koha(auth_client, db, monkeypatch):
    college = _device(db, "COLLEGE", "Entrance")
    _visit(db, college, patron_group=None)
    db.commit()
    client = FakeKoha(
        {9: {"patron_id": 9, "category_id": "ST"}},
        [{"patron_category_id": "ST", "name": "College Student"}],
    )
    monkeypatch.setattr(
        "app.api.routes.attendance_analytics.get_koha_client",
        lambda: client,
    )
    _login(
        auth_client,
        db,
        username="head",
        role_name="Department Head",
        department_code="COLLEGE",
    )
    response = auth_client.get(
        "/api/v1/attendance/analytics/rankings",
        params={"preset": "today", "group": "student"},
    )
    assert response.status_code == 200
    assert response.json()["most_visits"][0]["koha_patron_id"] == "9"


def test_ranking_lists_patron_categories_once_for_null_group(
    auth_client, db, monkeypatch
):
    college = _device(db, "COLLEGE", "Entrance")
    _visit(db, college, patron_group=None)
    db.commit()
    client = FakeKoha(
        {9: {"patron_id": 9, "category_id": "ST"}},
        [{"patron_category_id": "ST", "name": "College Student"}],
    )
    monkeypatch.setattr(
        "app.api.routes.attendance_analytics.get_koha_client",
        lambda: client,
    )
    _login(
        auth_client,
        db,
        username="head",
        role_name="Department Head",
        department_code="COLLEGE",
    )
    response = auth_client.get(
        "/api/v1/attendance/analytics/rankings",
        params={"preset": "today", "group": "student"},
    )
    assert response.status_code == 200
    assert client.category_calls == 1


def test_ranking_leaves_guest_out_of_both_groups(auth_client, db, monkeypatch):
    college = _device(db, "COLLEGE", "Entrance")
    _visit(db, college, patron_group=None)
    db.commit()
    client = FakeKoha(
        {9: {"patron_id": 9, "category_id": "G"}},
        [{"patron_category_id": "G", "name": "Guest"}],
    )
    monkeypatch.setattr(
        "app.api.routes.attendance_analytics.get_koha_client",
        lambda: client,
    )
    _login(
        auth_client,
        db,
        username="head",
        role_name="Department Head",
        department_code="COLLEGE",
    )
    students = auth_client.get(
        "/api/v1/attendance/analytics/rankings",
        params={"preset": "today", "group": "student"},
    )
    faculty = auth_client.get(
        "/api/v1/attendance/analytics/rankings",
        params={"preset": "today", "group": "faculty_staff"},
    )
    assert students.json()["most_visits"] == []
    assert faculty.json()["most_visits"] == []


def test_ranking_keeps_stored_rows_when_koha_fails(auth_client, db, monkeypatch):
    college = _device(db, "COLLEGE", "Entrance")
    _visit(db, college, koha_patron_id="9", patron_group="student")
    _visit(db, college, koha_patron_id="12", patron_label="Older", patron_group=None)
    db.commit()
    client = FakeKoha({}, [], error=KohaError())
    monkeypatch.setattr(
        "app.api.routes.attendance_analytics.get_koha_client",
        lambda: client,
    )
    _login(
        auth_client,
        db,
        username="head",
        role_name="Department Head",
        department_code="COLLEGE",
    )
    response = auth_client.get(
        "/api/v1/attendance/analytics/rankings",
        params={"preset": "today", "group": "student"},
    )
    body = response.json()
    assert response.status_code == 200
    assert body["omitted_older_visits"] is True
    assert [row["koha_patron_id"] for row in body["most_visits"]] == ["9"]


def test_ranking_keeps_stored_rows_when_koha_categories_json_invalid(
    auth_client, db, monkeypatch
):
    college = _device(db, "COLLEGE", "Entrance")
    _visit(db, college, koha_patron_id="9", patron_group="student")
    _visit(db, college, koha_patron_id="12", patron_label="Older", patron_group=None)
    db.commit()

    class JsonBrokenCategories(FakeKoha):
        def list_patron_categories(self):
            raise json.JSONDecodeError("Expecting value", "", 0)

    client = JsonBrokenCategories({}, [])
    monkeypatch.setattr(
        "app.api.routes.attendance_analytics.get_koha_client",
        lambda: client,
    )
    _login(
        auth_client,
        db,
        username="head",
        role_name="Department Head",
        department_code="COLLEGE",
    )
    response = auth_client.get(
        "/api/v1/attendance/analytics/rankings",
        params={"preset": "today", "group": "student"},
    )
    body = response.json()
    assert response.status_code == 200
    assert body["omitted_older_visits"] is True
    assert [row["koha_patron_id"] for row in body["most_visits"]] == ["9"]


def test_ranking_keeps_stored_rows_when_koha_categories_content_undecodable(
    auth_client, db, monkeypatch
):
    college = _device(db, "COLLEGE", "Entrance")
    _visit(db, college, koha_patron_id="9", patron_group="student")
    _visit(db, college, koha_patron_id="12", patron_label="Older", patron_group=None)
    db.commit()

    class UndecodableCategories(FakeKoha):
        def list_patron_categories(self):
            raise httpx.DecodingError("Content decoding failed")

    client = UndecodableCategories({}, [])
    monkeypatch.setattr(
        "app.api.routes.attendance_analytics.get_koha_client",
        lambda: client,
    )
    _login(
        auth_client,
        db,
        username="head",
        role_name="Department Head",
        department_code="COLLEGE",
    )
    response = auth_client.get(
        "/api/v1/attendance/analytics/rankings",
        params={"preset": "today", "group": "student"},
    )
    body = response.json()
    assert response.status_code == 200
    assert body["omitted_older_visits"] is True
    assert [row["koha_patron_id"] for row in body["most_visits"]] == ["9"]


def test_ranking_returns_at_most_ten_rows(auth_client, db, monkeypatch):
    college = _device(db, "COLLEGE", "Entrance")
    for index in range(11):
        _visit(
            db,
            college,
            koha_patron_id=str(index + 1),
            patron_label=f"Student {index + 1}",
            patron_group="student",
        )
    db.commit()
    monkeypatch.setattr(
        "app.api.routes.attendance_analytics.get_koha_client",
        lambda: FakeKoha({}, []),
    )
    _login(
        auth_client,
        db,
        username="head",
        role_name="Department Head",
        department_code="COLLEGE",
    )
    response = auth_client.get(
        "/api/v1/attendance/analytics/rankings",
        params={"preset": "today", "group": "student"},
    )
    assert len(response.json()["most_visits"]) == 10


def test_ranking_tie_uses_hours_then_patron_id(auth_client, db, monkeypatch):
    college = _device(db, "COLLEGE", "Entrance")
    _visit(
        db,
        college,
        koha_patron_id="20",
        patron_group="student",
        check_out_at=datetime(2026, 12, 12, 10, 0, tzinfo=MANILA),
    )
    _visit(
        db,
        college,
        koha_patron_id="10",
        patron_group="student",
        check_out_at=datetime(2026, 12, 12, 11, 0, tzinfo=MANILA),
    )
    db.commit()
    monkeypatch.setattr(
        "app.api.routes.attendance_analytics.get_koha_client",
        lambda: FakeKoha({}, []),
    )
    _login(
        auth_client,
        db,
        username="head",
        role_name="Department Head",
        department_code="COLLEGE",
    )
    response = auth_client.get(
        "/api/v1/attendance/analytics/rankings",
        params={"preset": "today", "group": "student"},
    )
    assert [row["koha_patron_id"] for row in response.json()["most_visits"]] == [
        "10",
        "20",
    ]


def test_auditor_can_read_rankings_and_librarian_cannot(auth_client, db):
    _login(
        auth_client,
        db,
        username="auditor",
        role_name="Auditor",
        department_code=None,
    )
    allowed = auth_client.get(
        "/api/v1/attendance/analytics/rankings",
        params={"preset": "today", "group": "student"},
    )
    assert allowed.status_code == 200

    auth_client.cookies.clear()
    _login(
        auth_client,
        db,
        username="ada",
        role_name="Librarian",
        department_code="COLLEGE",
    )
    denied = auth_client.get(
        "/api/v1/attendance/analytics/rankings",
        params={"preset": "today", "group": "student"},
    )
    assert denied.status_code == 403


def test_analytics_without_records_view_cannot_read_records(auth_client, db):
    from app.models.identity import Permission, Role, RolePermission

    _login(
        auth_client,
        db,
        username="auditor",
        role_name="Auditor",
        department_code=None,
    )
    role = db.query(Role).filter_by(name="Auditor").one()
    permission = db.query(Permission).filter_by(code="attendance.records.view").one()
    db.query(RolePermission).filter_by(
        role_id=role.id,
        permission_id=permission.id,
    ).delete()
    db.commit()

    summary = auth_client.get(
        "/api/v1/attendance/analytics/summary",
        params={"preset": "today"},
    )
    records = auth_client.get(
        "/api/v1/attendance/analytics/records",
        params={"preset": "today"},
    )
    rankings = auth_client.get(
        "/api/v1/attendance/analytics/rankings",
        params={"preset": "today", "group": "student"},
    )
    assert summary.status_code == 200
    assert records.status_code == 403
    assert rankings.status_code == 403


def test_records_search_matches_label_or_patron_id(auth_client, db):
    college = _device(db, "COLLEGE", "Entrance")
    _visit(db, college, patron_label="Bea Santos", koha_patron_id="9")
    _visit(db, college, patron_label="Carlo Reyes", koha_patron_id="44")
    db.commit()
    _login(
        auth_client,
        db,
        username="head",
        role_name="Department Head",
        department_code="COLLEGE",
    )
    by_name = auth_client.get(
        "/api/v1/attendance/analytics/records",
        params={"preset": "today", "q": "Bea"},
    )
    by_id = auth_client.get(
        "/api/v1/attendance/analytics/records",
        params={"preset": "today", "q": "44"},
    )
    assert by_name.json()["per_page"] == 20
    assert [row["koha_patron_id"] for row in by_name.json()["items"]] == ["9"]
    assert [row["koha_patron_id"] for row in by_id.json()["items"]] == ["44"]


def test_stale_open_visit_is_marked_on_records(auth_client, db):
    college = _device(db, "COLLEGE", "Entrance")
    _visit(
        db,
        college,
        check_in_at=datetime(2026, 12, 12, 2, 0, tzinfo=MANILA),
        check_out_at=None,
        visit_status="active",
    )
    db.commit()
    _login(
        auth_client,
        db,
        username="head",
        role_name="Department Head",
        department_code="COLLEGE",
    )
    response = auth_client.get(
        "/api/v1/attendance/analytics/records",
        params={"preset": "today"},
    )
    row = response.json()["items"][0]
    assert row["duration_kind"] == "open"
    assert row["stale"] is True
    assert "cardnumber" not in row
    assert "card_number" not in row


def test_student_detail_returns_patron_label_null_when_stored_null(auth_client, db):
    college = _device(db, "COLLEGE", "Entrance")
    _visit(db, college, koha_patron_id="9", patron_label=None)
    db.commit()
    _login(
        auth_client,
        db,
        username="head",
        role_name="Department Head",
        department_code="COLLEGE",
    )
    response = auth_client.get(
        "/api/v1/attendance/analytics/students/9",
        params={"preset": "today"},
    )
    body = response.json()
    assert response.status_code == 200
    assert body["koha_patron_id"] == "9"
    assert body["patron_label"] is None
    assert len(body["visits"]) == 1
    assert body["visits"][0]["patron_label"] is None


def test_student_detail_returns_period_visits(auth_client, db):
    college = _device(db, "COLLEGE", "Entrance")
    _visit(db, college, koha_patron_id="9")
    db.commit()
    _login(
        auth_client,
        db,
        username="head",
        role_name="Department Head",
        department_code="COLLEGE",
    )
    response = auth_client.get(
        "/api/v1/attendance/analytics/students/9",
        params={"preset": "today"},
    )
    body = response.json()
    assert response.status_code == 200
    assert body["koha_patron_id"] == "9"
    assert len(body["visits"]) == 1
    assert "cardnumber" not in body


def test_empty_charts_do_not_draw_a_series(auth_client, db):
    _login(
        auth_client,
        db,
        username="head",
        role_name="Department Head",
        department_code="COLLEGE",
    )
    response = auth_client.get(
        "/api/v1/attendance/analytics/charts",
        params={"preset": "today"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["empty"] is True
    assert len(body["daily"]) == 30
    assert len(body["monthly"]) == 12
    assert len(body["peak_hours"]) == 12
    assert body["departments"] == []
    assert all(row["visits"] == 0 for row in body["daily"])


def test_charts_ignore_an_incomplete_custom_range(auth_client, db):
    _login(
        auth_client,
        db,
        username="head",
        role_name="Department Head",
        department_code="COLLEGE",
    )
    response = auth_client.get(
        "/api/v1/attendance/analytics/charts",
        params={"preset": "custom"},
    )
    assert response.status_code == 200
    assert len(response.json()["daily"]) == 30


def test_charts_count_a_visit_on_the_daily_and_department_series(auth_client, db, monkeypatch):
    college = _device(db, "COLLEGE", "Entrance")
    _visit(db, college)
    db.commit()
    monkeypatch.setattr(
        "app.api.routes.attendance_analytics.get_koha_client",
        lambda: FakeKoha({}, [], error=KohaError()),
    )
    _login(
        auth_client,
        db,
        username="head",
        role_name="Department Head",
        department_code="COLLEGE",
    )
    response = auth_client.get(
        "/api/v1/attendance/analytics/charts",
        params={"preset": "today"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["empty"] is False
    assert body["daily"][-1]["date"] == "2026-12-12"
    assert body["daily"][-1]["visits"] == 1
    assert body["monthly"][-1]["label"] == "Dec"
    assert body["monthly"][-1]["visits"] == 1
    assert body["departments"][0]["label"] == "College Library"
    assert body["departments"][0]["share"] == 100
    peak = {row["hour"]: row["visits"] for row in body["peak_hours"]}
    assert peak[9] == 0


def test_department_pie_splits_college_visits_by_patron_library(
    auth_client, db, monkeypatch
):
    college = _device(db, "COLLEGE", "Entrance")
    _visit(db, college, koha_patron_id="9")
    _visit(db, college, koha_patron_id="11")
    db.commit()
    monkeypatch.setattr(
        "app.api.routes.attendance_analytics.get_koha_client",
        lambda: FakeKoha(
            {
                9: {"library_id": "COLLEGE"},
                11: {"library_id": "SHS"},
            },
            [],
        ),
    )
    _login(
        auth_client,
        db,
        username="head",
        role_name="Department Head",
        department_code="COLLEGE",
    )
    response = auth_client.get(
        "/api/v1/attendance/analytics/charts",
        params={"preset": "today"},
    )
    assert response.status_code == 200
    counts = {row["code"]: row["visits"] for row in response.json()["departments"]}
    assert counts["COLLEGE"] == 1
    assert counts["SHS"] == 1


def test_daily_report_preview_has_metadata(auth_client, db):
    college = _device(db, "COLLEGE", "Entrance")
    _visit(db, college)
    db.commit()
    _login(
        auth_client,
        db,
        username="head",
        role_name="Department Head",
        department_code="COLLEGE",
    )
    response = auth_client.get(
        "/api/v1/attendance/analytics/reports/daily",
        params={"preset": "today"},
    )
    body = response.json()
    assert response.status_code == 200
    assert body["title"] == "Daily attendance"
    assert body["source"] == "attendance_visits"
    assert body["timezone"] == "Asia/Manila"
    assert body["freshness"] == "computed_at_generation"
    assert body["rows"]


def test_auditor_can_preview_student_history_and_cannot_export(auth_client, db):
    from tests.api.test_auth import csrf_headers

    _login(
        auth_client,
        db,
        username="auditor",
        role_name="Auditor",
        department_code=None,
    )
    preview = auth_client.get(
        "/api/v1/attendance/analytics/reports/student_history",
        params={"preset": "today"},
    )
    export = auth_client.post(
        "/api/v1/attendance/analytics/exports",
        json={"report_id": "daily", "format": "csv", "preset": "today"},
        headers=csrf_headers(auth_client),
    )
    assert preview.status_code == 200
    assert export.status_code == 403


def test_csv_and_excel_match_preview_and_audit_has_no_card(auth_client, db):
    from io import BytesIO

    from openpyxl import load_workbook

    from app.models.identity import AuditLog
    from tests.api.test_auth import csrf_headers

    college = _device(db, "COLLEGE", "Entrance")
    _visit(db, college)
    db.commit()
    _login(
        auth_client,
        db,
        username="head",
        role_name="Department Head",
        department_code="COLLEGE",
    )
    preview = auth_client.get(
        "/api/v1/attendance/analytics/reports/daily",
        params={"preset": "today"},
    )
    csv_response = auth_client.post(
        "/api/v1/attendance/analytics/exports",
        json={"report_id": "daily", "format": "csv", "preset": "today"},
        headers=csrf_headers(auth_client),
    )
    excel_response = auth_client.post(
        "/api/v1/attendance/analytics/exports",
        json={"report_id": "daily", "format": "xlsx", "preset": "today"},
        headers=csrf_headers(auth_client),
    )
    preview_rows = len(preview.json()["rows"])
    csv_rows = len(csv_response.text.strip().splitlines()) - 1
    workbook = load_workbook(BytesIO(excel_response.content))
    excel_rows = workbook.active.max_row - 1
    assert csv_response.status_code == 200
    assert excel_response.status_code == 200
    assert csv_rows == preview_rows
    assert excel_rows == preview_rows
    audit = (
        db.query(AuditLog)
        .filter_by(action="attendance.export")
        .order_by(AuditLog.created_at.desc())
        .first()
    )
    assert audit is not None
    assert audit.details["row_count"] == preview_rows
    assert all("card" not in key for key in audit.details)


def test_unknown_report_returns_404(auth_client, db):
    _login(
        auth_client,
        db,
        username="head",
        role_name="Department Head",
        department_code="COLLEGE",
    )
    response = auth_client.get(
        "/api/v1/attendance/analytics/reports/term",
        params={"preset": "today"},
    )
    assert response.status_code == 404
    assert response.json()["detail"]["message"] == "That report was not found."