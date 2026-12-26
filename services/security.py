"""Local security helpers: PIN/passcode hashing and upload validation."""

from __future__ import annotations

import hashlib
import hmac
import os
from pathlib import Path

from config.defaults import (
    ALLOWED_RECEIPT_EXTENSIONS,
    ALLOWED_STATEMENT_EXTENSIONS,
    MAX_RECEIPT_SIZE_BYTES,
    MAX_RECEIPT_SIZE_MB,
    MAX_STATEMENT_SIZE_BYTES,
    MAX_STATEMENT_SIZE_MB,
)


def hash_passcode(passcode: str) -> tuple[str, str]:
    """Hash a PIN/passcode using scrypt with a random 16-byte salt."""
    if not passcode or len(passcode) < 4:
        raise ValueError("Passcode must be at least 4 characters.")
    salt = os.urandom(16)
    derived = hashlib.scrypt(
        passcode.encode("utf-8"),
        salt=salt,
        n=2**14,
        r=8,
        p=1,
        dklen=32,
    )
    return salt.hex(), derived.hex()


def verify_passcode(passcode: str, salt_hex: str, expected_hash_hex: str) -> bool:
    """Verify a PIN/passcode in constant time."""
    if not passcode or not salt_hex or not expected_hash_hex:
        return False
    try:
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(expected_hash_hex)
    except ValueError:
        return False

    derived = hashlib.scrypt(
        passcode.encode("utf-8"),
        salt=salt,
        n=2**14,
        r=8,
        p=1,
        dklen=32,
    )
    return hmac.compare_digest(derived, expected)


def validate_statement_upload(filename: str, size_bytes: int) -> tuple[bool, str]:
    """Validate uploaded bank statement filename and size."""
    if not filename:
        return False, "No file name provided."
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_STATEMENT_EXTENSIONS:
        allowed = ", ".join(sorted(ALLOWED_STATEMENT_EXTENSIONS))
        return False, f"Unsupported file type '{ext or 'unknown'}'. Please upload {allowed}."
    if size_bytes <= 0:
        return False, "The uploaded file is empty."
    if size_bytes > MAX_STATEMENT_SIZE_BYTES:
        return False, f"File is too large. Maximum allowed size is {MAX_STATEMENT_SIZE_MB} MB."
    return True, ""


def validate_receipt_upload(filename: str, size_bytes: int) -> tuple[bool, str]:
    """Validate uploaded receipt image filename and size."""
    if not filename:
        return False, "No file name provided."
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_RECEIPT_EXTENSIONS:
        allowed = ", ".join(sorted(ALLOWED_RECEIPT_EXTENSIONS))
        return False, f"Unsupported image type '{ext or 'unknown'}'. Please upload {allowed}."
    if size_bytes <= 0:
        return False, "The uploaded image is empty."
    if size_bytes > MAX_RECEIPT_SIZE_BYTES:
        return False, f"Image is too large. Maximum allowed size is {MAX_RECEIPT_SIZE_MB} MB."
    return True, ""
