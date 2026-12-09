from __future__ import annotations

import re
import uuid
from decimal import Decimal
from typing import Any

from sqlalchemy.orm import Session

from app.models.identity import AuditLog
from app.models.labels import LabelColorGroup, LabelColorRule, LabelTemplate

_HEX_COLOR = re.compile(r"^#[0-9A-Fa-f]{6}$")

_ALLOWED_PAPER = frozenset({"A4", "Letter", "Legal", "A5"})
_ALLOWED_ORIENTATION = frozenset({"portrait", "landscape"})
_ALLOWED_ALIGN = frozenset({"center", "start"})
_ALLOWED_FONT_FAMILIES = frozenset(
    {
        'Georgia, "Times New Roman", serif',
        '"Times New Roman", Times, serif',
        '"Playfair Display", Georgia, serif',
        "Arial, Helvetica, sans-serif",
    },
)


class LabelConfigError(Exception):
    def __init__(self, status_code: int, code: str, message: str) -> None:
        self.status_code = status_code
        self.code = code
        self.message = message
        super().__init__(message)


def legend_payload(db: Session) -> list[dict[str, Any]]:
    groups_by_id = {group.id: group for group in db.query(LabelColorGroup).all()}
    rules = (
        db.query(LabelColorRule)
        .order_by(LabelColorRule.sort_order)
        .all()
    )
    rules.sort(
        key=lambda rule: (
            groups_by_id[rule.group_id].sort_order,
            rule.sort_order,
        ),
    )
    payload: list[dict[str, Any]] = []
    for rule in rules:
        group = groups_by_id[rule.group_id]
        payload.append(
            {
                "id": str(rule.id),
                "group": group.code,
                "group_name": group.name,
                "code": rule.code,
                "display_name": rule.display_name,
                "color": rule.color,
                "enabled": rule.enabled,
            },
        )
    return payload


def _numeric(value: Any) -> float:
    if isinstance(value, Decimal):
        return float(value)
    return float(value)


def template_payload(db: Session) -> dict[str, Any]:
    template = db.query(LabelTemplate).one()
    return {
        "paper": template.paper,
        "orientation": template.orientation,
        "columns": template.columns,
        "rows": template.rows,
        "sticker_width_mm": _numeric(template.sticker_width_mm),
        "sticker_height_mm": _numeric(template.sticker_height_mm),
        "upper_height_mm": _numeric(template.upper_height_mm),
        "horizontal_align": template.horizontal_align,
        "vertical_align": template.vertical_align,
        "margin_left_mm": _numeric(template.margin_left_mm),
        "margin_top_mm": _numeric(template.margin_top_mm),
        "offset_x_mm": _numeric(template.offset_x_mm),
        "offset_y_mm": _numeric(template.offset_y_mm),
        "font_family": template.font_family,
        "max_font_pt": _numeric(template.max_font_pt),
        "line_height": _numeric(template.line_height),
        "border_mm": _numeric(template.border_mm),
        "show_collection": template.show_collection,
        "show_year": template.show_year,
    }


