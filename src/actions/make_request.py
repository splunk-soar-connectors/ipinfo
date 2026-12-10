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
import json
import re
from typing import Any
from urllib.parse import parse_qsl

from soar_sdk.abstract import SOARClient
from soar_sdk.action_results import ActionResult, MakeRequestOutput
from soar_sdk.exceptions import ActionFailure
from soar_sdk.params import MakeRequestParams, Param

from ..asset import Asset
from ..consts import IPINFO_DEFAULT_TIMEOUT, MAKE_REQUEST_INVALID_ENDPOINT
from ..ipinfo_client import ipinfo_request, redact_token

# Anything like "https://", "HTTP://" or "ftp://" at the start is a full URL
_URL_SCHEME = re.compile(r"^[a-z][a-z0-9+.-]*://", re.IGNORECASE)


class IpinfoMakeRequestParams(MakeRequestParams):
    endpoint: str = Param(
        description=(
            "ipinfo.io endpoint to call, appended to https://ipinfo.io. "
            "Examples: '/8.8.8.8/json', '/AS15169/json', '/me'. "
            "Use POST with '/batch' for batch lookups."
        ),
        required=True,
    )
    verify_ssl: bool = Param(
        description="Whether to verify the SSL certificate.",
        required=False,
        default=True,
    )


def _get_endpoint(endpoint: str) -> str:
    # Only ipinfo.io paths are allowed, so the asset token is never sent to another
    # host. Reject full URLs in any case ("HTTPS://..."), scheme-relative "//host"
    # paths, and "#fragments", which would be silently dropped from the request.
    endpoint = endpoint.strip()
    if (
        not endpoint
        or _URL_SCHEME.match(endpoint)
        or endpoint.startswith("//")
        or "#" in endpoint
    ):
        raise ActionFailure(MAKE_REQUEST_INVALID_ENDPOINT.format(endpoint=endpoint))
    return endpoint if endpoint.startswith("/") else f"/{endpoint}"


def _get_headers(params: IpinfoMakeRequestParams) -> dict[str, str]:
    headers = {
        "Accept": "application/json",
        "Content-Type": "application/json",
    }

    if not params.headers:
        return headers

    try:
        parsed_headers = json.loads(params.headers)
    except (json.JSONDecodeError, TypeError) as e:
        raise ActionFailure(f"Invalid JSON headers: {params.headers}") from e

    if not isinstance(parsed_headers, dict):
        raise ActionFailure(f"Invalid JSON headers: {params.headers}")

    # Header names are case-insensitive: a user "content-type" replaces the default
    user_headers = {str(name): str(value) for name, value in parsed_headers.items()}
    user_names = {name.lower() for name in user_headers}
    headers = {
        name: value for name, value in headers.items() if name.lower() not in user_names
    }
    headers.update(user_headers)
    return headers


def _get_query_params(
    params: IpinfoMakeRequestParams,
    endpoint: str,
) -> tuple[str, list[tuple[str, Any]] | None]:
    """Return (endpoint, params) for the request.

    A JSON object is sent as query parameters. httpx replaces any query already in
    the endpoint when params are given, so the endpoint's query is moved into the
    params too, and a key in the JSON object wins over the same key in the endpoint.
    """
    if not params.query_parameters:
        return endpoint, None

    # Accept a JSON object, or a plain query string such as ?a=1&b=2
    try:
        parsed_params = json.loads(params.query_parameters)
    except (json.JSONDecodeError, TypeError):
        query_string = params.query_parameters.lstrip("?")
        separator = "&" if "?" in endpoint else "?"
        return f"{endpoint}{separator}{query_string}", None

    if not isinstance(parsed_params, dict):
        raise ActionFailure(f"Invalid query parameters: {params.query_parameters}")

    path, _, endpoint_query = endpoint.partition("?")
    merged = [
        (name, value)
        for name, value in parse_qsl(endpoint_query, keep_blank_values=True)
        if name not in parsed_params
    ]
    for name, value in parsed_params.items():
        # {"a": [1, 2]} becomes ?a=1&a=2, as httpx does for a dict
        values = value if isinstance(value, list) else [value]
        merged.extend((str(name), item) for item in values)
    return path, merged


def _get_body(
    params: IpinfoMakeRequestParams, headers: dict[str, str]
) -> tuple[Any, str | None]:
    """Return (json_body, content): a parsed JSON body, or the raw text body."""
    if not params.body:
        return None, None

    content_type = next(
        (value for name, value in headers.items() if name.lower() == "content-type"),
        "",
    )
    if "json" not in content_type.lower():
        return None, params.body

    try:
        parsed_body = json.loads(params.body)
    except (json.JSONDecodeError, TypeError) as e:
        raise ActionFailure(f"Invalid JSON body: {params.body}") from e

    # httpx sends no body at all for json=None, so send an explicit null as text
    if parsed_body is None:
        return None, "null"
    return parsed_body, None


def make_request(
    params: IpinfoMakeRequestParams, soar: SOARClient, asset: Asset
) -> MakeRequestOutput:
    """Send the request and return its status code and (token-redacted) body."""
    endpoint = _get_endpoint(params.endpoint)
    headers = _get_headers(params)
    endpoint, query_params = _get_query_params(params, endpoint)
    json_body, content = _get_body(params, headers)
    timeout = params.timeout or IPINFO_DEFAULT_TIMEOUT

    # HTTP error statuses are returned, not raised, so the caller can inspect them
    response = ipinfo_request(
        asset,
        params.http_method,
        endpoint,
        headers=headers,
        params=query_params,
        json_body=json_body,
        content=content,
        timeout=timeout,
        verify=params.verify_ssl,
    )

    # ipinfo echoes the token in some replies (e.g. 401 errors and /me),
    # so never return it in the action result
    return MakeRequestOutput(
        status_code=response.status_code,
        response_body=redact_token(response.text, asset),
    )


def make_request_action(
    params: IpinfoMakeRequestParams, soar: SOARClient, asset: Asset
):
    """
    Make an arbitrary ipinfo.io API request using this asset's token. The action completes for any HTTP status; check the status code in the summary or the status_code output.
    """
    # The action succeeds whatever the HTTP status (a 404 is still a completed
    # request), so show the status code in the summary and message too.
    # SDK 8.0.2's make_request decorator ignores soar.set_summary(), so build the
    # ActionResult here; the SDK stores a returned ActionResult as is. This
    # function has no return annotation on purpose: the decorator reads the
    # output schema from output_class=MakeRequestOutput instead (see register_actions).
    output = make_request(params, soar, asset)

    result = ActionResult(
        status=True,
        message=f"Status code: {output.status_code}",
        param=params.model_dump(),
    )
    result.add_data(output.model_dump(by_alias=True))
    result.set_summary({"status_code": output.status_code})
    return result
