import base64
import json
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))


class HTTPException(Exception):
    def __init__(self, status_code, detail=None, headers=None):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail
        self.headers = headers


# Stub hanya untuk mengimpor modul di CPython lokal.
# Tidak menggantikan pengujian Web Crypto di Worker.
class RequestStub:
    def __init__(self, scope=None, headers=None):
        self.scope = scope or {}
        self.headers = headers or {}


fastapi_stub = types.ModuleType("fastapi")
fastapi_stub.HTTPException = HTTPException
fastapi_stub.Request = RequestStub
sys.modules["fastapi"] = fastapi_stub

js_stub = types.ModuleType("js")
js_stub.Object = object()
js_stub.Uint8Array = object()
js_stub.crypto = object()
js_stub.fetch = object()
sys.modules["js"] = js_stub

pyodide_stub = types.ModuleType("pyodide")
pyodide_stub.__path__ = []

ffi_stub = types.ModuleType("pyodide.ffi")
ffi_stub.to_js = lambda value, **kwargs: value

sys.modules["pyodide"] = pyodide_stub
sys.modules["pyodide.ffi"] = ffi_stub

import auth


NOW = 2_000_000_000
VALID_USER_ID = "c73e43a7-fd40-45ef-9f1e-ca4fd9ffe9d0"


