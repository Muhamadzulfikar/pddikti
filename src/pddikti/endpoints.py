"""Validation and URL helpers shared by the client."""

import time
from typing import Any, Union
from urllib.parse import quote

from .exceptions import ValidationError

ORIGIN = "https://pddikti.kemdiktisaintek.go.id"
API_BASE = ORIGIN + "/api"


def quote_segment(value: Union[str, int]) -> str:
    """URL-encode a single path segment."""
    if value is None:
        raise ValidationError("Cannot encode None value")
    text = value if isinstance(value, str) else str(value)
    if not text.strip():
        raise ValidationError("Cannot encode an empty value")
    return quote(text, safe="=")


def build_path(path: str, *args: Union[str, int]) -> str:
    """Join a relative path with URL-encoded positional segments."""
    if not path:
        raise ValidationError("API path cannot be empty")
    parts = [quote_segment(a) for a in args if a is not None]
    return path + ("/" + "/".join(parts) if parts else "")


def validate_keyword(keyword: str, max_length: int = 100) -> str:
    if not isinstance(keyword, str):
        raise ValidationError("Keyword must be a string")
    if not keyword.strip():
        raise ValidationError("Keyword cannot be empty")
    if len(keyword) > max_length:
        raise ValidationError(f"Keyword too long (max {max_length} characters)")
    return keyword


def validate_id(value: str, field_name: str = "ID", min_length: int = 6) -> str:
    if not isinstance(value, str):
        raise ValidationError(f"{field_name} must be a string")
    if not value.strip():
        raise ValidationError(f"{field_name} cannot be empty")
    if len(value) < min_length:
        raise ValidationError(f"{field_name} appears to be too short")
    return value


def validate_semester(semester: Union[int, str], field_name: str = "Semester") -> str:
    if semester is None:
        raise ValidationError(f"{field_name} cannot be None")
    text = str(semester).strip()
    if not text:
        raise ValidationError(f"{field_name} cannot be empty")
    try:
        number = int(text)
    except ValueError as exc:
        raise ValidationError(
            f"{field_name} must be a valid semester number in YYYYS format"
        ) from exc
    if len(text) != 5:
        raise ValidationError(
            f"{field_name} must be in YYYYS format (5 digits), e.g., 20241 or 20242"
        )
    year, sem = divmod(number, 10)
    if not 1900 <= year <= 2100:
        raise ValidationError(f"Year in {field_name} must be between 1900 and 2100")
    if sem not in (1, 2):
        raise ValidationError(f"Semester digit in {field_name} must be 1 or 2 (got {sem})")
    return text


def validate_year(year: Union[int, str], field_name: str = "Year") -> str:
    if year is None:
        raise ValidationError(f"{field_name} cannot be None")
    text = str(year).strip()
    if not text:
        raise ValidationError(f"{field_name} cannot be empty")
    try:
        number = int(text)
    except ValueError as exc:
        raise ValidationError(f"{field_name} must be a valid year number") from exc
    if not 1900 <= number <= 2100:
        raise ValidationError(f"{field_name} must be between 1900 and 2100")
    return text


def now_ms() -> int:
    return int(time.time() * 1000)


def clean_params(params: Any) -> Any:
    """Drop None values from a query-parameter mapping."""
    if not isinstance(params, dict):
        return params
    return {k: v for k, v in params.items() if v is not None}
