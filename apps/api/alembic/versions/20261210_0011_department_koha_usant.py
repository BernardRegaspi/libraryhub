"""Map library departments to USant Koha library branch codes.

Revision ID: 20261210_0011
Revises: 20261209_0010
Create Date: 2026-12-10

The sample Koha mapping in 20261124_0007 (UCL, GradeL, JL, …) does not match
the institution Koha host, where home_library_id matches each department code.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261210_0011"
down_revision: Union[str, Sequence[str], None] = "20261209_0010"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Koha library_id on the USant host (see /api/v1/libraries).
_BRANCHES = (
    ("COLLEGE", "COLLEGE"),
    ("GRADE", "GRADE"),
    ("GRADUATE", "GRADUATE"),
    ("JHS", "JHS"),
    ("SHS", "SHS"),
)

_SAMPLE_BRANCHES = (
    ("COLLEGE", "UCL"),
    ("GRADE", "GradeL"),
    ("GRADUATE", "GL"),
    ("JHS", "JL"),
    ("SHS", "SL"),
)


def upgrade() -> None:
    for code, branch in _BRANCHES:
        op.execute(
            sa.text(
                "UPDATE library_departments "
                "SET koha_branchcode = :branch "
                "WHERE code = :code"
            ).bindparams(code=code, branch=branch)
        )


def downgrade() -> None:
    for code, branch in _SAMPLE_BRANCHES:
        op.execute(
            sa.text(
                "UPDATE library_departments "
                "SET koha_branchcode = :branch "
                "WHERE code = :code"
            ).bindparams(code=code, branch=branch)
        )