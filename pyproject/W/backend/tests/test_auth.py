"""Tests for Supabase JWT verification using local keys and JWKS transport."""

import base64
from io import BytesIO
import json
from datetime import datetime, timedelta, timezone
from urllib.error import URLError
from uuid import uuid4

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
import jwt
import pytest
from jwt.algorithms import ECAlgorithm, RSAAlgorithm
from pydantic import ValidationError

from app.auth import VerifiedUser, _get_jwks_client, get_verified_user
from app.config import Settings, get_settings

_ISSUER = "https://briefready-test.supabase.co/auth/v1"
_AUDIENCE = "authenticated"
_KID = "local-test-key"


def _make_client(
    settings: Settings,
    raise_server_exceptions: bool = True,
) -> TestClient:
    app = FastAPI()

    @app.get("/test-user")
    async def test_user(user: VerifiedUser = Depends(get_verified_user)):
        return {"user_id": str(user.user_id)}

    app.dependency_overrides[get_settings] = lambda: settings
    return TestClient(app, raise_server_exceptions=raise_server_exceptions)


def _create_token(
    private_key,
    missing_claims=(),
    token_headers=None,
    **claim_overrides,
) -> str:
    now = datetime.now(timezone.utc)
    claims = {
        "iss": _ISSUER,
        "aud": _AUDIENCE,
        "sub": str(uuid4()),
        "iat": now,
        "nbf": now - timedelta(seconds=1),
        "exp": now + timedelta(minutes=5),
    }
    claims.update(claim_overrides)
    for claim in missing_claims:
        claims.pop(claim, None)
    return jwt.encode(
        claims,
        private_key,
        algorithm="ES256",
        headers={"kid": _KID} if token_headers is None else token_headers,
    )


def _public_jwk(private_key, kid=_KID):
    public_jwk = json.loads(ECAlgorithm.to_jwk(private_key.public_key()))
    public_jwk.update({"alg": "ES256", "kid": kid, "use": "sig"})
    return public_jwk


def _mock_jwks_http(monkeypatch, response_provider):
    requests = []

    class MockOpener:
        def open(self, request, timeout):
            requests.append(request.full_url)
            body = response_provider()
            if not isinstance(body, bytes):
                body = json.dumps(body).encode("utf-8")
            return BytesIO(body)

    monkeypatch.setattr(
        "jwt.jwks_client.urllib.request.build_opener",
        lambda *handlers: MockOpener(),
    )
    return requests


def _expire_jwks_cooldown():
    jwks_url = _settings().supabase_jwks_url
    assert jwks_url is not None
    client = _get_jwks_client(jwks_url)
    assert client._last_successful_fetch is not None
    client._last_successful_fetch -= client.cooldown_duration + 1


def _create_non_p256_es256_token(private_key) -> str:
    now = datetime.now(timezone.utc).timestamp()
    claims = {
        "iss": _ISSUER,
        "aud": _AUDIENCE,
        "sub": str(uuid4()),
        "iat": now,
        "nbf": now - 1,
        "exp": now + 300,
    }
    header = {"alg": "ES256", "kid": _KID}
    encoded_header = base64.urlsafe_b64encode(
        json.dumps(header, separators=(",", ":")).encode("utf-8")
    ).rstrip(b"=")
    encoded_claims = base64.urlsafe_b64encode(
        json.dumps(claims, separators=(",", ":"), default=str).encode("utf-8")
    ).rstrip(b"=")
    signing_input = encoded_header + b"." + encoded_claims
    der_signature = private_key.sign(
        signing_input,
        ec.ECDSA(hashes.SHA256()),
    )
    r, s = decode_dss_signature(der_signature)
    component_size = (private_key.curve.key_size + 7) // 8
    raw_signature = r.to_bytes(component_size, "big") + s.to_bytes(
        component_size,
        "big",
    )
    encoded_signature = base64.urlsafe_b64encode(raw_signature).rstrip(b"=")
    return b".".join((signing_input, encoded_signature)).decode("ascii")


