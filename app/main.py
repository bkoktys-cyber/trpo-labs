"""Точка входа сервера: uvicorn app.main:app --reload

ЛР3 — POST /api/v1/palindrome (вариант 28).
ЛР4 — REST API «Прокат автомобилей» по ТЗ Кажан Н.М. (28 методов, PostgreSQL).
"""

import logging

from fastapi import FastAPI
from fastapi.openapi.utils import get_openapi
from fastapi.responses import RedirectResponse

from app.errors import install_error_handlers
from app.middleware import AccessControlMiddleware, RateLimitMiddleware
from app.routers import auth, cars, dictionaries, palindrome, rentals, staff

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

DESCRIPTION = """
REST API информационной системы **«Прокат автомобилей»** (ТЗ: Кажан Н.М., реализация: Коктыш Б.А.).

**Идентификация.** После входа (`POST /api/v1/auth/login`) клиент передаёт полученный `id` в заголовке
`X-User-Id`. Без заголовка запрос считается запросом гостя.

**Middleware.**
* `AccessControlMiddleware` — проверка учётной записи и роли по таблице «метод + маршрут → роли»:
  401 `UNAUTHORIZED`, 403 `ACCOUNT_BLOCKED`, 403 `FORBIDDEN`, 403 `ALREADY_AUTHENTICATED`.
* `RateLimitMiddleware` — не больше N запросов за окно (по умолчанию 60 за 60 с) на клиента:
  429 `TOO_MANY_REQUESTS` с заголовком `Retry-After`.

**Формат.** JSON, UTF-8. Время — ISO 8601 со смещением (+03:00), даты — ГГГГ-ММ-ДД, суммы — BYN.
Успех: `{"data": ...}`. Ошибка: `{"error": {"code", "message", "details": [{"field", "message"}]}}`.

**Учётная запись администратора:** `admin@rental.example` / `User12345!`.
"""

TAGS = [
    {"name": "Auth flow и учётная запись", "description": "Регистрация, подтверждение email, вход, восстановление пароля, профиль, удостоверение."},
    {"name": "Справочники", "description": "Статусы, марки, модели, КПП, топливо."},
    {"name": "Автомобили", "description": "Каталог, карточка, создание, редактирование, архивация."},
    {"name": "Аренды", "description": "Заявки на аренду, расчёт стоимости, смена статусов."},
    {"name": "Клиенты и операторы", "description": "Данные клиента для сотрудников, учётные записи операторов."},
    {"name": "ЛР3: вариант 28", "description": "Проверка строки на палиндром из лабораторной работы №3."},
]

app = FastAPI(title="Прокат автомобилей — REST API", version="1.0.0", description=DESCRIPTION, openapi_tags=TAGS)

install_error_handlers(app)

# Порядок важен: последним добавляется внешний слой. Сначала срабатывает 429, затем проверка прав.
app.add_middleware(AccessControlMiddleware)
app.add_middleware(RateLimitMiddleware)

for module in (auth, dictionaries, cars, rentals, staff, palindrome):
    app.include_router(module.router)


@app.api_route("/", methods=["GET", "HEAD"], include_in_schema=False)
def root() -> RedirectResponse:
    """Корень сайта (ЛР5): открытие адреса сервера сразу ведёт на документацию API."""
    return RedirectResponse(url="/docs")


def custom_openapi() -> dict:
    """OpenAPI без стандартного ответа 422: ошибки валидации у нас — 400 VALIDATION_ERROR."""
    if app.openapi_schema:
        return app.openapi_schema
    schema = get_openapi(title=app.title, version=app.version, description=app.description,
                         routes=app.routes, tags=TAGS)
    for path_item in schema.get("paths", {}).values():
        for operation in path_item.values():
            responses = operation.get("responses", {})
            responses.pop("422", None)
            for resp in responses.values():
                if resp.get("description") == "Successful Response":
                    resp["description"] = "Успешный ответ"
    comps = schema.get("components", {}).get("schemas", {})
    comps.pop("HTTPValidationError", None)
    comps.pop("ValidationError", None)
    app.openapi_schema = schema
    return schema


app.openapi = custom_openapi