def b64url(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def valid_claims():
    return {
        "iss": "https://issuer.example",
        "aud": "https://audience.example",
        "sub": VALID_USER_ID,
        "exp": NOW + 300,
        "iat": NOW - 60,
        "nbf": NOW - 30,
    }


def make_token(header=None, payload=None, signature=None):
    header = header or {
        "alg": "EdDSA",
        "kid": "test-key",
        "typ": "JWT",
    }

    payload = payload or valid_claims()
    signature = signature if signature is not None else b"S" * 64

    encoded_header = b64url(
        json.dumps(header, separators=(",", ":")).encode()
    )

    encoded_payload = b64url(
        json.dumps(payload, separators=(",", ":")).encode()
    )

    encoded_signature = b64url(signature)

    return ".".join([
        encoded_header,
        encoded_payload,
        encoded_signature,
    ])


class StrictJsonTests(unittest.TestCase):

    def assert_invalid_json(self, raw):
        encoded = b64url(raw)

        with self.assertRaises(ValueError):
            auth._decode_json_segment(encoded)

    def test_valid_json_object(self):
        result = auth._decode_json_segment(
            b64url(b'{"alg":"EdDSA","kid":"test"}')
        )
        self.assertEqual(result["alg"], "EdDSA")

    def test_duplicate_top_level_key_rejected(self):
        self.assert_invalid_json(
            b'{"alg":"EdDSA","alg":"none"}'
        )

    def test_duplicate_nested_key_rejected(self):
        self.assert_invalid_json(
            b'{"claims":{"sub":"a","sub":"b"}}'
        )

    def test_nan_rejected(self):
        self.assert_invalid_json(b'{"exp":NaN}')

    def test_positive_infinity_rejected(self):
        self.assert_invalid_json(b'{"exp":Infinity}')

    def test_negative_infinity_rejected(self):
        self.assert_invalid_json(b'{"exp":-Infinity}')

    def test_json_array_rejected(self):
        self.assert_invalid_json(b'["EdDSA"]')


class ClaimValidationTests(unittest.TestCase):

    def setUp(self):
        self.clock = patch.object(
            auth.time,
            "time",
            return_value=NOW,
        )
        self.clock.start()

    def tearDown(self):
        self.clock.stop()

    def assert_unauthorized(self, function, *args):
        with self.assertRaises(HTTPException) as context:
            function(*args)

        self.assertEqual(context.exception.status_code, 401)

    def test_valid_claims(self):
        result = auth._validate_claims(
            valid_claims(),
            "https://issuer.example",
            "https://audience.example",
        )

        self.assertEqual(result["sub"], VALID_USER_ID)

    def test_audience_array_supported(self):
        claims = valid_claims()
        claims["aud"] = [
            "https://other.example",
            "https://audience.example",
        ]

        result = auth._validate_claims(
            claims,
            "https://issuer.example",
            "https://audience.example",
        )

        self.assertEqual(result["sub"], VALID_USER_ID)

    def test_wrong_issuer_rejected(self):
        claims = valid_claims()
        claims["iss"] = "https://wrong.example"

        self.assert_unauthorized(
            auth._validate_claims,
            claims,
            "https://issuer.example",
            "https://audience.example",
        )

    def test_missing_issuer_rejected(self):
        claims = valid_claims()
        claims.pop("iss")

        self.assert_unauthorized(
            auth._validate_claims,
            claims,
            "https://issuer.example",
            "https://audience.example",
        )

    def test_wrong_audience_rejected(self):
        claims = valid_claims()
        claims["aud"] = "https://wrong.example"

        self.assert_unauthorized(
            auth._validate_claims,
            claims,
            "https://issuer.example",
            "https://audience.example",
        )

    def test_missing_audience_rejected(self):
        claims = valid_claims()
        claims.pop("aud")

        self.assert_unauthorized(
            auth._validate_claims,
            claims,
            "https://issuer.example",
            "https://audience.example",
        )

    def test_invalid_subject_rejected(self):
        claims = valid_claims()
        claims["sub"] = "not-a-uuid"

        self.assert_unauthorized(
            auth._validate_claims,
            claims,
            "https://issuer.example",
            "https://audience.example",
        )

    def test_expired_token_rejected(self):
        claims = valid_claims()
        claims["exp"] = NOW - 100

        self.assert_unauthorized(
            auth._validate_claims,
            claims,
            "https://issuer.example",
            "https://audience.example",
        )

    def test_future_issued_at_rejected(self):
        claims = valid_claims()
        claims["iat"] = NOW + 100

        self.assert_unauthorized(
            auth._validate_claims,
            claims,
            "https://issuer.example",
            "https://audience.example",
        )

    def test_future_not_before_rejected(self):
        claims = valid_claims()
        claims["nbf"] = NOW + 100

        self.assert_unauthorized(
            auth._validate_claims,
            claims,
            "https://issuer.example",
            "https://audience.example",
        )

    def test_missing_exp_rejected(self):
        claims = valid_claims()
        claims.pop("exp")

        self.assert_unauthorized(
            auth._validate_claims,
            claims,
            "https://issuer.example",
            "https://audience.example",
        )

    def test_missing_iat_rejected(self):
        claims = valid_claims()
        claims.pop("iat")

        self.assert_unauthorized(
            auth._validate_claims,
            claims,
            "https://issuer.example",
            "https://audience.example",
        )

    def test_nan_exp_rejected(self):
        claims = valid_claims()
        claims["exp"] = float("nan")

        self.assert_unauthorized(
            auth._validate_claims,
            claims,
            "https://issuer.example",
            "https://audience.example",
        )

    def test_infinite_iat_rejected(self):
        claims = valid_claims()
        claims["iat"] = float("inf")

        self.assert_unauthorized(
            auth._validate_claims,
            claims,
            "https://issuer.example",
            "https://audience.example",
        )

    def test_boolean_exp_rejected(self):
        claims = valid_claims()
        claims["exp"] = True

        self.assert_unauthorized(
            auth._validate_claims,
            claims,
            "https://issuer.example",
            "https://audience.example",
        )

    def test_string_iat_rejected(self):
        claims = valid_claims()
        claims["iat"] = str(NOW)

        self.assert_unauthorized(
            auth._validate_claims,
            claims,
            "https://issuer.example",
            "https://audience.example",
        )


class TokenVerificationTests(unittest.IsolatedAsyncioTestCase):

    async def asyncSetUp(self):
        self.config_patch = patch.object(
            auth,
            "_get_auth_config",
            return_value=(
                "https://jwks.example",
                "https://issuer.example",
                "https://audience.example",
            ),
        )
        self.load_patch = patch.object(
            auth,
            "_load_jwks",
            new_callable=AsyncMock,
        )
        self.verify_patch = patch.object(
            auth,
            "_verify_ed25519",
            new_callable=AsyncMock,
        )

        self.config_patch.start()
        self.load_mock = self.load_patch.start()
        self.verify_mock = self.verify_patch.start()

        self.load_mock.return_value = [{
            "kid": "test-key",
            "kty": "OKP",
            "crv": "Ed25519",
            "alg": "EdDSA",
            "use": "sig",
            "x": b64url(b"K" * 32),
        }]

        self.verify_mock.return_value = True

    async def asyncTearDown(self):
        self.verify_patch.stop()
        self.load_patch.stop()
        self.config_patch.stop()

    async def assert_token_rejected(self, token):
        with self.assertRaises(HTTPException) as context:
            await auth.verify_bearer_token(
                "Bearer " + token,
                object(),
            )

        self.assertEqual(context.exception.status_code, 401)

    async def test_valid_token(self):
        token = make_token()

        with patch.object(auth.time, "time", return_value=NOW):
            claims = await auth.verify_bearer_token(
                "Bearer " + token,
                object(),
            )

        self.assertEqual(claims["sub"], VALID_USER_ID)
        self.verify_mock.assert_awaited_once()

    async def test_empty_authorization_rejected(self):
        with self.assertRaises(HTTPException) as context:
            await auth.verify_bearer_token(None, object())

        self.assertEqual(context.exception.status_code, 401)

    async def test_wrong_scheme_rejected(self):
        with self.assertRaises(HTTPException) as context:
            await auth.verify_bearer_token(
                "Basic abc",
                object(),
            )

        self.assertEqual(context.exception.status_code, 401)

    async def test_malformed_token_rejected(self):
        await self.assert_token_rejected("one.two")

    async def test_extra_segment_rejected(self):
        await self.assert_token_rejected("one.two.three.four")

    async def test_none_algorithm_rejected(self):
        token = make_token(header={
            "alg": "none",
            "kid": "test-key",
        })

        await self.assert_token_rejected(token)
        self.load_mock.assert_not_awaited()

    async def test_hs256_algorithm_rejected(self):
        token = make_token(header={
            "alg": "HS256",
            "kid": "test-key",
        })

        await self.assert_token_rejected(token)

    async def test_duplicate_header_key_rejected(self):
        raw_header = b'{"alg":"EdDSA","alg":"none","kid":"test-key"}'

        payload = b64url(
            json.dumps(valid_claims()).encode()
        )

        token = (
            b64url(raw_header)
            + "."
            + payload
            + "."
            + b64url(b"S" * 64)
        )

        await self.assert_token_rejected(token)
        self.load_mock.assert_not_awaited()

    async def test_unknown_key_id_rejected_after_refresh(self):
        token = make_token(header={
            "alg": "EdDSA",
            "kid": "unknown-key",
        })

        await self.assert_token_rejected(token)

        self.assertEqual(
            self.load_mock.await_count,
            2,
        )

    async def test_invalid_signature_rejected(self):
        self.verify_mock.return_value = False

        await self.assert_token_rejected(make_token())

    async def test_wrong_claim_rejected(self):
        claims = valid_claims()
        claims["aud"] = "https://wrong.example"

        await self.assert_token_rejected(
            make_token(payload=claims)
        )

    async def test_nan_payload_rejected(self):
        raw_payload = (
            b'{"iss":"https://issuer.example",'
            b'"aud":"https://audience.example",'
            b'"sub":"' + VALID_USER_ID.encode() +
            b'","exp":NaN,"iat":1999999900}'
        )

        token = (
            b64url(json.dumps({
                "alg": "EdDSA",
                "kid": "test-key",
            }).encode())
            + "."
            + b64url(raw_payload)
            + "."
            + b64url(b"S" * 64)
        )

        await self.assert_token_rejected(token)


class CurrentUserDependencyTests(unittest.IsolatedAsyncioTestCase):

    async def test_missing_cloudflare_environment_returns_503(self):
        request = RequestStub(
            scope={},
            headers={"authorization": "Bearer test-token"},
        )

        with self.assertRaises(HTTPException) as context:
            await auth.get_current_user(request)

        self.assertEqual(context.exception.status_code, 503)

    async def test_dependency_forwards_bearer_and_environment(self):
        env = object()

        request = RequestStub(
            scope={"env": env},
            headers={"authorization": "Bearer test-token"},
        )

        expected = {
            "sub": VALID_USER_ID,
            "exp": NOW + 300,
        }

        with patch.object(
            auth,
            "verify_bearer_token",
            new_callable=AsyncMock,
        ) as verifier:

            verifier.return_value = expected

            result = await auth.get_current_user(request)

            verifier.assert_awaited_once_with(
                "Bearer test-token",
                env,
            )

        self.assertEqual(result, expected)

    async def test_missing_authorization_is_forwarded_to_verifier(self):
        env = object()

        request = RequestStub(
            scope={"env": env},
            headers={},
        )

        with patch.object(
            auth,
            "verify_bearer_token",
            new_callable=AsyncMock,
        ) as verifier:

            verifier.return_value = {"sub": VALID_USER_ID}

            result = await auth.get_current_user(request)

            verifier.assert_awaited_once_with(None, env)

        self.assertEqual(result["sub"], VALID_USER_ID)

if __name__ == "__main__":
    unittest.main(verbosity=2)