def _settings() -> Settings:
    return Settings(
        supabase_url="https://briefready-test.supabase.co",
        supabase_jwt_audience=_AUDIENCE,
    )


def test_verified_user_accepts_es256_jwt_with_mocked_jwks(monkeypatch):
    private_key = ec.generate_private_key(ec.SECP256R1())
    user_id = uuid4()
    public_jwk = _public_jwk(private_key)
    requests = _mock_jwks_http(
        monkeypatch,
        lambda: {"keys": [public_jwk]},
    )
    _get_jwks_client.cache_clear()
    try:
        token = _create_token(private_key, sub=str(user_id))
        with _make_client(_settings()) as client:
            response = client.get(
                "/test-user",
                headers={"Authorization": f"Bearer {token}"},
            )
    finally:
        _get_jwks_client.cache_clear()

    assert response.status_code == 200
    assert response.json() == {"user_id": str(user_id)}
    assert len(requests) == 1


def test_supabase_url_requires_https():
    with pytest.raises(ValidationError):
        Settings(
            supabase_url="http://briefready-test.supabase.co",
            supabase_jwt_audience=_AUDIENCE,
        )


def test_missing_bearer_token_is_rejected():
    with _make_client(_settings()) as client:
        response = client.get("/test-user")

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_unconfigured_supabase_verification_fails_closed():
    settings = Settings(
        supabase_url=None,
        supabase_jwt_audience=_AUDIENCE,
    )
    with _make_client(settings) as client:
        response = client.get(
            "/test-user",
            headers={"Authorization": "Bearer arbitrary-token"},
        )

    assert response.status_code == 503


def test_invalid_issuer_audience_expiry_and_not_before_are_rejected(monkeypatch):
    private_key = ec.generate_private_key(ec.SECP256R1())
    public_jwk = _public_jwk(private_key)
    _mock_jwks_http(
        monkeypatch,
        lambda: {"keys": [public_jwk]},
    )
    _get_jwks_client.cache_clear()
    invalid_claims = [
        {"iss": "https://wrong.example/auth/v1"},
        {"aud": "wrong-audience"},
        {"exp": datetime.now(timezone.utc) - timedelta(seconds=1)},
        {"nbf": datetime.now(timezone.utc) + timedelta(minutes=1)},
        {"exp": None},
    ]
    try:
        with _make_client(_settings()) as client:
            tokens = [
                _create_token(private_key, **claims)
                for claims in invalid_claims
            ]
            tokens.append(_create_token(private_key, missing_claims=("exp",)))
            for token in tokens:
                response = client.get(
                    "/test-user",
                    headers={"Authorization": f"Bearer {token}"},
                )
                assert response.status_code == 401
    finally:
        _get_jwks_client.cache_clear()


def test_invalid_signature_is_rejected(monkeypatch):
    private_key = ec.generate_private_key(ec.SECP256R1())
    public_jwk = _public_jwk(private_key)
    _mock_jwks_http(
        monkeypatch,
        lambda: {"keys": [public_jwk]},
    )
    _get_jwks_client.cache_clear()
    try:
        token = _create_token(ec.generate_private_key(ec.SECP256R1()))
        with _make_client(_settings()) as client:
            response = client.get(
                "/test-user",
                headers={"Authorization": f"Bearer {token}"},
            )
    finally:
        _get_jwks_client.cache_clear()

    assert response.status_code == 401


def test_non_es256_token_is_rejected_before_jwks_lookup(monkeypatch):
    token = jwt.encode(
        {"sub": str(uuid4()), "aud": _AUDIENCE, "iss": _ISSUER, "exp": 4_000_000_000},
        "non-production-test-signing-key-with-adequate-length",
        algorithm="HS256",
        headers={"kid": _KID},
    )

    def fail_if_jwks_is_requested(jwks_url):
        raise AssertionError("JWKS should not be requested for an unsupported algorithm")

    monkeypatch.setattr("app.auth._get_jwks_client", fail_if_jwks_is_requested)
    with _make_client(_settings()) as client:
        response = client.get(
            "/test-user",
            headers={"Authorization": f"Bearer {token}"},
        )

    assert response.status_code == 401


