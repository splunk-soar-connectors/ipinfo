# Copyright (c) 2026 Splunk Inc.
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
"""Checks how the actions are registered, which is what ends up in manifest.json."""

from src.app import app


def test_app_has_the_legacy_actions_plus_make_request() -> None:
    assert set(app.actions_manager.get_actions()) == {
        "test_connectivity",
        "lookup_ip",
        "lookup_asn",
        "make_request",
    }


def test_lookup_ip_uses_the_custom_map_view() -> None:
    action = app.actions_manager.get_action("lookup_ip")

    assert action.meta.render_as == "custom"
    assert action.meta.view_handler is not None
    assert action.meta.read_only is True
    assert action.meta.type == "investigate"


def test_lookup_asn_uses_a_table_widget() -> None:
    action = app.actions_manager.get_action("lookup_asn")

    assert action.meta.action == "lookup asn"
    assert (
        action.meta.description == "Lookup the details of an Autonomous System Number"
    )
    assert action.meta.summary_type is not None
    assert action.meta.render_as == "table"
    assert action.meta.read_only is True
    assert action.meta.type == "investigate"


def test_lookup_asn_table_columns_match_legacy() -> None:
    # The table widget shows only datapaths with a column_name. The Status column
    # reads action_result.data.*.status: "success", or "failed" from lookup_asn_action
    action = app.actions_manager.get_action("lookup_asn")
    output_fields = action.meta.model_dump()["output"]
    columns = sorted(
        (f for f in output_fields if "column_name" in f),
        key=lambda f: f["column_order"],
    )

    assert [(f["column_name"], f["data_path"]) for f in columns] == [
        ("ASN", "action_result.parameter.asn"),
        ("Status", "action_result.data.*.status"),
        ("Name", "action_result.data.*.name"),
        ("Domain", "action_result.data.*.domain"),
        ("Registry", "action_result.data.*.registry"),
        ("Country", "action_result.data.*.country"),
    ]


def test_make_request_is_a_generic_action() -> None:
    action = app.actions_manager.get_action("make_request")

    assert action.meta.action == "make request"
    assert action.meta.type == "generic"
    assert action.meta.read_only is False


def test_make_request_keeps_the_sdk_output_datapaths() -> None:
    # The registered function returns an ActionResult (to carry a summary), so the
    # output schema must come from output_class=MakeRequestOutput
    action = app.actions_manager.get_action("make_request")
    data_paths = {f["data_path"] for f in action.meta.model_dump()["output"]}

    assert "action_result.data.*.status_code" in data_paths
    assert "action_result.data.*.response_body" in data_paths


def test_asset_token_is_sensitive() -> None:
    token_field = app.asset_cls.model_fields["token"]

    assert token_field.json_schema_extra["sensitive"] is True


def test_lookup_ip_accepts_ipv4_and_ipv6() -> None:
    # Legacy registered its own validator that accepted IPv6. Without "ipv6" here,
    # SOAR rejects addresses like 2001:4860:4860::8888 before the action runs
    # (app-tests lookup_ip_IPv6_000)
    action = app.actions_manager.get_action("lookup_ip")
    ip_param = action.meta.parameters._to_json_schema()["ip"]

    assert ip_param["contains"] == ["ip", "ipv6"]
