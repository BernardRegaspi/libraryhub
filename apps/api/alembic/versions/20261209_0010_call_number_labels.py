"""Call number label legend, template, and permissions.

Revision ID: 20261209_0010
Revises: 20261206_0009
Create Date: 2026-12-09
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261209_0010"
down_revision: Union[str, Sequence[str], None] = "20261206_0009"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

SCHEMA = "libraryhub"
UUID = postgresql.UUID(as_uuid=True)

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

LABEL_PERMISSIONS = (
    ("labels.view", "View call number labels"),
    ("labels.print", "Print call number labels"),
    ("labels.manage_colors", "Edit label color rules"),
    ("labels.manage_templates", "Edit the label print template"),
)

COLOR_GROUPS = (
    ("general", "General Library Collections", 1),
    ("master", "Masteral Thesis", 2),
    ("under", "Undergrad Thesis", 3),
)

SEED_RULES: tuple[tuple[str, str, str, int], ...] = (
    ("general", "FIL", "#FFFF00", 1),
    ("general", "CIR", "#FFFFFF", 2),
    ("general", "GNR", "#00B0F0", 3),
    ("general", "RES", "#ED7D31", 4),
    ("general", "BKL", "#7030A0", 5),
    ("general", "FIC", "#C00000", 6),
    ("general", "NON FIC", "#70AD47", 7),
    ("master", "PHD", "#806000", 1),
    ("master", "MED", "#FF4DB8", 2),
    ("master", "MBA", "#FFFF00", 3),
    ("master", "MSC", "#C00000", 4),
    ("master", "MAN", "#70AD47", 5),
    ("under", "CEA", "#FFFF00", 1),
    ("under", "CLA", "#FFFFFF", 2),
    ("under", "CTE", "#00B0F0", 3),
    ("under", "CME", "#4472C4", 4),
    ("under", "COA", "#7030A0", 5),
    ("under", "CCJE", "#C00000", 6),
    ("under", "CHCE", "#70AD47", 7),
    ("under", "CIBM", "#ED7D31", 8),
)


def upgrade() -> None:
    bind = op.get_bind()

    op.create_table(
        "label_color_groups",
        sa.Column(
            "id",
            UUID,
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("code", sa.String(32), nullable=False),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False),
        sa.UniqueConstraint("code", name="uq_label_color_groups_code"),
        schema=SCHEMA,
    )

    op.create_table(
        "label_color_rules",
        sa.Column(
            "id",
            UUID,
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("group_id", UUID, nullable=False),
        sa.Column("code", sa.String(64), nullable=False),
        sa.Column("display_name", sa.String(64), nullable=False),
        sa.Column("color", sa.String(7), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("sort_order", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["group_id"],
            [f"{SCHEMA}.label_color_groups.id"],
        ),
        schema=SCHEMA,
    )
    op.create_index(
        "uq_label_color_rules_enabled_code",
        "label_color_rules",
        [sa.text("lower(code)")],
        unique=True,
        schema=SCHEMA,
        postgresql_where=sa.text("enabled"),
    )

    op.create_table(
        "label_templates",
        sa.Column(
            "id",
            UUID,
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("paper", sa.String(16), nullable=False),
        sa.Column("orientation", sa.String(16), nullable=False),
        sa.Column("columns", sa.Integer(), nullable=False),
        sa.Column("rows", sa.Integer(), nullable=False),
        sa.Column("sticker_width_mm", sa.Numeric(6, 2), nullable=False),
        sa.Column("sticker_height_mm", sa.Numeric(6, 2), nullable=False),
        sa.Column("upper_height_mm", sa.Numeric(6, 2), nullable=False),
        sa.Column("horizontal_align", sa.String(16), nullable=False),
        sa.Column("vertical_align", sa.String(16), nullable=False),
        sa.Column("margin_left_mm", sa.Numeric(6, 2), nullable=False),
        sa.Column("margin_top_mm", sa.Numeric(6, 2), nullable=False),
        sa.Column("offset_x_mm", sa.Numeric(6, 2), nullable=False),
        sa.Column("offset_y_mm", sa.Numeric(6, 2), nullable=False),
        sa.Column("font_family", sa.String(255), nullable=False),
        sa.Column("max_font_pt", sa.Numeric(6, 2), nullable=False),
        sa.Column("line_height", sa.Numeric(6, 2), nullable=False),
        sa.Column("border_mm", sa.Numeric(6, 2), nullable=False),
        sa.Column(
            "show_collection",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
        sa.Column(
            "show_year",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
        schema=SCHEMA,
    )

    for code, name, sort_order in COLOR_GROUPS:
        bind.execute(
            sa.text(f"""
                INSERT INTO {SCHEMA}.label_color_groups (id, code, name, sort_order)
                VALUES (gen_random_uuid(), :code, :name, :sort_order)
            """),
            {"code": code, "name": name, "sort_order": sort_order},
        )

    for group_code, rule_code, color, sort_order in SEED_RULES:
        bind.execute(
            sa.text(f"""
                INSERT INTO {SCHEMA}.label_color_rules
                    (id, group_id, code, display_name, color, enabled, sort_order)
                SELECT gen_random_uuid(), g.id, :rule_code, :rule_code, :color, true, :sort_order
                FROM {SCHEMA}.label_color_groups g
                WHERE g.code = :group_code
            """),
            {
                "group_code": group_code,
                "rule_code": rule_code,
                "color": color,
                "sort_order": sort_order,
            },
        )

    bind.execute(
        sa.text(f"""
            INSERT INTO {SCHEMA}.label_templates (
                id, paper, orientation, columns, rows,
                sticker_width_mm, sticker_height_mm, upper_height_mm,
                horizontal_align, vertical_align,
                margin_left_mm, margin_top_mm, offset_x_mm, offset_y_mm,
                font_family, max_font_pt, line_height, border_mm,
                show_collection, show_year
            ) VALUES (
                gen_random_uuid(), 'A4', 'portrait', 5, 4,
                38, 60, 39,
                'center', 'center',
                10, 20, 0, 0,
                'Georgia, "Times New Roman", serif', 15, 1.15, 0.3,
                true, true
            )
        """),
    )

    for perm_code, description in LABEL_PERMISSIONS:
        bind.execute(
            sa.text(f"""
                INSERT INTO {SCHEMA}.permissions (id, code, module, description)
                SELECT gen_random_uuid(), '{perm_code}', 'labels', :description
                WHERE NOT EXISTS (
                    SELECT 1 FROM {SCHEMA}.permissions WHERE code = '{perm_code}'
                )
            """),
            {"description": description},
        )

    for role_name in VIEW_ROLES:
        bind.execute(
            sa.text(f"""
                INSERT INTO {SCHEMA}.role_permissions (role_id, permission_id)
                SELECT r.id, p.id
                FROM {SCHEMA}.roles r
                CROSS JOIN {SCHEMA}.permissions p
                WHERE r.name = :role_name AND p.code = 'labels.view'
                AND NOT EXISTS (
                    SELECT 1 FROM {SCHEMA}.role_permissions rp
                    WHERE rp.role_id = r.id AND rp.permission_id = p.id
                )
            """),
            {"role_name": role_name},
        )

    for role_name in PRINT_ROLES:
        bind.execute(
            sa.text(f"""
                INSERT INTO {SCHEMA}.role_permissions (role_id, permission_id)
                SELECT r.id, p.id
                FROM {SCHEMA}.roles r
                CROSS JOIN {SCHEMA}.permissions p
                WHERE r.name = :role_name AND p.code = 'labels.print'
                AND NOT EXISTS (
                    SELECT 1 FROM {SCHEMA}.role_permissions rp
                    WHERE rp.role_id = r.id AND rp.permission_id = p.id
                )
            """),
            {"role_name": role_name},
        )

    for role_name in ADMIN_ROLES:
        for perm_code in ("labels.manage_colors", "labels.manage_templates"):
            bind.execute(
                sa.text(f"""
                    INSERT INTO {SCHEMA}.role_permissions (role_id, permission_id)
                    SELECT r.id, p.id
                    FROM {SCHEMA}.roles r
                    CROSS JOIN {SCHEMA}.permissions p
                    WHERE r.name = :role_name AND p.code = :perm_code
                    AND NOT EXISTS (
                        SELECT 1 FROM {SCHEMA}.role_permissions rp
                        WHERE rp.role_id = r.id AND rp.permission_id = p.id
                    )
                """),
                {"role_name": role_name, "perm_code": perm_code},
            )


def downgrade() -> None:
    bind = op.get_bind()

    for perm_code in (
        "labels.view",
        "labels.print",
        "labels.manage_colors",
        "labels.manage_templates",
    ):
        bind.execute(
            sa.text(f"""
                DELETE FROM {SCHEMA}.role_permissions rp
                USING {SCHEMA}.permissions p
                WHERE rp.permission_id = p.id AND p.code = :perm_code
            """),
            {"perm_code": perm_code},
        )
        bind.execute(
            sa.text(f"""
                DELETE FROM {SCHEMA}.permissions WHERE code = :perm_code
            """),
            {"perm_code": perm_code},
        )

    op.drop_index(
        "uq_label_color_rules_enabled_code",
        table_name="label_color_rules",
        schema=SCHEMA,
    )
    op.drop_table("label_color_rules", schema=SCHEMA)
    op.drop_table("label_templates", schema=SCHEMA)
    op.drop_table("label_color_groups", schema=SCHEMA)