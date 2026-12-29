"""私钥镜像与账期快照。私钥明文不落库，仅存 SHA-256。"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import ARRAY, DateTime, ForeignKey, Integer, Numeric, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from gov.models.base import Base, Timestamps, UUIDPk


class ApiKey(Base, UUIDPk, Timestamps):
    __tablename__ = "api_keys"

    key_alias: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    key_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    secret_last4: Mapped[str] = mapped_column(String(8), nullable=False)
    litellm_key_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    member_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("members.id"), nullable=False, index=True)
    dept_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("departments.id"), nullable=False, index=True)
    purpose: Mapped[str] = mapped_column(String(128), nullable=False)
    allowed_models: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, default=list)
    quota_unit: Mapped[str] = mapped_column(String(16), nullable=False, default="token")
    quota_limit: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, default=Decimal(0))
    quota_used: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, default=Decimal(0))
    period: Mapped[str] = mapped_column(String(7), nullable=False, default="")
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    rpm: Mapped[int] = mapped_column(Integer, nullable=False, default=60)
    tpm: Mapped[int] = mapped_column(Integer, nullable=False, default=90000)
    max_concurrency: Mapped[int] = mapped_column(Integer, nullable=False, default=4)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")
    sync_state: Mapped[str] = mapped_column(String(16), nullable=False, default="synced")
    created_by: Mapped[str] = mapped_column(String(64), nullable=False, default="admin")
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoke_reason: Mapped[str | None] = mapped_column(Text, nullable=True)


class KeyPeriod(Base, UUIDPk):
    __tablename__ = "key_periods"
    __table_args__ = (UniqueConstraint("key_id", "period", name="uq_key_period"),)

    key_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("api_keys.id"), nullable=False)
    period: Mapped[str] = mapped_column(String(7), nullable=False)
    used: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, default=Decimal(0))
    cost: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, default=Decimal(0))
    request_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
