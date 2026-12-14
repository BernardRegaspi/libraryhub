import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.schemas.academic import AcademicWrite
from app.services.academic_catalog import (
    AcademicError,
    catalog_options,
    update_program,
    validate_academic_selection,
)
from tests.api.test_auth import add_user


def test_college_accountancy_lists_only_its_programs(db):
    options = catalog_options(db, level_code="COLLEGE", department_code="COA")
    codes = {row["code"] for row in options["programs"]}
    assert codes == {"BSA", "BSAIS", "BSMA", "CAREGIVING-II"}


def test_college_options_include_unmapped_caregiving_without_department(db):
    options = catalog_options(db, level_code="COLLEGE")
    codes = {row["code"] for row in options["programs"]}
    assert "CAREGIVING-II" in codes
    caregiving = next(row for row in options["programs"] if row["code"] == "CAREGIVING-II")
    assert caregiving["name"] == "Caregiving NC II"


def test_architecture_years_include_five(db):
    options = catalog_options(db, level_code="COLLEGE", department_code="CEA", program_code="BSARCH")
    assert options["years"] == [1, 2, 3, 4, 5]


def test_nursing_rejects_year_five(db):
    with pytest.raises(AcademicError) as exc:
        validate_academic_selection(
            db,
            AcademicWrite(
                educational_level="COLLEGE",
                department="CHE",
                course_code="BSN",
                year_level=5,
            ),
        )
    assert exc.value.code == "invalid_academic"


def test_senior_high_requires_strand(db):
    with pytest.raises(AcademicError):
        validate_academic_selection(
            db,
            AcademicWrite(
                educational_level="SHS",
                department="SHS",
                grade_level="Grade 11",
            ),
        )


def test_update_program_survives_session_close(db):
    user = add_user(
        db,
        username="acad-commit",
        email="acad-commit@usant.edu.ph",
        display_name="Acad Commit",
        password="local-secret",
        role_name="Library Administrator",
        department_code="COLLEGE",
    )
    connection = db.connection()
    work = Session(bind=connection, join_transaction_mode="create_savepoint")
    try:
        update_program(work, "CAREGIVING-II", "CHE", [1], user.id)
    finally:
        work.close()

    verify = Session(bind=connection, join_transaction_mode="create_savepoint")
    try:
        row = verify.execute(
            text(
                """
                SELECT d.code AS department_code
                FROM libraryhub.academic_programs p
                LEFT JOIN libraryhub.academic_departments d ON d.id = p.department_id
                WHERE p.code = 'CAREGIVING-II'
                """
            ),
        ).one()
    finally:
        verify.close()
    assert row.department_code == "CHE"