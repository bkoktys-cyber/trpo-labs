"""Описание ошибок и заголовка X-User-Id для openapi.yaml."""

from typing import Annotated

from fastapi import Header

from app.schemas import ErrorResponse

ERRORS: dict[str, tuple[int, str]] = {
    "VALIDATION_ERROR": (400, "Тело запроса, путь или формат поля не прошли проверку; детали — в details."),
    "INVALID_CREDENTIALS": (401, "Email или пароль неверны."),
    "UNAUTHORIZED": (401, "Нет обязательного X-User-Id, он некорректен, запись отсутствует или вход не выполнен."),
    "ALREADY_AUTHENTICATED": (403, "Публичный Auth endpoint вызван из уже авторизованной сессии."),
    "EMAIL_NOT_CONFIRMED": (403, "Попытка входа или восстановления пароля до подтверждения email."),
    "ACCOUNT_BLOCKED": (403, "Учётная запись заблокирована."),
    "FORBIDDEN": (403, "Роль запрещена для операции или нет доступа к объекту."),
    "ACCOUNT_NOT_FOUND": (404, "Учётная запись или Оператор не найдены."),
    "CAR_NOT_FOUND": (404, "Автомобиль отсутствует или архивная карточка скрыта от клиента."),
    "RENTAL_NOT_FOUND": (404, "Заявка на аренду не найдена."),
    "BRAND_NOT_FOUND": (404, "Марка с указанным идентификатором отсутствует."),
    "EMAIL_ALREADY_EXISTS": (409, "Email уже зарегистрирован."),
    "EMAIL_ALREADY_CONFIRMED": (409, "Email ранее подтверждён."),
    "REGISTRATION_NUMBER_EXISTS": (409, "Автомобиль с таким регистрационным номером уже существует."),
    "CAR_NOT_AVAILABLE": (409, "Автомобиль в архиве, на обслуживании или занят."),
    "RENTAL_PERIOD_CONFLICT": (409, "Период пересекается с другой CONFIRMED или ACTIVE арендой."),
    "RENTAL_STATUS_CONFLICT": (409, "Недопустимый переход между статусами аренды."),
    "CAR_HAS_RENTALS": (409, "Автомобиль нельзя архивировать из-за открытой заявки или аренды."),
    "LICENSE_REQUIRED": (409, "У клиента отсутствует водительское удостоверение."),
    "LICENSE_NOT_VALID": (409, "Срок действия удостоверения не покрывает период аренды."),
    "LICENSE_NUMBER_EXISTS": (409, "Номер удостоверения принадлежит другой учётной записи."),
    "TOO_MANY_REQUESTS": (429, "Превышен лимит запросов (middleware 429); заголовок Retry-After — через сколько секунд повторить."),
    "INTERNAL_ERROR": (500, "Непредвиденная ошибка сервера."),
}


def errors(*codes: str) -> dict:
    """Блок responses для маршрута: ошибки сгруппированы по HTTP-статусу, у каждой — пример тела."""
    by_status: dict[int, list[str]] = {}
    for code in (*codes, "TOO_MANY_REQUESTS", "INTERNAL_ERROR"):
        by_status.setdefault(ERRORS[code][0], []).append(code)
    result = {}
    for status, cs in sorted(by_status.items()):
        result[status] = {
            "model": ErrorResponse,
            "description": "; ".join(f"{c} — {ERRORS[c][1].rstrip('.')}" for c in cs) + ".",
            "content": {
                "application/json": {
                    "examples": {
                        c: {"summary": c, "value": {"error": {"code": c, "message": ERRORS[c][1], "details": []}}}
                        for c in cs
                    }
                }
            },
        }
    return result


# Заголовок для документации. Саму проверку выполняет AccessControlMiddleware.
XUserId = Annotated[str, Header(alias="X-User-Id", description="Идентификатор (UUID) вошедшей учётной записи.")]
XUserIdOptional = Annotated[str | None, Header(alias="X-User-Id", description="Необязателен. Если передан — учётная запись должна существовать и быть вошедшей.")]
