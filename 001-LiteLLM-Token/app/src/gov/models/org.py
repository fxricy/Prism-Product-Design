"""组织：部门树与人员档案（人员不是登录账号）。"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import Boolean, DateTime, ForeignKey, Numeric, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from gov.models.base import Base, Timestamps, UUIDPk


class Department(Base, UUIDPk, Timestamps):
    __tablename__ = "departments"

    code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    parent_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("departments.id"), nullable=True)
    path: Mapped[str] = mapped_column(Text, nullable=False, default="/")
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")
    budget_unit: Mapped[str] = mapped_column(String(16), nullable=False, default="token")
    monthly_budget: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, default=Decimal(0))
    budget_used: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, default=Decimal(0))
    period: Mapped[str] = mapped_column(String(7), nullable=False, default="")
    remark: Mapped[str | None] = mapped_column(Text, nullable=True)


class Member(Base, UUIDPk, Timestamps):
    __tablename__ = "members"

    employee_no: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    dept_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("departments.id"), nullable=False, index=True)
    account_id: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")
    departed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    risk_flag: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    remark: Mapped[str | None] = mapped_column(Text, nullable=True)
