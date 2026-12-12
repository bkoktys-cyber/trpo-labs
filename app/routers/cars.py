"""Автомобили: методы 8–12."""

from decimal import Decimal
from typing import Literal
from uuid import UUID

import psycopg
from fastapi import APIRouter, Depends, Path, Query, Request
from pydantic import AwareDatetime

from app import clock
from app.db import get_db
from app.docs import XUserId, XUserIdOptional, errors
from app.errors import ApiError, conflict, not_found, validation_error
from app.logic import STATUS_SQL, available_sql, lock_car, money
from app.schemas import (
    ArchivedData, CarCard, CarCreatedData, CarCreateRequest, CarListItem, CarPatchRequest, DataResponse, Page,
    UpdatedData,
)
from app.security import current_account, optional_account

router = APIRouter(prefix="/api/v1", tags=["Автомобили"])

STAFF = {"OPERATOR", "ADMIN"}
CAR_FROM = "FROM cars c JOIN car_models m ON m.id = c.model_id JOIN car_brands b ON b.id = m.brand_id"


def _is_staff(account: dict | None) -> bool:
    return account is not None and account["role"] in STAFF


def _check_period(start_at, end_at) -> bool:
    if (start_at is None) != (end_at is None):
        missing = "endAt" if end_at is None else "startAt"
        raise validation_error(missing, "startAt и endAt передаются парой.", "Неверный период.")
    if start_at is not None and end_at <= start_at:
        raise validation_error("endAt", "Окончание должно быть позже начала.", "Неверный период.")
    return start_at is not None


def _check_code(conn, table: str, code: str | None, field: str) -> None:
    if code is not None and not conn.execute(f"SELECT 1 FROM {table} WHERE code = %s", (code,)).fetchone():
        raise validation_error(field, f"Неизвестный код {code}: допустимые значения — в справочнике {table}.")


@router.get(
    "/cars", response_model=DataResponse[Page[CarListItem]],
    summary="8. Список автомобилей",
    description="Каталог с фильтрами (условие «И») и страницами, порядок — по id. Гость и USER видят только доступные "
                "машины (сейчас или на период startAt–endAt), сотрудники — весь неархивированный парк. "
                "available относится к периоду, status — к текущему состоянию. Доступ: гость и все роли.",
    responses=errors("VALIDATION_ERROR", "UNAUTHORIZED", "ACCOUNT_BLOCKED"),
)
def list_cars(
    request: Request,
    x_user_id: XUserIdOptional = None,
    brandId: int | None = Query(None, gt=0, description="Положительный идентификатор марки."),
    modelId: int | None = Query(None, gt=0, description="Положительный идентификатор модели."),
    transmission: str | None = Query(None, description="Код из transmission_types."),
    fuelType: str | None = Query(None, description="Код из fuel_types."),
    minSeats: int | None = Query(None, ge=2, le=9, description="Минимальное число мест от 2 до 9."),
    minDailyRate: Decimal | None = Query(None, ge=0, description="Нижняя граница тарифа, BYN, включительно."),
    maxDailyRate: Decimal | None = Query(None, ge=0, description="Верхняя граница тарифа, BYN, включительно."),
    status: Literal["AVAILABLE", "RENTED", "MAINTENANCE"] | None = Query(None, description="Текущее состояние."),
    startAt: AwareDatetime | None = Query(None, description="Начало периода с часовым поясом (передаётся вместе с endAt)."),
    endAt: AwareDatetime | None = Query(None, description="Конец периода с часовым поясом (передаётся вместе с startAt)."),
    page: int = Query(1, ge=1, description="Номер страницы от 1."),
    pageSize: int = Query(20, ge=1, le=100, description="Размер страницы от 1 до 100."),
    conn: psycopg.Connection = Depends(get_db),
):
    if minDailyRate is not None and maxDailyRate is not None and minDailyRate > maxDailyRate:
        raise validation_error("maxDailyRate", "minDailyRate не может быть больше maxDailyRate.")
    has_period = _check_period(startAt, endAt)
    _check_code(conn, "transmission_types", transmission, "transmission")
    _check_code(conn, "fuel_types", fuelType, "fuelType")

    params = {"p_now": clock.now(), "p_start": startAt, "p_end": endAt, "brand": brandId, "model": modelId,
              "tr": transmission, "fuel": fuelType, "seats": minSeats, "rmin": minDailyRate, "rmax": maxDailyRate,
              "status": status, "limit": pageSize, "offset": (page - 1) * pageSize}
    avail = available_sql(has_period)
    where = ["NOT c.is_archived"]
    for cond, key in [("m.brand_id = %(brand)s", "brand"), ("c.model_id = %(model)s", "model"),
                      ("c.transmission_code = %(tr)s", "tr"), ("c.fuel_code = %(fuel)s", "fuel"),
                      ("c.seats >= %(seats)s", "seats"), ("c.daily_rate >= %(rmin)s", "rmin"),
                      ("c.daily_rate <= %(rmax)s", "rmax"), (f"({STATUS_SQL}) = %(status)s", "status")]:
        if params[key] is not None:
            where.append(cond)
    if not _is_staff(optional_account(request)):
        where.append(avail)
    where_sql = " AND ".join(where)

    total = conn.execute(f"SELECT count(*) AS n {CAR_FROM} WHERE {where_sql}", params).fetchone()["n"]
    rows = conn.execute(
        f"""SELECT c.id, b.name AS brand, m.name AS model, c.daily_rate, ({STATUS_SQL}) AS status, {avail} AS available
            {CAR_FROM} WHERE {where_sql} ORDER BY c.id LIMIT %(limit)s OFFSET %(offset)s""",
        params,
    ).fetchall()
    items = [{"id": r["id"], "brand": r["brand"], "model": r["model"], "dailyRate": money(r["daily_rate"]),
              "status": r["status"], "available": r["available"]} for r in rows]
    return {"data": {"items": items, "total": total, "page": page, "pageSize": pageSize}}


