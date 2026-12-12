"""Аренды: методы 13–17."""

from uuid import UUID

import psycopg
from fastapi import APIRouter, Depends, Path, Query, Request

from app import clock
from app.db import get_db
from app.docs import XUserId, errors
from app.errors import ApiError, conflict, not_found, validation_error
from app.logic import (
    STAFF_TRANSITIONS, check_license, check_no_overlap, ensure_car_usable, lock_car, raise_from_db, rental_days,
    rental_view, total_price, validate_period,
)
from app.schemas import (
    DataResponse, Page, RentalCard, RentalCreatedData, RentalCreateRequest, RentalListItem, RentalStatusChangedData,
    RentalStatusData, RentalStatusRequest,
)
from app.security import current_account

router = APIRouter(prefix="/api/v1", tags=["Аренды"])

STAFF = {"OPERATOR", "ADMIN"}


@router.get(
    "/rentals", response_model=DataResponse[Page[RentalListItem]],
    summary="13. Список аренд",
    description="USER получает только свои аренды, сотрудники — все. Порядок — по created_at по убыванию, затем по id. "
                "Доступ: USER, OPERATOR, ADMIN.",
    responses=errors("VALIDATION_ERROR", "UNAUTHORIZED", "ACCOUNT_BLOCKED"),
)
def list_rentals(
    request: Request, x_user_id: XUserId,
    status: str | None = Query(None, description="Код из rental_statuses."),
    page: int = Query(1, ge=1, description="Номер страницы от 1."),
    pageSize: int = Query(20, ge=1, le=100, description="Размер страницы от 1 до 100."),
    conn: psycopg.Connection = Depends(get_db),
):
    acc = current_account(request)
    if status is not None and not conn.execute("SELECT 1 FROM rental_statuses WHERE code = %s", (status,)).fetchone():
        raise validation_error("status", "Неизвестный статус: допустимые значения — в справочнике rental_statuses.")
    where, params = [], {"limit": pageSize, "offset": (page - 1) * pageSize}
    if acc["role"] not in STAFF:
        where.append("account_id = %(acc)s")
        params["acc"] = acc["id"]
    if status is not None:
        where.append("status = %(status)s")
        params["status"] = status
    where_sql = ("WHERE " + " AND ".join(where)) if where else ""
    total = conn.execute(f"SELECT count(*) AS n FROM rentals {where_sql}", params).fetchone()["n"]
    rows = conn.execute(
        f"SELECT * FROM rentals {where_sql} ORDER BY created_at DESC, id LIMIT %(limit)s OFFSET %(offset)s", params
    ).fetchall()
    items = []
    for r in rows:
        v = rental_view(r)
        items.append({k: v[k] for k in ("id", "carId", "startAt", "endAt", "status", "totalPrice")})
    return {"data": {"items": items, "total": total, "page": page, "pageSize": pageSize}}


def _load_rental(conn, rental_id, acc, lock: bool = False) -> dict:
    row = conn.execute("SELECT * FROM rentals WHERE id = %s" + (" FOR UPDATE" if lock else ""), (rental_id,)).fetchone()
    if row is None:
        raise not_found("RENTAL_NOT_FOUND", "Заявка на аренду не найдена.")
    if acc["role"] not in STAFF and row["account_id"] != acc["id"]:
        raise ApiError(403, "FORBIDDEN", "Клиент может работать только со своими заявками.")
    return row


@router.get(
    "/rentals/{rentalId}", response_model=DataResponse[RentalCard],
    summary="14. Карточка аренды",
    description="USER может открыть только свою аренду, сотрудник — любую. Номер удостоверения берётся из текущего "
                "профиля клиента, тариф — из снимка в аренде. Доступ: USER, OPERATOR, ADMIN.",
    responses=errors("VALIDATION_ERROR", "UNAUTHORIZED", "FORBIDDEN", "ACCOUNT_BLOCKED", "RENTAL_NOT_FOUND"),
)
def get_rental(request: Request, x_user_id: XUserId, rentalId: UUID = Path(description="Идентификатор аренды."),
               conn: psycopg.Connection = Depends(get_db)):
    row = _load_rental(conn, rentalId, current_account(request))
    lic = conn.execute("SELECT driver_license_number FROM driver_licenses WHERE account_id = %s", (row["account_id"],)).fetchone()
    data = rental_view(row)
    data["accountId"] = row["account_id"]
    data["driverLicenseNumber"] = lic["driver_license_number"] if lic else None
    return {"data": data}


