"""内容规则：规则集 / 版本 / 规则 / 词表。版本不可变，单条 enabled 可改。"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import ARRAY, Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from gov.models.base import JSONType, Base, Timestamps, UUIDPk


class Wordlist(Base, UUIDPk, Timestamps):
    __tablename__ = "wordlists"

    code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    words: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, default=list)
    raw_md: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")


class RuleSet(Base, UUIDPk, Timestamps):
    __tablename__ = "rule_sets"

    name: Mapped[str] = mapped_column(String(128), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")


class RuleVersion(Base, UUIDPk):
    __tablename__ = "rule_versions"

    rule_set_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("rule_sets.id"), nullable=False)
    version_no: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="draft")
    source_filename: Mapped[str | None] = mapped_column(String(255), nullable=True)
    file_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    raw_md: Mapped[str] = mapped_column(Text, nullable=False, default="")
    parse_report: Mapped[dict] = mapped_column(JSONType, nullable=False, default=dict)
    pass_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    fail_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    version_hash: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    created_by: Mapped[str] = mapped_column(String(64), nullable=False, default="admin")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    activated_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    activated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    previous_version_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)


class Rule(Base, UUIDPk):
    __tablename__ = "rules"
    __table_args__ = (UniqueConstraint("rule_version_id", "code", name="uq_rule_version_code"),)

    rule_version_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("rule_versions.id"), nullable=False, index=True)
    code: Mapped[str] = mapped_column(String(16), nullable=False)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    category: Mapped[str] = mapped_column(String(32), nullable=False)
    direction: Mapped[str] = mapped_column(String(8), nullable=False, default="in")
    action: Mapped[str] = mapped_column(String(8), nullable=False, default="alert")
    severity: Mapped[str] = mapped_column(String(8), nullable=False, default="medium")
    match_type: Mapped[str] = mapped_column(String(16), nullable=False, default="regex")
    pattern: Mapped[str | None] = mapped_column(Text, nullable=True)
    wordlist_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    wordlist_code: Mapped[str | None] = mapped_column(String(32), nullable=True)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    raw_snippet: Mapped[str] = mapped_column(Text, nullable=False, default="")
    line_no: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
