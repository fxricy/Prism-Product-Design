"""模型通道、上游凭据（加密）、价目版本。"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, Numeric, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from gov.models.base import Base, Timestamps, UUIDPk


class Channel(Base, UUIDPk, Timestamps):
    __tablename__ = "channels"

    public_name: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    vendor: Mapped[str] = mapped_column(String(32), nullable=False)
    upstream_model: Mapped[str] = mapped_column(String(128), nullable=False)
    api_base: Mapped[str | None] = mapped_column(String(255), nullable=True)
    timeout_s: Mapped[int] = mapped_column(Integer, nullable=False, default=60)
    retries: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="disabled")
    model_tier: Mapped[str] = mapped_column(String(16), nullable=False, default="standard")
    last_test_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_test_ok: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    last_test_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    remark: Mapped[str | None] = mapped_column(Text, nullable=True)


class Credential(Base, UUIDPk, Timestamps):
    __tablename__ = "credentials"

    channel_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("channels.id"), nullable=False, index=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    ciphertext: Mapped[str] = mapped_column(Text, nullable=False)
    secret_last4: Mapped[str] = mapped_column(String(8), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")
    created_by: Mapped[str] = mapped_column(String(64), nullable=False, default="admin")
    rotated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class PriceVersion(Base, UUIDPk, Timestamps):
    __tablename__ = "price_versions"

    version_no: Mapped[int] = mapped_column(Integer, unique=True, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="draft")
    currency: Mapped[str] = mapped_column(String(8), nullable=False, default="CNY")
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    published_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    remark: Mapped[str | None] = mapped_column(Text, nullable=True)


class PriceItem(Base, UUIDPk):
    __tablename__ = "price_items"
    __table_args__ = (UniqueConstraint("version_id", "model", name="uq_price_item"),)

    version_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("price_versions.id"), nullable=False)
    model: Mapped[str] = mapped_column(String(64), nullable=False)
    input_per_1m: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False, default=Decimal(0))
    output_per_1m: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False, default=Decimal(0))
    cache_per_1m: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False, default=Decimal(0))