def test_jwks_connection_failure_returns_service_unavailable(monkeypatch):
    class FailingOpener:
        def open(self, request, timeout):
            raise URLError(ConnectionError("private connection detail"))

    monkeypatch.setattr(
        "jwt.jwks_client.urllib.request.build_opener",
        lambda *handlers: FailingOpener(),
    )
    _get_jwks_client.cache_clear()
    try:
        token = _create_token(ec.generate_private_key(ec.SECP256R1()))
        with _make_client(_settings()) as client:
            response = client.get(
                "/test-user",
                headers={"Authorization": f"Bearer {token}"},
            )
    finally:
        _get_jwks_client.cache_clear()

    assert response.status_code == 503
    assert token not in response.text
    assert "private connection detail" not in response.text


@pytest.mark.parametrize(
    "response_body",
    [
        b"{malformed-json",
        {"keys": "not-an-array"},
    ],
)
def test_invalid_jwks_response_returns_service_unavailable(
    monkeypatch,
    response_body,
):
    requests = _mock_jwks_http(monkeypatch, lambda: response_body)
    _get_jwks_client.cache_clear()
    try:
        token = _create_token(ec.generate_private_key(ec.SECP256R1()))
        with _make_client(_settings()) as client:
            response = client.get(
                "/test-user",
                headers={"Authorization": f"Bearer {token}"},
            )
    finally:
        _get_jwks_client.cache_clear()

    assert response.status_code == 503
    assert token not in response.text
    assert len(requests) == 1


def test_unknown_kid_refreshes_jwks_when_cooldown_permits(monkeypatch):
    published_key = ec.generate_private_key(ec.SECP256R1())
    unknown_key = ec.generate_private_key(ec.SECP256R1())
    requests = _mock_jwks_http(
        monkeypatch,
        lambda: {"keys": [_public_jwk(published_key, "published-key")]},
    )
    _get_jwks_client.cache_clear()
    try:
        with _make_client(_settings()) as client:
            known_response = client.get(
                "/test-user",
                headers={
                    "Authorization": (
                        "Bearer "
                        + _create_token(
                            published_key,
                            token_headers={"kid": "published-key"},
                        )
                    )
                },
            )
            assert known_response.status_code == 200
            assert len(requests) == 1

            _expire_jwks_cooldown()
            token = _create_token(
                unknown_key,
                token_headers={"kid": "unknown-key"},
            )
            response = client.get(
                "/test-user",
                headers={"Authorization": f"Bearer {token}"},
            )
    finally:
        _get_jwks_client.cache_clear()

    assert response.status_code == 401
    assert len(requests) == 2
    assert token not in response.text


def test_new_signing_key_is_accepted_after_permitted_refresh(monkeypatch):
    old_key = ec.generate_private_key(ec.SECP256R1())
    new_key = ec.generate_private_key(ec.SECP256R1())
    published_jwks = {"keys": [_public_jwk(old_key, "old-key")]}
    requests = _mock_jwks_http(monkeypatch, lambda: published_jwks)
    _get_jwks_client.cache_clear()
    try:
        with _make_client(_settings()) as client:
            old_response = client.get(
                "/test-user",
                headers={
                    "Authorization": (
                        "Bearer "
                        + _create_token(old_key, token_headers={"kid": "old-key"})
                    )
                },
            )
            assert old_response.status_code == 200

            published_jwks = {
                "keys": [
                    _public_jwk(old_key, "old-key"),
                    _public_jwk(new_key, "new-key"),
                ]
            }
            _expire_jwks_cooldown()
            response = client.get(
                "/test-user",
                headers={
                    "Authorization": (
                        "Bearer "
                        + _create_token(new_key, token_headers={"kid": "new-key"})
                    )
                },
            )
    finally:
        _get_jwks_client.cache_clear()

    assert response.status_code == 200
    assert len(requests) == 2


