import uuid

import pytest

from app.models.identity import AuditLog
from app.services.label_config import (
    LabelConfigError,
    legend_payload,
    replace_rules,
    replace_template,
    template_payload,
)
from tests.api.test_auth import add_user


@pytest.fixture
def label_admin_id(db):
    user = add_user(
        db,
        username="labeladmin",
        email="labeladmin@usant.edu.ph",
        display_name="Label Admin",
        password="secret-password-12",
        role_name="Library Administrator",
        department_code="COLLEGE",
    )
    return user.id


def test_replace_rules_rejects_duplicate_enabled_codes(db):
    rules = legend_payload(db)
    rules[0] = {**rules[0], "code": "cir"}
    base = next(row for row in rules if row["group"] == "general")
    rules.append(
        {
            "id": str(uuid.uuid4()),
            "group": base["group"],
            "group_name": base["group_name"],
            "code": "CIR",
            "display_name": "CIR duplicate",
            "color": "#FFC000",
            "enabled": True,
        },
    )
    with pytest.raises(LabelConfigError) as exc_info:
        replace_rules(db, uuid.uuid4(), rules)
    assert exc_info.value.code == "duplicate_code"


def test_replace_rules_rejects_invalid_color(db):
    rules = legend_payload(db)
    rules[0] = {**rules[0], "color": "red"}
    with pytest.raises(LabelConfigError) as exc_info:
        replace_rules(db, uuid.uuid4(), rules)
    assert exc_info.value.code == "invalid_color"


def test_replace_rules_accepts_hex_stores_uppercase_and_audits(db, label_admin_id):
    rules = legend_payload(db)
    rules[0] = {**rules[0], "color": "#ffc000"}
    result = replace_rules(db, label_admin_id, rules)
    assert result[0]["color"] == "#FFC000"
    audit = (
        db.query(AuditLog)
        .filter_by(action="labels.colors.update", module="labels")
        .order_by(AuditLog.created_at.desc())
        .first()
    )
    assert audit is not None
    assert audit.user_id == label_admin_id
    assert "barcode" not in (audit.details or {})
    assert "enabled_codes" in (audit.details or {})


def test_replace_template_rejects_invalid_columns(db):
    values = template_payload(db)
    values["columns"] = 0
    with pytest.raises(LabelConfigError) as exc_info:
        replace_template(db, uuid.uuid4(), values)
    assert exc_info.value.code == "invalid_template"


def test_replace_template_seed_values_writes_audit(db, label_admin_id):
    values = template_payload(db)
    replace_template(db, label_admin_id, values)
    audit = (
        db.query(AuditLog)
        .filter_by(action="labels.template.update", module="labels")
        .one()
    )
    assert audit.user_id == label_admin_id
    assert audit.details == template_payload(db)