from app.models.identity import LibraryDepartment, Role


def test_reference_departments_and_roles(db):
    codes = {row.code for row in db.query(LibraryDepartment).all()}
    assert codes == {"COLLEGE", "JHS", "SHS", "GRADE", "GRADUATE"}
    branches = {row.code: row.koha_branchcode for row in db.query(LibraryDepartment).all()}
    assert branches == {
        "COLLEGE": "COLLEGE",
        "GRADE": "GRADE",
        "GRADUATE": "GRADUATE",
        "JHS": "JHS",
        "SHS": "SHS",
    }
    assert all(row.is_active for row in db.query(LibraryDepartment))
    names = {row.name for row in db.query(Role).all()}
    assert names == {
        "Super Administrator",
        "Library Administrator",
        "Department Head",
        "Librarian",
        "Student",
        "Auditor",
    }