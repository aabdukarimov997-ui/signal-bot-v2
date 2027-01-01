"""Telegram Web App HMAC authentication. Never trust initDataUnsafe or browser IDs."""

import hashlib
import hmac
import json
import time
from urllib.parse import parse_qsl

from aiogram.types import User


def validate_init_data(raw: str, token: str, *, now: float | None = None, max_age: int = 3600) -> User:
    if not raw or len(raw) > 16384:
        raise ValueError("Telegram orqali qayta oching.")
    pairs = parse_qsl(raw, keep_blank_values=True, strict_parsing=True)
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError("Takrorlangan maydon.")
    received = data.pop("hash", "")
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()

    def digest(fields: dict) -> str:
        check = "\n".join(f"{key}={value}" for key, value in sorted(fields.items()))
        return hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()

    # Telegram keeps its Ed25519 `signature` field inside the HMAC data-check-string.
    # Some clients omit it or leave it outside, so accept the documented form first
    # and the legacy form without `signature` as a fallback.
    candidates = [digest(data)]
    if "signature" in data:
        candidates.append(digest({key: value for key, value in data.items() if key != "signature"}))
    if not any(hmac.compare_digest(expected, received) for expected in candidates):
        raise ValueError("Telegram imzosi noto'g'ri.")
    timestamp = int(data.get("auth_date", "0"))
    age = (time.time() if now is None else now) - timestamp
    if age < -30 or age > max_age:
        raise ValueError("Seans tugadi. Mini App'ni qayta oching.")
    try:
        raw_user = json.loads(data.get("user", "{}"))
    except json.JSONDecodeError:
        raise ValueError("Foydalanuvchi noto'g'ri.") from None
    if not isinstance(raw_user, dict):
        raise ValueError("Foydalanuvchi noto'g'ri.")
    # Telegram Web initData user objects omit `is_bot`; aiogram's User model requires it.
    raw_user.setdefault("is_bot", False)
    user = User.model_validate(raw_user)
    if user.is_bot or user.id <= 0:
        raise ValueError("Foydalanuvchi noto'g'ri.")
    return user
