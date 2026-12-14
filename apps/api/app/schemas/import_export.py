from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class ImportMappingIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mapping: dict[str, str] = Field(min_length=1)