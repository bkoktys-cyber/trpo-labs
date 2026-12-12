"""Хэширование паролей (bcrypt) и доступ к текущей учётной записи."""

import bcrypt
from fastapi import Request

from app.errors import ApiError


def _bytes(password: str) -> bytes:
    # bcrypt учитывает только первые 72 байта пароля
    return password.encode("utf-8")[:72]


def hash_password(password: str) -> str:
    return bcrypt.hashpw(_bytes(password), bcrypt.gensalt(rounds=12)).decode("ascii")


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(_bytes(password), password_hash.encode("ascii"))
    except ValueError:
        return False


def current_account(request: Request) -> dict:
    """Учётная запись, проверенная AccessControlMiddleware."""
    account = getattr(request.state, "account", None)
    if account is None:  # защита на случай, если маршрут не описан в таблице правил
        raise ApiError(401, "UNAUTHORIZED", "Требуется вход в учётную запись.")
    return account


def optional_account(request: Request) -> dict | None:
    return getattr(request.state, "account", None)