def replace_rules(
    db: Session,
    user_id: uuid.UUID,
    rules: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    groups = {group.code: group for group in db.query(LabelColorGroup).all()}
    enabled_folds: list[str] = []

    rows: list[LabelColorRule] = []
    for index, rule in enumerate(rules):
        group_code = rule.get("group")
        group = groups.get(group_code)
        if group is None:
            raise LabelConfigError(422, "invalid_color", "Choose a legend group.")

        color = rule.get("color", "")
        if not isinstance(color, str) or not _HEX_COLOR.match(color):
            raise LabelConfigError(422, "invalid_color", "Choose a hex color.")
        normalized_color = f"#{color[1:].upper()}"

        code = (rule.get("code") or "").strip()
        if code == "":
            raise LabelConfigError(
                422,
                "duplicate_code",
                "Every mapping needs a code.",
            )

        enabled = bool(rule.get("enabled", False))
        if enabled:
            folded = code.casefold()
            if folded in enabled_folds:
                raise LabelConfigError(
                    422,
                    "duplicate_code",
                    "Each enabled code maps to one color.",
                )
            enabled_folds.append(folded)

        rule_id = rule.get("id")
        if rule_id is None:
            parsed_id = uuid.uuid4()
        else:
            parsed_id = rule_id if isinstance(rule_id, uuid.UUID) else uuid.UUID(str(rule_id))

        display_name = str(rule.get("display_name") or code)
        rows.append(
            LabelColorRule(
                id=parsed_id,
                group_id=group.id,
                code=code,
                display_name=display_name,
                color=normalized_color,
                enabled=enabled,
                sort_order=index,
            ),
        )

    db.query(LabelColorRule).delete()
    db.add_all(rows)
    enabled_codes = [row.code for row in rows if row.enabled]
    db.add(
        AuditLog(
            user_id=user_id,
            action="labels.colors.update",
            module="labels",
            entity_type="label_colors",
            entity_id=None,
            details={"enabled_codes": enabled_codes},
        ),
    )
    db.flush()
    return legend_payload(db)


def _invalid_template() -> LabelConfigError:
    return LabelConfigError(
        422,
        "invalid_template",
        "That layout value is out of range.",
    )


def _in_range(value: float, low: float, high: float) -> bool:
    return low <= value <= high


def replace_template(
    db: Session,
    user_id: uuid.UUID,
    values: dict[str, Any],
) -> dict[str, Any]:
    paper = values.get("paper")
    if paper not in _ALLOWED_PAPER:
        raise _invalid_template()

    orientation = values.get("orientation")
    if orientation not in _ALLOWED_ORIENTATION:
        raise _invalid_template()

    try:
        columns = int(values["columns"])
        rows_count = int(values["rows"])
    except (KeyError, TypeError, ValueError):
        raise _invalid_template() from None
    if not _in_range(columns, 1, 12) or not _in_range(rows_count, 1, 12):
        raise _invalid_template()

    try:
        sticker_width = float(values["sticker_width_mm"])
        sticker_height = float(values["sticker_height_mm"])
        upper_height = float(values["upper_height_mm"])
        margin_left = float(values["margin_left_mm"])
        margin_top = float(values["margin_top_mm"])
        offset_x = float(values["offset_x_mm"])
        offset_y = float(values["offset_y_mm"])
        max_font = float(values["max_font_pt"])
        line_height = float(values["line_height"])
        border = float(values["border_mm"])
    except (KeyError, TypeError, ValueError):
        raise _invalid_template() from None

    if not _in_range(sticker_width, 10, 150):
        raise _invalid_template()
    if not _in_range(sticker_height, 10, 200):
        raise _invalid_template()
    if not _in_range(upper_height, 5, 190):
        raise _invalid_template()
    if not _in_range(margin_left, 0, 100) or not _in_range(margin_top, 0, 100):
        raise _invalid_template()
    if not _in_range(offset_x, -10, 10) or not _in_range(offset_y, -10, 10):
        raise _invalid_template()
    if not _in_range(max_font, 5, 40):
        raise _invalid_template()
    if not _in_range(line_height, 0.8, 2):
        raise _invalid_template()
    if not _in_range(border, 0.1, 1.5):
        raise _invalid_template()

    horizontal_align = values.get("horizontal_align")
    vertical_align = values.get("vertical_align")
    if horizontal_align not in _ALLOWED_ALIGN or vertical_align not in _ALLOWED_ALIGN:
        raise _invalid_template()

    font_family = values.get("font_family")
    if font_family not in _ALLOWED_FONT_FAMILIES:
        raise _invalid_template()

    show_collection = bool(values.get("show_collection", False))
    show_year = bool(values.get("show_year", False))

    template = db.query(LabelTemplate).one()
    template.paper = str(paper)
    template.orientation = str(orientation)
    template.columns = columns
    template.rows = rows_count
    template.sticker_width_mm = sticker_width
    template.sticker_height_mm = sticker_height
    template.upper_height_mm = upper_height
    template.horizontal_align = str(horizontal_align)
    template.vertical_align = str(vertical_align)
    template.margin_left_mm = margin_left
    template.margin_top_mm = margin_top
    template.offset_x_mm = offset_x
    template.offset_y_mm = offset_y
    template.font_family = str(font_family)
    template.max_font_pt = max_font
    template.line_height = line_height
    template.border_mm = border
    template.show_collection = show_collection
    template.show_year = show_year

    saved = template_payload(db)
    db.add(
        AuditLog(
            user_id=user_id,
            action="labels.template.update",
            module="labels",
            entity_type="label_template",
            entity_id=str(template.id),
            details=saved,
        ),
    )
    db.flush()
    return saved