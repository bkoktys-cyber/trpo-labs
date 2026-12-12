"""Данные клиента и управление операторами: методы 18–22."""

from uuid import UUID

import psycopg
from fastapi import APIRouter, Depends, Path, Request

from app import clock
from app.db import get_db
from app.docs import XUserId, errors
from app.errors import conflict, not_found
from app.schemas import (
    ContactData, ContactPatchRequest, DataResponse, OperatorCard, OperatorCreatedData, OperatorCreateRequest,
    OperatorList, OperatorPatchedData, OperatorPatchRequest,
)
from app.security import current_account, hash_password

router = APIRouter(prefix="/api/v1", tags=["Клиенты и операторы"])


@router.patch(
    "/accounts/{accountId}/contact", response_model=DataResponse[ContactData],
    summary="18. Изменение профиля клиента сотрудником",
    description="Корректирует ФИО, телефон и водительское удостоверение учётной записи USER. Три поля удостоверения "
                "передаются вместе, пропуск всего блока разрешён. Профиль и удостоверение сохраняются в одной "
                "транзакции. Доступ: OPERATOR и ADMIN.",
    responses=errors("VALIDATION_ERROR", "UNAUTHORIZED", "ACCOUNT_BLOCKED", "FORBIDDEN", "ACCOUNT_NOT_FOUND", "LICENSE_NUMBER_EXISTS"),
)
def patch_contact(body: ContactPatchRequest, request: Request, x_user_id: XUserId,
                  accountId: UUID = Path(description="Идентификатор учётной записи клиента."),
                  conn: psycopg.Connection = Depends(get_db)):
    current_account(request)
    now = clock.now()
    try:
        with conn.transaction():
            acc = conn.execute("SELECT * FROM accounts WHERE id = %s AND role = 'USER' FOR UPDATE", (accountId,)).fetchone()
            if acc is None:
                raise not_found("ACCOUNT_NOT_FOUND", "Клиент с таким идентификатором не найден.")
            sets, values = [], []
            if "fullName" in body.model_fields_set:
                sets.append("full_name = %s")
                values.append(body.fullName)
            if "phone" in body.model_fields_set:
                sets.append("phone = %s")
                values.append(body.phone)
            sets.append("updated_at = %s")
            values.append(now)
            conn.execute(f"UPDATE accounts SET {', '.join(sets)} WHERE id = %s", (*values, accountId))
            if body.has_license():
                taken = conn.execute(
                    "SELECT 1 FROM driver_licenses WHERE driver_license_number = %s AND account_id <> %s",
                    (body.driverLicenseNumber, accountId),
                ).fetchone()
                if taken:
                    raise conflict("LICENSE_NUMBER_EXISTS", "Номер удостоверения уже принадлежит другой учётной записи.")
                conn.execute(
                    """INSERT INTO driver_licenses (account_id, driver_license_number, issue_date, expiry_date)
                       VALUES (%s, %s, %s, %s)
                       ON CONFLICT (account_id) DO UPDATE
                       SET driver_license_number = EXCLUDED.driver_license_number,
                           issue_date = EXCLUDED.issue_date, expiry_date = EXCLUDED.expiry_date""",
                    (accountId, body.driverLicenseNumber, body.driverLicenseIssueDate, body.driverLicenseExpiryDate),
                )
    except psycopg.errors.UniqueViolation:
        raise conflict("LICENSE_NUMBER_EXISTS", "Номер удостоверения уже принадлежит другой учётной записи.")
    row = conn.execute(
        """SELECT a.id, a.full_name, a.phone, d.driver_license_number, d.issue_date, d.expiry_date
           FROM accounts a LEFT JOIN driver_licenses d ON d.account_id = a.id WHERE a.id = %s""",
        (accountId,),
    ).fetchone()
    return {"data": {
        "id": row["id"], "fullName": row["full_name"], "phone": row["phone"],
        "driverLicenseNumber": row["driver_license_number"], "driverLicenseIssueDate": row["issue_date"],
        "driverLicenseExpiryDate": row["expiry_date"],
    }}


ADMIN_ERRORS = ("UNAUTHORIZED", "ACCOUNT_BLOCKED", "FORBIDDEN")


@router.get(
    "/admin/operators", response_model=DataResponse[OperatorList],
    summary="19. Список операторов",
    description="Все учётные записи OPERATOR, включая заблокированные, одним списком, отсортированным по email. "
                "Доступ: только ADMIN.",
    responses=errors(*ADMIN_ERRORS),
)
def list_operators(request: Request, x_user_id: XUserId, conn: psycopg.Connection = Depends(get_db)):
    current_account(request)
    rows = conn.execute(
        "SELECT id, email, full_name, phone, is_blocked, created_at FROM accounts WHERE role = 'OPERATOR' ORDER BY email"
    ).fetchall()
    items = [{"id": r["id"], "email": r["email"], "fullName": r["full_name"], "phone": r["phone"],
              "isBlocked": r["is_blocked"], "createdAt": clock.iso(r["created_at"])} for r in rows]
    return {"data": {"items": items, "total": len(items)}}


