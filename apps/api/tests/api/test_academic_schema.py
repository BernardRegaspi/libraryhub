from sqlalchemy import text

from app.models.identity import Permission

CODES = ("imports.view", "imports.execute", "exports.execute")


def test_academic_tables_and_permissions_exist(db):
    tables = {
        row[0]
        for row in db.execute(
            text(
                """
                SELECT tablename FROM pg_tables
                WHERE schemaname = 'libraryhub'
                """
            )
        )
    }
    for name in (
        "academic_levels",
        "academic_departments",
        "academic_programs",
        "academic_program_years",
        "academic_grade_levels",
        "academic_strands",
        "patron_academic_records",
        "data_transfer_jobs",
        "data_transfer_job_rows",
    ):
        assert name in tables
    rows = db.query(Permission).filter(Permission.code.in_(CODES)).all()
    assert {row.code for row in rows} == set(CODES)
    grants = db.execute(
        text(
            """
            SELECT r.name, p.code
            FROM libraryhub.roles r
            JOIN libraryhub.role_permissions rp ON rp.role_id = r.id
            JOIN libraryhub.permissions p ON p.id = rp.permission_id
            WHERE p.code IN ('imports.view', 'imports.execute', 'exports.execute')
            """
        )
    ).all()
    by_role: dict[str, set[str]] = {}
    for name, code in grants:
        by_role.setdefault(name, set()).add(code)
    assert by_role["Library Administrator"] == set(CODES)
    assert by_role["Super Administrator"] == set(CODES)
    assert by_role["Auditor"] == {"imports.view"}
    assert "Librarian" not in by_role
    caregiving = db.execute(
        text(
            """
            SELECT d.code
            FROM libraryhub.academic_programs p
            LEFT JOIN libraryhub.academic_departments d ON d.id = p.department_id
            WHERE p.code = 'CAREGIVING-II'
            """
        )
    ).one()
    assert caregiving[0] is None
    years = {
        row[0]
        for row in db.execute(
            text(
                """
                SELECT y.year_level
                FROM libraryhub.academic_program_years y
                JOIN libraryhub.academic_programs p ON p.id = y.program_id
                WHERE p.code = 'BSARCH'
                """
            )
        )
    }
    assert years == {1, 2, 3, 4, 5}