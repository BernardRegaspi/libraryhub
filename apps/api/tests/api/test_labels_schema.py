from sqlalchemy import inspect, text

from app.models.identity import Permission
from app.models.labels import LabelColorGroup, LabelColorRule, LabelTemplate

VIEW_ROLES = (
    "Librarian",
    "Department Head",
    "Library Administrator",
    "Super Administrator",
    "Auditor",
)
PRINT_ROLES = (
    "Librarian",
    "Department Head",
    "Library Administrator",
    "Super Administrator",
)
ADMIN_ROLES = ("Library Administrator", "Super Administrator")


def test_label_tables_and_seed(db):
    inspector = inspect(db.get_bind())
    names = set(inspector.get_table_names(schema="libraryhub"))
    assert {"label_color_groups", "label_color_rules", "label_templates"} <= names
    assert db.query(LabelColorGroup).count() == 3
    assert db.query(LabelColorRule).filter_by(code="NON FIC", color="#70AD47").count() == 1
    template = db.query(LabelTemplate).one()
    assert template.paper == "A4"
    assert template.columns == 5
    assert template.rows == 4
    assert template.sticker_width_mm == 38
    assert template.upper_height_mm == 39


def test_label_permissions(db):
    codes = {
        "labels.view",
        "labels.print",
        "labels.manage_colors",
        "labels.manage_templates",
    }
    rows = db.query(Permission).filter(Permission.code.in_(codes)).all()
    assert {row.code for row in rows} == codes
    granted = db.execute(
        text(
            """
            SELECT r.name, p.code
            FROM libraryhub.roles r
            JOIN libraryhub.role_permissions rp ON rp.role_id = r.id
            JOIN libraryhub.permissions p ON p.id = rp.permission_id
            WHERE p.code LIKE 'labels.%'
            """
        )
    ).all()
    by_role: dict[str, set[str]] = {}
    for name, code in granted:
        by_role.setdefault(name, set()).add(code)
    for name in VIEW_ROLES:
        assert "labels.view" in by_role[name]
    for name in PRINT_ROLES:
        assert "labels.print" in by_role[name]
    for name in ADMIN_ROLES:
        assert "labels.manage_colors" in by_role[name]
        assert "labels.manage_templates" in by_role[name]
    assert "labels.print" not in by_role.get("Auditor", set())
    assert "Student" not in by_role