def test_repeated_unknown_kids_within_cooldown_do_not_refetch(monkeypatch):
    published_key = ec.generate_private_key(ec.SECP256R1())
    requests = _mock_jwks_http(
        monkeypatch,
        lambda: {"keys": [_public_jwk(published_key, "published-key")]},
    )
    _get_jwks_client.cache_clear()
    try:
        with _make_client(_settings()) as client:
            known_response = client.get(
                "/test-user",
                headers={
                    "Authorization": (
                        "Bearer "
                        + _create_token(
                            published_key,
                            token_headers={"kid": "published-key"},
                        )
                    )
                },
            )
            assert known_response.status_code == 200

            for kid in ("unknown-one", "unknown-two"):
                token = _create_token(
                    ec.generate_private_key(ec.SECP256R1()),
                    token_headers={"kid": kid},
                )
                response = client.get(
                    "/test-user",
                    headers={"Authorization": f"Bearer {token}"},
                )
                assert response.status_code == 401
    finally:
        _get_jwks_client.cache_clear()

    assert len(requests) == 1


def test_new_key_is_rejected_until_refresh_cooldown_expires(monkeypatch):
    old_key = ec.generate_private_key(ec.SECP256R1())
    new_key = ec.generate_private_key(ec.SECP256R1())
    published_jwks = {"keys": [_public_jwk(old_key, "old-key")]}
    requests = _mock_jwks_http(monkeypatch, lambda: published_jwks)
    _get_jwks_client.cache_clear()
    try:
        with _make_client(_settings()) as client:
            old_response = client.get(
                "/test-user",
                headers={
                    "Authorization": (
                        "Bearer "
                        + _create_token(old_key, token_headers={"kid": "old-key"})
                    )
                },
            )
            assert old_response.status_code == 200
            published_jwks = {
                "keys": [
                    _public_jwk(old_key, "old-key"),
                    _public_jwk(new_key, "new-key"),
                ]
            }
            new_token = _create_token(
                new_key,
                token_headers={"kid": "new-key"},
            )
            rejected_response = client.get(
                "/test-user",
                headers={"Authorization": f"Bearer {new_token}"},
            )
            assert rejected_response.status_code == 401
            assert len(requests) == 1

            _expire_jwks_cooldown()
            accepted_response = client.get(
                "/test-user",
                headers={"Authorization": f"Bearer {new_token}"},
            )
    finally:
        _get_jwks_client.cache_clear()

    assert accepted_response.status_code == 200
    assert len(requests) == 2


@pytest.mark.parametrize(
    ("key_shape", "expected_status"),
    [
        ("wrong-type", 401),
        ("wrong-curve", 401),
        ("missing-material", 503),
        ("malformed-material", 503),
    ],
)
def test_incompatible_jwks_keys_are_rejected(
    monkeypatch,
    key_shape,
    expected_status,
):
    private_key = ec.generate_private_key(ec.SECP256R1())
    token = _create_token(private_key)
    if key_shape == "wrong-type":
        jwk = json.loads(
            RSAAlgorithm.to_jwk(
                rsa.generate_private_key(public_exponent=65537, key_size=2048)
                .public_key()
            )
        )
        jwk.update({"alg": "RS256", "kid": _KID, "use": "sig"})
    elif key_shape == "wrong-curve":
        private_key = ec.generate_private_key(ec.SECP384R1())
        jwk = _public_jwk(private_key)
        token = _create_non_p256_es256_token(private_key)
    else:
        jwk = _public_jwk(private_key)
        if key_shape == "missing-material":
            jwk.pop("x")
        else:
            jwk["x"] = "!malformed-key-material!"

    requests = _mock_jwks_http(
        monkeypatch,
        lambda: {"keys": [jwk]},
    )
    _get_jwks_client.cache_clear()
    try:
        with _make_client(_settings()) as client:
            response = client.get(
                "/test-user",
                headers={"Authorization": f"Bearer {token}"},
            )
    finally:
        _get_jwks_client.cache_clear()

    assert response.status_code == expected_status
    assert token not in response.text
    assert len(requests) == 1


