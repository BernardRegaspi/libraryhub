from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.models.academic import (
    AcademicDepartment,
    AcademicGradeLevel,
    AcademicLevel,
    AcademicProgram,
    AcademicProgramYear,
    AcademicStrand,
)
from app.models.identity import AuditLog
from app.schemas.academic import AcademicSelection, AcademicWrite

_SCHOOL_LEVELS = frozenset({"PRESCHOOL", "GRADE", "JHS", "SHS"})
_DEGREE_LEVELS = frozenset({"COLLEGE", "GRADUATE"})
_CAREGIVING_CODE = "CAREGIVING-II"


class AcademicError(Exception):
    def __init__(self, status_code: int, code: str, message: str) -> None:
        self.status_code = status_code
        self.code = code
        self.message = message
        super().__init__(message)


def _invalid_academic() -> AcademicError:
    return AcademicError(
        422,
        "invalid_academic",
        "That academic selection is not valid.",
    )


_NOT_FOUND = AcademicError(404, "not_found", "That program was not found.")


def _row(code: str, name: str) -> dict[str, str]:
    return {"code": code, "name": name}


def catalog_options(
    db: Session,
    *,
    level_code: str | None = None,
    department_code: str | None = None,
    program_code: str | None = None,
) -> dict[str, Any]:
    levels = (
        db.query(AcademicLevel)
        .order_by(AcademicLevel.sort_order)
        .all()
    )
    payload: dict[str, Any] = {
        "levels": [_row(level.code, level.name) for level in levels],
    }

    level_row: AcademicLevel | None = None
    if level_code:
        level_row = db.query(AcademicLevel).filter_by(code=level_code).one_or_none()
        payload["departments"] = []
        payload["grades"] = []
        payload["strands"] = []
        if level_row is not None:
            departments = (
                db.query(AcademicDepartment)
                .filter_by(level_id=level_row.id)
                .order_by(AcademicDepartment.code)
                .all()
            )
            payload["departments"] = [
                _row(dept.code, dept.name) for dept in departments
            ]
            if level_row.code in _SCHOOL_LEVELS:
                grades = (
                    db.query(AcademicGradeLevel)
                    .filter_by(level_id=level_row.id)
                    .order_by(AcademicGradeLevel.sort_order)
                    .all()
                )
                payload["grades"] = [_row(grade.code, grade.name) for grade in grades]
            if level_row.code == "SHS":
                strands = (
                    db.query(AcademicStrand)
                    .order_by(AcademicStrand.code)
                    .all()
                )
                payload["strands"] = [_row(strand.code, strand.name) for strand in strands]

    payload["programs"] = []
    payload["years"] = []

    department_row: AcademicDepartment | None = None
    if department_code:
        department_row = (
            db.query(AcademicDepartment).filter_by(code=department_code).one_or_none()
        )
        if department_row is not None:
            programs = (
                db.query(AcademicProgram)
                .filter_by(department_id=department_row.id)
                .order_by(AcademicProgram.code)
                .all()
            )
            payload["programs"] = [
                _row(program.code, program.name) for program in programs
            ]

    college_level = level_row is not None and level_row.code == "COLLEGE"
    if not college_level and department_row is not None:
        department_level = db.get(AcademicLevel, department_row.level_id)
        college_level = department_level is not None and department_level.code == "COLLEGE"
    if college_level:
        caregiving = (
            db.query(AcademicProgram)
            .filter_by(code=_CAREGIVING_CODE)
            .one_or_none()
        )
        if (
            caregiving is not None
            and caregiving.department_id is None
            and not any(row["code"] == _CAREGIVING_CODE for row in payload["programs"])
        ):
            payload["programs"].append(_row(caregiving.code, caregiving.name))
            payload["programs"].sort(key=lambda row: row["code"])

    if program_code:
        program = db.query(AcademicProgram).filter_by(code=program_code).one_or_none()
        if program is not None:
            years = (
                db.query(AcademicProgramYear.year_level)
                .filter_by(program_id=program.id)
                .order_by(AcademicProgramYear.year_level)
                .all()
            )
            payload["years"] = [row[0] for row in years]

    return payload


def _level_by_code(db: Session, code: str) -> AcademicLevel:
    level = db.query(AcademicLevel).filter_by(code=code).one_or_none()
    if level is None:
        raise _invalid_academic()
    return level


def _department_for_level(
    db: Session,
    level: AcademicLevel,
    department_code: str | None,
) -> AcademicDepartment | None:
    if department_code is None:
        return None
    department = (
        db.query(AcademicDepartment).filter_by(code=department_code).one_or_none()
    )
    if department is None or department.level_id != level.id:
        raise _invalid_academic()
    return department


def _program_for_department(
    db: Session,
    program_code: str,
    department: AcademicDepartment | None,
    level: AcademicLevel,
) -> AcademicProgram:
    program = db.query(AcademicProgram).filter_by(code=program_code).one_or_none()
    if program is None or program.level_id != level.id:
        raise _invalid_academic()
    if program.department_id is None:
        if program.code != "CAREGIVING-II":
            raise _invalid_academic()
        return program
    if department is None or program.department_id != department.id:
        raise _invalid_academic()
    return program


