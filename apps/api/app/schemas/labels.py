from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class ItemsResolveIn(BaseModel):
    item_ids: list[int] = Field(min_length=1, max_length=200)


class LabelPrintIn(BaseModel):
    sticker_count: int
    page_count: int
    paper: str
    orientation: str


class LabelTemplateIn(BaseModel):
    paper: str
    orientation: str
    columns: int
    rows: int
    sticker_width_mm: float
    sticker_height_mm: float
    upper_height_mm: float
    horizontal_align: str
    vertical_align: str
    margin_left_mm: float
    margin_top_mm: float
    offset_x_mm: float
    offset_y_mm: float
    font_family: str
    max_font_pt: float
    line_height: float
    border_mm: float
    show_collection: bool
    show_year: bool


class LabelColorRuleIn(BaseModel):
    id: str
    group: str
    group_name: str
    code: str
    display_name: str
    color: str
    enabled: bool

    def as_dict(self) -> dict[str, Any]:
        return self.model_dump()