@pytest.mark.parametrize(
    ("missing_claims", "claim_overrides"),
    [
        (("iss",), {}),
        ((), {"iss": "https://wrong.example/auth/v1"}),
        (("aud",), {}),
        ((), {"aud": "wrong-audience"}),
        ((), {"aud": 42}),
        (("sub",), {}),
        ((), {"sub": "not-a-uuid"}),
    ],
)
def test_missing_or_invalid_identity_claims_are_rejected(
    monkeypatch,
    missing_claims,
    claim_overrides,
):
    private_key = ec.generate_private_key(ec.SECP256R1())
    _mock_jwks_http(
        monkeypatch,
        lambda: {"keys": [_public_jwk(private_key)]},
    )
    _get_jwks_client.cache_clear()
    try:
        token = _create_token(
            private_key,
            missing_claims=missing_claims,
            **claim_overrides,
        )
        with _make_client(_settings()) as client:
            response = client.get(
                "/test-user",
                headers={"Authorization": f"Bearer {token}"},
            )
    finally:
        _get_jwks_client.cache_clear()

    assert response.status_code == 401
    assert token not in response.text


def test_missing_kid_is_rejected_without_fetching_jwks(monkeypatch):
    requests = _mock_jwks_http(monkeypatch, lambda: {"keys": []})
    _get_jwks_client.cache_clear()
    try:
        token = _create_token(
            ec.generate_private_key(ec.SECP256R1()),
            token_headers={},
        )
        with _make_client(_settings()) as client:
            response = client.get(
                "/test-user",
                headers={"Authorization": f"Bearer {token}"},
            )
    finally:
        _get_jwks_client.cache_clear()

    assert response.status_code == 401
    assert requests == []
    assert token not in response.text


@pytest.mark.parametrize("token", ["not-a-jwt", "a.b.c", "eyJhbGciOi"])
def test_malformed_token_structure_is_rejected(monkeypatch, token):
    requests = _mock_jwks_http(monkeypatch, lambda: {"keys": []})
    _get_jwks_client.cache_clear()
    try:
        with _make_client(_settings()) as client:
            response = client.get(
                "/test-user",
                headers={"Authorization": f"Bearer {token}"},
            )
    finally:
        _get_jwks_client.cache_clear()

    assert response.status_code == 401
    assert requests == []
    assert token not in response.text


@pytest.mark.parametrize(
    "fetch_error",
    [
        TimeoutError("private timeout detail"),
        URLError(ConnectionError("private connection detail")),
    ],
)
def test_jwks_timeout_and_connection_failures_are_sanitized(
    monkeypatch,
    fetch_error,
):
    class FailingOpener:
        def open(self, request, timeout):
            raise fetch_error

    monkeypatch.setattr(
        "jwt.jwks_client.urllib.request.build_opener",
        lambda *handlers: FailingOpener(),
    )
    _get_jwks_client.cache_clear()
    try:
        token = _create_token(ec.generate_private_key(ec.SECP256R1()))
        with _make_client(_settings()) as client:
            response = client.get(
                "/test-user",
                headers={"Authorization": f"Bearer {token}"},
            )
    finally:
        _get_jwks_client.cache_clear()

    assert response.status_code == 503
    assert token not in response.text
    assert "private" not in response.text


def test_unexpected_jwks_fetch_failure_does_not_expose_details(monkeypatch):
    class FailingOpener:
        def open(self, request, timeout):
            raise RuntimeError("private internal JWKS detail")

    monkeypatch.setattr(
        "jwt.jwks_client.urllib.request.build_opener",
        lambda *handlers: FailingOpener(),
    )
    _get_jwks_client.cache_clear()
    try:
        token = _create_token(ec.generate_private_key(ec.SECP256R1()))
        with _make_client(
            _settings(),
            raise_server_exceptions=False,
        ) as client:
            response = client.get(
                "/test-user",
                headers={"Authorization": f"Bearer {token}"},
            )
    finally:
        _get_jwks_client.cache_clear()

    assert response.status_code == 503
    assert token not in response.text
    assert "private internal JWKS detail" not in response.text
