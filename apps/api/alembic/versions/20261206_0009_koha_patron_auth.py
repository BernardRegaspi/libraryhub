"""Koha patron auth session check and identity uniqueness.

Revision ID: 20261206_0009
Revises: 20261124_0007, 20261128_0008
Create Date: 2026-12-06
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261206_0009"
down_revision: Union[str, Sequence[str], None] = ("20261124_0007", "20261128_0008")
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

SCHEMA = "libraryhub"


def upgrade() -> None:
    op.add_column(
        "user_sessions",
        sa.Column("patron_checked_at", sa.DateTime(timezone=True), nullable=True),
        schema=SCHEMA,
    )
    op.create_unique_constraint(
        "uq_auth_identities_provider_subject",
        "auth_identities",
        ["provider", "provider_subject"],
        schema=SCHEMA,
    )


def downgrade() -> None:
    op.drop_constraint(
        "uq_auth_identities_provider_subject",
        "auth_identities",
        schema=SCHEMA,
        type_="unique",
    )
    op.drop_column("user_sessions", "patron_checked_at", schema=SCHEMA)