import pytest

from app.schemas.academic import AcademicWrite
from app.services.academic_catalog import AcademicError, catalog_options, validate_academic_selection


def test_college_accountancy_lists_only_its_programs(db):
    options = catalog_options(db, level_code="COLLEGE", department_code="COA")
    codes = {row["code"] for row in options["programs"]}
    assert codes == {"BSA", "BSAIS", "BSMA"}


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