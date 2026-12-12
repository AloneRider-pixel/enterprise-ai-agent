"""JWT creation/verification unit tests (no database needed)."""
from datetime import timedelta

import jwt

from app.auth.utils import create_access_token, decode_access_token
from app.config import settings


def test_token_roundtrip_carries_claims():
    token = create_access_token("u-1", "a@example.com", role="admin")
    payload = decode_access_token(token)
    assert payload["sub"] == "u-1"
    assert payload["email"] == "a@example.com"
    assert payload["role"] == "admin"
    assert payload["jti"]


def test_default_role_is_user():
    assert decode_access_token(create_access_token("u-2", "b@example.com"))["role"] == "user"


def test_each_token_has_unique_jti():
    a = decode_access_token(create_access_token("u", "e@example.com"))
    b = decode_access_token(create_access_token("u", "e@example.com"))
    assert a["jti"] != b["jti"]


def test_expired_token_is_rejected():
    token = create_access_token("u", "e@example.com", expires_delta=timedelta(seconds=-5))
    assert decode_access_token(token) is None


def test_tampered_signature_is_rejected():
    token = create_access_token("u", "e@example.com")
    head, body, sig = token.split(".")
    bad = ".".join([head, body, sig[:-2] + ("AA" if not sig.endswith("AA") else "BB")])
    assert decode_access_token(bad) is None


def test_token_signed_with_other_secret_is_rejected():
    forged = jwt.encode({"sub": "x", "role": "admin"}, "not-the-secret-not-the-secret-123456", algorithm=settings.jwt_algorithm)
    assert decode_access_token(forged) is None


def test_garbage_is_rejected():
    assert decode_access_token("not.a.jwt") is None
    assert decode_access_token("") is None
