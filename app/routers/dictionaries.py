"""Справочники: методы 7, 23–27."""

import psycopg
from fastapi import APIRouter, Depends, Path, Request

from app.db import get_db
from app.docs import XUserId, XUserIdOptional, errors
from app.errors import not_found
from app.schemas import BrandData, CodeTitle, DataResponse, ModelData

router = APIRouter(prefix="/api/v1", tags=["Справочники"])

CAR_STATUSES = [
    {"code": "AVAILABLE", "title": "Доступен"},
    {"code": "RENTED", "title": "В прокате"},
    {"code": "MAINTENANCE", "title": "На обслуживании"},
]

PUBLIC_ERRORS = errors("UNAUTHORIZED", "ACCOUNT_BLOCKED")


@router.get(
    "/car-statuses", response_model=DataResponse[list[CodeTitle]],
    summary="7. Статусы автомобилей",
    description="Полный перечень состояний автомобиля для подписей и фильтра каталога. Состояние вычисляется: "
                "MAINTENANCE — на обслуживании, RENTED — есть ACTIVE аренда, иначе AVAILABLE. "
                "Доступ: гость и все роли, X-User-Id необязателен.",
    responses=PUBLIC_ERRORS,
)
def car_statuses(x_user_id: XUserIdOptional = None):
    return {"data": CAR_STATUSES}


@router.get(
    "/car-brands", response_model=DataResponse[list[BrandData]],
    summary="23. Марки автомобилей",
    description="Марки из car_brands, по возрастанию id. Выбранный id передаётся как brandId. Доступ: гость и все роли.",
    responses=PUBLIC_ERRORS,
)
def car_brands(x_user_id: XUserIdOptional = None, conn: psycopg.Connection = Depends(get_db)):
    rows = conn.execute("SELECT id, name FROM car_brands ORDER BY id").fetchall()
    return {"data": rows}


@router.get(
    "/car-brands/{brandId}/models", response_model=DataResponse[list[ModelData]],
    summary="24. Модели выбранной марки",
    description="Модели по car_models.brand_id. Для существующей марки без моделей — пустой массив. Доступ: гость и все роли.",
    responses=errors("VALIDATION_ERROR", "UNAUTHORIZED", "ACCOUNT_BLOCKED", "BRAND_NOT_FOUND"),
)
def car_models(brandId: int = Path(gt=0, description="Положительный идентификатор марки."),
               x_user_id: XUserIdOptional = None, conn: psycopg.Connection = Depends(get_db)):
    if not conn.execute("SELECT 1 FROM car_brands WHERE id = %s", (brandId,)).fetchone():
        raise not_found("BRAND_NOT_FOUND", "Марка с указанным идентификатором отсутствует.")
    rows = conn.execute(
        'SELECT id, brand_id AS "brandId", name FROM car_models WHERE brand_id = %s ORDER BY id', (brandId,)
    ).fetchall()
    return {"data": rows}


@router.get(
    "/transmission-types", response_model=DataResponse[list[CodeTitle]],
    summary="25. Типы трансмиссий",
    description="Коды коробок передач из transmission_types. Доступ: гость и все роли.",
    responses=PUBLIC_ERRORS,
)
def transmission_types(x_user_id: XUserIdOptional = None, conn: psycopg.Connection = Depends(get_db)):
    rows = conn.execute(
        "SELECT code, title FROM transmission_types ORDER BY array_position(ARRAY['MANUAL','AUTOMATIC'], code), code"
    ).fetchall()
    return {"data": rows}


@router.get(
    "/fuel-types", response_model=DataResponse[list[CodeTitle]],
    summary="26. Виды топлива",
    description="Коды из fuel_types. Доступ: гость и все роли.",
    responses=PUBLIC_ERRORS,
)
def fuel_types(x_user_id: XUserIdOptional = None, conn: psycopg.Connection = Depends(get_db)):
    rows = conn.execute(
        "SELECT code, title FROM fuel_types ORDER BY array_position(ARRAY['GASOLINE','DIESEL','HYBRID','ELECTRIC','GAS'], code), code"
    ).fetchall()
    return {"data": rows}


@router.get(
    "/rental-statuses", response_model=DataResponse[list[CodeTitle]],
    summary="27. Статусы аренд",
    description="Статусы из rental_statuses в порядке жизненного цикла. Доступ: USER, OPERATOR, ADMIN.",
    responses=errors("UNAUTHORIZED", "ACCOUNT_BLOCKED"),
)
def rental_statuses(request: Request, x_user_id: XUserId, conn: psycopg.Connection = Depends(get_db)):
    rows = conn.execute(
        "SELECT code, title FROM rental_statuses ORDER BY array_position(ARRAY['PENDING','CONFIRMED','ACTIVE','COMPLETED','CANCELLED'], code), code"
    ).fetchall()
    return {"data": rows}