def _allowed_years(db: Session, program_id: uuid.UUID) -> set[int]:
    rows = (
        db.query(AcademicProgramYear.year_level)
        .filter_by(program_id=program_id)
        .all()
    )
    return {row[0] for row in rows}


def validate_academic_selection(db: Session, payload: AcademicWrite) -> AcademicSelection:
    fields_set = payload.model_fields_set
    if not fields_set:
        raise _invalid_academic()

    level_code = payload.educational_level
    if level_code is None:
        raise _invalid_academic()
    level = _level_by_code(db, level_code)

    department = _department_for_level(db, level, payload.department)

    if level.code in _SCHOOL_LEVELS:
        if payload.course_code is not None:
            raise _invalid_academic()
        if payload.year_level is not None:
            raise _invalid_academic()
        if payload.grade_level is None:
            raise _invalid_academic()
        grade = (
            db.query(AcademicGradeLevel)
            .filter_by(level_id=level.id, code=payload.grade_level)
            .one_or_none()
        )
        if grade is None:
            raise _invalid_academic()
        strand_code: str | None = None
        if level.code == "SHS":
            if payload.strand is None:
                raise _invalid_academic()
            strand = (
                db.query(AcademicStrand).filter_by(code=payload.strand).one_or_none()
            )
            if strand is None:
                raise _invalid_academic()
            strand_code = strand.code
        elif payload.strand is not None:
            raise _invalid_academic()
        return AcademicSelection(
            level_code=level.code,
            level_name=level.name,
            department_code=department.code if department else None,
            department_name=department.name if department else None,
            grade_level=grade.code,
            strand=strand_code,
            academic_year=payload.academic_year,
        )

    if level.code in _DEGREE_LEVELS:
        if payload.grade_level is not None or payload.strand is not None:
            raise _invalid_academic()
        if payload.course_code is None or payload.year_level is None:
            raise _invalid_academic()
        program = _program_for_department(db, payload.course_code, department, level)
        allowed = _allowed_years(db, program.id)
        if payload.year_level not in allowed:
            raise _invalid_academic()
        dept: AcademicDepartment | None = None
        if program.department_id is not None:
            dept = db.get(AcademicDepartment, program.department_id)
        return AcademicSelection(
            level_code=level.code,
            level_name=level.name,
            department_code=dept.code if dept else None,
            department_name=dept.name if dept else None,
            course_code=program.code,
            course_name=program.name,
            year_level=payload.year_level,
            academic_year=payload.academic_year,
        )

    raise _invalid_academic()


def _validate_program_department(
    db: Session,
    program: AcademicProgram,
    department_code: str | None,
) -> AcademicDepartment | None:
    level = db.get(AcademicLevel, program.level_id)
    if level is None:
        raise _invalid_academic()
    if level.code not in _DEGREE_LEVELS:
        raise _invalid_academic()

    if department_code is None:
        if program.department_id is not None:
            raise _invalid_academic()
        return None

    department = (
        db.query(AcademicDepartment).filter_by(code=department_code).one_or_none()
    )
    if department is None or department.level_id != level.id:
        raise _invalid_academic()
    if level.code == "COLLEGE" and department.code == "GRAD":
        raise _invalid_academic()
    if level.code == "GRADUATE" and department.code != "GRAD":
        raise _invalid_academic()
    if program.department_id is not None and program.department_id != department.id:
        raise _invalid_academic()
    return department


def _validate_years(years: list[int]) -> list[int]:
    if not years:
        raise _invalid_academic()
    cleaned = sorted({year for year in years if isinstance(year, int)})
    if not cleaned or any(year < 1 for year in cleaned):
        raise _invalid_academic()
    if len(cleaned) != len(years):
        raise _invalid_academic()
    return cleaned


def update_program(
    db: Session,
    program_code: str,
    department_code: str | None,
    years: list[int],
    user_id: uuid.UUID,
) -> dict[str, Any]:
    program = db.query(AcademicProgram).filter_by(code=program_code).one_or_none()
    if program is None:
        raise _NOT_FOUND

    department = _validate_program_department(db, program, department_code)
    allowed_years = _validate_years(years)

    program.department_id = department.id if department else None
    db.query(AcademicProgramYear).filter_by(program_id=program.id).delete()
    db.add_all(
        [
            AcademicProgramYear(program_id=program.id, year_level=year)
            for year in allowed_years
        ],
    )
    db.add(
        AuditLog(
            user_id=user_id,
            action="academic.program.update",
            module="patrons",
            entity_type="academic_program",
            entity_id=program.code,
            details={
                "department_code": department.code if department else None,
                "years": allowed_years,
            },
        ),
    )
    db.commit()

    return {
        "code": program.code,
        "name": program.name,
        "department_code": department.code if department else None,
        "department_name": department.name if department else None,
        "years": allowed_years,
    }