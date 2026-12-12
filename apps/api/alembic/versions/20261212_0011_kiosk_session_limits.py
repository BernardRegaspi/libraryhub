"""Kiosk session limits and automatic logout columns.

Revision ID: 20261212_0011
Revises: 20261209_0010
Create Date: 2026-12-12
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261212_0011"
down_revision: Union[str, Sequence[str], None] = "20261209_0010"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

SCHEMA = "libraryhub"
UUID = postgresql.UUID(as_uuid=True)
CODE = "attendance.session_limits.manage"
GRANT_ROLES = ("Library Administrator", "Super Administrator")


def upgrade() -> None:
    bind = op.get_bind()
    op.create_table(
        "attendance_session_limits",
        sa.Column("group_key", sa.String(32), primary_key=True),
        sa.Column("limit_hours", sa.Integer(), nullable=True),
        sa.Column("updated_by", UUID, nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "group_key in ('student', 'faculty_staff')",
            name="ck_attendance_session_limits_group_key",
        ),
        sa.CheckConstraint(
            "limit_hours is null or limit_hours in (4, 5)",
            name="ck_attendance_session_limits_limit_hours",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            [f"{SCHEMA}.app_users.id"],
            ondelete="SET NULL",
        ),
        schema=SCHEMA,
    )
    bind.execute(
        sa.text(
            f"""
            INSERT INTO {SCHEMA}.attendance_session_limits (group_key, limit_hours)
            VALUES ('student', NULL), ('faculty_staff', NULL)
            """
        )
    )
    op.add_column(
        "attendance_visits",
        sa.Column("patron_group", sa.String(32), nullable=True),
        schema=SCHEMA,
    )
    op.add_column(
        "attendance_visits",
        sa.Column("session_limit_hours", sa.Integer(), nullable=True),
        schema=SCHEMA,
    )
    op.create_check_constraint(
        "ck_attendance_visits_patron_group",
        "attendance_visits",
        "patron_group is null or patron_group in ('student', 'faculty_staff')",
        schema=SCHEMA,
    )
    op.create_check_constraint(
        "ck_attendance_visits_session_limit_hours",
        "attendance_visits",
        "session_limit_hours is null or session_limit_hours in (4, 5)",
        schema=SCHEMA,
    )
    op.drop_constraint(
        "ck_attendance_scan_receipts_result",
        "attendance_scan_receipts",
        schema=SCHEMA,
        type_="check",
    )
    op.create_check_constraint(
        "ck_attendance_scan_receipts_result",
        "attendance_scan_receipts",
        "result in ('checked_in', 'checked_out', 'unable', 'library_closed')",
        schema=SCHEMA,
    )
    bind.execute(
        sa.text(
            f"""
            INSERT INTO {SCHEMA}.permissions (id, code, module, description)
            SELECT gen_random_uuid(), '{CODE}', 'attendance', 'Manage attendance session limits'
            WHERE NOT EXISTS (
                SELECT 1 FROM {SCHEMA}.permissions WHERE code = '{CODE}'
            )
            """
        )
    )
    for role_name in GRANT_ROLES:
        bind.execute(
            sa.text(
                f"""
                INSERT INTO {SCHEMA}.role_permissions (role_id, permission_id)
                SELECT r.id, p.id
                FROM {SCHEMA}.roles r
                CROSS JOIN {SCHEMA}.permissions p
                WHERE r.name = :role_name AND p.code = '{CODE}'
                AND NOT EXISTS (
                    SELECT 1 FROM {SCHEMA}.role_permissions rp
                    WHERE rp.role_id = r.id AND rp.permission_id = p.id
                )
                """
            ),
            {"role_name": role_name},
        )


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(
        sa.text(
            f"""
            DELETE FROM {SCHEMA}.role_permissions rp
            USING {SCHEMA}.permissions p
            WHERE rp.permission_id = p.id AND p.code = '{CODE}'
            """
        )
    )
    bind.execute(sa.text(f"DELETE FROM {SCHEMA}.permissions WHERE code = '{CODE}'"))
    op.drop_constraint(
        "ck_attendance_scan_receipts_result",
        "attendance_scan_receipts",
        schema=SCHEMA,
        type_="check",
    )
    op.create_check_constraint(
        "ck_attendance_scan_receipts_result",
        "attendance_scan_receipts",
        "result in ('checked_in', 'checked_out', 'unable')",
        schema=SCHEMA,
    )
    op.drop_constraint(
        "ck_attendance_visits_session_limit_hours",
        "attendance_visits",
        schema=SCHEMA,
        type_="check",
    )
    op.drop_constraint(
        "ck_attendance_visits_patron_group",
        "attendance_visits",
        schema=SCHEMA,
        type_="check",
    )
    op.drop_column("attendance_visits", "session_limit_hours", schema=SCHEMA)
    op.drop_column("attendance_visits", "patron_group", schema=SCHEMA)
    op.drop_table("attendance_session_limits", schema=SCHEMA)