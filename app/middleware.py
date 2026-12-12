"""Два middleware из задания ЛР4.

AccessControlMiddleware — проверка учётной записи и роли (401 / 403 FORBIDDEN).
RateLimitMiddleware     — ограничение частоты запросов (429 TOO_MANY_REQUESTS).

Правила доступа заданы таблицей «HTTP-метод + маршрут → допустимые роли»,
как описано в ТЗ (раздел «Как сервер проверяет права»).
"""

import re
import threading
import time
import uuid
from collections import defaultdict, deque
from dataclasses import dataclass

from starlette.concurrency import run_in_threadpool
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request

from app.config import RATE_LIMIT_REQUESTS, RATE_LIMIT_WINDOW
from app.db import connect
from app.errors import error_response

USER, OPERATOR, ADMIN = "USER", "OPERATOR", "ADMIN"
ALL_ROLES = frozenset({USER, OPERATOR, ADMIN})
STAFF = frozenset({OPERATOR, ADMIN})

# Вид доступа к маршруту
GUEST_ONLY = "guest_only"   # только Гость (Auth flow)
PUBLIC = "public"           # Гость и все роли, заголовок необязателен
PROTECTED = "protected"     # нужен вход и роль из списка


@dataclass(frozen=True)
class Rule:
    method: str
    pattern: re.Pattern
    kind: str
    roles: frozenset = ALL_ROLES
    forbidden_message: str = "Операция недоступна для вашей роли."


UUID_RE = r"[^/]+"   # формат uuid проверяет уже сам маршрут (400 VALIDATION_ERROR)
INT_RE = r"[^/]+"


def _r(method: str, path: str, kind: str, roles=ALL_ROLES, msg: str | None = None) -> Rule:
    pattern = re.compile("^" + path.replace("{uuid}", UUID_RE).replace("{int}", INT_RE) + "/?$")
    return Rule(method, pattern, kind, frozenset(roles), msg or "Операция недоступна для вашей роли.")


P = "/api/v1"
RULES: list[Rule] = [
    # Auth flow — только гость
    _r("POST", P + "/auth/register", GUEST_ONLY),
    _r("POST", P + "/auth/confirm-email", GUEST_ONLY),
    _r("POST", P + "/auth/login", GUEST_ONLY),
    _r("POST", P + "/auth/password-reset", GUEST_ONLY),
    # Своя учётная запись
    _r("POST", P + "/auth/logout", PROTECTED, ALL_ROLES),
    _r("GET", P + "/account", PROTECTED, ALL_ROLES),
    _r("PUT", P + "/account/driver-license", PROTECTED, {USER}, "Удостоверение в своём профиле сохраняет только клиент."),
    # Справочники
    _r("GET", P + "/car-statuses", PUBLIC),
    _r("GET", P + "/car-brands", PUBLIC),
    _r("GET", P + "/car-brands/{int}/models", PUBLIC),
    _r("GET", P + "/transmission-types", PUBLIC),
    _r("GET", P + "/fuel-types", PUBLIC),
    _r("GET", P + "/rental-statuses", PROTECTED, ALL_ROLES),
    # Автомобили
    _r("GET", P + "/cars", PUBLIC),
    _r("GET", P + "/cars/{uuid}", PUBLIC),
    _r("POST", P + "/cars", PROTECTED, STAFF, "Создание автомобилей доступно оператору и администратору."),
    _r("PATCH", P + "/cars/{uuid}", PROTECTED, STAFF, "Редактирование автомобилей доступно оператору и администратору."),
    _r("DELETE", P + "/cars/{uuid}", PROTECTED, {ADMIN}, "Архивация автомобилей доступна только администратору."),
    # Аренды
    _r("GET", P + "/rentals", PROTECTED, ALL_ROLES),
    _r("GET", P + "/rentals/{uuid}", PROTECTED, ALL_ROLES),
    _r("POST", P + "/rentals", PROTECTED, {USER}, "Заявку на аренду оформляет только клиент."),
    _r("POST", P + "/rentals/{uuid}/cancel", PROTECTED, {USER}, "Отменить свою заявку может только клиент."),
    _r("PATCH", P + "/rentals/{uuid}/status", PROTECTED, STAFF, "Статус аренды меняют оператор и администратор."),
    # Данные клиента
    _r("PATCH", P + "/accounts/{uuid}/contact", PROTECTED, STAFF, "Данные клиента меняют оператор и администратор."),
    # Операторы
    _r("GET", P + "/admin/operators", PROTECTED, {ADMIN}, "Управление операторами доступно только администратору."),
    _r("POST", P + "/admin/operators", PROTECTED, {ADMIN}, "Управление операторами доступно только администратору."),
    _r("GET", P + "/admin/operators/{uuid}", PROTECTED, {ADMIN}, "Управление операторами доступно только администратору."),
    _r("PATCH", P + "/admin/operators/{uuid}", PROTECTED, {ADMIN}, "Управление операторами доступно только администратору."),
]


