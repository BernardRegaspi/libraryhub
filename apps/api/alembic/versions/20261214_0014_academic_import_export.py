"""Academic catalog, overlay tables, and import permissions.

Revision ID: 20261214_0014
Revises: 20261214_0013
Create Date: 2026-12-14
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261214_0014"
down_revision: Union[str, Sequence[str], None] = "20261214_0013"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

SCHEMA = "libraryhub"
UUID = postgresql.UUID(as_uuid=True)

ADMIN_ROLES = ("Library Administrator", "Super Administrator")
IMPORT_VIEW_ROLES = ADMIN_ROLES + ("Auditor",)
PERMISSION_ROWS = (
    ("imports.view", "View import and export history and reports"),
    ("imports.execute", "Upload, map, validate, and confirm imports"),
    ("exports.execute", "Download academic data exports"),
)

ACADEMIC_LEVELS = (
    ("PRESCHOOL", "Pre-School", 1),
    ("GRADE", "Grade School", 2),
    ("JHS", "Junior High School", 3),
    ("SHS", "Senior High School", 4),
    ("COLLEGE", "College", 5),
    ("GRADUATE", "Graduate School", 6),
)

ACADEMIC_DEPARTMENTS = (
    ("PRESCHOOL", "Pre-School", "PRESCHOOL"),
    ("GRADE", "Grade School", "GRADE"),
    ("JHS", "Junior High School", "JHS"),
    ("SHS", "Senior High School", "SHS"),
    ("COA", "College of Accountancy", "COLLEGE"),
    ("CCJE", "College of Criminal Justice Education", "COLLEGE"),
    ("CEA", "College of Engineering and Architecture", "COLLEGE"),
    ("CHE", "College of Healthcare Education", "COLLEGE"),
    ("CIBM", "College of Information and Business Management", "COLLEGE"),
    ("CLA", "College of Liberal Arts", "COLLEGE"),
    ("CME", "College of Maritime Education", "COLLEGE"),
    ("CTE", "College of Teacher Education", "COLLEGE"),
    ("GRAD", "Graduate School", "GRADUATE"),
)

# (department_code or None, program_code, display_name, max_year)
COLLEGE_PROGRAMS = (
    ("COA", "BSA", "Bachelor of Science in Accountancy", 4),
    ("COA", "BSAIS", "Bachelor of Science in Accounting Information System", 4),
    ("COA", "BSMA", "Bachelor of Science in Management Accounting", 4),
    ("CCJE", "BSCR", "Bachelor of Science in Criminology", 4),
    ("CCJE", "BSCR-ETEEAP", "Bachelor of Science in Criminology (ETEEAP)", 4),
    ("CEA", "BSARCH", "Bachelor of Science in Architecture", 5),
    ("CEA", "BSCE", "Bachelor of Science in Civil Engineering", 5),
    ("CHE", "BSN", "Bachelor of Science in Nursing", 4),
    ("CIBM", "BSBA-BE", "Bachelor of Science in Business Administration Major in Business Economics", 4),
    ("CIBM", "BSBA-FM", "Bachelor of Science in Business Administration Major in Financial Management", 4),
    ("CIBM", "BSBA-HRM", "Bachelor of Science in Business Administration Major in Human Resource Management", 4),
    ("CIBM", "BSBA-MM", "Bachelor of Science in Business Administration Major in Marketing Management", 4),
    ("CIBM", "BSCS", "Bachelor of Science in Computer Science", 4),
    ("CIBM", "BSHM", "Bachelor of Science in Hospitality Management", 4),
    ("CIBM", "BSOA", "Bachelor of Science in Office Administration", 4),
    ("CIBM", "BSTM", "Bachelor of Science in Tourism Management", 4),
    ("CLA", "ABCOM", "Bachelor of Arts in Communication", 4),
    ("CLA", "ABEL", "Bachelor of Arts in English Language", 4),
    ("CLA", "ABPS", "Bachelor of Arts in Political Science", 4),
    ("CLA", "ABPSY", "Bachelor of Arts in Psychology", 4),
    ("CME", "BSMARE", "Bachelor of Science in Marine Engineering", 4),
    ("CME", "BSMT", "Bachelor of Science in Marine Transportation", 4),
    ("CTE", "BECED", "Bachelor of Early Childhood Education", 4),
    ("CTE", "BEED", "Bachelor of Elementary Education (Generalist)", 4),
    ("CTE", "BLIS", "Bachelor of Library and Information Science", 4),
    ("CTE", "BPED", "Bachelor of Physical Education", 4),
    ("CTE", "BSED", "Bachelor of Secondary Education", 4),
    ("CTE", "BSED-MT", "Bachelor of Secondary Education (Methods of Teaching)", 4),
    ("CTE", "BSED-ENG", "Bachelor of Secondary Education Major in English", 4),
    ("CTE", "BSED-FIL", "Bachelor of Secondary Education Major in Filipino", 4),
    ("CTE", "BSED-MATH", "Bachelor of Secondary Education Major in Mathematics", 4),
    ("CTE", "BSED-SCI", "Bachelor of Secondary Education Major in Science", 4),
    ("CTE", "BSED-SS", "Bachelor of Secondary Education Major in Social Studies", 4),
    ("CTE", "BSED-VE", "Bachelor of Secondary Education Major in Values Education", 4),
    ("CTE", "BSNED", "Bachelor of Special Needs Education", 4),
    ("CTE", "BTLED", "Bachelor of Technology and Livelihood Education (Home Economics)", 4),
    (None, "CAREGIVING-II", "Caregiving NC II", 1),
)

GRADUATE_PROGRAMS = (
    ("MAED-TLE", "Master of Arts in Education Major in TLE", 2),
    ("MAED-ENG", "Master of Arts in Education Major in English", 2),
    ("PHD-EDMGT", "Doctor of Philosophy in Education Major in Educational Management", 3),
    ("MAED-HIST", "Master of Arts in Education Major in History", 2),
    ("MAED-ADMIN", "Master of Arts in Education Major in Administration & Supervision", 2),
    ("MAED-SCI", "Master of Arts in Education Major in Science", 2),
    ("MAED-MAPEH", "Master of Arts in Education Major in MAPEH", 2),
    ("MAED-MATH", "Master of Arts in Education Major in Mathematics", 2),
    ("MAED-FIL", "Master of Arts in Education Major in Filipino", 2),
    ("MBA", "Master in Business Administration", 2),
    ("MAED-GC", "Master of Arts in Education Major in Guidance & Counseling", 2),
    ("MAED-SNED", "Master of Arts in Education Major in SNED", 2),
    ("MSCR", "Master of Science in Criminology", 2),
    ("MAN", "Master of Arts in Nursing", 2),
    ("PHD-FIL", "Doctor of Philosophy in Education Major in Filipino", 3),
    ("MAED-SPED", "Master of Arts in Education Major in SPED", 2),
    ("MAED-ALS", "Master of Arts in Education Major in ALS", 2),
    ("MAED-PS", "Master of Arts in Education Major in Preschool", 2),
)

GRADE_LEVELS_BY_LEVEL = {
    "PRESCHOOL": (
        ("Toddler", "Toddler", 1),
        ("Nursery 1", "Nursery 1", 2),
        ("Nursery 2", "Nursery 2", 3),
        ("Kindergarten", "Kindergarten", 4),
    ),
    "GRADE": tuple((f"Grade {n}", f"Grade {n}", n) for n in range(1, 7)),
    "JHS": tuple((f"Grade {n}", f"Grade {n}", n - 6) for n in range(7, 11)),
    "SHS": tuple((f"Grade {n}", f"Grade {n}", n - 10) for n in range(11, 13)),
}

STRANDS = (
    "STEM",
    "NMRC",
    "EA",
    "HUMSS",
    "GE",
    "ABM",
    "MAR",
    "HE",
    "CAH",
    "BA",
    "ICTSPT",
    "GAS",
    "SHW",
)


def _seed_catalog(bind) -> None:
    for code, name, sort_order in ACADEMIC_LEVELS:
        bind.execute(
            sa.text(
                f"""
                INSERT INTO {SCHEMA}.academic_levels (id, code, name, sort_order)
                VALUES (gen_random_uuid(), :code, :name, :sort_order)
                """
            ),
            {"code": code, "name": name, "sort_order": sort_order},
        )

    for dept_code, dept_name, level_code in ACADEMIC_DEPARTMENTS:
        bind.execute(
            sa.text(
                f"""
                INSERT INTO {SCHEMA}.academic_departments (id, code, name, level_id)
                SELECT gen_random_uuid(), :dept_code, :dept_name, l.id
                FROM {SCHEMA}.academic_levels l
                WHERE l.code = :level_code
                """
            ),
            {"dept_code": dept_code, "dept_name": dept_name, "level_code": level_code},
        )

    for dept_code, prog_code, prog_name, max_year in COLLEGE_PROGRAMS:
        if dept_code is None:
            bind.execute(
                sa.text(
                    f"""
                    INSERT INTO {SCHEMA}.academic_programs (id, code, name, level_id, department_id)
                    SELECT gen_random_uuid(), :prog_code, :prog_name, l.id, NULL
                    FROM {SCHEMA}.academic_levels l
                    WHERE l.code = 'COLLEGE'
                    """
                ),
                {"prog_code": prog_code, "prog_name": prog_name},
            )
        else:
            bind.execute(
                sa.text(
                    f"""
                    INSERT INTO {SCHEMA}.academic_programs (id, code, name, level_id, department_id)
                    SELECT gen_random_uuid(), :prog_code, :prog_name, l.id, d.id
                    FROM {SCHEMA}.academic_levels l
                    JOIN {SCHEMA}.academic_departments d ON d.code = :dept_code
                    WHERE l.code = 'COLLEGE'
                    """
                ),
                {"prog_code": prog_code, "prog_name": prog_name, "dept_code": dept_code},
            )
        for year in range(1, max_year + 1):
            bind.execute(
                sa.text(
                    f"""
                    INSERT INTO {SCHEMA}.academic_program_years (id, program_id, year_level)
                    SELECT gen_random_uuid(), p.id, :year
                    FROM {SCHEMA}.academic_programs p
                    WHERE p.code = :prog_code
                    """
                ),
                {"prog_code": prog_code, "year": year},
            )

    for prog_code, prog_name, max_year in GRADUATE_PROGRAMS:
        bind.execute(
            sa.text(
                f"""
                INSERT INTO {SCHEMA}.academic_programs (id, code, name, level_id, department_id)
                SELECT gen_random_uuid(), :prog_code, :prog_name, l.id, d.id
                FROM {SCHEMA}.academic_levels l
                JOIN {SCHEMA}.academic_departments d ON d.code = 'GRAD'
                WHERE l.code = 'GRADUATE'
                """
            ),
            {"prog_code": prog_code, "prog_name": prog_name},
        )
        for year in range(1, max_year + 1):
            bind.execute(
                sa.text(
                    f"""
                    INSERT INTO {SCHEMA}.academic_program_years (id, program_id, year_level)
                    SELECT gen_random_uuid(), p.id, :year
                    FROM {SCHEMA}.academic_programs p
                    WHERE p.code = :prog_code
                    """
                ),
                {"prog_code": prog_code, "year": year},
            )

    for level_code, grades in GRADE_LEVELS_BY_LEVEL.items():
        for gl_code, gl_name, sort_order in grades:
            bind.execute(
                sa.text(
                    f"""
                    INSERT INTO {SCHEMA}.academic_grade_levels (id, level_id, code, name, sort_order)
                    SELECT gen_random_uuid(), l.id, :gl_code, :gl_name, :sort_order
                    FROM {SCHEMA}.academic_levels l
                    WHERE l.code = :level_code
                    """
                ),
                {
                    "gl_code": gl_code,
                    "gl_name": gl_name,
                    "sort_order": sort_order,
                    "level_code": level_code,
                },
            )

    for strand_code in STRANDS:
        bind.execute(
            sa.text(
                f"""
                INSERT INTO {SCHEMA}.academic_strands (id, code, name)
                VALUES (gen_random_uuid(), :code, :name)
                """
            ),
            {"code": strand_code, "name": strand_code},
        )


def _insert_permissions(bind) -> None:
    for code, description in PERMISSION_ROWS:
        bind.execute(
            sa.text(
                f"""
                INSERT INTO {SCHEMA}.permissions (id, code, module, description)
                SELECT gen_random_uuid(), '{code}', 'imports', :description
                WHERE NOT EXISTS (
                    SELECT 1 FROM {SCHEMA}.permissions WHERE code = '{code}'
                )
                """
            ),
            {"description": description},
        )

    for role_name in IMPORT_VIEW_ROLES:
        bind.execute(
            sa.text(
                f"""
                INSERT INTO {SCHEMA}.role_permissions (role_id, permission_id)
                SELECT r.id, p.id
                FROM {SCHEMA}.roles r
                CROSS JOIN {SCHEMA}.permissions p
                WHERE r.name = :role_name AND p.code = 'imports.view'
                AND NOT EXISTS (
                    SELECT 1 FROM {SCHEMA}.role_permissions rp
                    WHERE rp.role_id = r.id AND rp.permission_id = p.id
                )
                """
            ),
            {"role_name": role_name},
        )

    for role_name in ADMIN_ROLES:
        for code in ("imports.execute", "exports.execute"):
            bind.execute(
                sa.text(
                    f"""
                    INSERT INTO {SCHEMA}.role_permissions (role_id, permission_id)
                    SELECT r.id, p.id
                    FROM {SCHEMA}.roles r
                    CROSS JOIN {SCHEMA}.permissions p
                    WHERE r.name = :role_name AND p.code = :code
                    AND NOT EXISTS (
                        SELECT 1 FROM {SCHEMA}.role_permissions rp
                        WHERE rp.role_id = r.id AND rp.permission_id = p.id
                    )
                    """
                ),
                {"role_name": role_name, "code": code},
            )


def upgrade() -> None:
    op.create_table(
        "academic_levels",
        sa.Column("id", UUID, primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("code", sa.String(32), nullable=False, unique=True),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("sort_order", sa.Integer, nullable=False),
        schema=SCHEMA,
    )

    op.create_table(
        "academic_departments",
        sa.Column("id", UUID, primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("code", sa.String(32), nullable=False, unique=True),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("level_id", UUID, nullable=False),
        sa.ForeignKeyConstraint(["level_id"], [f"{SCHEMA}.academic_levels.id"]),
        schema=SCHEMA,
    )

    op.create_table(
        "academic_programs",
        sa.Column("id", UUID, primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("code", sa.String(64), nullable=False, unique=True),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("level_id", UUID, nullable=False),
        sa.Column("department_id", UUID, nullable=True),
        sa.ForeignKeyConstraint(["level_id"], [f"{SCHEMA}.academic_levels.id"]),
        sa.ForeignKeyConstraint(["department_id"], [f"{SCHEMA}.academic_departments.id"]),
        schema=SCHEMA,
    )

    op.create_table(
        "academic_program_years",
        sa.Column("id", UUID, primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("program_id", UUID, nullable=False),
        sa.Column("year_level", sa.Integer, nullable=False),
        sa.UniqueConstraint("program_id", "year_level", name="uq_academic_program_years_program_year"),
        sa.ForeignKeyConstraint(
            ["program_id"],
            [f"{SCHEMA}.academic_programs.id"],
            ondelete="CASCADE",
        ),
        schema=SCHEMA,
    )

    op.create_table(
        "academic_grade_levels",
        sa.Column("id", UUID, primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("level_id", UUID, nullable=False),
        sa.Column("code", sa.String(64), nullable=False),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("sort_order", sa.Integer, nullable=False),
        sa.UniqueConstraint("level_id", "code", name="uq_academic_grade_levels_level_code"),
        sa.ForeignKeyConstraint(["level_id"], [f"{SCHEMA}.academic_levels.id"]),
        schema=SCHEMA,
    )

    op.create_table(
        "academic_strands",
        sa.Column("id", UUID, primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("code", sa.String(32), nullable=False, unique=True),
        sa.Column("name", sa.String(128), nullable=False),
        schema=SCHEMA,
    )

    op.create_table(
        "data_transfer_jobs",
        sa.Column("id", UUID, primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("dataset_type", sa.String(64), nullable=False),
        sa.Column("direction", sa.String(16), nullable=False),
        sa.Column("filename", sa.String(255), nullable=False),
        sa.Column("educational_level_code", sa.String(32), nullable=True),
        sa.Column("actor_user_id", UUID, nullable=True),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("column_mapping", postgresql.JSONB, nullable=True),
        sa.Column("counts", postgresql.JSONB, nullable=True),
        sa.Column("error_report_path", sa.Text, nullable=True),
        sa.Column("preview_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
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
            "status in ('preview', 'completed', 'failed', 'expired')",
            name="ck_data_transfer_jobs_status",
        ),
        sa.CheckConstraint(
            "direction in ('import', 'export')",
            name="ck_data_transfer_jobs_direction",
        ),
        sa.ForeignKeyConstraint(
            ["actor_user_id"],
            [f"{SCHEMA}.app_users.id"],
            ondelete="SET NULL",
        ),
        schema=SCHEMA,
    )

    op.create_table(
        "patron_academic_records",
        sa.Column("id", UUID, primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("koha_patron_id", sa.String(64), nullable=False, unique=True),
        sa.Column("student_number", sa.String(32), nullable=False, unique=True),
        sa.Column("level_id", UUID, nullable=False),
        sa.Column("department_id", UUID, nullable=True),
        sa.Column("program_id", UUID, nullable=True),
        sa.Column("year_level", sa.Integer, nullable=True),
        sa.Column("grade_level_id", UUID, nullable=True),
        sa.Column("strand_id", UUID, nullable=True),
        sa.Column("academic_year", sa.String(32), nullable=True),
        sa.Column("updated_by_user_id", UUID, nullable=True),
        sa.Column("updated_by_job_id", UUID, nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(["level_id"], [f"{SCHEMA}.academic_levels.id"]),
        sa.ForeignKeyConstraint(["department_id"], [f"{SCHEMA}.academic_departments.id"]),
        sa.ForeignKeyConstraint(["program_id"], [f"{SCHEMA}.academic_programs.id"]),
        sa.ForeignKeyConstraint(["grade_level_id"], [f"{SCHEMA}.academic_grade_levels.id"]),
        sa.ForeignKeyConstraint(["strand_id"], [f"{SCHEMA}.academic_strands.id"]),
        sa.ForeignKeyConstraint(
            ["updated_by_user_id"],
            [f"{SCHEMA}.app_users.id"],
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by_job_id"],
            [f"{SCHEMA}.data_transfer_jobs.id"],
            ondelete="SET NULL",
        ),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_patron_academic_records_student_number",
        "patron_academic_records",
        ["student_number"],
        schema=SCHEMA,
    )
    op.create_index(
        "ix_patron_academic_records_level_id",
        "patron_academic_records",
        ["level_id"],
        schema=SCHEMA,
    )
    op.create_index(
        "ix_patron_academic_records_department_id",
        "patron_academic_records",
        ["department_id"],
        schema=SCHEMA,
    )
    op.create_index(
        "ix_patron_academic_records_program_id",
        "patron_academic_records",
        ["program_id"],
        schema=SCHEMA,
    )
    op.create_index(
        "ix_patron_academic_records_year_level",
        "patron_academic_records",
        ["year_level"],
        schema=SCHEMA,
    )
    op.create_index(
        "ix_patron_academic_records_grade_level_id",
        "patron_academic_records",
        ["grade_level_id"],
        schema=SCHEMA,
    )
    op.create_index(
        "ix_patron_academic_records_strand_id",
        "patron_academic_records",
        ["strand_id"],
        schema=SCHEMA,
    )

    op.create_table(
        "data_transfer_job_rows",
        sa.Column("id", UUID, primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("job_id", UUID, nullable=False),
        sa.Column("row_number", sa.Integer, nullable=False),
        sa.Column("classification", sa.String(32), nullable=False),
        sa.Column("row_payload", postgresql.JSONB, nullable=True),
        sa.Column("errors", postgresql.JSONB, nullable=True),
        sa.CheckConstraint(
            "classification in ("
            "'valid', 'update', 'unchanged', 'duplicate', "
            "'invalid', 'unmatched', 'conflict'"
            ")",
            name="ck_data_transfer_job_rows_classification",
        ),
        sa.ForeignKeyConstraint(
            ["job_id"],
            [f"{SCHEMA}.data_transfer_jobs.id"],
            ondelete="CASCADE",
        ),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_data_transfer_job_rows_job_id",
        "data_transfer_job_rows",
        ["job_id"],
        schema=SCHEMA,
    )

    bind = op.get_bind()
    _seed_catalog(bind)
    _insert_permissions(bind)


def downgrade() -> None:
    bind = op.get_bind()

    for code in ("imports.view", "imports.execute", "exports.execute"):
        bind.execute(
            sa.text(
                f"""
                DELETE FROM {SCHEMA}.role_permissions rp
                USING {SCHEMA}.permissions p
                WHERE rp.permission_id = p.id AND p.code = :code
                """
            ),
            {"code": code},
        )
        bind.execute(
            sa.text(f"DELETE FROM {SCHEMA}.permissions WHERE code = :code"),
            {"code": code},
        )

    op.drop_table("data_transfer_job_rows", schema=SCHEMA)
    op.drop_table("patron_academic_records", schema=SCHEMA)
    op.drop_table("data_transfer_jobs", schema=SCHEMA)
    op.drop_table("academic_program_years", schema=SCHEMA)
    op.drop_table("academic_programs", schema=SCHEMA)
    op.drop_table("academic_grade_levels", schema=SCHEMA)
    op.drop_table("academic_strands", schema=SCHEMA)
    op.drop_table("academic_departments", schema=SCHEMA)
    op.drop_table("academic_levels", schema=SCHEMA)