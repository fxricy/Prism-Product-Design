"""管理面认证：Argon2id 口令、Cookie 会话、CSRF 双提交（架构 15）。"""

from __future__ import annotations

import secrets
from datetime import timedelta

from fastapi import Depends, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gov.common.config import get_settings
from gov.common.db import get_session
from gov.common.errors import Forbidden, Unauthenticated
from gov.common.period import now
from gov.common.security import hash_password, sha256_hex, verify_password
from gov.models import AdminSession, AdminUser

MAX_FAILED = 5
LOCK_MINUTES = 10
CSRF_EXEMPT = {"/api/admin/v1/auth/login"}


async def idle_timeout_minutes(session: AsyncSession) -> int:
    from gov.common import config_store

    try:
        value = await config_store.get_value(session, "session.idle_timeout_minutes", 30)
        return int(value or 30)
    except Exception:  # noqa: BLE001
        return 30


async def login(session: AsyncSession, username: str, password: str, ip: str, user_agent: str) -> tuple[str, str, AdminUser]:
    user = (await session.execute(select(AdminUser).where(AdminUser.username == username))).scalar_one_or_none()
    if user is None or user.status != "active":
        raise Unauthenticated("用户名或密码不正确")
    if user.locked_until and user.locked_until > now():
        raise Forbidden("连续登录失败，账号已临时锁定，请稍后再试")
    if not verify_password(password, user.password_hash):
        user.failed_attempts = (user.failed_attempts or 0) + 1
        if user.failed_attempts >= MAX_FAILED:
            user.locked_until = now() + timedelta(minutes=LOCK_MINUTES)
            user.failed_attempts = 0
        await session.flush()
        raise Unauthenticated("用户名或密码不正确")

    token = secrets.token_urlsafe(32)
    csrf = secrets.token_urlsafe(24)
    timeout = await idle_timeout_minutes(session)
    current = now()
    session.add(
        AdminSession(
            token_hash=sha256_hex(token),
            csrf_token=csrf,
            admin_id=user.id,
            created_at=current,
            last_seen_at=current,
            expires_at=current + timedelta(minutes=timeout),
            ip=ip,
            user_agent=user_agent[:300],
        )
    )
    user.failed_attempts = 0
    user.locked_until = None
    user.last_login_at = current
    await session.flush()
    return token, csrf, user


async def logout(session: AsyncSession, token: str) -> None:
    row = (
        await session.execute(select(AdminSession).where(AdminSession.token_hash == sha256_hex(token)))
    ).scalar_one_or_none()
    if row is not None:
        row.revoked_at = now()
        await session.flush()


async def change_password(session: AsyncSession, user: AdminUser, old_password: str, new_password: str) -> None:
    from gov.common.security import password_strength_error

    if not verify_password(old_password, user.password_hash):
        raise Forbidden("原密码不正确")
    error = password_strength_error(new_password)
    if error:
        raise Forbidden(error)
    user.password_hash = hash_password(new_password)
    user.must_change_password = False
    await session.flush()


async def current_admin(request: Request, session: AsyncSession = Depends(get_session)) -> AdminUser:
    token = request.cookies.get(get_settings().session_cookie_name)
    if not token:
        raise Unauthenticated()
    row = (
        await session.execute(select(AdminSession).where(AdminSession.token_hash == sha256_hex(token)))
    ).scalar_one_or_none()
    if row is None or row.revoked_at is not None or row.expires_at < now():
        raise Unauthenticated()
    admin = await session.get(AdminUser, row.admin_id)
    if admin is None or admin.status != "active":
        raise Unauthenticated()
    timeout = await idle_timeout_minutes(session)
    if (now() - row.last_seen_at).total_seconds() > timeout * 60:
        row.revoked_at = now()
        await session.flush()
        raise Unauthenticated("登录已超时，请重新登录")
    if (now() - row.last_seen_at).total_seconds() > 30:
        row.last_seen_at = now()
        row.expires_at = now() + timedelta(minutes=timeout)
        await session.flush()
    if request.method in ("POST", "PUT", "PATCH", "DELETE") and request.url.path not in CSRF_EXEMPT:
        csrf = request.headers.get("x-csrf-token")
        if not csrf or csrf != row.csrf_token:
            raise Forbidden("CSRF 校验失败，请刷新页面重试")
    request.state.admin = admin
    request.state.admin_session = row
    return admin


def csrf_of(request: Request) -> str:
    row = getattr(request.state, "admin_session", None)
    return row.csrf_token if row else ""


AdminDep = Depends(current_admin)
