import time
from unittest.mock import AsyncMock

import httpx
import jwt
import pytest

from src.internal_client import InternalClient, InternalClientError


def test_initial_client_is_singleton(initial_client):
    client = InternalClient(
        base_url="http://another-url",
        service_id="service_id_2",
        service_token="service_token_2",
        gateway_name="gateway_name_2",
        access_token_expire_sec=100,
        jwt_secret="jwt_secret_2",
    )

    assert initial_client is client
    assert client.service_id == "service_id"


def test_get_headers(initial_client):
    headers = initial_client._get_headers(
        user_context="user-context", request_id="request-id"
    )

    assert headers == {
        "X-Service-ID": "service_id",
        "X-Service-Token": "service_token",
        "X-User-Context": "user-context",
        "X-Request-ID": "request-id",
    }


def test_build_user_context_valid_claims(initial_client):
    claims = {
        "user_id": 123,
        "is_active": True,
        "is_superuser": False,
    }

    before = int(time.time())
    token = initial_client._build_user_context(claims)
    after = int(time.time())

    payload = jwt.decode(
        token,
        "jwt_secret",
        algorithms=["HS256"],
        audience="gateway_name",
    )

    assert payload["sub"] == "123"
    assert payload["is_active"] is True
    assert payload["is_superuser"] is False
    assert payload["aud"] == "gateway_name"
    assert before + 50 <= payload["exp"] <= after + 50


@pytest.mark.parametrize(
    "claims",
    [
        None,
        {},
        {"is_active": True, "is_superuser": False},
        {"id": 123, "is_superuser": False},
        {"id": 123, "is_active": True},
    ],
)
def test_build_user_context_invalid_claims(initial_client, claims):
    with pytest.raises(ValueError):
        initial_client._build_user_context(claims)


@pytest.mark.anyio
async def test_request_success(initial_client):
    response = httpx.Response(
        200,
        json={"ok": True},
        request=httpx.Request("GET", "http://localhost/test"),
    )
    initial_client.client.request = AsyncMock(return_value=response)

    result = await initial_client._request(
        method="GET",
        path="/test",
        user_context="test-token",
        request_id="request-id",
        params={"id": 123},
        json=None,
    )

    assert result.status_code == 200
    assert result.json() == {"ok": True}

    initial_client.client.request.assert_awaited_once_with(
        "GET",
        "/test",
        headers={
            "X-Service-ID": "service_id",
            "X-Service-Token": "service_token",
            "X-User-Context": "test-token",
            "X-Request-ID": "request-id",
        },
        params={"id": 123},
        json=None,
    )


@pytest.mark.anyio
async def test_request_merges_extra_headers(initial_client):
    response = httpx.Response(
        200,
        json={"ok": True},
        request=httpx.Request("GET", "http://localhost/test"),
    )
    initial_client.client.request = AsyncMock(return_value=response)

    await initial_client._request(
        method="GET",
        path="/test",
        user_context="test-token",
        request_id="request-id",
        headers={
            "X-Timestamp": "1786960000",
            "X-Nonce": "nonce",
            "X-Signature": "signature",
            "X-Service-Token": "custom-token",
        },
    )

    initial_client.client.request.assert_awaited_once_with(
        "GET",
        "/test",
        headers={
            "X-Service-ID": "service_id",
            "X-Service-Token": "custom-token",
            "X-User-Context": "test-token",
            "X-Request-ID": "request-id",
            "X-Timestamp": "1786960000",
            "X-Nonce": "nonce",
            "X-Signature": "signature",
        },
        params=None,
        json=None,
    )


@pytest.mark.anyio
@pytest.mark.parametrize("status_code", [400, 401, 404, 422, 500])
async def test_request_http_error(initial_client, status_code):
    response = httpx.Response(
        status_code,
        json={"detail": "error"},
        request=httpx.Request("GET", "http://localhost/test"),
    )
    initial_client.client.request = AsyncMock(return_value=response)

    with pytest.raises(InternalClientError) as exc_info:
        await initial_client._request(
            method="GET",
            path="/test",
            user_context="test-token",
            request_id="request-id",
        )

    error = exc_info.value
    assert isinstance(error, httpx.HTTPStatusError)
    assert error.status_code == status_code
    assert error.response is response
    assert error.response.status_code == status_code
    assert str(status_code) in str(error)


@pytest.mark.anyio
async def test_request_connection_error(initial_client):
    initial_client.client.request = AsyncMock(
        side_effect=httpx.ConnectError("Connection failed")
    )

    with pytest.raises(httpx.ConnectError, match="Connection failed"):
        await initial_client._request(
            method="GET",
            path="/test",
            user_context="test-token",
            request_id="request-id",
        )


@pytest.mark.anyio
async def test_request_timeout(initial_client):
    initial_client.client.request = AsyncMock(
        side_effect=httpx.TimeoutException("Request timed out")
    )

    with pytest.raises(httpx.TimeoutException, match="Request timed out"):
        await initial_client._request(
            method="GET",
            path="/test",
            user_context="test-token",
            request_id="request-id",
        )


@pytest.mark.anyio
async def test_request_passes_request_id(initial_client):
    initial_client._request = AsyncMock(
        return_value=httpx.Response(200),
    )

    await initial_client.request(
        method="GET",
        path="/test",
        user_context="test-token",
        request_id="request-id",
        params={"id": 123},
        json=None,
    )

    initial_client._request.assert_awaited_once_with(
        method="GET",
        path="/test",
        user_context="test-token",
        request_id="request-id",
        params={"id": 123},
        json=None,
        headers=None,
    )


@pytest.mark.anyio
async def test_close(initial_client):
    initial_client.client.aclose = AsyncMock()
    await initial_client.close()
    initial_client.client.aclose.assert_awaited_once()
