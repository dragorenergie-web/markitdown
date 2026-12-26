import asyncio
from types import SimpleNamespace
from unittest.mock import Mock

import httpx2 as httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from markitdown_mcp import __main__ as server
from markitdown_mcp import _auth
from mcp.server.mcpserver import MCPServer

AUTH0_ENV = {
    "MARKITDOWN_AUTH0_ISSUER": "https://tenant.example.auth0.com/",
    "MARKITDOWN_AUTH0_AUDIENCE": "https://markitdown.example/mcp",
    "MARKITDOWN_AUTH0_ALLOWED_SUB": "auth0|user-123",
    "MARKITDOWN_PUBLIC_URL": "https://markitdown.example",
}


class FakeJwksClient:
    def __init__(self, *_args, **_kwargs):
        pass

    def get_signing_key_from_jwt(self, _token):
        return SimpleNamespace(key="verified-signing-key")


def build_verifier(monkeypatch, claims):
    monkeypatch.setattr(_auth, "PyJWKClient", FakeJwksClient)
    monkeypatch.setattr(_auth.jwt, "decode", Mock(return_value=claims))
    return _auth.Auth0TokenVerifier(
        issuer=AUTH0_ENV["MARKITDOWN_AUTH0_ISSUER"],
        audience=AUTH0_ENV["MARKITDOWN_AUTH0_AUDIENCE"],
        allowed_subject=AUTH0_ENV["MARKITDOWN_AUTH0_ALLOWED_SUB"],
        jwks_url="https://tenant.example.auth0.com/.well-known/jwks.json",
    )


def test_auth0_token_is_verified_and_scopes_are_returned(monkeypatch):
    claims = {
        "iss": AUTH0_ENV["MARKITDOWN_AUTH0_ISSUER"],
        "aud": AUTH0_ENV["MARKITDOWN_AUTH0_AUDIENCE"],
        "sub": AUTH0_ENV["MARKITDOWN_AUTH0_ALLOWED_SUB"],
        "azp": "claude-client",
        "scope": "convert:document",
        "exp": 2_000_000_000,
    }
    verifier = build_verifier(monkeypatch, claims)

    token = asyncio.run(verifier.verify_token("jwt-token"))

    assert token is not None
    assert token.subject == AUTH0_ENV["MARKITDOWN_AUTH0_ALLOWED_SUB"]
    assert token.client_id == "claude-client"
    assert token.scopes == ["convert:document"]
    assert token.resource == AUTH0_ENV["MARKITDOWN_AUTH0_AUDIENCE"]
    _auth.jwt.decode.assert_called_once_with(
        "jwt-token",
        "verified-signing-key",
        algorithms=["RS256"],
        audience=AUTH0_ENV["MARKITDOWN_AUTH0_AUDIENCE"],
        issuer=AUTH0_ENV["MARKITDOWN_AUTH0_ISSUER"],
        options={"require": ["exp", "iss", "sub", "aud", "azp"]},
    )


def test_auth0_token_for_another_user_is_rejected(monkeypatch):
    claims = {
        "iss": AUTH0_ENV["MARKITDOWN_AUTH0_ISSUER"],
        "aud": AUTH0_ENV["MARKITDOWN_AUTH0_AUDIENCE"],
        "sub": "auth0|different-user",
        "azp": "claude-client",
        "scope": "convert:document",
        "exp": 2_000_000_000,
    }
    verifier = build_verifier(monkeypatch, claims)

    assert asyncio.run(verifier.verify_token("jwt-token")) is None


def test_invalid_auth0_token_is_rejected(monkeypatch):
    verifier = build_verifier(monkeypatch, {})
    _auth.jwt.decode.side_effect = jwt.InvalidTokenError("invalid token")

    assert asyncio.run(verifier.verify_token("bad-token")) is None


