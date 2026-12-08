"""Regression tests for long-password handling (bcrypt 72-byte limit)."""
import base64
import hashlib

import bcrypt
import pytest

from app.auth.utils import hash_password, verify_password


def test_long_password_roundtrip():
    # Schema allows up to 128 characters; bcrypt>=5 rejects >72 raw bytes.
    password = "x" * 120
    hashed = hash_password(password)
    assert verify_password(password, hashed)
    assert not verify_password("x" * 119, hashed)


def test_short_password_roundtrip():
    password = "simple-pass-9"
    hashed = hash_password(password)
    assert verify_password(password, hashed)
    assert not verify_password("simple-pass-8", hashed)


def test_unicode_password_roundtrip():
    password = "पासवर्ड-" + "é" * 40
    hashed = hash_password(password)
    assert verify_password(password, hashed)


def test_legacy_raw_hash_still_verifies():
    # Hashes created before the pre-hash change used the raw password.
    password = "legacy-pass-10"
    legacy = bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")
    assert verify_password(password, legacy)


def test_legacy_truncated_hash_still_verifies():
    # bcrypt<5 silently truncated >72-byte passwords; the stored hash is of the
    # first 72 bytes. The legacy verify path must reproduce that.
    password = "y" * 120
    legacy = bcrypt.hashpw(password.encode("utf-8")[:72], bcrypt.gensalt()).decode("utf-8")
    assert verify_password(password, legacy)
    assert not verify_password("y" * 71 + "z" + "y" * 48, legacy)


def test_new_scheme_uses_prehash():
    # New hashes must not match a raw-password check (proves pre-hash path).
    password = "scheme-check-1"
    hashed = hash_password(password).encode("utf-8")
    assert not bcrypt.checkpw(password.encode("utf-8"), hashed)
    prehashed = base64.b64encode(hashlib.sha256(password.encode("utf-8")).digest())
    assert bcrypt.checkpw(prehashed, hashed)
