"""Shared parsing and display helpers."""

from datetime import date, datetime
from decimal import Decimal, InvalidOperation
import re


def clean_text(value):
    if isinstance(value, str):
        return value.strip() or None
    return value


def parse_date(value) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        try:
            return date.fromisoformat(value)
        except ValueError:
            pass
    return None


def parse_number(value) -> Decimal | None:
    if isinstance(value, bool):
        return None
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    # Excel numbers have at most 15 significant digits. Bound the magnitude
    # so text masquerading as a number cannot overflow charts or calculations.
    return number if number.is_finite() and abs(number) < Decimal("1e16") else None


def date_in_text(text):
    match = re.search(r"(?<!\d)\d{4}[-_]\d{2}[-_]\d{2}(?!\d)", text)
    return parse_date(match[0].replace("_", "-")) if match else None


def money(value):
    return f"{value:,.2f}"


def excel_safe(value):
    # Spreadsheet programs may interpret exported user-provided text as formulas.
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value
