from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.orm import Session

from app.models.academic import (
    AcademicDepartment,
    AcademicGradeLevel,
    AcademicLevel,
    AcademicProgram,
    AcademicStrand,
    PatronAcademicRecord,
)
from app.schemas.academic import AcademicSelection, AcademicWrite
from app.services.academic_catalog import AcademicError, validate_academic_selection

_CAREGIVING_CODE = "CAREGIVING-II"
_CONFLICT = AcademicError(
    409,
    "academic_conflict",
    "That student number is already linked to another patron.",
)


def _patron_key(patron_id: int) -> str:
    return str(patron_id)


def _record_to_overlay(db: Session, record: PatronAcademicRecord) -> dict[str, Any]:
    level = db.get(AcademicLevel, record.level_id)
    department = (
        db.get(AcademicDepartment, record.department_id)
        if record.department_id is not None
        else None
    )
    program = (
        db.get(AcademicProgram, record.program_id) if record.program_id is not None else None
    )
    grade = (
        db.get(AcademicGradeLevel, record.grade_level_id)
        if record.grade_level_id is not None
        else None
    )
    strand_row = (
        db.get(AcademicStrand, record.strand_id) if record.strand_id is not None else None
    )
    needs_department_review = (
        program is not None
        and program.code == _CAREGIVING_CODE
        and record.department_id is None
    )
    return {
        "student_number": record.student_number,
        "educational_level": level.code if level else None,
        "educational_level_name": level.name if level else None,
        "department": department.code if department else None,
        "department_name": department.name if department else None,
        "course_code": program.code if program else None,
        "course_name": program.name if program else None,
        "year_level": record.year_level,
        "grade_level": grade.code if grade else None,
        "strand": strand_row.code if strand_row else None,
        "academic_year": record.academic_year,
        "needs_department_review": needs_department_review,
    }


def overlay_for_patron(db: Session, patron_id: int) -> dict[str, Any] | None:
    record = (
        db.query(PatronAcademicRecord)
        .filter_by(koha_patron_id=_patron_key(patron_id))
        .one_or_none()
    )
    if record is None:
        return None
    return _record_to_overlay(db, record)


def overlays_for_patrons(db: Session, patron_ids: list[int]) -> dict[int, dict[str, Any]]:
    if not patron_ids:
        return {}
    keys = [_patron_key(patron_id) for patron_id in patron_ids]
    records = (
        db.query(PatronAcademicRecord)
        .filter(PatronAcademicRecord.koha_patron_id.in_(keys))
        .all()
    )
    return {int(record.koha_patron_id): _record_to_overlay(db, record) for record in records}


def matching_patron_ids(
    db: Session,
    *,
    academic_level: str | None = None,
    academic_department: str | None = None,
    program_code: str | None = None,
    year_or_grade: int | str | None = None,
    strand: str | None = None,
) -> list[int]:
    query = db.query(PatronAcademicRecord)

    if academic_level is not None:
        query = query.join(
            AcademicLevel,
            PatronAcademicRecord.level_id == AcademicLevel.id,
        ).filter(AcademicLevel.code == academic_level)

    if academic_department is not None:
        query = query.join(
            AcademicDepartment,
            PatronAcademicRecord.department_id == AcademicDepartment.id,
        ).filter(AcademicDepartment.code == academic_department)

    if program_code is not None:
        query = query.join(
            AcademicProgram,
            PatronAcademicRecord.program_id == AcademicProgram.id,
        ).filter(AcademicProgram.code == program_code)

    if strand is not None:
        query = query.join(
            AcademicStrand,
            PatronAcademicRecord.strand_id == AcademicStrand.id,
        ).filter(AcademicStrand.code == strand)

    if year_or_grade is not None:
        if isinstance(year_or_grade, int) or (
            isinstance(year_or_grade, str) and year_or_grade.isdigit()
        ):
            year_level = (
                year_or_grade
                if isinstance(year_or_grade, int)
                else int(year_or_grade)
            )
            query = query.filter(PatronAcademicRecord.year_level == year_level)
        else:
            query = query.join(
                AcademicGradeLevel,
                PatronAcademicRecord.grade_level_id == AcademicGradeLevel.id,
            ).filter(AcademicGradeLevel.code == year_or_grade)

    rows = query.order_by(PatronAcademicRecord.koha_patron_id).all()
    return [int(row.koha_patron_id) for row in rows]


def _ids_from_selection(db: Session, selection: AcademicSelection) -> dict[str, Any]:
    level = db.query(AcademicLevel).filter_by(code=selection.level_code).one()

    department_id: uuid.UUID | None = None
    if selection.department_code is not None:
        department = (
            db.query(AcademicDepartment).filter_by(code=selection.department_code).one()
        )
        department_id = department.id

    program_id: uuid.UUID | None = None
    if selection.course_code is not None:
        program = db.query(AcademicProgram).filter_by(code=selection.course_code).one()
        program_id = program.id

    grade_level_id: uuid.UUID | None = None
    if selection.grade_level is not None:
        grade = (
            db.query(AcademicGradeLevel)
            .filter_by(level_id=level.id, code=selection.grade_level)
            .one()
        )
        grade_level_id = grade.id

    strand_id: uuid.UUID | None = None
    if selection.strand is not None:
        strand = db.query(AcademicStrand).filter_by(code=selection.strand).one()
        strand_id = strand.id

    return {
        "level_id": level.id,
        "department_id": department_id,
        "program_id": program_id,
        "year_level": selection.year_level,
        "grade_level_id": grade_level_id,
        "strand_id": strand_id,
        "academic_year": selection.academic_year,
    }


def save_overlay(
    db: Session,
    *,
    patron_id: int,
    student_number: str,
    payload: AcademicWrite,
    user_id: uuid.UUID | None,
    job_id: uuid.UUID | None = None,
) -> dict[str, Any]:
    patron_key = _patron_key(patron_id)
    by_number = (
        db.query(PatronAcademicRecord)
        .filter_by(student_number=student_number)
        .one_or_none()
    )
    if by_number is not None and by_number.koha_patron_id != patron_key:
        raise _CONFLICT

    selection = validate_academic_selection(db, payload)
    field_ids = _ids_from_selection(db, selection)

    record = (
        db.query(PatronAcademicRecord)
        .filter_by(koha_patron_id=patron_key)
        .one_or_none()
    )
    now = datetime.now(UTC)
    if record is None:
        record = PatronAcademicRecord(
            koha_patron_id=patron_key,
            student_number=student_number,
            level_id=field_ids["level_id"],
            department_id=field_ids["department_id"],
            program_id=field_ids["program_id"],
            year_level=field_ids["year_level"],
            grade_level_id=field_ids["grade_level_id"],
            strand_id=field_ids["strand_id"],
            academic_year=field_ids["academic_year"],
            updated_by_user_id=user_id,
            updated_by_job_id=job_id,
            updated_at=now,
        )
        db.add(record)
    else:
        record.student_number = student_number
        record.level_id = field_ids["level_id"]
        record.department_id = field_ids["department_id"]
        record.program_id = field_ids["program_id"]
        record.year_level = field_ids["year_level"]
        record.grade_level_id = field_ids["grade_level_id"]
        record.strand_id = field_ids["strand_id"]
        record.academic_year = field_ids["academic_year"]
        record.updated_by_user_id = user_id
        record.updated_by_job_id = job_id
        record.updated_at = now

    db.flush()
    return _record_to_overlay(db, record)