def test_auth0_verifier_checks_rsa_signature_issuer_and_audience(monkeypatch):
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    monkeypatch.setattr(
        _auth,
        "PyJWKClient",
        lambda *_args, **_kwargs: SimpleNamespace(
            get_signing_key_from_jwt=lambda _token: SimpleNamespace(
                key=private_key.public_key()
            )
        ),
    )
    verifier = _auth.Auth0TokenVerifier(
        issuer=AUTH0_ENV["MARKITDOWN_AUTH0_ISSUER"],
        audience=AUTH0_ENV["MARKITDOWN_AUTH0_AUDIENCE"],
        allowed_subject=AUTH0_ENV["MARKITDOWN_AUTH0_ALLOWED_SUB"],
        jwks_url="https://tenant.example.auth0.com/.well-known/jwks.json",
    )
    claims = {
        "iss": AUTH0_ENV["MARKITDOWN_AUTH0_ISSUER"],
        "aud": AUTH0_ENV["MARKITDOWN_AUTH0_AUDIENCE"],
        "sub": AUTH0_ENV["MARKITDOWN_AUTH0_ALLOWED_SUB"],
        "azp": "claude-client",
        "scope": "convert:document",
        "exp": 2_000_000_000,
    }

    valid_token = jwt.encode(claims, private_key, algorithm="RS256")
    invalid_audience = jwt.encode(
        {**claims, "aud": "https://other.example/mcp"},
        private_key,
        algorithm="RS256",
    )
    invalid_signature = jwt.encode(
        claims,
        rsa.generate_private_key(public_exponent=65537, key_size=2048),
        algorithm="RS256",
    )

    assert asyncio.run(verifier.verify_token(valid_token)) is not None
    assert asyncio.run(verifier.verify_token(invalid_audience)) is None
    assert asyncio.run(verifier.verify_token(invalid_signature)) is None


def test_auth0_configuration_requires_all_values():
    with pytest.raises(ValueError, match="MARKITDOWN_AUTH0_ALLOWED_SUB"):
        _auth.auth0_config_from_environment(
            {
                key: value
                for key, value in AUTH0_ENV.items()
                if key != "MARKITDOWN_AUTH0_ALLOWED_SUB"
            }
        )


def test_auth0_configuration_sets_resource_and_required_scope():
    config = _auth.auth0_config_from_environment(AUTH0_ENV)

    assert config is not None
    assert (
        str(config.settings.resource_server_url)
        == AUTH0_ENV["MARKITDOWN_AUTH0_AUDIENCE"]
    )
    assert config.settings.required_scopes == [_auth.REQUIRED_SCOPE]
    assert config.settings.validate_token_resource is True


def test_empty_auth0_configuration_keeps_local_mode_optional():
    assert _auth.auth0_config_from_environment({}) is None


def test_auth0_configuration_requires_matching_https_resource():
    invalid = {**AUTH0_ENV, "MARKITDOWN_AUTH0_AUDIENCE": "https://other.example/mcp"}

    with pytest.raises(ValueError, match="must equal"):
        _auth.auth0_config_from_environment(invalid)


def test_public_http_bind_requires_authentication():
    with pytest.raises(RuntimeError, match="Configure Auth0"):
        server.create_starlette_app(server.mcp, host="0.0.0.0")


def test_authenticated_http_server_challenges_requests_without_a_token(monkeypatch):
    monkeypatch.setattr(_auth, "PyJWKClient", FakeJwksClient)
    config = _auth.auth0_config_from_environment(AUTH0_ENV)
    assert config is not None
    mcp = MCPServer(
        "protected-markitdown",
        auth=config.settings,
        token_verifier=config.token_verifier,
    )
    app = server.create_starlette_app(mcp, host="0.0.0.0")

    async def call_without_token():
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="https://markitdown.example",
                headers={"accept": "application/json, text/event-stream"},
            ) as client:
                return await client.post(
                    "/mcp",
                    json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                )

    response = asyncio.run(call_without_token())

    assert response.status_code == 401
    assert "resource_metadata" in response.headers["www-authenticate"]
