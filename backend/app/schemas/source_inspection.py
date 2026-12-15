from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field, HttpUrl, model_validator


class SourceInspectionRequest(BaseModel):
    url: HttpUrl | None = None
    source_id: str | None = Field(default=None, min_length=1, max_length=64)
    configuration: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def require_source_or_url(self):
        if not self.source_id and not self.url:
            raise ValueError("Provide a public source URL or an existing source ID")
        return self