def find_rule(method: str, path: str) -> Rule | None:
    for rule in RULES:
        if rule.method == method and rule.pattern.match(path):
            return rule
    return None


def load_account(account_id: uuid.UUID) -> dict | None:
    with connect() as conn:
        return conn.execute(
            "SELECT id, email, full_name, role, is_blocked, is_logged_in FROM accounts WHERE id = %s",
            (account_id,),
        ).fetchone()


def _unauthorized(message: str = "Требуется вход в учётную запись."):
    return error_response(401, "UNAUTHORIZED", message)


class AccessControlMiddleware(BaseHTTPMiddleware):
    """Middleware 403: определяет учётную запись по X-User-Id и проверяет роль.

    Порядок проверок (по ТЗ): формат UUID и наличие записи → 401;
    блокировка → 403 ACCOUNT_BLOCKED; флаг входа → 401; роль → 403 FORBIDDEN.
    Найденная учётная запись сохраняется в request.state.account.
    """

    async def dispatch(self, request: Request, call_next):
        request.state.account = None
        rule = find_rule(request.method, request.url.path)
        if rule is None:          # документация, ЛР3, неизвестные пути
            return await call_next(request)

        header = request.headers.get("X-User-Id")
        account = None
        bad_header = False
        if header is not None and header.strip():
            try:
                account_id = uuid.UUID(header.strip())
            except ValueError:
                bad_header = True
            else:
                account = await run_in_threadpool(load_account, account_id)
                if account is None:
                    bad_header = True

        if rule.kind == GUEST_ONLY:
            if account and account["is_logged_in"] and not account["is_blocked"]:
                return error_response(403, "ALREADY_AUTHENTICATED", "Метод доступен только неавторизованному пользователю.")
            return await call_next(request)

        if rule.kind == PUBLIC and header is None:
            return await call_next(request)

        # Заголовок передан (PUBLIC) или маршрут защищён (PROTECTED)
        if header is None or not header.strip():
            return _unauthorized()
        if bad_header:
            return _unauthorized("Некорректный X-User-Id или учётная запись не найдена.")
        if account["is_blocked"]:
            return error_response(403, "ACCOUNT_BLOCKED", "Учётная запись заблокирована.")
        if not account["is_logged_in"]:
            return _unauthorized("Вход в учётную запись не выполнен.")
        if account["role"] not in rule.roles:
            return error_response(403, "FORBIDDEN", rule.forbidden_message)

        request.state.account = account
        return await call_next(request)


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Middleware 429: не больше RATE_LIMIT_REQUESTS запросов за RATE_LIMIT_WINDOW секунд.

    Счётчик ведётся отдельно для каждого клиента: по X-User-Id, а если его нет — по IP.
    Используется «скользящее окно»: хранятся моменты последних запросов клиента.
    """

    def __init__(self, app, limit: int | None = None, window: float | None = None):
        super().__init__(app)
        self.limit = limit if limit is not None else RATE_LIMIT_REQUESTS
        self.window = window if window is not None else RATE_LIMIT_WINDOW
        self.hits: dict[str, deque] = defaultdict(deque)
        self.lock = threading.Lock()

    def client_key(self, request: Request) -> str:
        user = request.headers.get("X-User-Id")
        if user:
            return "user:" + user.strip().lower()
        host = request.client.host if request.client else "unknown"
        return "ip:" + host

    async def dispatch(self, request: Request, call_next):
        if not request.url.path.startswith("/api/"):
            return await call_next(request)

        key = self.client_key(request)
        moment = time.monotonic()
        with self.lock:
            q = self.hits[key]
            while q and moment - q[0] >= self.window:
                q.popleft()
            if len(q) >= self.limit:
                retry = max(1, int(self.window - (moment - q[0])) + 1)
                return error_response(
                    429, "TOO_MANY_REQUESTS",
                    f"Слишком много запросов. Разрешено {self.limit} за {int(self.window)} с, повторите позже.",
                    headers={"Retry-After": str(retry)},
                )
            q.append(moment)
        return await call_next(request)
