"""Бизнес-логика проката: расчёт стоимости, доступность, проверка удостоверения."""

import math
from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal

import psycopg

from app import clock
from app.errors import ApiError, conflict

SECONDS_PER_DAY = 86400
MAX_RENTAL_DAYS = 365
BLOCKING = ("CONFIRMED", "ACTIVE")       # статусы, которые занимают автомобиль

# Допустимые переходы статусов аренды для сотрудников (ТЗ, «Переходы статусов аренды»)
STAFF_TRANSITIONS = {
    "PENDING": {"CONFIRMED", "CANCELLED"},
    "CONFIRMED": {"ACTIVE", "CANCELLED"},
    "ACTIVE": {"COMPLETED"},
    "COMPLETED": set(),
    "CANCELLED": set(),
}


# ---------- деньги и сутки ----------

def money(value) -> float:
    return float(Decimal(value).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def rental_days(start_at: datetime, end_at: datetime) -> int:
    """rentalDays = ceil((endAt − startAt) в секундах / 86400), минимум 1 сутки."""
    seconds = (end_at - start_at).total_seconds()
    return max(1, math.ceil(seconds / SECONDS_PER_DAY))


def total_price(days: int, daily_rate_snapshot) -> float:
    return money(Decimal(days) * Decimal(daily_rate_snapshot))


# ---------- SQL-фрагменты состояния автомобиля ----------

STATUS_SQL = """
    CASE WHEN c.in_maintenance THEN 'MAINTENANCE'
         WHEN EXISTS (SELECT 1 FROM rentals r WHERE r.car_id = c.id AND r.status = 'ACTIVE') THEN 'RENTED'
         ELSE 'AVAILABLE' END
"""


def available_sql(has_period: bool) -> str:
    """Доступность: не в архиве, не на обслуживании и нет занятости.

    Без периода — «сейчас»: нет фактической выдачи (ACTIVE) и нет подтверждённой
    брони, которая идёт в текущий момент. С периодом — нет CONFIRMED/ACTIVE аренды,
    пересекающей полуоткрытый интервал [startAt, endAt).
    """
    if has_period:
        busy = """EXISTS (SELECT 1 FROM rentals r WHERE r.car_id = c.id
                          AND r.status IN ('CONFIRMED', 'ACTIVE')
                          AND r.start_at < %(p_end)s AND r.end_at > %(p_start)s)"""
    else:
        busy = """EXISTS (SELECT 1 FROM rentals r WHERE r.car_id = c.id
                          AND (r.status = 'ACTIVE'
                               OR (r.status = 'CONFIRMED' AND r.start_at <= %(p_now)s AND r.end_at > %(p_now)s)))"""
    return f"(NOT c.is_archived AND NOT c.in_maintenance AND NOT {busy})"


# ---------- проверки для заявки ----------

def validate_period(start_at: datetime, end_at: datetime, *, allow_past: bool = False) -> None:
    from app.errors import validation_error

    if end_at <= start_at:
        raise validation_error("endAt", "Окончание должно быть позже начала.", "Неверный период аренды.")
    if (end_at - start_at) > timedelta(days=MAX_RENTAL_DAYS):
        raise validation_error("endAt", "Срок аренды не может превышать 365 суток.", "Неверный период аренды.")
    if not allow_past and start_at < clock.now():
        raise validation_error("startAt", "Начало аренды не может быть в прошлом.", "Неверный период аренды.")


def check_license(conn: psycopg.Connection, account_id, start_at: datetime, end_at: datetime, lock: bool = False) -> dict:
    """Удостоверение есть и покрывает период аренды (даты — по Минску)."""
    sql = "SELECT driver_license_number, issue_date, expiry_date FROM driver_licenses WHERE account_id = %s"
    if lock:
        sql += " FOR UPDATE"
    lic = conn.execute(sql, (account_id,)).fetchone()
    if lic is None:
        raise conflict("LICENSE_REQUIRED", "У клиента нет водительского удостоверения. Заполните его через PUT /api/v1/account/driver-license.")
    valid_from = clock.minsk_midnight(lic["issue_date"])
    valid_to = clock.minsk_midnight(lic["expiry_date"] + timedelta(days=1))
    if start_at < valid_from or end_at > valid_to:
        raise conflict("LICENSE_NOT_VALID", "Срок действия удостоверения не покрывает период аренды.")
    return lic


def check_no_overlap(conn: psycopg.Connection, car_id, start_at: datetime, end_at: datetime, exclude_rental=None) -> None:
    row = conn.execute(
        """SELECT 1 FROM rentals
           WHERE car_id = %s AND status IN ('CONFIRMED', 'ACTIVE')
             AND start_at < %s AND end_at > %s AND id IS DISTINCT FROM %s
           LIMIT 1""",
        (car_id, end_at, start_at, exclude_rental),
    ).fetchone()
    if row:
        raise conflict("RENTAL_PERIOD_CONFLICT", "Период пересекается с другой подтверждённой или активной арендой этого автомобиля.")


def lock_car(conn: psycopg.Connection, car_id) -> dict | None:
    return conn.execute("SELECT * FROM cars WHERE id = %s FOR UPDATE", (car_id,)).fetchone()


def ensure_car_usable(car: dict) -> None:
    if car["is_archived"]:
        raise conflict("CAR_NOT_AVAILABLE", "Автомобиль находится в архиве.")
    if car["in_maintenance"]:
        raise conflict("CAR_NOT_AVAILABLE", "Автомобиль находится на техническом обслуживании.")


def is_db_overlap_error(exc: Exception) -> bool:
    return isinstance(exc, psycopg.errors.ExclusionViolation) or (
        isinstance(exc, psycopg.errors.UniqueViolation) and "ux_one_active_rental" in str(exc)
    )


def raise_from_db(exc: Exception) -> None:
    """Перевод нарушений ограничений БД, возникших при гонке запросов, в ответ 409."""
    if isinstance(exc, psycopg.errors.ExclusionViolation):
        raise conflict("RENTAL_PERIOD_CONFLICT", "Период пересекается с другой подтверждённой или активной арендой.") from exc
    if isinstance(exc, psycopg.errors.UniqueViolation) and "ux_one_active_rental" in str(exc):
        raise conflict("CAR_NOT_AVAILABLE", "Автомобиль уже выдан по другой аренде.") from exc
    raise exc


def rental_view(r: dict) -> dict:
    days = rental_days(r["start_at"], r["end_at"])
    return {
        "id": r["id"],
        "carId": r["car_id"],
        "startAt": clock.iso(r["start_at"]),
        "endAt": clock.iso(r["end_at"]),
        "status": r["status"],
        "rentalDays": days,
        "dailyRateSnapshot": money(r["daily_rate_snapshot"]),
        "totalPrice": total_price(days, r["daily_rate_snapshot"]),
    }


__all__ = ["ApiError"]