def _operator(conn, operator_id, lock: bool = False) -> dict:
    row = conn.execute(
        "SELECT * FROM accounts WHERE id = %s AND role = 'OPERATOR'" + (" FOR UPDATE" if lock else ""), (operator_id,)
    ).fetchone()
    if row is None:
        raise not_found("ACCOUNT_NOT_FOUND", "Оператор с таким идентификатором не найден.")
    return row


@router.get(
    "/admin/operators/{operatorId}", response_model=DataResponse[OperatorCard],
    summary="20. Карточка оператора",
    description="Находит учётную запись по идентификатору и роли OPERATOR. Доступ: только ADMIN.",
    responses=errors("VALIDATION_ERROR", *ADMIN_ERRORS, "ACCOUNT_NOT_FOUND"),
)
def get_operator(request: Request, x_user_id: XUserId, operatorId: UUID = Path(description="Идентификатор оператора."),
                 conn: psycopg.Connection = Depends(get_db)):
    current_account(request)
    r = _operator(conn, operatorId)
    return {"data": {"id": r["id"], "email": r["email"], "fullName": r["full_name"], "phone": r["phone"],
                     "isBlocked": r["is_blocked"], "emailConfirmed": r["email_confirmed"]}}


@router.post(
    "/admin/operators", status_code=201, response_model=DataResponse[OperatorCreatedData],
    summary="21. Создание оператора",
    description="Создаёт учётную запись с ролью OPERATOR и неподтверждённым email: оператор подтверждает email "
                "(метод 2) перед первым входом. Доступ: только ADMIN.",
    responses=errors("VALIDATION_ERROR", *ADMIN_ERRORS, "EMAIL_ALREADY_EXISTS"),
)
def create_operator(body: OperatorCreateRequest, request: Request, x_user_id: XUserId,
                    conn: psycopg.Connection = Depends(get_db)):
    current_account(request)
    now = clock.now()
    try:
        with conn.transaction():
            if conn.execute("SELECT 1 FROM accounts WHERE email = %s", (body.email,)).fetchone():
                raise conflict("EMAIL_ALREADY_EXISTS", "Email уже зарегистрирован.")
            row = conn.execute(
                """INSERT INTO accounts (email, password_hash, full_name, phone, role, created_at, updated_at)
                   VALUES (%s, %s, %s, %s, 'OPERATOR', %s, %s) RETURNING id, email, role, email_confirmed""",
                (body.email, hash_password(body.password), body.fullName, body.phone, now, now),
            ).fetchone()
    except psycopg.errors.UniqueViolation:
        raise conflict("EMAIL_ALREADY_EXISTS", "Email уже зарегистрирован.")
    return {"data": {"id": row["id"], "email": row["email"], "role": row["role"], "emailConfirmed": row["email_confirmed"]}}


@router.patch(
    "/admin/operators/{operatorId}", response_model=DataResponse[OperatorPatchedData],
    summary="22. Редактирование и блокировка оператора",
    description="Изменяет ФИО, телефон или блокировку. При блокировке снимает is_logged_in; разблокированный "
                "оператор входит заново. Доступ: только ADMIN.",
    responses=errors("VALIDATION_ERROR", *ADMIN_ERRORS, "ACCOUNT_NOT_FOUND"),
)
def patch_operator(body: OperatorPatchRequest, request: Request, x_user_id: XUserId,
                   operatorId: UUID = Path(description="Идентификатор оператора."), conn: psycopg.Connection = Depends(get_db)):
    current_account(request)
    with conn.transaction():
        _operator(conn, operatorId, lock=True)
        sets, values = [], []
        if "fullName" in body.model_fields_set:
            sets.append("full_name = %s")
            values.append(body.fullName)
        if "phone" in body.model_fields_set:
            sets.append("phone = %s")
            values.append(body.phone)
        if "isBlocked" in body.model_fields_set:
            sets.append("is_blocked = %s")
            values.append(body.isBlocked)
            if body.isBlocked:
                sets.append("is_logged_in = false")
        sets.append("updated_at = %s")
        values.append(clock.now())
        r = conn.execute(
            f"UPDATE accounts SET {', '.join(sets)} WHERE id = %s RETURNING id, full_name, phone, is_blocked",
            (*values, operatorId),
        ).fetchone()
    return {"data": {"id": r["id"], "fullName": r["full_name"], "phone": r["phone"], "isBlocked": r["is_blocked"]}}