@router.get(
    "/cars/{carId}", response_model=DataResponse[CarCard], response_model_exclude_unset=True,
    summary="9. Карточка автомобиля",
    description="Характеристики и доступность (сейчас или на период startAt–endAt). Сотрудники дополнительно "
                "получают isArchived; архивную карточку может открыть только сотрудник. Доступ: гость и все роли.",
    responses=errors("VALIDATION_ERROR", "UNAUTHORIZED", "ACCOUNT_BLOCKED", "CAR_NOT_FOUND"),
)
def get_car(
    request: Request,
    carId: UUID = Path(description="Идентификатор автомобиля."),
    x_user_id: XUserIdOptional = None,
    startAt: AwareDatetime | None = Query(None, description="Начало периода с часовым поясом."),
    endAt: AwareDatetime | None = Query(None, description="Конец периода с часовым поясом."),
    conn: psycopg.Connection = Depends(get_db),
):
    has_period = _check_period(startAt, endAt)
    staff = _is_staff(optional_account(request))
    row = conn.execute(
        f"""SELECT c.*, b.name AS brand, m.name AS model, ({STATUS_SQL}) AS status, {available_sql(has_period)} AS available
            {CAR_FROM} WHERE c.id = %(id)s""",
        {"id": carId, "p_now": clock.now(), "p_start": startAt, "p_end": endAt},
    ).fetchone()
    if row is None or (row["is_archived"] and not staff):
        raise not_found("CAR_NOT_FOUND", "Автомобиль не найден.")
    data = {
        "id": row["id"], "brand": row["brand"], "model": row["model"], "year": row["year"],
        "registrationNumber": row["registration_number"], "transmission": row["transmission_code"],
        "fuelType": row["fuel_code"], "seats": row["seats"], "dailyRate": money(row["daily_rate"]),
        "status": row["status"], "available": row["available"],
    }
    if staff:
        data["isArchived"] = row["is_archived"]
    return {"data": data}


def _check_car_refs(conn, model_id=None, transmission=None, fuel=None) -> None:
    if model_id is not None and not conn.execute("SELECT 1 FROM car_models WHERE id = %s", (model_id,)).fetchone():
        raise validation_error("modelId", "Модель с таким идентификатором не найдена.")
    _check_code(conn, "transmission_types", transmission, "transmission")
    _check_code(conn, "fuel_types", fuel, "fuelType")


def _reg_taken(conn, number: str, exclude=None) -> bool:
    return conn.execute(
        "SELECT 1 FROM cars WHERE registration_number = %s AND id IS DISTINCT FROM %s", (number, exclude)
    ).fetchone() is not None


@router.post(
    "/cars", status_code=201, response_model=DataResponse[CarCreatedData],
    summary="10. Создание автомобиля",
    description="Добавляет машину по идентификатору модели и кодам справочников; марка определяется моделью. "
                "Без status машина получает AVAILABLE. Доступ: OPERATOR и ADMIN.",
    responses=errors("VALIDATION_ERROR", "UNAUTHORIZED", "ACCOUNT_BLOCKED", "FORBIDDEN", "REGISTRATION_NUMBER_EXISTS"),
)
def create_car(body: CarCreateRequest, request: Request, x_user_id: XUserId, conn: psycopg.Connection = Depends(get_db)):
    current_account(request)
    _check_car_refs(conn, body.modelId, body.transmission, body.fuelType)
    now = clock.now()
    maintenance = body.status == "MAINTENANCE"
    try:
        with conn.transaction():
            if _reg_taken(conn, body.registrationNumber):
                raise conflict("REGISTRATION_NUMBER_EXISTS", "Автомобиль с таким регистрационным номером уже существует.")
            row = conn.execute(
                """INSERT INTO cars (model_id, year, registration_number, transmission_code, fuel_code, seats,
                                     daily_rate, in_maintenance, created_at, updated_at)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id, registration_number""",
                (body.modelId, body.year, body.registrationNumber, body.transmission, body.fuelType, body.seats,
                 body.dailyRate, maintenance, now, now),
            ).fetchone()
    except psycopg.errors.UniqueViolation:
        raise conflict("REGISTRATION_NUMBER_EXISTS", "Автомобиль с таким регистрационным номером уже существует.")
    return {"data": {"id": row["id"], "registrationNumber": row["registration_number"],
                     "status": "MAINTENANCE" if maintenance else "AVAILABLE"}}


