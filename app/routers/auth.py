"""Auth flow и своя учётная запись: методы 1–6 и 28."""

import psycopg
from fastapi import APIRouter, Depends, Request

from app import clock
from app.db import get_db
from app.docs import XUserId, errors
from app.errors import ApiError, conflict, not_found
from app.schemas import (
    AccountData, DataResponse, DriverLicenseData, DriverLicenseRequest, EmailConfirmedData, EmailRequest,
    LoggedOutData, LoginData, LoginRequest, PasswordChangedData, PasswordResetRequest, RegisterData,
    RegisterRequest,
)
from app.security import current_account, hash_password, verify_password

router = APIRouter(prefix="/api/v1", tags=["Auth flow и учётная запись"])


def _license_taken(conn, number: str, owner=None) -> bool:
    row = conn.execute(
        "SELECT account_id FROM driver_licenses WHERE driver_license_number = %s", (number,)
    ).fetchone()
    return row is not None and row["account_id"] != owner


@router.post(
    "/auth/register", status_code=201, response_model=DataResponse[RegisterData],
    summary="1. Регистрация",
    description="Создаёт учётную запись USER с неподтверждённым email. Учётная запись и переданное "
                "удостоверение записываются в одной транзакции. Доступ: только гость.",
    responses=errors("VALIDATION_ERROR", "ALREADY_AUTHENTICATED", "EMAIL_ALREADY_EXISTS", "LICENSE_NUMBER_EXISTS"),
)
def register(body: RegisterRequest, conn: psycopg.Connection = Depends(get_db)):
    now = clock.now()
    try:
        with conn.transaction():
            if conn.execute("SELECT 1 FROM accounts WHERE email = %s", (body.email,)).fetchone():
                raise conflict("EMAIL_ALREADY_EXISTS", "Email уже зарегистрирован.")
            if body.has_license() and _license_taken(conn, body.driverLicenseNumber):
                raise conflict("LICENSE_NUMBER_EXISTS", "Номер удостоверения уже принадлежит другой учётной записи.")
            acc = conn.execute(
                """INSERT INTO accounts (email, password_hash, full_name, phone, role, created_at, updated_at)
                   VALUES (%s, %s, %s, %s, 'USER', %s, %s) RETURNING id, email""",
                (body.email, hash_password(body.password), body.fullName, body.phone, now, now),
            ).fetchone()
            if body.has_license():
                conn.execute(
                    "INSERT INTO driver_licenses (account_id, driver_license_number, issue_date, expiry_date) VALUES (%s, %s, %s, %s)",
                    (acc["id"], body.driverLicenseNumber, body.driverLicenseIssueDate, body.driverLicenseExpiryDate),
                )
    except psycopg.errors.UniqueViolation as e:   # одновременная регистрация с тем же email/номером
        if "driver_license_number" in str(e):
            raise conflict("LICENSE_NUMBER_EXISTS", "Номер удостоверения уже принадлежит другой учётной записи.")
        raise conflict("EMAIL_ALREADY_EXISTS", "Email уже зарегистрирован.")
    return {"data": {"accountId": acc["id"], "email": acc["email"]}}


@router.post(
    "/auth/confirm-email", response_model=DataResponse[EmailConfirmedData],
    summary="2. Подтверждение email",
    description="Устанавливает email_confirmed для записи с указанным адресом. В учебном сценарии клиент "
                "повторно отправляет адрес регистрации, письма и кода нет. Доступ: только гость.",
    responses=errors("VALIDATION_ERROR", "ALREADY_AUTHENTICATED", "ACCOUNT_NOT_FOUND", "EMAIL_ALREADY_CONFIRMED"),
)
def confirm_email(body: EmailRequest, conn: psycopg.Connection = Depends(get_db)):
    acc = conn.execute("SELECT id, email_confirmed FROM accounts WHERE email = %s", (body.email,)).fetchone()
    if acc is None:
        raise not_found("ACCOUNT_NOT_FOUND", "Учётная запись с таким email не найдена.")
    if acc["email_confirmed"]:
        raise conflict("EMAIL_ALREADY_CONFIRMED", "Email уже подтверждён.")
    conn.execute("UPDATE accounts SET email_confirmed = true, updated_at = %s WHERE id = %s", (clock.now(), acc["id"]))
    return {"data": {"emailConfirmed": True}}


@router.post(
    "/auth/login", response_model=DataResponse[LoginData],
    summary="3. Авторизация",
    description="Проверяет пароль, подтверждение email и блокировку. При успехе устанавливает is_logged_in. "
                "Полученный id передаётся дальше в заголовке X-User-Id. Доступ: только гость.",
    responses=errors("VALIDATION_ERROR", "INVALID_CREDENTIALS", "EMAIL_NOT_CONFIRMED", "ACCOUNT_BLOCKED", "ALREADY_AUTHENTICATED"),
)
def login(body: LoginRequest, conn: psycopg.Connection = Depends(get_db)):
    acc = conn.execute("SELECT * FROM accounts WHERE email = %s", (body.email,)).fetchone()
    if acc is None or not verify_password(body.password, acc["password_hash"]):
        raise ApiError(401, "INVALID_CREDENTIALS", "Неверный email или пароль.")
    if acc["is_blocked"]:
        raise ApiError(403, "ACCOUNT_BLOCKED", "Учётная запись заблокирована.")
    if not acc["email_confirmed"]:
        raise ApiError(403, "EMAIL_NOT_CONFIRMED", "Подтвердите email перед входом.")
    conn.execute("UPDATE accounts SET is_logged_in = true, updated_at = %s WHERE id = %s", (clock.now(), acc["id"]))
    return {"data": {"id": acc["id"], "email": acc["email"], "fullName": acc["full_name"], "role": acc["role"]}}


