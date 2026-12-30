import base64
import json
import math
import re
import time
from uuid import UUID

from fastapi import HTTPException, Request

from js import Object, Uint8Array, crypto, fetch
from pyodide.ffi import to_js


_JWKS_CACHE = {}
_JWKS_CACHE_TTL_SECONDS = 3600
_CLOCK_SKEW_SECONDS = 30
_MAX_TOKEN_LENGTH = 16384


def unauthorized():
    raise HTTPException(
        status_code=401,
        detail="Bearer token tidak valid atau sudah kedaluwarsa.",
        headers={"WWW-Authenticate": "Bearer"},
    )


def _decode_base64url(value):
    if not isinstance(value, str) or not re.fullmatch(
        r"[A-Za-z0-9_-]+", value
    ):
        raise ValueError("Invalid base64url value.")

    padded = value + ("=" * ((4 - len(value) % 4) % 4))

    return base64.b64decode(
        padded,
        altchars=b"-_",
        validate=True,
    )


def _reject_duplicate_json_keys(pairs):
    result = {}

    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON key.")

        result[key] = value

    return result


def _reject_json_constant(value):
    raise ValueError("Non-standard JSON numeric constant.")


def _decode_json_segment(value):
    decoded = _decode_base64url(value)

    result = json.loads(
        decoded.decode("utf-8"),
        object_pairs_hook=_reject_duplicate_json_keys,
        parse_constant=_reject_json_constant,
    )

    if not isinstance(result, dict):
        raise ValueError("JWT segment must be a JSON object.")

    return result


def _get_auth_config(env):
    try:
        jwks_url = str(env.NEON_AUTH_JWKS_URL)
        issuer = str(env.NEON_AUTH_ISSUER)
        audience = str(env.NEON_AUTH_AUDIENCE)
    except Exception:
        raise HTTPException(
            status_code=503,
            detail="Konfigurasi autentikasi belum tersedia.",
        )

    if not all((jwks_url, issuer, audience)):
        raise HTTPException(
            status_code=503,
            detail="Konfigurasi autentikasi belum lengkap.",
        )

    if not jwks_url.startswith("https://"):
        raise HTTPException(
            status_code=503,
            detail="URL JWKS harus menggunakan HTTPS.",
        )

    return jwks_url, issuer, audience


async def _load_jwks(jwks_url, force_refresh=False):
    now = time.time()
    cached = _JWKS_CACHE.get(jwks_url)

    if (
        not force_refresh
        and cached is not None
        and now - cached["fetched_at"] < _JWKS_CACHE_TTL_SECONDS
    ):
        return cached["keys"]

    try:
        response = await fetch(jwks_url)

        if not response.ok:
            raise RuntimeError("JWKS endpoint returned an error.")

        payload = await response.json()

        if hasattr(payload, "to_py"):
            payload = payload.to_py()

        if not isinstance(payload, dict):
            raise RuntimeError("Invalid JWKS response.")

        keys = payload.get("keys")

        if not isinstance(keys, list) or not keys:
            raise RuntimeError("JWKS contains no keys.")

        _JWKS_CACHE[jwks_url] = {
            "fetched_at": now,
            "keys": keys,
        }

        return keys

    except Exception as exc:
        print(
            "Neon JWKS fetch error:",
            type(exc).__name__,
        )

        raise HTTPException(
            status_code=503,
            detail="Tidak dapat mengambil kunci autentikasi.",
        )


def _find_jwk(keys, kid):
    for key in keys:
        if isinstance(key, dict) and key.get("kid") == kid:
            return key

    return None


def _validate_jwk(jwk):
    if not isinstance(jwk, dict):
        unauthorized()

    if (
        jwk.get("kty") != "OKP"
        or jwk.get("crv") != "Ed25519"
        or not isinstance(jwk.get("x"), str)
    ):
        unauthorized()

    if jwk.get("alg") not in (None, "EdDSA"):
        unauthorized()

    if jwk.get("use") not in (None, "sig"):
        unauthorized()

    key_ops = jwk.get("key_ops")

    if key_ops is not None:
        if not isinstance(key_ops, list) or "verify" not in key_ops:
            unauthorized()

    try:
        public_key_bytes = _decode_base64url(jwk["x"])

        if len(public_key_bytes) != 32:
            unauthorized()

    except Exception:
        unauthorized()


def _uint8_array(data):
    result = Uint8Array.new(len(data))
    result.assign(data)
    return result


