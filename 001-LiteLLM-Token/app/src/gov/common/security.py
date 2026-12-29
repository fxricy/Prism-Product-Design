"""口令、私钥摘要与上游凭据加解密。"""

from __future__ import annotations

import base64
import hashlib
import os

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from gov.common.config import get_settings

_hasher = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=1)


def sha256_hex(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, hashed: str) -> bool:
    try:
        return _hasher.verify(hashed, password)
    except VerifyMismatchError:
        return False
    except Exception:  # noqa: BLE001 - 哈希损坏按失败处理
        return False


def password_strength_error(password: str) -> str | None:
    """≥12 位且含三类字符（架构 15）。"""
    if len(password) < 12:
        return "密码至少 12 位"
    classes = sum(
        [
            any(c.islower() for c in password),
            any(c.isupper() for c in password),
            any(c.isdigit() for c in password),
            any(not c.isalnum() for c in password),
        ]
    )
    if classes < 3:
        return "密码需包含大小写字母、数字、符号中的至少三类"
    return None


def _kek() -> bytes:
    settings = get_settings()
    raw = settings.kek or ""
    raw = raw.strip()
    if raw:
        try:
            if len(raw) == 64:
                return bytes.fromhex(raw)
            return base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4))
        except Exception:  # noqa: BLE001 - 非法 KEK 退回派生
            pass
    return hashlib.sha256(settings.secret_key.encode()).digest()


def encrypt_secret(plaintext: str, aad: str) -> str:
    aes = AESGCM(_kek())
    nonce = os.urandom(12)
    ct = aes.encrypt(nonce, plaintext.encode(), aad.encode())
    return "v1:" + base64.urlsafe_b64encode(nonce + ct).decode()


def decrypt_secret(token: str, aad: str) -> str:
    if not token.startswith("v1:"):
        raise ValueError("未知密文版本")
    blob = base64.urlsafe_b64decode(token[3:].encode())
    nonce, ct = blob[:12], blob[12:]
    return AESGCM(_kek()).decrypt(nonce, ct, aad.encode()).decode()


def secret_last4(secret: str) -> str:
    return secret[-4:]


def mask_hit(value: str) -> str:
    """命中片段脱敏：保留首 4 末 4，中间按长度归一为 *（架构 8.6）。"""
    text = value or ""
    if len(text) < 8:
        return "***"
    return text[:4] + "*" * min(len(text) - 8, 12) + text[-4:]


def csv_safe(value: object) -> str:
    """CSV 公式注入转义（架构 15）。"""
    text = "" if value is None else str(value)
    if text[:1] in ("=", "+", "-", "@"):
        return "'" + text
    return text
