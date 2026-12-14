"""Attendance analytics permission.

Revision ID: 20261212_0012
Revises: 20261212_0011
Create Date: 2026-12-12
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261212_0012"
down_revision: Union[str, Sequence[str], None] = "20261212_0011"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

SCHEMA = "libraryhub"
CODE = "attendance.analytics.view"
GRANT_ROLES = (
    "Department Head",
    "Library Administrator",
    "Super Administrator",
    "Auditor",
)


def upgrade() -> None:
    bind = op.get_bind()
    bind.execute(
        sa.text(
            f"""
            INSERT INTO {SCHEMA}.permissions (id, code, module, description)
            SELECT gen_random_uuid(), '{CODE}', 'attendance', 'View visitor statistics'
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