async def _verify_ed25519(jwk, signing_input, signature):
    _validate_jwk(jwk)

    if len(signature) != 64:
        unauthorized()

    import_key_data = {
        "kty": "OKP",
        "crv": "Ed25519",
        "x": jwk["x"],
        "ext": False,
        "key_ops": ["verify"],
    }

    try:
        crypto_key = await crypto.subtle.importKey(
            "jwk",
            to_js(
                import_key_data,
                dict_converter=Object.fromEntries,
            ),
            to_js(
                {"name": "Ed25519"},
                dict_converter=Object.fromEntries,
            ),
            False,
            to_js(["verify"]),
        )

        valid = await crypto.subtle.verify(
            to_js(
                {"name": "Ed25519"},
                dict_converter=Object.fromEntries,
            ),
            crypto_key,
            _uint8_array(signature),
            _uint8_array(signing_input),
        )

        return bool(valid)

    except HTTPException:
        raise

    except Exception as exc:
        print(
            "JWT cryptographic verification error:",
            type(exc).__name__,
        )

        raise HTTPException(
            status_code=503,
            detail="Layanan verifikasi token tidak tersedia.",
        )


def _numeric_claim(claims, name):
    value = claims.get(name)

    if isinstance(value, bool) or not isinstance(value, (int, float)):
        unauthorized()

    try:
        number = float(value)
    except (OverflowError, ValueError):
        unauthorized()

    if not math.isfinite(number):
        unauthorized()

    return number


def _validate_claims(claims, issuer, audience):
    if claims.get("iss") != issuer:
        unauthorized()

    token_audience = claims.get("aud")

    if isinstance(token_audience, str):
        audience_valid = token_audience == audience
    elif isinstance(token_audience, list):
        audience_valid = audience in token_audience
    else:
        audience_valid = False

    if not audience_valid:
        unauthorized()

    subject = claims.get("sub")

    if not isinstance(subject, str):
        unauthorized()

    try:
        normalized_subject = str(UUID(subject))
    except (ValueError, TypeError, AttributeError):
        unauthorized()

    now = time.time()
    exp = _numeric_claim(claims, "exp")
    issued_at = _numeric_claim(claims, "iat")

    if exp <= now - _CLOCK_SKEW_SECONDS:
        unauthorized()

    if issued_at > now + _CLOCK_SKEW_SECONDS:
        unauthorized()

    if issued_at >= exp:
        unauthorized()

    if "nbf" in claims:
        not_before = _numeric_claim(claims, "nbf")

        if not_before > now + _CLOCK_SKEW_SECONDS:
            unauthorized()

    result = dict(claims)
    result["sub"] = normalized_subject

    return result


async def verify_bearer_token(authorization, env):
    if not isinstance(authorization, str):
        unauthorized()

    scheme, separator, token = authorization.partition(" ")

    if (
        not separator
        or scheme.lower() != "bearer"
        or not token
        or token != token.strip()
        or " " in token
        or len(token) > _MAX_TOKEN_LENGTH
    ):
        unauthorized()

    parts = token.split(".")

    if len(parts) != 3:
        unauthorized()

    encoded_header, encoded_payload, encoded_signature = parts

    try:
        header = _decode_json_segment(encoded_header)
        payload = _decode_json_segment(encoded_payload)
        signature = _decode_base64url(encoded_signature)
        signing_input = (
            encoded_header + "." + encoded_payload
        ).encode("ascii")
    except Exception:
        unauthorized()

    if header.get("alg") != "EdDSA":
        unauthorized()

    kid = header.get("kid")

    if not isinstance(kid, str) or not kid:
        unauthorized()

    jwks_url, issuer, audience = _get_auth_config(env)

    keys = await _load_jwks(jwks_url)
    jwk = _find_jwk(keys, kid)

    # Key ID yang belum dikenal memicu refresh JWKS.
    if jwk is None:
        keys = await _load_jwks(
            jwks_url,
            force_refresh=True,
        )
        jwk = _find_jwk(keys, kid)

    if jwk is None:
        unauthorized()

    signature_valid = await _verify_ed25519(
        jwk,
        signing_input,
        signature,
    )

    if not signature_valid:
        unauthorized()

    return _validate_claims(
        payload,
        issuer,
        audience,
    )

async def get_current_user(request: Request):
    """
    FastAPI dependency untuk memperoleh identitas pengguna
    berdasarkan Bearer JWT yang sudah diverifikasi.
    """

    env = request.scope.get("env")

    if env is None:
        raise HTTPException(
            status_code=503,
            detail="Cloudflare environment tidak tersedia.",
        )

    authorization = request.headers.get("authorization")

    return await verify_bearer_token(
        authorization,
        env,
    )