@router.patch(
    "/cars/{carId}", response_model=DataResponse[UpdatedData],
    summary="11. Редактирование автомобиля",
    description="Меняет переданные поля. Машину с открытой арендой CONFIRMED или ACTIVE нельзя перевести на "
                "обслуживание; RENTED вычисляется при выдаче и вручную не задаётся. Архивную машину изменить нельзя. "
                "Доступ: OPERATOR и ADMIN.",
    responses=errors("VALIDATION_ERROR", "UNAUTHORIZED", "ACCOUNT_BLOCKED", "FORBIDDEN", "CAR_NOT_FOUND",
                     "REGISTRATION_NUMBER_EXISTS", "CAR_NOT_AVAILABLE"),
)
def patch_car(body: CarPatchRequest, request: Request, x_user_id: XUserId,
              carId: UUID = Path(description="Идентификатор автомобиля."), conn: psycopg.Connection = Depends(get_db)):
    current_account(request)
    _check_car_refs(conn, body.modelId, body.transmission, body.fuelType)
    columns = {"modelId": "model_id", "year": "year", "registrationNumber": "registration_number",
               "transmission": "transmission_code", "fuelType": "fuel_code", "seats": "seats", "dailyRate": "daily_rate"}
    now = clock.now()
    try:
        with conn.transaction():
            car = lock_car(conn, carId)
            if car is None:
                raise not_found("CAR_NOT_FOUND", "Автомобиль не найден.")
            if car["is_archived"]:
                raise conflict("CAR_NOT_AVAILABLE", "Автомобиль находится в архиве и не редактируется.")
            if body.registrationNumber is not None and _reg_taken(conn, body.registrationNumber, exclude=carId):
                raise conflict("REGISTRATION_NUMBER_EXISTS", "Автомобиль с таким регистрационным номером уже существует.")
            sets, values = [], []
            for field, column in columns.items():
                if field in body.model_fields_set:
                    sets.append(f"{column} = %s")
                    values.append(getattr(body, field))
            if body.status is not None:
                if body.status == "MAINTENANCE" and not car["in_maintenance"]:
                    busy = conn.execute(
                        "SELECT 1 FROM rentals WHERE car_id = %s AND status IN ('CONFIRMED', 'ACTIVE') LIMIT 1", (carId,)
                    ).fetchone()
                    if busy:
                        raise conflict("CAR_NOT_AVAILABLE", "Машину с открытой арендой CONFIRMED или ACTIVE нельзя перевести на обслуживание.")
                sets.append("in_maintenance = %s")
                values.append(body.status == "MAINTENANCE")
            sets.append("updated_at = %s")
            values.append(now)
            conn.execute(f"UPDATE cars SET {', '.join(sets)} WHERE id = %s", (*values, carId))
    except psycopg.errors.UniqueViolation:
        raise conflict("REGISTRATION_NUMBER_EXISTS", "Автомобиль с таким регистрационным номером уже существует.")
    return {"data": {"id": carId, "updatedAt": clock.iso(now)}}


@router.delete(
    "/cars/{carId}", response_model=DataResponse[ArchivedData],
    summary="12. Архивация автомобиля",
    description="Логическое удаление: is_archived = true. Открытая заявка PENDING, CONFIRMED или ACTIVE препятствует "
                "архивации, история завершённых аренд сохраняется. Доступ: только ADMIN.",
    responses=errors("VALIDATION_ERROR", "UNAUTHORIZED", "ACCOUNT_BLOCKED", "FORBIDDEN", "CAR_NOT_FOUND", "CAR_HAS_RENTALS"),
)
def archive_car(request: Request, x_user_id: XUserId, carId: UUID = Path(description="Идентификатор автомобиля."),
                conn: psycopg.Connection = Depends(get_db)):
    current_account(request)
    with conn.transaction():
        car = lock_car(conn, carId)
        if car is None:
            raise not_found("CAR_NOT_FOUND", "Автомобиль не найден.")
        if not car["is_archived"]:
            open_rental = conn.execute(
                "SELECT 1 FROM rentals WHERE car_id = %s AND status IN ('PENDING', 'CONFIRMED', 'ACTIVE') LIMIT 1", (carId,)
            ).fetchone()
            if open_rental:
                raise conflict("CAR_HAS_RENTALS", "Автомобиль нельзя архивировать: есть открытая заявка или аренда.")
            conn.execute("UPDATE cars SET is_archived = true, updated_at = %s WHERE id = %s", (clock.now(), carId))
    return {"data": {"id": carId, "archived": True}}


__all__ = ["router", "ApiError"]
