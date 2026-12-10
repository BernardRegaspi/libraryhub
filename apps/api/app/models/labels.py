import uuid
from decimal import Decimal

from sqlalchemy import Boolean, ForeignKey, Index, Integer, Numeric, String, func, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base

_SCHEMA = "libraryhub"


class LabelColorGroup(Base):
    __tablename__ = "label_color_groups"
    __table_args__ = ({"schema": _SCHEMA},)

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        server_default=text("gen_random_uuid()"),
    )
    code: Mapped[str] = mapped_column(String(32), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False)


class LabelColorRule(Base):
    __tablename__ = "label_color_rules"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        server_default=text("gen_random_uuid()"),
    )
    group_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(f"{_SCHEMA}.label_color_groups.id"),
        nullable=False,
    )
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    display_name: Mapped[str] = mapped_column(String(64), nullable=False)
    color: Mapped[str] = mapped_column(String(7), nullable=False)
    enabled: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        server_default=text("true"),
    )
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False)

    __table_args__ = (
        Index(
            "uq_label_color_rules_enabled_code",
            func.lower(code),
            unique=True,
            postgresql_where=text("enabled"),
        ),
        {"schema": _SCHEMA},
    )


class LabelTemplate(Base):
    __tablename__ = "label_templates"
    __table_args__ = ({"schema": _SCHEMA},)

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        server_default=text("gen_random_uuid()"),
    )
    paper: Mapped[str] = mapped_column(String(16), nullable=False)
    orientation: Mapped[str] = mapped_column(String(16), nullable=False)
    columns: Mapped[int] = mapped_column(Integer, nullable=False)
    rows: Mapped[int] = mapped_column(Integer, nullable=False)
    sticker_width_mm: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False)
    sticker_height_mm: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False)
    upper_height_mm: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False)
    horizontal_align: Mapped[str] = mapped_column(String(16), nullable=False)
    vertical_align: Mapped[str] = mapped_column(String(16), nullable=False)
    margin_left_mm: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False)
    margin_top_mm: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False)
    offset_x_mm: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False)
    offset_y_mm: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False)
    font_family: Mapped[str] = mapped_column(String(255), nullable=False)
    max_font_pt: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False)
    line_height: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False)
    border_mm: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False)
    show_collection: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        server_default=text("true"),
    )
    show_year: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        server_default=text("true"),
    )