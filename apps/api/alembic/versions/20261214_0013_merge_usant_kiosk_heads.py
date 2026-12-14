"""Merge USant Koha branch mapping and kiosk session limit heads.

Revision ID: 20261214_0013
Revises: 20261210_0011, 20261212_0012
Create Date: 2026-12-14

Parallel migrations from 20261209_0010 (dev vs attendance feature branch).
"""

from typing import Sequence, Union

revision: str = "20261214_0013"
down_revision: Union[str, Sequence[str], None] = ("20261210_0011", "20261212_0012")
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass