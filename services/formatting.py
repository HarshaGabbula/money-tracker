"""Formatting, parsing, masking, and CSV-safety helpers for INR and DD/MM/YYYY."""

from __future__ import annotations

import math
import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any

from config.defaults import CURRENCY_SYMBOL, DATE_FORMAT_DISPLAY

_LONG_DIGIT_RE = re.compile(r"\b(\d{8,})(\d{4})\b")
_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def _format_indian_integer(n: int) -> str:
    """Format a non-negative integer using Indian numbering (e.g., 1234567 -> 12,34,567)."""
    s = str(n)
    if len(s) <= 3:
        return s
    last_three = s[-3:]
    rest = s[:-3]
    groups = []
    while len(rest) > 2:
        groups.append(rest[-2:])
        rest = rest[:-2]
    if rest:
        groups.append(rest)
    return ",".join(reversed(groups)) + "," + last_three


def paise_to_inr(paise: int, include_symbol: bool = True) -> str:
    """Format integer paise as INR string (e.g., 123450 -> '₹1,234.50')."""
    sign = "-" if paise < 0 else ""
    abs_paise = abs(int(paise))
    rupees, rem_paise = divmod(abs_paise, 100)
    formatted = f"{_format_indian_integer(rupees)}.{rem_paise:02d}"
    prefix = CURRENCY_SYMBOL if include_symbol else ""
    return f"{sign}{prefix}{formatted}"


def parse_amount_to_paise(value: Any) -> int | None:
    """Parse a numeric or currency string into non-negative integer paise.

    Returns None for empty/blank/zero values or unparseable/invalid inputs.
    """
    if value is None:
        return None
    if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
        return None

    text = str(value).strip()
    if not text or text.lower() in {"nan", "none", "null", "-", "--", "nil"}:
        return None

    # Strip currency symbols, commas, spaces, and DR/CR suffixes
    cleaned = text.replace(",", "").replace("₹", "")
    cleaned = re.sub(r"(?i)\b(?:inr|rs\.?|dr|cr)\b", "", cleaned).strip()
    if not cleaned:
        return None

    # Support accounting parentheses like (500.00) -> 500.00 (caller handles direction if needed)
    if cleaned.startswith("(") and cleaned.endswith(")"):
        cleaned = cleaned[1:-1].strip()

    try:
        dec = Decimal(cleaned)
    except InvalidOperation:
        return None

    if not dec.is_finite():
        return None

    paise = int((abs(dec) * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    return paise if paise > 0 else None


def parse_date_iso(value: Any) -> str | None:
    """Parse various date representations (prioritizing DD/MM/YYYY) into ISO YYYY-MM-DD."""
    if value is None:
        return None

    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()

    text = str(value).strip()
    if not text or text.lower() in {"nan", "nat", "none", "null"}:
        return None

    # Strip time portion if present (e.g. "25/12/2026 14:30:00" or "2026-12-25T00:00:00")
    date_part = re.split(r"[T\s]+", text)[0].strip()

    formats = [
        "%d/%m/%Y",
        "%d-%m-%Y",
        "%d.%m.%Y",
        "%d/%m/%y",
        "%d-%m-%y",
        "%d %b %Y",
        "%d-%b-%Y",
        "%d %B %Y",
        "%Y-%m-%d",
        "%Y/%m/%d",
    ]
    for fmt in formats:
        try:
            return datetime.strptime(date_part, fmt).date().isoformat()
        except ValueError:
            continue

    # Try full string with spaces for formats like "25 Dec 2026"
    for fmt in ("%d %b %Y", "%d-%b-%Y", "%d %B %Y", "%d %b %y", "%d-%b-%y"):
        try:
            return datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            continue

    return None


def format_date_display(iso_date: str) -> str:
    """Convert ISO YYYY-MM-DD to DD/MM/YYYY."""
    if not iso_date:
        return ""
    try:
        return datetime.strptime(iso_date[:10], "%Y-%m-%d").strftime(DATE_FORMAT_DISPLAY)
    except ValueError:
        return iso_date


def mask_sensitive_numbers(text: str) -> str:
    """Mask long digit sequences (12+ digits, like card/account numbers) for display."""
    if not text:
        return ""
    return _LONG_DIGIT_RE.sub(lambda m: "*" * len(m.group(1)) + m.group(2), text)


def sanitize_csv_cell(value: Any) -> str:
    """Neutralize spreadsheet formula injection when exporting CSVs."""
    text = "" if value is None else str(value)
    if text.startswith(_FORMULA_PREFIXES):
        return "'" + text
    return text
