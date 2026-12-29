"""行为规则：行为集 / 版本 / 场景 / 基线。"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import ARRAY, Boolean, Date, DateTime, ForeignKey, Integer, Numeric, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from gov.models.base import JSONType, Base, Timestamps, UUIDPk


class BehaviorSet(Base, UUIDPk, Timestamps):
    __tablename__ = "behavior_sets"

    name: Mapped[str] = mapped_column(String(128), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")


class BehaviorVersion(Base, UUIDPk):
    __tablename__ = "behavior_versions"

    behavior_set_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("behavior_sets.id"), nullable=False)
    version_no: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="draft")
    source_filename: Mapped[str | None] = mapped_column(String(255), nullable=True)
    file_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    raw_md: Mapped[str] = mapped_column(Text, nullable=False, default="")
    parse_report: Mapped[dict] = mapped_column(JSONType, nullable=False, default=dict)
    pass_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    fail_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_by: Mapped[str] = mapped_column(String(64), nullable=False, default="admin")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    activated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class BehaviorScenario(Base, UUIDPk):
    __tablename__ = "behavior_scenarios"
    __table_args__ = (UniqueConstraint("behavior_version_id", "code", name="uq_scenario_version_code"),)

    behavior_version_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("behavior_versions.id"), nullable=False, index=True
    )
    code: Mapped[str] = mapped_column(String(16), nullable=False)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    dimension: Mapped[str] = mapped_column(String(16), nullable=False)
    scope_type: Mapped[str] = mapped_column(String(16), nullable=False, default="all")
    scope_dept_ids: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, default=list)
    metric: Mapped[str] = mapped_column(String(32), nullable=False)
    threshold: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    unit: Mapped[str] = mapped_column(String(16), nullable=False, default="count")
    window: Mapped[str] = mapped_column(String(8), nullable=False, default="10m")
    consecutive: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    action: Mapped[str] = mapped_column(String(8), nullable=False, default="alert")
    severity: Mapped[str] = mapped_column(String(8), nullable=False, default="medium")
    ban_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=100)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    baseline_days: Mapped[int] = mapped_column(Integer, nullable=False, default=7)
    raw_snippet: Mapped[str] = mapped_column(Text, nullable=False, default="")
    line_no: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class MetricBaseline(Base, UUIDPk):
    __tablename__ = "metric_baselines"
    __table_args__ = (UniqueConstraint("scope_type", "scope_id", "day", name="uq_baseline"),)

    scope_type: Mapped[str] = mapped_column(String(16), nullable=False)
    scope_id: Mapped[str] = mapped_column(String(64), nullable=False)
    day: Mapped[date] = mapped_column(Date, nullable=False)
    days_7_avg: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=Decimal(0))
    days_14_avg: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=Decimal(0))
    days_30_avg: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=Decimal(0))
    sample_days: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