@router.post(
    "/rentals", status_code=201, response_model=DataResponse[RentalCreatedData],
    summary="15. Создание заявки на аренду",
    description="Принимает автомобиль и период. Сервер берёт account_id из проверенной учётной записи, проверяет "
                "удостоверение (есть и действует на весь период), обслуживание и пересечения с CONFIRMED/ACTIVE "
                "арендами. Начало — не в прошлом, конец строго позже начала, максимум 365 суток. "
                "rentalDays = ceil(секунды / 86400), totalPrice = rentalDays × тариф; тариф копируется в заявку. "
                "Заявка создаётся в статусе PENDING. Доступ: только USER.",
    responses=errors("VALIDATION_ERROR", "UNAUTHORIZED", "ACCOUNT_BLOCKED", "FORBIDDEN", "CAR_NOT_FOUND",
                     "CAR_NOT_AVAILABLE", "LICENSE_REQUIRED", "LICENSE_NOT_VALID", "RENTAL_PERIOD_CONFLICT"),
)
def create_rental(body: RentalCreateRequest, request: Request, x_user_id: XUserId,
                  conn: psycopg.Connection = Depends(get_db)):
    acc = current_account(request)
    start_at, end_at = body.startAt, body.endAt
    validate_period(start_at, end_at)
    now = clock.now()
    with conn.transaction():
        car = lock_car(conn, body.carId)
        if car is None or car["is_archived"]:
            raise not_found("CAR_NOT_FOUND", "Автомобиль не найден.")
        ensure_car_usable(car)
        check_license(conn, acc["id"], start_at, end_at)
        check_no_overlap(conn, car["id"], start_at, end_at)
        row = conn.execute(
            """INSERT INTO rentals (account_id, car_id, start_at, end_at, status, daily_rate_snapshot, created_at, updated_at)
               VALUES (%s, %s, %s, %s, 'PENDING', %s, %s, %s) RETURNING *""",
            (acc["id"], car["id"], start_at, end_at, car["daily_rate"], now, now),
        ).fetchone()
    return {"data": rental_view(row)}


@router.post(
    "/rentals/{rentalId}/cancel", response_model=DataResponse[RentalStatusData],
    summary="16. Отмена собственной заявки",
    description="Проверяет владельца и переводит его заявку из PENDING в CANCELLED. Тело запроса отсутствует. "
                "Доступ: только USER.",
    responses=errors("VALIDATION_ERROR", "UNAUTHORIZED", "ACCOUNT_BLOCKED", "FORBIDDEN", "RENTAL_NOT_FOUND", "RENTAL_STATUS_CONFLICT"),
)
def cancel_rental(request: Request, x_user_id: XUserId, rentalId: UUID = Path(description="Идентификатор аренды."),
                  conn: psycopg.Connection = Depends(get_db)):
    acc = current_account(request)
    with conn.transaction():
        row = _load_rental(conn, rentalId, acc, lock=True)
        if row["status"] != "PENDING":
            raise conflict("RENTAL_STATUS_CONFLICT", "Клиент может отменить заявку только в статусе PENDING.")
        conn.execute("UPDATE rentals SET status = 'CANCELLED', updated_at = %s WHERE id = %s", (clock.now(), rentalId))
    return {"data": {"id": rentalId, "status": "CANCELLED"}}


@router.patch(
    "/rentals/{rentalId}/status", response_model=DataResponse[RentalStatusChangedData],
    summary="17. Изменение статуса аренды",
    description="Переходы: PENDING→CONFIRMED, PENDING→CANCELLED, CONFIRMED→ACTIVE (выдача), CONFIRMED→CANCELLED, "
                "ACTIVE→COMPLETED (возврат). Перед подтверждением и выдачей проверяются автомобиль, период и "
                "удостоверение; выдача возможна только в пределах согласованного периода и если машина не выдана "
                "по другой аренде. Доступ: OPERATOR и ADMIN.",
    responses=errors("VALIDATION_ERROR", "UNAUTHORIZED", "ACCOUNT_BLOCKED", "FORBIDDEN", "RENTAL_NOT_FOUND",
                     "RENTAL_STATUS_CONFLICT", "RENTAL_PERIOD_CONFLICT", "CAR_NOT_AVAILABLE", "LICENSE_REQUIRED",
                     "LICENSE_NOT_VALID"),
)
def change_status(body: RentalStatusRequest, request: Request, x_user_id: XUserId,
                  rentalId: UUID = Path(description="Идентификатор аренды."), conn: psycopg.Connection = Depends(get_db)):
    acc = current_account(request)
    target = body.status
    now = clock.now()
    try:
        with conn.transaction():
            row = _load_rental(conn, rentalId, acc, lock=True)
            if target not in STAFF_TRANSITIONS[row["status"]]:
                raise conflict("RENTAL_STATUS_CONFLICT", f"Переход {row['status']} → {target} недопустим.")
            if target in ("CONFIRMED", "ACTIVE"):
                car = lock_car(conn, row["car_id"])
                ensure_car_usable(car)
                check_license(conn, row["account_id"], row["start_at"], row["end_at"], lock=True)
                check_no_overlap(conn, row["car_id"], row["start_at"], row["end_at"], exclude_rental=rentalId)
            if target == "ACTIVE":
                if not (row["start_at"] <= now < row["end_at"]):
                    raise conflict("RENTAL_STATUS_CONFLICT", "Выдача возможна только в пределах согласованного периода аренды.")
                other = conn.execute(
                    "SELECT 1 FROM rentals WHERE car_id = %s AND status = 'ACTIVE' AND id <> %s", (row["car_id"], rentalId)
                ).fetchone()
                if other:
                    raise conflict("CAR_NOT_AVAILABLE", "Автомобиль ещё не возвращён по предыдущей аренде.")
            conn.execute("UPDATE rentals SET status = %s, updated_at = %s WHERE id = %s", (target, now, rentalId))
    except (psycopg.errors.ExclusionViolation, psycopg.errors.UniqueViolation) as e:
        raise_from_db(e)
    return {"data": {"id": rentalId, "status": target, "updatedAt": clock.iso(now)}}


__all__ = ["router", "rental_days", "total_price"]
