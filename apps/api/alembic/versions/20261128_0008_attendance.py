"""Attendance kiosk tables and permissions.

Revision ID: 20261128_0008
Revises: 20261124_0007
Create Date: 2026-11-28
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261128_0008"
down_revision: Union[str, Sequence[str], None] = "20261120_0005"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

SCHEMA = "libraryhub"
UUID = postgresql.UUID(as_uuid=True)

LIBRARIAN_CODES = (
    "attendance.records.view",
    "attendance.kiosk.access",
    "attendance.kiosk.activate",
    "attendance.kiosk.unlock",
    "attendance.devices.view",
)

FULL_ATTENDANCE_CODES = (
    "attendance.records.view",
    "attendance.kiosk.access",
    "attendance.kiosk.activate",
    "attendance.kiosk.unlock",
    "attendance.devices.view",
    "attendance.devices.manage",
    "attendance.records.correct",
    "attendance.records.export",
)

FULL_ROLES = (
    "Department Head",
    "Library Administrator",
    "Super Administrator",
)

PERMISSION_ROWS = (
    ("attendance.records.view", "View attendance records"),
    ("attendance.kiosk.access", "Open the attendance kiosk station"),
    ("attendance.kiosk.activate", "Activate an attendance kiosk session"),
    ("attendance.kiosk.unlock", "Unlock a kiosk session with staff credentials"),
    ("attendance.devices.view", "View attendance devices"),
    ("attendance.devices.manage", "Register and revoke attendance devices"),
    ("attendance.records.correct", "Correct attendance visits"),
    ("attendance.records.export", "Export attendance records"),
)


def upgrade() -> None:
    bind = op.get_bind()

    op.create_table(
        "attendance_devices",
        sa.Column(
            "id",
            UUID,
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("device_code", sa.String(64), nullable=False, unique=True),
        sa.Column("department_id", UUID, nullable=False),
        sa.Column("location", sa.String(255), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("registered_by", UUID, nullable=True),
        sa.Column("registered_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.CheckConstraint(
            "status in ('active', 'revoked')",
            name="ck_attendance_devices_status",
        ),
        sa.ForeignKeyConstraint(
            ["department_id"],
            [f"{SCHEMA}.library_departments.id"],
        ),
        sa.ForeignKeyConstraint(
            ["registered_by"],
            [f"{SCHEMA}.app_users.id"],
            ondelete="SET NULL",
        ),
        schema=SCHEMA,
    )

    op.create_table(
        "attendance_kiosk_sessions",
        sa.Column(
            "id",
            UUID,
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("device_id", UUID, nullable=False),
        sa.Column("department_id", UUID, nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("csrf_token_hash", sa.String(64), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("activated_by", UUID, nullable=True),
        sa.Column("activated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("unlocked_by", UUID, nullable=True),
        sa.Column("unlocked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.CheckConstraint(
            "status in ('active', 'unlocked', 'revoked', 'expired')",
            name="ck_attendance_kiosk_sessions_status",
        ),
        sa.ForeignKeyConstraint(
            ["device_id"],
            [f"{SCHEMA}.attendance_devices.id"],
        ),
        sa.ForeignKeyConstraint(
            ["department_id"],
            [f"{SCHEMA}.library_departments.id"],
        ),
        sa.ForeignKeyConstraint(
            ["activated_by"],
            [f"{SCHEMA}.app_users.id"],
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["unlocked_by"],
            [f"{SCHEMA}.app_users.id"],
            ondelete="SET NULL",
        ),
        schema=SCHEMA,
    )
    op.create_index(
        "uq_attendance_kiosk_one_active",
        "attendance_kiosk_sessions",
        ["device_id"],
        unique=True,
        schema=SCHEMA,
        postgresql_where=sa.text("status = 'active'"),
    )

    op.create_table(
        "attendance_visits",
        sa.Column(
            "id",
            UUID,
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("koha_patron_id", sa.String(64), nullable=False),
        sa.Column("patron_label", sa.String(255), nullable=True),
        sa.Column("department_id", UUID, nullable=False),
        sa.Column("location", sa.String(255), nullable=False),
        sa.Column("check_in_device_id", UUID, nullable=False),
        sa.Column("check_out_device_id", UUID, nullable=True),
        sa.Column("check_in_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("check_out_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("visit_status", sa.String(32), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.CheckConstraint(
            "visit_status in ('active', 'completed', 'needs_review', 'corrected')",
            name="ck_attendance_visits_visit_status",
        ),
        sa.ForeignKeyConstraint(
            ["department_id"],
            [f"{SCHEMA}.library_departments.id"],
        ),
        sa.ForeignKeyConstraint(
            ["check_in_device_id"],
            [f"{SCHEMA}.attendance_devices.id"],
        ),
        sa.ForeignKeyConstraint(
            ["check_out_device_id"],
            [f"{SCHEMA}.attendance_devices.id"],
        ),
        schema=SCHEMA,
    )
    op.create_index(
        "uq_attendance_visits_one_open",
        "attendance_visits",
        ["koha_patron_id"],
        unique=True,
        schema=SCHEMA,
        postgresql_where=sa.text("visit_status IN ('active', 'needs_review')"),
    )
    op.create_index(
        "ix_attendance_visits_department_check_in",
        "attendance_visits",
        ["department_id", "check_in_at"],
        schema=SCHEMA,
    )
    op.create_index(
        "ix_attendance_visits_status_check_in",
        "attendance_visits",
        ["visit_status", "check_in_at"],
        schema=SCHEMA,
    )

    op.create_table(
        "attendance_events",
        sa.Column(
            "id",
            UUID,
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("visit_id", UUID, nullable=False),
        sa.Column("koha_patron_id", sa.String(64), nullable=False),
        sa.Column("device_id", UUID, nullable=False),
        sa.Column("department_id", UUID, nullable=False),
        sa.Column("event_type", sa.String(32), nullable=False),
        sa.Column("event_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.CheckConstraint(
            "event_type in ('check_in', 'check_out')",
            name="ck_attendance_events_event_type",
        ),
        sa.ForeignKeyConstraint(
            ["visit_id"],
            [f"{SCHEMA}.attendance_visits.id"],
        ),
        sa.ForeignKeyConstraint(
            ["device_id"],
            [f"{SCHEMA}.attendance_devices.id"],
        ),
        sa.ForeignKeyConstraint(
            ["department_id"],
            [f"{SCHEMA}.library_departments.id"],
        ),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_attendance_events_visit_id",
        "attendance_events",
        ["visit_id"],
        schema=SCHEMA,
    )

    op.create_table(
        "attendance_scan_receipts",
        sa.Column(
            "id",
            UUID,
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("idempotency_key", UUID, nullable=False, unique=True),
        sa.Column("device_id", UUID, nullable=False),
        sa.Column("result", sa.String(32), nullable=False),
        sa.Column("visit_id", UUID, nullable=True),
        sa.Column("koha_patron_id", sa.String(64), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.CheckConstraint(
            "result in ('checked_in', 'checked_out', 'unable')",
            name="ck_attendance_scan_receipts_result",
        ),
        sa.ForeignKeyConstraint(
            ["device_id"],
            [f"{SCHEMA}.attendance_devices.id"],
        ),
        sa.ForeignKeyConstraint(
            ["visit_id"],
            [f"{SCHEMA}.attendance_visits.id"],
        ),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_attendance_scan_receipts_device_created",
        "attendance_scan_receipts",
        ["device_id", "created_at"],
        schema=SCHEMA,
    )

    op.create_table(
        "attendance_exceptions",
        sa.Column(
            "id",
            UUID,
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("visit_id", UUID, nullable=False),
        sa.Column("koha_patron_id", sa.String(64), nullable=False),
        sa.Column("open_department_id", UUID, nullable=False),
        sa.Column("device_id", UUID, nullable=False),
        sa.Column("department_id", UUID, nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(
            ["visit_id"],
            [f"{SCHEMA}.attendance_visits.id"],
        ),
        sa.ForeignKeyConstraint(
            ["open_department_id"],
            [f"{SCHEMA}.library_departments.id"],
        ),
        sa.ForeignKeyConstraint(
            ["device_id"],
            [f"{SCHEMA}.attendance_devices.id"],
        ),
        sa.ForeignKeyConstraint(
            ["department_id"],
            [f"{SCHEMA}.library_departments.id"],
        ),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_attendance_exceptions_department_id",
        "attendance_exceptions",
        ["department_id"],
        schema=SCHEMA,
    )
    op.create_index(
        "ix_attendance_exceptions_open_department_id",
        "attendance_exceptions",
        ["open_department_id"],
        schema=SCHEMA,
    )

    op.create_table(
        "attendance_corrections",
        sa.Column(
            "id",
            UUID,
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("visit_id", UUID, nullable=False),
        sa.Column("corrected_by", UUID, nullable=True),
        sa.Column("correction_type", sa.String(32), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column(
            "original_values",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column(
            "corrected_values",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.CheckConstraint(
            "correction_type in ('flag_review', 'close', 'adjust_time')",
            name="ck_attendance_corrections_correction_type",
        ),
        sa.ForeignKeyConstraint(
            ["visit_id"],
            [f"{SCHEMA}.attendance_visits.id"],
        ),
        sa.ForeignKeyConstraint(
            ["corrected_by"],
            [f"{SCHEMA}.app_users.id"],
            ondelete="SET NULL",
        ),
        schema=SCHEMA,
    )

    for code, description in PERMISSION_ROWS:
        bind.execute(
            sa.text(f"""
                INSERT INTO {SCHEMA}.permissions (id, code, module, description)
                SELECT gen_random_uuid(), '{code}', 'attendance', '{description}'
                WHERE NOT EXISTS (
                    SELECT 1 FROM {SCHEMA}.permissions WHERE code = '{code}'
                )
            """),
        )

    for code in LIBRARIAN_CODES:
        bind.execute(
            sa.text(f"""
                INSERT INTO {SCHEMA}.role_permissions (role_id, permission_id)
                SELECT r.id, p.id
                FROM {SCHEMA}.roles r
                CROSS JOIN {SCHEMA}.permissions p
                WHERE r.name = 'Librarian' AND p.code = '{code}'
                AND NOT EXISTS (
                    SELECT 1 FROM {SCHEMA}.role_permissions rp
                    WHERE rp.role_id = r.id AND rp.permission_id = p.id
                )
            """),
        )

    for role_name in FULL_ROLES:
        for code in FULL_ATTENDANCE_CODES:
            bind.execute(
                sa.text(f"""
                    INSERT INTO {SCHEMA}.role_permissions (role_id, permission_id)
                    SELECT r.id, p.id
                    FROM {SCHEMA}.roles r
                    CROSS JOIN {SCHEMA}.permissions p
                    WHERE r.name = :role_name AND p.code = '{code}'
                    AND NOT EXISTS (
                        SELECT 1 FROM {SCHEMA}.role_permissions rp
                        WHERE rp.role_id = r.id AND rp.permission_id = p.id
                    )
                """),
                {"role_name": role_name},
            )

    bind.execute(
        sa.text(f"""
            INSERT INTO {SCHEMA}.role_permissions (role_id, permission_id)
            SELECT r.id, p.id
            FROM {SCHEMA}.roles r
            CROSS JOIN {SCHEMA}.permissions p
            WHERE r.name = 'Auditor' AND p.code = 'attendance.records.view'
            AND NOT EXISTS (
                SELECT 1 FROM {SCHEMA}.role_permissions rp
                WHERE rp.role_id = r.id AND rp.permission_id = p.id
            )
        """),
    )


def downgrade() -> None:
    bind = op.get_bind()

    for code in FULL_ATTENDANCE_CODES:
        bind.execute(
            sa.text(f"""
                DELETE FROM {SCHEMA}.role_permissions rp
                USING {SCHEMA}.permissions p
                WHERE rp.permission_id = p.id AND p.code = '{code}'
            """),
        )

    for code in FULL_ATTENDANCE_CODES:
        bind.execute(
            sa.text(f"""
                DELETE FROM {SCHEMA}.permissions WHERE code = '{code}'
            """),
        )

    op.drop_table("attendance_corrections", schema=SCHEMA)
    op.drop_index(
        "ix_attendance_exceptions_open_department_id",
        table_name="attendance_exceptions",
        schema=SCHEMA,
    )
    op.drop_index(
        "ix_attendance_exceptions_department_id",
        table_name="attendance_exceptions",
        schema=SCHEMA,
    )
    op.drop_table("attendance_exceptions", schema=SCHEMA)
    op.drop_index(
        "ix_attendance_scan_receipts_device_created",
        table_name="attendance_scan_receipts",
        schema=SCHEMA,
    )
    op.drop_table("attendance_scan_receipts", schema=SCHEMA)
    op.drop_index(
        "ix_attendance_events_visit_id",
        table_name="attendance_events",
        schema=SCHEMA,
    )
    op.drop_table("attendance_events", schema=SCHEMA)
    op.drop_index(
        "ix_attendance_visits_status_check_in",
        table_name="attendance_visits",
        schema=SCHEMA,
    )
    op.drop_index(
        "ix_attendance_visits_department_check_in",
        table_name="attendance_visits",
        schema=SCHEMA,
    )
    op.drop_index(
        "uq_attendance_visits_one_open",
        table_name="attendance_visits",
        schema=SCHEMA,
    )
    op.drop_table("attendance_visits", schema=SCHEMA)
    op.drop_index(
        "uq_attendance_kiosk_one_active",
        table_name="attendance_kiosk_sessions",
        schema=SCHEMA,
    )
    op.drop_table("attendance_kiosk_sessions", schema=SCHEMA)
    op.drop_table("attendance_devices", schema=SCHEMA)