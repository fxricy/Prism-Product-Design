"""运行态事实表：会话、封禁、调用明细、事件、处置时间线、名单、通知。"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import ARRAY, Boolean, DateTime, ForeignKey, Integer, Numeric, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from gov.models.base import JSONType, Base, Timestamps, UUIDPk


class Session(Base):
    __tablename__ = "sessions"

    session_id: Mapped[str] = mapped_column(String(80), primary_key=True)
    key_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    member_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    ip: Mapped[str | None] = mapped_column(String(45), nullable=True)
    fingerprint: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    first_seen: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_seen: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    request_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class SessionBan(Base, UUIDPk):
    __tablename__ = "session_bans"

    session_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    key_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    member_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active", index=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    source_event_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    created_by: Mapped[str] = mapped_column(String(64), nullable=False, default="admin")


class Call(Base):
    __tablename__ = "calls"

    request_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    key_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True, index=True)
    key_alias: Mapped[str | None] = mapped_column(String(64), nullable=True)
    member_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    dept_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True, index=True)
    model: Mapped[str | None] = mapped_column(String(64), nullable=True)
    upstream_model: Mapped[str | None] = mapped_column(String(128), nullable=True)
    prompt_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    completion_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    cached_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    estimated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    cost: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False, default=Decimal(0))
    price_version_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    price_version_no: Mapped[int | None] = mapped_column(Integer, nullable=True)
    unit_prices: Mapped[dict] = mapped_column(JSONType, nullable=False, default=dict)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="ok", index=True)
    http_status: Mapped[int] = mapped_column(Integer, nullable=False, default=200)
    dlp_action: Mapped[str] = mapped_column(String(16), nullable=False, default="pass")
    dlp_direction: Mapped[str | None] = mapped_column(String(8), nullable=True)
    dlp_rules: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, default=list)
    event_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    session_id: Mapped[str | None] = mapped_column(String(80), nullable=True, index=True)
    ip: Mapped[str | None] = mapped_column(String(45), nullable=True)
    stream: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    retries: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    latency_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    upstream_latency_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    latency_breakdown: Mapped[dict] = mapped_column(JSONType, nullable=False, default=dict)
    ledger_state: Mapped[str] = mapped_column(String(16), nullable=False, default="written")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class Event(Base, UUIDPk):
    __tablename__ = "events"

    event_no: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    source: Mapped[str] = mapped_column(String(16), nullable=False)
    rule_code: Mapped[str | None] = mapped_column(String(16), nullable=True)
    rule_name: Mapped[str | None] = mapped_column(String(64), nullable=True)
    scenario_code: Mapped[str | None] = mapped_column(String(16), nullable=True)
    scenario_name: Mapped[str | None] = mapped_column(String(64), nullable=True)
    direction: Mapped[str | None] = mapped_column(String(8), nullable=True)
    action: Mapped[str] = mapped_column(String(8), nullable=False)
    severity: Mapped[str] = mapped_column(String(8), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending", index=True)
    subject_type: Mapped[str] = mapped_column(String(16), nullable=False, default="member")
    subject_label: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    member_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    dept_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    key_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    session_id: Mapped[str | None] = mapped_column(String(80), nullable=True, index=True)
    request_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    call_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    model: Mapped[str | None] = mapped_column(String(64), nullable=True)
    ip: Mapped[str | None] = mapped_column(String(45), nullable=True)
    snippet_masked: Mapped[str | None] = mapped_column(Text, nullable=True)
    detail: Mapped[dict] = mapped_column(JSONType, nullable=False, default=dict)
    dedup_key: Mapped[str] = mapped_column(String(160), unique=True, nullable=False)
    handled_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    handled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    handle_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)


class EventAction(Base, UUIDPk):
    __tablename__ = "event_actions"

    event_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("events.id"), nullable=False, index=True)
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    actor: Mapped[str] = mapped_column(String(64), nullable=False)
    action: Mapped[str] = mapped_column(String(32), nullable=False)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    before_status: Mapped[str | None] = mapped_column(String(16), nullable=True)
    after_status: Mapped[str | None] = mapped_column(String(16), nullable=True)


class ListEntry(Base, UUIDPk, Timestamps):
    __tablename__ = "list_entries"

    entry_no: Mapped[str] = mapped_column(String(16), unique=True, nullable=False)
    side: Mapped[str] = mapped_column(String(8), nullable=False, index=True)
    object_type: Mapped[str] = mapped_column(String(16), nullable=False)
    object_value: Mapped[str] = mapped_column(String(128), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    source: Mapped[str] = mapped_column(String(16), nullable=False, default="manual")
    source_event_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")
    created_by: Mapped[str] = mapped_column(String(64), nullable=False, default="admin")


class Notification(Base, UUIDPk):
    __tablename__ = "notifications"

    event_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True, index=True)
    channel: Mapped[str] = mapped_column(String(16), nullable=False, default="inapp")
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    body: Mapped[str | None] = mapped_column(Text, nullable=True)
    severity: Mapped[str] = mapped_column(String(8), nullable=False, default="high")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
