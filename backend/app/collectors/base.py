from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, Field, HttpUrl

from app.db.models import MonitoringSource


class NormalizedRecord(BaseModel):
    product_name: str = Field(min_length=1, max_length=240)
    price: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=2)
    currency: str = Field(default="USD", min_length=3, max_length=8)
    availability: str = "unknown"
    url: HttpUrl | str
    description: str = ""
    brand: str = ""
    category: str = ""
    image_url: str | None = None
    source_date: datetime | None = None
    source_position: int | None = None


@dataclass(slots=True)
class CollectorResult:
    records: list[NormalizedRecord]
    http_status_code: int | None = None
    retries: int = 0
    source_label: str | None = None
    configuration_update: dict | None = None


class CollectionError(RuntimeError):
    def __init__(self, message: str, category: str = "collection_error", status_code: int | None = None, retries: int = 0):
        super().__init__(message)
        self.category = category
        self.status_code = status_code
        self.retries = retries


class BaseCollector(ABC):
    @abstractmethod
    async def collect(self, source: MonitoringSource) -> CollectorResult:
        """Return normalized records without persisting them."""

