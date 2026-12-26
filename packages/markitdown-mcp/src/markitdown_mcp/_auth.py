import asyncio
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

import jwt
from jwt import PyJWKClient, PyJWTError
from mcp.server.auth.provider import AccessToken, TokenVerifier
from mcp.server.auth.settings import AuthSettings
from pydantic import AnyHttpUrl

REQUIRED_SCOPE = "convert:document"


class Auth0TokenVerifier(TokenVerifier):
    def __init__(
        self,
        *,
        issuer: str,
        audience: str,
        allowed_subject: str,
        jwks_url: str,
    ) -> None:
        self._issuer = issuer
        self._audience = audience
        self._allowed_subject = allowed_subject
        self._jwks_client = PyJWKClient(jwks_url, cache_keys=True, timeout=5)

    async def verify_token(self, token: str) -> AccessToken | None:
        try:
            signing_key = await asyncio.to_thread(
                self._jwks_client.get_signing_key_from_jwt, token
            )
            claims = await asyncio.to_thread(self._decode_token, token, signing_key.key)
        except PyJWTError:
            return None

        subject = claims.get("sub")
        client_id = claims.get("azp")
        raw_scope = claims.get("scope", "")
        if (
            subject != self._allowed_subject
            or not isinstance(client_id, str)
            or not client_id
            or not isinstance(raw_scope, str)
        ):
            return None

        return AccessToken(
            token=token,
            client_id=client_id,
            scopes=raw_scope.split(),
            expires_at=claims["exp"],
            resource=self._audience,
            subject=subject,
            claims={"iss": claims["iss"]},
        )

    def _decode_token(self, token: str, signing_key: Any) -> dict[str, Any]:
        claims = jwt.decode(
            token,
            signing_key,
            algorithms=["RS256"],
            audience=self._audience,
            issuer=self._issuer,
            options={"require": ["exp", "iss", "sub", "aud", "azp"]},
        )
        if not isinstance(claims, dict):
            raise PyJWTError("JWT claims must be an object")
        return claims


@dataclass(frozen=True)
class Auth0Config:
    settings: AuthSettings
    token_verifier: Auth0TokenVerifier


def auth0_config_from_environment(
    environment: Mapping[str, str],
) -> Auth0Config | None:
    variable_names = (
        "MARKITDOWN_AUTH0_ISSUER",
        "MARKITDOWN_AUTH0_AUDIENCE",
        "MARKITDOWN_AUTH0_ALLOWED_SUB",
        "MARKITDOWN_PUBLIC_URL",
    )
    configured = [environment.get(name, "").strip() for name in variable_names]
    if not any(configured):
        return None
    if not all(configured):
        missing = [name for name, value in zip(variable_names, configured) if not value]
        raise ValueError(
            "Auth0 configuration is incomplete; set: " + ", ".join(missing)
        )

    issuer, audience, allowed_subject, public_url = configured
    resource_url = f"{public_url.rstrip('/')}/mcp"
    for label, url in (("Auth0 issuer", issuer), ("public URL", public_url)):
        parsed = urlsplit(url)
        if (
            parsed.scheme != "https"
            or not parsed.netloc
            or parsed.username
            or parsed.password
            or parsed.query
            or parsed.fragment
            or parsed.path not in ("", "/")
        ):
            raise ValueError(
                f"{label} must be an HTTPS origin without a path, credentials, "
                "query, or fragment"
            )
    if not issuer.endswith("/"):
        raise ValueError("MARKITDOWN_AUTH0_ISSUER must end with '/'")
    if audience != resource_url:
        raise ValueError(
            "MARKITDOWN_AUTH0_AUDIENCE must equal MARKITDOWN_PUBLIC_URL + '/mcp'"
        )

    settings = AuthSettings(
        issuer_url=AnyHttpUrl(issuer),
        resource_server_url=AnyHttpUrl(resource_url),
        required_scopes=[REQUIRED_SCOPE],
        scopes_supported=[REQUIRED_SCOPE],
        validate_token_resource=True,
    )
    verifier = Auth0TokenVerifier(
        issuer=issuer,
        audience=audience,
        allowed_subject=allowed_subject,
        jwks_url=f"{issuer}.well-known/jwks.json",
    )
    return Auth0Config(settings=settings, token_verifier=verifier)
