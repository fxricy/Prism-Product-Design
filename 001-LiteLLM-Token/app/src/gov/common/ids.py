"""业务编号与主键生成。"""

from __future__ import annotations

import secrets
import uuid

from gov.common.period import now


def new_uuid() -> uuid.UUID:
    return uuid.uuid4()


def request_id() -> str:
    return "REQ-" + secrets.token_hex(4).upper()


def session_id_ok(value: str | None) -> bool:
    if not value or len(value) > 64:
        return False
    allowed = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._-")
    return all(ch in allowed for ch in value)


def fingerprint_session(key_id: str, ip: str) -> str:
    import hashlib

    digest = hashlib.sha256(f"{key_id}|{ip}".encode()).hexdigest()[:16]
    return "FP-" + digest


def event_no(seq: int) -> str:
    return f"EVT-{now():%Y%m%d}-{seq:04d}"


def list_entry_no(side: str, seq: int) -> str:
    return f"L-{'B' if side == 'block' else 'W'}{seq:02d}"


def key_alias(employee_no: str, seq: int) -> str:
    return f"litellm-{employee_no.lower()}-{seq:02d}"


def api_secret() -> str:
    return "sk-gov-" + secrets.token_urlsafe(32)
