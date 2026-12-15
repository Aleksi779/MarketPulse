from __future__ import annotations

import re
from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, field_validator, model_validator


SourceType = Literal["api", "html", "rss", "demo"]
Availability = Literal["in_stock", "out_of_stock", "preorder", "unknown"]
Severity = Literal["low", "medium", "high", "critical"]
EventType = Literal["price_changed", "availability_changed", "product_changed", "source_failure", "source_recovered", "new_product", "all"]
AlertField = Literal["current_price", "availability", "source_published_at", "name", "description", "brand", "category", "product_url", "image_url", "source_position", "currency", "__new_product__", "__source_status__"]


class SourceBase(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    url: HttpUrl
    source_type: SourceType
    description: str = Field(default="", max_length=2000)
    monitoring_interval: int = Field(default=60, ge=5, le=10080)
    configuration: dict[str, Any] = Field(default_factory=dict)
    is_active: bool = True

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Source name cannot be blank")
        return value

    @model_validator(mode="after")
    def validate_config(self):
        if self.source_type == "demo" and self.configuration:
            self.configuration = {k: v for k, v in self.configuration.items() if k in {"label", "scenario", "demo_items"}}
        if self.source_type in {"html", "api"}:
            pagination = self.configuration.get("pagination", {})
            if not isinstance(pagination, dict):
                raise ValueError("pagination must be an object")
            if pagination.get("enabled"):
                parameter = str(pagination.get("parameter") or pagination.get("param") or "").strip()
                if not re.fullmatch(r"[A-Za-z0-9_.~-]{1,80}", parameter):
                    raise ValueError("Pagination needs a valid query parameter, such as page")
                all_pages = pagination.get("all_pages", False)
                if not isinstance(all_pages, bool):
                    raise ValueError("pagination.all_pages must be a boolean")
                omit_first_parameter = pagination.get("omit_first_parameter", False)
                if not isinstance(omit_first_parameter, bool):
                    raise ValueError("pagination.omit_first_parameter must be a boolean")
                start = pagination.get("start", 1)
                max_pages = pagination.get("max_pages", 1)
                if isinstance(start, bool) or not isinstance(start, int) or not 0 <= start <= 1_000_000:
                    raise ValueError("pagination.start must be a whole number from 0 to 1000000")
                if isinstance(max_pages, bool) or not isinstance(max_pages, int) or not 1 <= max_pages <= 100:
                    raise ValueError("pagination.max_pages must be from 1 to 100")
        if self.source_type == "html":
            render_js = self.configuration.get("render_js", False)
            if not isinstance(render_js, bool):
                raise ValueError("render_js must be a boolean")
            selectors = self.configuration.get("selectors", {})
            if not isinstance(selectors, dict):
                raise ValueError("HTML selectors must be an object")
            if len(selectors) > 30:
                raise ValueError("At most 30 CSS selectors may be configured")
        if self.source_type == "api":
            for key in ("headers", "query_params", "field_mapping"):
                value = self.configuration.get(key, {})
                if not isinstance(value, dict) or len(value) > 40:
                    raise ValueError(f"{key} must be an object with at most 40 entries")
            timeout = self.configuration.get("timeout", 20)
            if not isinstance(timeout, (int, float)) or timeout < 3 or timeout > 60:
                raise ValueError("API timeout must be between 3 and 60 seconds")
        return self


class SourceCreate(SourceBase):
    pass


class SourceUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=160)
    url: HttpUrl | None = None
    source_type: SourceType | None = None
    description: str | None = Field(default=None, max_length=2000)
    monitoring_interval: int | None = Field(default=None, ge=5, le=10080)
    configuration: dict[str, Any] | None = None
    is_active: bool | None = None


class SourceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    name: str
    url: str
    source_type: str
    description: str
    configuration: dict[str, Any]
    monitoring_interval: int
    is_active: bool
    last_checked_at: datetime | None
    last_success_at: datetime | None
    last_execution_status: str
    next_run_at: datetime | None
    created_at: datetime


class ProductCreate(BaseModel):
    source_id: str
    name: str = Field(min_length=2, max_length=240)
    description: str = Field(default="", max_length=5000)
    brand: str = Field(default="", max_length=120)
    category: str = Field(default="", max_length=120)
    product_url: HttpUrl
    image_url: HttpUrl | None = None
    current_price: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=2)
    currency: str = Field(default="USD", min_length=3, max_length=8)
    availability: Availability = "unknown"


class ProductUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=240)
    description: str | None = Field(default=None, max_length=5000)
    brand: str | None = Field(default=None, max_length=120)
    category: str | None = Field(default=None, max_length=120)
    product_url: HttpUrl | None = None
    image_url: HttpUrl | None = None
    current_price: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=2)
    currency: str | None = Field(default=None, min_length=3, max_length=8)
    availability: Availability | None = None
    is_active: bool | None = None


class ProductResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    source_id: str
    source_name: str | None = None
    name: str
    description: str
    brand: str
    category: str
    product_url: str
    image_url: str | None
    current_price: Decimal | None
    previous_price: Decimal | None = None
    price_change_percent: Decimal | None = None
    currency: str
    availability: str
    source_published_at: datetime | None = None
    source_position: int | None = None
    is_active: bool
    is_demo: bool
    last_checked_at: datetime | None
    created_at: datetime
    updated_at: datetime


class SnapshotResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    product_id: str
    price: Decimal | None
    currency: str
    availability: str
    product_name: str
    collected_at: datetime
    is_demo: bool


class EventResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    product_id: str | None
    source_id: str | None
    product_name: str | None = None
    source_name: str | None = None
    job_id: str | None
    event_type: str
    title: str
    previous_value: Any | None
    new_value: Any | None
    percentage_change: Decimal | None
    severity: str
    ai_status: str
    ai_analysis: dict[str, Any] | None
    ai_error: str | None
    is_demo: bool
    created_at: datetime


class JobResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    source_id: str
    status: str
    started_at: datetime
    finished_at: datetime | None
    duration_ms: int | None
    http_status_code: int | None
    records_collected: int
    retries: int
    error_category: str | None
    error_message: str | None


class NotificationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    event_id: str | None
    title: str
    message: str
    channel: str
    is_read: bool
    delivery_status: str
    created_at: datetime


class RuleCreate(BaseModel):
    event_type: EventType = "price_changed"
    threshold: Decimal = Field(default=Decimal("5"), ge=0, max_digits=10, decimal_places=4)
    threshold_unit: Literal["percent", "amount"] = "percent"
    direction: Literal["either", "increase", "decrease"] = "either"
    source_ids: list[str] = Field(default_factory=list, max_length=100)
    product_ids: list[str] = Field(default_factory=list, max_length=500)
    fields: list[AlertField] = Field(default_factory=lambda: ["current_price"], min_length=1, max_length=30)
    min_price: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=2)
    max_price: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=2)
    currency: str | None = Field(default=None, min_length=3, max_length=8)
    check_interval_minutes: int = Field(default=60, ge=5, le=10080)
    min_severity: Severity = "low"
    channel: Literal["in_app", "telegram", "both"] = "in_app"
    is_enabled: bool = True

    @model_validator(mode="after")
    def validate_price_range(self):
        if self.min_price is not None and self.max_price is not None and self.min_price > self.max_price:
            raise ValueError("Minimum price cannot be greater than maximum price")
        return self


class RuleResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    event_type: str
    threshold: Decimal
    threshold_unit: str
    direction: str
    source_ids: list[str]
    product_ids: list[str]
    fields: list[str]
    min_price: Decimal | None
    max_price: Decimal | None
    currency: str | None
    check_interval_minutes: int
    next_run_at: datetime | None
    last_checked_at: datetime | None
    min_severity: str
    channel: str
    is_enabled: bool
    created_at: datetime


class ReportRequest(BaseModel):
    period_days: int = Field(default=7, ge=1, le=90)


class ReportResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    title: str
    period_start: datetime
    period_end: datetime
    content: dict[str, Any]
    data_sources: list[str]
    model: str
    is_demo: bool
    created_at: datetime


class TelegramSettings(BaseModel):
    chat_id: str | None = Field(default=None, max_length=80)


class ChangeAnalysis(BaseModel):
    summary: str = Field(min_length=1, max_length=1200)
    importance: Severity
    explanation: str = Field(min_length=1, max_length=2000)
    evidence: list[str] = Field(default_factory=list, max_length=10)
    recommendations: list[str] = Field(default_factory=list, max_length=5)


class IntelligenceReport(BaseModel):
    executive_summary: str = Field(min_length=1, max_length=3000)
    importance: Severity
    key_findings: list[ChangeAnalysis] = Field(default_factory=list, max_length=20)
    recommendations: list[str] = Field(default_factory=list, max_length=10)

