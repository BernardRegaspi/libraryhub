import json

import httpx
import pytest

from app.integrations.koha.client import KohaClient
from tests.api.test_auth import add_user, csrf_headers, establish_session

PASSWORD = "local-secret"

COLLEGE_CSV = (
    "Student No.,Surname,First Name,Middle Name,Sex,Year Level,Program Code,Program Name\n"
    "202621671,Añes,Francis Jeff,Selga,Male,1,ABCOM,Bachelor of Arts in Communication\n"
)


def _login(client, db, *, username: str, role_name: str) -> None:
    add_user(
        db,
        username=username,
        email=f"{username}@usant.edu.ph",
        display_name=username,
        password=PASSWORD,
        role_name=role_name,
        department_code="COLLEGE",
    )
    establish_session(client, db, username)


def _patch_koha(monkeypatch: pytest.MonkeyPatch, handler) -> None:
    monkeypatch.setattr(
        "app.api.routes.import_export.KohaClient",
        lambda settings: KohaClient(settings, transport=httpx.MockTransport(handler)),
    )


def test_librarian_cannot_upload(auth_client, db, monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/oauth/token"):
            return httpx.Response(200, json={"access_token": "token-1", "expires_in": 3600})
        return httpx.Response(404)

    _patch_koha(monkeypatch, handler)
    _login(auth_client, db, username="imp-lib", role_name="Librarian")
    response = auth_client.post(
        "/api/v1/import-export/jobs",
        data={
            "dataset": "student_academic",
            "educational_level": "COLLEGE",
        },
        files={"file": ("college.csv", COLLEGE_CSV.encode("utf-8"), "text/csv")},
        headers=csrf_headers(auth_client),
    )
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "permission_denied"
    assert "import and export" in response.json()["detail"]["message"]


def test_admin_upload_returns_preview_counts(auth_client, db, monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/oauth/token"):
            return httpx.Response(200, json={"access_token": "token-1", "expires_in": 3600})
        if request.url.path.endswith("/patrons"):
            params = dict(request.url.params)
            query = json.loads(params["q"])
            if query.get("cardnumber") == "202621671":
                return httpx.Response(
                    200,
                    json=[
                        {
                            "patron_id": 17333,
                            "cardnumber": "202621671",
                            "firstname": "Francis",
                            "surname": "Añes",
                        }
                    ],
                )
            return httpx.Response(200, json=[])
        return httpx.Response(404)

    _patch_koha(monkeypatch, handler)
    _login(auth_client, db, username="imp-admin", role_name="Library Administrator")
    response = auth_client.post(
        "/api/v1/import-export/jobs",
        data={
            "dataset": "student_academic",
            "educational_level": "COLLEGE",
        },
        files={"file": ("college.csv", COLLEGE_CSV.encode("utf-8"), "text/csv")},
        headers=csrf_headers(auth_client),
    )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "preview"
    assert body["direction"] == "import"
    assert body["counts"]["processed"] == 1
    assert body["counts"]["matched"] == 1
    assert "preview_expires_at" in body
    job_id = body["id"]
    get_resp = auth_client.get(f"/api/v1/import-export/jobs/{job_id}")
    assert get_resp.status_code == 200
    detail = get_resp.json()
    assert "tabs" in detail
    assert any(tab["key"] == "valid" for tab in detail["tabs"])


def test_auditor_can_read_jobs_but_not_upload(auth_client, db, monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/oauth/token"):
            return httpx.Response(200, json={"access_token": "token-1", "expires_in": 3600})
        if request.url.path.endswith("/patrons"):
            return httpx.Response(
                200,
                json=[
                    {
                        "patron_id": 17333,
                        "cardnumber": "202621671",
                    }
                ],
            )
        return httpx.Response(404)

    _patch_koha(monkeypatch, handler)
    _login(auth_client, db, username="imp-auditor-upload", role_name="Auditor")
    upload = auth_client.post(
        "/api/v1/import-export/jobs",
        data={
            "dataset": "student_academic",
            "educational_level": "COLLEGE",
        },
        files={"file": ("college.csv", COLLEGE_CSV.encode("utf-8"), "text/csv")},
        headers=csrf_headers(auth_client),
    )
    assert upload.status_code == 403

    _login(auth_client, db, username="imp-aud-admin", role_name="Library Administrator")
    created = auth_client.post(
        "/api/v1/import-export/jobs",
        data={
            "dataset": "student_academic",
            "educational_level": "COLLEGE",
        },
        files={"file": ("college.csv", COLLEGE_CSV.encode("utf-8"), "text/csv")},
        headers=csrf_headers(auth_client),
    )
    assert created.status_code == 200
    job_id = created.json()["id"]

    _login(auth_client, db, username="imp-auditor-read", role_name="Auditor")
    history = auth_client.get("/api/v1/import-export/jobs")
    assert history.status_code == 200
    items = history.json()["items"]
    assert any(item["id"] == job_id for item in items)
    import_item = next(item for item in items if item["id"] == job_id)
    assert import_item["direction"] == "import"


def _koha_college_handler(request: httpx.Request) -> httpx.Response:
    if request.url.path.endswith("/oauth/token"):
        return httpx.Response(200, json={"access_token": "token-1", "expires_in": 3600})
    if request.url.path.endswith("/patrons"):
        params = dict(request.url.params)
        query = json.loads(params["q"])
        if query.get("cardnumber") == "202621671":
            return httpx.Response(
                200,
                json=[
                    {
                        "patron_id": 17333,
                        "cardnumber": "202621671",
                        "firstname": "Francis",
                        "surname": "Añes",
                    }
                ],
            )
        return httpx.Response(200, json=[])
    return httpx.Response(404)


def _admin_college_preview(auth_client, db, monkeypatch) -> str:
    _patch_koha(monkeypatch, _koha_college_handler)
    _login(auth_client, db, username="imp-confirm-admin", role_name="Library Administrator")
    created = auth_client.post(
        "/api/v1/import-export/jobs",
        data={
            "dataset": "student_academic",
            "educational_level": "COLLEGE",
        },
        files={"file": ("college.csv", COLLEGE_CSV.encode("utf-8"), "text/csv")},
        headers=csrf_headers(auth_client),
    )
    assert created.status_code == 200
    return created.json()["id"]


def test_library_administrator_confirm_writes_overlay(auth_client, db, monkeypatch):
    from app.services.patron_academics import overlay_for_patron

    job_id = _admin_college_preview(auth_client, db, monkeypatch)
    response = auth_client.post(
        f"/api/v1/import-export/jobs/{job_id}/confirm",
        headers=csrf_headers(auth_client),
    )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "completed"
    assert body["counts"]["successfully_written_rows"] == 1
    overlay = overlay_for_patron(db, 17333)
    assert overlay is not None
    assert overlay["course_code"] == "ABCOM"


def test_librarian_confirm_is_forbidden(auth_client, db, monkeypatch):
    job_id = _admin_college_preview(auth_client, db, monkeypatch)
    _login(auth_client, db, username="imp-confirm-lib", role_name="Librarian")
    response = auth_client.post(
        f"/api/v1/import-export/jobs/{job_id}/confirm",
        headers=csrf_headers(auth_client),
    )
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "permission_denied"


def test_confirm_without_csrf_fails(auth_client, db, monkeypatch):
    job_id = _admin_college_preview(auth_client, db, monkeypatch)
    response = auth_client.post(f"/api/v1/import-export/jobs/{job_id}/confirm")
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "csrf_failed"


def test_mapping_completed_job_returns_import_not_ready(auth_client, db, monkeypatch):
    job_id = _admin_college_preview(auth_client, db, monkeypatch)
    detail = auth_client.get(f"/api/v1/import-export/jobs/{job_id}")
    assert detail.status_code == 200
    mapping = detail.json()["mapping"]
    confirm = auth_client.post(
        f"/api/v1/import-export/jobs/{job_id}/confirm",
        headers=csrf_headers(auth_client),
    )
    assert confirm.status_code == 200
    mapped = auth_client.put(
        f"/api/v1/import-export/jobs/{job_id}/mapping",
        json={"mapping": mapping},
        headers=csrf_headers(auth_client),
    )
    assert mapped.status_code == 409
    assert mapped.json()["detail"]["code"] == "import_not_ready"
    assert mapped.json()["detail"]["message"] == "That import is not ready to confirm."


def test_mapping_expired_preview_returns_import_expired(auth_client, db, monkeypatch):
    from datetime import UTC, datetime, timedelta

    from app.models.academic import DataTransferJob, DataTransferJobRow

    job_id = _admin_college_preview(auth_client, db, monkeypatch)
    detail = auth_client.get(f"/api/v1/import-export/jobs/{job_id}")
    mapping = detail.json()["mapping"]
    row = db.get(DataTransferJob, job_id)
    assert row is not None
    row.preview_expires_at = datetime.now(UTC) - timedelta(hours=1)
    db.commit()

    mapped = auth_client.put(
        f"/api/v1/import-export/jobs/{job_id}/mapping",
        json={"mapping": mapping},
        headers=csrf_headers(auth_client),
    )
    assert mapped.status_code == 409
    assert mapped.json()["detail"]["code"] == "import_expired"
    assert mapped.json()["detail"]["message"] == "That import preview has expired."
    db.refresh(row)
    assert row.status == "expired"
    remaining = db.query(DataTransferJobRow).filter_by(job_id=row.id).count()
    assert remaining == 0


def test_overdue_preview_get_expires_job_and_keeps_header(auth_client, db, monkeypatch):
    from datetime import UTC, datetime, timedelta

    from app.models.academic import DataTransferJob, DataTransferJobRow

    job_id = _admin_college_preview(auth_client, db, monkeypatch)
    row = db.get(DataTransferJob, job_id)
    assert row is not None
    assert db.query(DataTransferJobRow).filter_by(job_id=row.id).count() >= 1
    row.preview_expires_at = datetime.now(UTC) - timedelta(hours=1)
    db.commit()

    detail = auth_client.get(f"/api/v1/import-export/jobs/{job_id}")
    assert detail.status_code == 200
    body = detail.json()
    assert body["id"] == job_id
    assert body["status"] == "expired"
    tabs = body.get("tabs") or []
    assert all(len(tab.get("rows") or []) == 0 for tab in tabs)
    db.refresh(row)
    assert row.status == "expired"
    assert db.query(DataTransferJobRow).filter_by(job_id=row.id).count() == 0

    history = auth_client.get("/api/v1/import-export/jobs")
    assert history.status_code == 200
    assert any(item["id"] == job_id for item in history.json()["items"])


def test_confirm_overlay_conflict_returns_academic_envelope(auth_client, db, monkeypatch):
    from app.models.academic import DataTransferJob
    from app.schemas.academic import AcademicWrite
    from app.services.patron_academics import overlay_for_patron, save_overlay

    job_id = _admin_college_preview(auth_client, db, monkeypatch)
    save_overlay(
        db,
        patron_id=99901,
        student_number="202621671",
        payload=AcademicWrite(
            educational_level="COLLEGE",
            department="CLA",
            course_code="ABCOM",
            year_level=1,
        ),
        user_id=None,
    )
    db.commit()

    response = auth_client.post(
        f"/api/v1/import-export/jobs/{job_id}/confirm",
        headers=csrf_headers(auth_client),
    )
    assert response.status_code == 409
    detail = response.json()["detail"]
    assert detail["code"] == "academic_conflict"
    assert detail["message"] == "That student number is already linked to another patron."
    job = db.get(DataTransferJob, job_id)
    assert job is not None
    assert job.status == "failed"
    assert overlay_for_patron(db, 17333) is None
    other = overlay_for_patron(db, 99901)
    assert other is not None
    assert other["course_code"] == "ABCOM"


def test_confirm_completed_job_returns_import_not_ready(auth_client, db, monkeypatch):
    job_id = _admin_college_preview(auth_client, db, monkeypatch)
    first = auth_client.post(
        f"/api/v1/import-export/jobs/{job_id}/confirm",
        headers=csrf_headers(auth_client),
    )
    assert first.status_code == 200
    again = auth_client.post(
        f"/api/v1/import-export/jobs/{job_id}/confirm",
        headers=csrf_headers(auth_client),
    )
    assert again.status_code == 409
    assert again.json()["detail"]["code"] == "import_not_ready"
    assert again.json()["detail"]["message"] == "That import is not ready to confirm."


INVALID_ROW_CSV = (
    "Student No.,Surname,First Name,Middle Name,Sex,Year Level,Program Code,Program Name\n"
    "BAD,,,,,1,NOTREAL,Not Real\n"
)


def _koha_export_handler(request: httpx.Request) -> httpx.Response:
    if request.url.path.endswith("/oauth/token"):
        return httpx.Response(200, json={"access_token": "token-1", "expires_in": 3600})
    if request.url.path.endswith("/patron_categories"):
        return httpx.Response(
            200,
            json=[{"patron_category_id": "ST", "name": "Student"}],
        )
    if request.url.path.endswith("/libraries"):
        return httpx.Response(
            200,
            json=[{"library_id": "CPL", "name": "College Library"}],
        )
    if request.url.path.endswith("/patrons"):
        params = dict(request.url.params)
        query = json.loads(params["q"])
        card = query.get("cardnumber")
        if card == "202621671":
            return httpx.Response(
                200,
                json=[
                    {
                        "patron_id": 17333,
                        "cardnumber": "202621671",
                        "firstname": "Francis",
                        "surname": "Añes",
                    }
                ],
            )
        if card == "BAD":
            return httpx.Response(200, json=[])
        return httpx.Response(200, json=[])
    if "/patrons/" in request.url.path:
        patron_id = request.url.path.rstrip("/").split("/")[-1]
        if patron_id == "17333":
            return httpx.Response(
                200,
                json={
                    "patron_id": 17333,
                    "cardnumber": "202621671",
                    "firstname": "Francis",
                    "surname": "Añes",
                },
            )
        return httpx.Response(404)
    return httpx.Response(404)


def _admin_preview_with_invalid_row(auth_client, db, monkeypatch) -> str:
    _patch_koha(monkeypatch, _koha_export_handler)
    _login(auth_client, db, username="imp-errors-admin", role_name="Library Administrator")
    created = auth_client.post(
        "/api/v1/import-export/jobs",
        data={
            "dataset": "student_academic",
            "educational_level": "COLLEGE",
        },
        files={"file": ("invalid-row.csv", INVALID_ROW_CSV.encode("utf-8"), "text/csv")},
        headers=csrf_headers(auth_client),
    )
    assert created.status_code == 200
    return created.json()["id"]


def test_library_administrator_downloads_student_template(auth_client, db, monkeypatch):
    _patch_koha(monkeypatch, _koha_college_handler)
    _login(auth_client, db, username="imp-tpl-admin", role_name="Library Administrator")
    response = auth_client.get(
        "/api/v1/import-export/templates/student_academic",
        params={"format": "csv"},
    )
    assert response.status_code == 200
    text = response.content.decode("utf-8-sig")
    assert text.splitlines()[0].startswith("student_id,")
    assert "student-academic-template.csv" in response.headers.get("content-disposition", "")


def test_export_unknown_status_returns_invalid_search(auth_client, db, monkeypatch):
    _patch_koha(monkeypatch, _koha_export_handler)
    _login(auth_client, db, username="imp-export-status", role_name="Library Administrator")
    response = auth_client.post(
        "/api/v1/import-export/exports",
        json={
            "dataset": "student_academic",
            "format": "csv",
            "filters": {"status": "not_a_status"},
        },
        headers=csrf_headers(auth_client),
    )
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "invalid_search"


def test_export_unknown_academic_department_returns_invalid_search(
    auth_client, db, monkeypatch
):
    _patch_koha(monkeypatch, _koha_export_handler)
    _login(auth_client, db, username="imp-export-bad-dept", role_name="Library Administrator")
    response = auth_client.post(
        "/api/v1/import-export/exports",
        json={
            "dataset": "student_academic",
            "format": "csv",
            "filters": {"academic_department": "NOTADEPT"},
        },
        headers=csrf_headers(auth_client),
    )
    assert response.status_code == 422
    body = response.json()["detail"]
    assert body["code"] == "invalid_search"
    assert body["message"] == "That search is not valid."


def test_export_unknown_category_id_returns_invalid_search(auth_client, db, monkeypatch):
    _patch_koha(monkeypatch, _koha_export_handler)
    _login(auth_client, db, username="imp-export-bad-cat", role_name="Library Administrator")
    response = auth_client.post(
        "/api/v1/import-export/exports",
        json={
            "dataset": "student_academic",
            "format": "csv",
            "filters": {"category_id": "NOTACAT"},
        },
        headers=csrf_headers(auth_client),
    )
    assert response.status_code == 422
    body = response.json()["detail"]
    assert body["code"] == "invalid_search"
    assert body["message"] == "That search is not valid."


def test_export_unknown_library_id_returns_invalid_search(auth_client, db, monkeypatch):
    _patch_koha(monkeypatch, _koha_export_handler)
    _login(auth_client, db, username="imp-export-bad-lib", role_name="Library Administrator")
    response = auth_client.post(
        "/api/v1/import-export/exports",
        json={
            "dataset": "student_academic",
            "format": "csv",
            "filters": {"library_id": "NOTALIB"},
        },
        headers=csrf_headers(auth_client),
    )
    assert response.status_code == 422
    body = response.json()["detail"]
    assert body["code"] == "invalid_search"
    assert body["message"] == "That search is not valid."


def test_get_export_job_detail_returns_header(auth_client, db, monkeypatch):
    from app.models.academic import DataTransferJob

    _patch_koha(monkeypatch, _koha_export_handler)
    _login(auth_client, db, username="imp-export-detail", role_name="Library Administrator")
    created = auth_client.post(
        "/api/v1/import-export/jobs",
        data={
            "dataset": "student_academic",
            "educational_level": "COLLEGE",
        },
        files={"file": ("college.csv", COLLEGE_CSV.encode("utf-8"), "text/csv")},
        headers=csrf_headers(auth_client),
    )
    assert created.status_code == 200
    preview_id = created.json()["id"]
    confirm = auth_client.post(
        f"/api/v1/import-export/jobs/{preview_id}/confirm",
        headers=csrf_headers(auth_client),
    )
    assert confirm.status_code == 200

    export = auth_client.post(
        "/api/v1/import-export/exports",
        json={
            "dataset": "student_academic",
            "format": "csv",
            "filters": {"academic_department": "CLA"},
        },
        headers=csrf_headers(auth_client),
    )
    assert export.status_code == 200

    export_job = (
        db.query(DataTransferJob)
        .filter_by(direction="export")
        .order_by(DataTransferJob.created_at.desc())
        .first()
    )
    assert export_job is not None

    detail = auth_client.get(f"/api/v1/import-export/jobs/{export_job.id}")
    assert detail.status_code == 200
    body = detail.json()
    assert body["id"] == str(export_job.id)
    assert body["direction"] == "export"
    assert body["dataset"] == "student_academic"
    assert body["status"] == "completed"
    assert body["counts"].get("exported_rows") == 1
    assert "tabs" not in body


def test_successful_export_appears_in_history(auth_client, db, monkeypatch):
    from app.models.academic import DataTransferJob

    _patch_koha(monkeypatch, _koha_export_handler)
    _login(auth_client, db, username="imp-export-history", role_name="Library Administrator")
    created = auth_client.post(
        "/api/v1/import-export/jobs",
        data={
            "dataset": "student_academic",
            "educational_level": "COLLEGE",
        },
        files={"file": ("college.csv", COLLEGE_CSV.encode("utf-8"), "text/csv")},
        headers=csrf_headers(auth_client),
    )
    assert created.status_code == 200
    preview_id = created.json()["id"]
    confirm = auth_client.post(
        f"/api/v1/import-export/jobs/{preview_id}/confirm",
        headers=csrf_headers(auth_client),
    )
    assert confirm.status_code == 200

    export = auth_client.post(
        "/api/v1/import-export/exports",
        json={
            "dataset": "student_academic",
            "format": "csv",
            "filters": {"academic_department": "CLA"},
        },
        headers=csrf_headers(auth_client),
    )
    assert export.status_code == 200

    history = auth_client.get("/api/v1/import-export/jobs")
    assert history.status_code == 200
    items = history.json()["items"]
    export_jobs = [
        item
        for item in items
        if db.get(DataTransferJob, item["id"]) is not None
        and db.get(DataTransferJob, item["id"]).direction == "export"
    ]
    assert len(export_jobs) >= 1
    export_item = export_jobs[0]
    assert export_item["direction"] == "export"
    assert export_item["dataset"] == "student_academic"
    assert export_item["status"] == "completed"
    assert export_item["counts"].get("exported_rows") == 1
    assert "tabs" not in export_item
    assert "preview" not in str(export_item)


def test_library_administrator_export_student_academic(auth_client, db, monkeypatch):
    _patch_koha(monkeypatch, _koha_export_handler)
    _login(auth_client, db, username="imp-export-admin", role_name="Library Administrator")
    created = auth_client.post(
        "/api/v1/import-export/jobs",
        data={
            "dataset": "student_academic",
            "educational_level": "COLLEGE",
        },
        files={"file": ("college.csv", COLLEGE_CSV.encode("utf-8"), "text/csv")},
        headers=csrf_headers(auth_client),
    )
    assert created.status_code == 200
    preview_id = created.json()["id"]
    confirm = auth_client.post(
        f"/api/v1/import-export/jobs/{preview_id}/confirm",
        headers=csrf_headers(auth_client),
    )
    assert confirm.status_code == 200

    export = auth_client.post(
        "/api/v1/import-export/exports",
        json={
            "dataset": "student_academic",
            "format": "csv",
            "filters": {"academic_department": "CLA"},
        },
        headers=csrf_headers(auth_client),
    )
    assert export.status_code == 200
    assert export.headers.get("x-export-count") == "1"
    body = export.content.decode("utf-8-sig")
    assert "student_number,patron_id,surname,firstname" in body.splitlines()[0]
    assert "202621671" in body
    assert "date_of_birth" not in body.splitlines()[0]


def test_librarian_cannot_export(auth_client, db, monkeypatch):
    _patch_koha(monkeypatch, _koha_college_handler)
    _login(auth_client, db, username="imp-export-lib", role_name="Librarian")
    response = auth_client.post(
        "/api/v1/import-export/exports",
        json={"dataset": "student_academic", "format": "csv", "filters": {}},
        headers=csrf_headers(auth_client),
    )
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "permission_denied"


def test_auditor_reads_history_and_errors_but_not_export(auth_client, db, monkeypatch):
    job_id = _admin_preview_with_invalid_row(auth_client, db, monkeypatch)

    _login(auth_client, db, username="imp-auditor-export", role_name="Auditor")
    history = auth_client.get("/api/v1/import-export/jobs")
    assert history.status_code == 200
    item = next(row for row in history.json()["items"] if row["id"] == job_id)
    assert "actor" in item

    errors = auth_client.get(f"/api/v1/import-export/jobs/{job_id}/errors")
    assert errors.status_code == 200
    assert errors.content.decode("utf-8-sig").splitlines()[0] == (
        "source_file,row_number,student_id,field,reason"
    )

    template = auth_client.get("/api/v1/import-export/templates/student_academic")
    assert template.status_code == 403

    export = auth_client.post(
        "/api/v1/import-export/exports",
        json={"dataset": "student_academic", "format": "csv", "filters": {}},
        headers=csrf_headers(auth_client),
    )
    assert export.status_code == 403