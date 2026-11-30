# Copyright (c) 2019-2026 Splunk Inc.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
from typing import Any

import httpx2
from soar_sdk.exceptions import ActionFailure

from .asset import Asset
from .consts import IPINFO_BASE_URL, IPINFO_DEFAULT_TIMEOUT


def ipinfo_request(
    asset: Asset,
    method: str,
    endpoint: str,
    *,
    headers: dict[str, str] | None = None,
    params: dict[str, Any] | list[tuple[str, Any]] | None = None,
    json_body: Any = None,
    content: str | None = None,
    timeout: float = IPINFO_DEFAULT_TIMEOUT,
    verify: bool = True,
) -> httpx2.Response:
    """Send one request to https://ipinfo.io/<endpoint> with the asset's token.

    This is the only place that adds the Authorization header, so every action
    authenticates the same way. Connection errors become ActionFailure; HTTP
    error statuses are returned to the caller to handle.
    """
    request_headers = dict(headers or {})
    if asset.token:
        # The asset token wins: drop a caller's Authorization header in any case
        # (e.g. "authorization") so ipinfo never gets two credentials
        request_headers = {
            name: value
            for name, value in request_headers.items()
            if name.lower() != "authorization"
        }
        request_headers["Authorization"] = f"Bearer {asset.token}"

    try:
        return httpx2.request(
            method,
            IPINFO_BASE_URL + endpoint.lstrip("/"),
            headers=request_headers,
            params=params,
            json=json_body,
            content=content,
            timeout=timeout,
            verify=verify,
        )
    except httpx2.HTTPError as e:
        raise ActionFailure(f"Error connecting to ipinfo.io: {e}") from e


def redact_token(text: str, asset: Asset) -> str:
    """Replace the asset token in text, since ipinfo echoes it in some replies."""
    if asset.token:
        return text.replace(asset.token, "***")
    return text


def _error_detail(body: Any) -> str:
    """Pick only the error text out of an ipinfo reply, never the whole body.

    ipinfo sends either {"error": "text"} or {"error": {"title": ..., "message": ...}}.
    """
    error = body.get("error") if isinstance(body, dict) else None
    if isinstance(error, str):
        return error
    if isinstance(error, dict):
        parts = [error.get("title"), error.get("message")]
        return ": ".join(str(part) for part in parts if part) or "Unknown error"
    return "Unknown error"


def ipinfo_get(asset: Asset, endpoint: str) -> dict:
    """GET https://ipinfo.io/<endpoint> and return the JSON body, or raise ActionFailure.

    Error messages carry only the status code and ipinfo's error text, with the
    token redacted, because SOAR shows them to anyone who can see the action.
    """
    response = ipinfo_request(asset, "GET", endpoint)
    status = response.status_code

    try:
        body = response.json()
    except ValueError as e:
        raise ActionFailure(
            f"Unable to parse JSON response. Status code: {status}"
        ) from e

    # A redirect (3xx) or any other non-2xx is not a usable lookup result
    if not response.is_success or (isinstance(body, dict) and "error" in body):
        detail = redact_token(_error_detail(body), asset)
        raise ActionFailure(
            f"API returned an error. Status code: {status}. Error: {detail}"
        )

    if not isinstance(body, dict):
        raise ActionFailure(
            f"Unexpected response from ipinfo.io. Status code: {status}. "
            "Expected a JSON object."
        )

    return body
