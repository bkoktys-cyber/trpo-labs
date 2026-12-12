"""ЛР3, вариант 28: проверка строки на палиндром (перенесено из app/main.py без изменений логики)."""

import logging

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict

from app.docs import errors
from app.errors import error_response
from app.palindrome import PalindromeInputError, check_palindrome

log = logging.getLogger("lab3")

router = APIRouter(tags=["ЛР3: вариант 28"])


class PalindromeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str


class PalindromeData(BaseModel):
    text: str
    normalized: str
    isPalindrome: bool
    message: str


class PalindromeResponse(BaseModel):
    data: PalindromeData


@router.post(
    "/api/v1/palindrome",
    response_model=PalindromeResponse,
    summary="Проверка строки на палиндром",
    responses=errors("VALIDATION_ERROR"),
)
def palindrome(body: PalindromeRequest):
    try:
        result = check_palindrome(body.text)
    except PalindromeInputError as e:
        log.info("VALIDATION_ERROR text=%r: %s", body.text, e)
        return error_response(400, "VALIDATION_ERROR", "Переданные данные не прошли проверку",
                              [{"field": "text", "message": str(e)}])

    # вывод результата на экран сервера
    print(f"[palindrome] «{result.text}» — {result.message}", flush=True)

    return {
        "data": {
            "text": result.text,
            "normalized": result.normalized,
            "isPalindrome": result.is_palindrome,
            "message": result.message,
        }
    }
