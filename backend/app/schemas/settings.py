from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class NotificationRuleUpdate(BaseModel):
    event_type: str | None = Field(default=None, pattern="^(price_changed|availability_changed|product_changed|source_failure|source_recovered|new_product|all)$")
    threshold: Decimal | None = Field(default=None, ge=0, max_digits=10, decimal_places=4)
    threshold_unit: str | None = Field(default=None, pattern="^(percent|amount)$")
    direction: str | None = Field(default=None, pattern="^(either|increase|decrease)$")
    source_ids: list[str] | None = Field(default=None, max_length=100)
    product_ids: list[str] | None = Field(default=None, max_length=500)
    fields: list[str] | None = Field(default=None, min_length=1, max_length=30)
    min_price: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=2)
    max_price: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=2)
    currency: str | None = Field(default=None, min_length=3, max_length=8)
    check_interval_minutes: int | None = Field(default=None, ge=5, le=10080)
    min_severity: str | None = Field(default=None, pattern="^(low|medium|high|critical)$")
    channel: str | None = Field(default=None, pattern="^(in_app|telegram|both)$")
    is_enabled: bool | None = None


class TelegramSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    chat_id: str | None = Field(default=None, pattern=r"^[1-9][0-9]{0,19}$")

    @field_validator("chat_id", mode="before")
    @classmethod
    def clean_chat_id(cls, value):
        return (value.strip() or None) if isinstance(value, str) else value