@router.post(
    "/auth/password-reset", response_model=DataResponse[PasswordChangedData],
    summary="4. Восстановление пароля",
    description="Заменяет хэш пароля учётной записи с подтверждённым email и снимает флаг входа. "
                "Упрощённый сценарий из методических указаний. Доступ: только гость.",
    responses=errors("VALIDATION_ERROR", "EMAIL_NOT_CONFIRMED", "ALREADY_AUTHENTICATED", "ACCOUNT_NOT_FOUND"),
)
def password_reset(body: PasswordResetRequest, conn: psycopg.Connection = Depends(get_db)):
    acc = conn.execute("SELECT id, email_confirmed FROM accounts WHERE email = %s", (body.email,)).fetchone()
    if acc is None:
        raise not_found("ACCOUNT_NOT_FOUND", "Учётная запись с таким email не найдена.")
    if not acc["email_confirmed"]:
        raise ApiError(403, "EMAIL_NOT_CONFIRMED", "Email не подтверждён.")
    conn.execute(
        "UPDATE accounts SET password_hash = %s, is_logged_in = false, updated_at = %s WHERE id = %s",
        (hash_password(body.newPassword), clock.now(), acc["id"]),
    )
    return {"data": {"passwordChanged": True}}


@router.post(
    "/auth/logout", response_model=DataResponse[LoggedOutData],
    summary="5. Выход из учётной записи",
    description="Снимает флаг is_logged_in у текущей учётной записи. Тело запроса отсутствует. Доступ: USER, OPERATOR, ADMIN.",
    responses=errors("UNAUTHORIZED", "ACCOUNT_BLOCKED"),
)
def logout(request: Request, x_user_id: XUserId, conn: psycopg.Connection = Depends(get_db)):
    acc = current_account(request)
    conn.execute("UPDATE accounts SET is_logged_in = false, updated_at = %s WHERE id = %s", (clock.now(), acc["id"]))
    return {"data": {"loggedOut": True}}


def account_profile(conn, account_id) -> dict:
    row = conn.execute(
        """SELECT a.id, a.email, a.full_name, a.phone, a.role, a.email_confirmed,
                  d.driver_license_number, d.issue_date, d.expiry_date
           FROM accounts a LEFT JOIN driver_licenses d ON d.account_id = a.id
           WHERE a.id = %s""",
        (account_id,),
    ).fetchone()
    return {
        "id": row["id"], "email": row["email"], "fullName": row["full_name"], "phone": row["phone"],
        "role": row["role"], "emailConfirmed": row["email_confirmed"],
        "driverLicenseNumber": row["driver_license_number"],
        "driverLicenseIssueDate": row["issue_date"], "driverLicenseExpiryDate": row["expiry_date"],
    }


@router.get(
    "/account", response_model=DataResponse[AccountData],
    summary="6. Данные своей учётной записи",
    description="Возвращает профиль текущего владельца без пароля и хэша. Три поля удостоверения равны null, "
                "если у записи нет удостоверения. Доступ: USER, OPERATOR, ADMIN.",
    responses=errors("UNAUTHORIZED", "ACCOUNT_BLOCKED"),
)
def get_account(request: Request, x_user_id: XUserId, conn: psycopg.Connection = Depends(get_db)):
    return {"data": account_profile(conn, current_account(request)["id"])}


@router.put(
    "/account/driver-license", response_model=DataResponse[DriverLicenseData],
    summary="28. Сохранение своего удостоверения",
    description="Создаёт или заменяет единственную запись driver_licenses текущего пользователя. Повторная отправка "
                "тех же значений даёт тот же результат. Доступ: только USER.",
    responses=errors("VALIDATION_ERROR", "UNAUTHORIZED", "ACCOUNT_BLOCKED", "FORBIDDEN", "LICENSE_NUMBER_EXISTS"),
)
def put_driver_license(body: DriverLicenseRequest, request: Request, x_user_id: XUserId,
                       conn: psycopg.Connection = Depends(get_db)):
    acc = current_account(request)
    try:
        with conn.transaction():
            if _license_taken(conn, body.driverLicenseNumber, owner=acc["id"]):
                raise conflict("LICENSE_NUMBER_EXISTS", "Номер удостоверения уже принадлежит другой учётной записи.")
            conn.execute(
                """INSERT INTO driver_licenses (account_id, driver_license_number, issue_date, expiry_date)
                   VALUES (%s, %s, %s, %s)
                   ON CONFLICT (account_id) DO UPDATE
                   SET driver_license_number = EXCLUDED.driver_license_number,
                       issue_date = EXCLUDED.issue_date, expiry_date = EXCLUDED.expiry_date""",
                (acc["id"], body.driverLicenseNumber, body.driverLicenseIssueDate, body.driverLicenseExpiryDate),
            )
    except psycopg.errors.UniqueViolation:
        raise conflict("LICENSE_NUMBER_EXISTS", "Номер удостоверения уже принадлежит другой учётной записи.")
    return {"data": {
        "driverLicenseNumber": body.driverLicenseNumber,
        "driverLicenseIssueDate": body.driverLicenseIssueDate,
        "driverLicenseExpiryDate": body.driverLicenseExpiryDate,
    }}
