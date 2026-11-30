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
from soar_sdk.action_results import MakeRequestOutput
from soar_sdk.app import App

from .lookup_asn import LookupAsnOutput, LookupAsnSummary, lookup_asn_action
from .lookup_ip import LookupIpSummary, lookup_ip
from .make_request import make_request_action
from ..views.lookup_ip import display_view as display_lookup_ip_view


def register_actions(app: App) -> App:
    """Register every IPinfo action on the given app and return it."""
    app.make_request(output_class=MakeRequestOutput)(make_request_action)
    app.register_action(
        action=lookup_ip,
        description="Lookup the details of an IP address",
        action_type="investigate",
        read_only=True,
        summary_type=LookupIpSummary,
        view_handler=display_lookup_ip_view,
        view_template="ipinfo_lookup_ip.html",
    )
    app.register_action(
        action=lookup_asn_action,
        name="lookup asn",
        identifier="lookup_asn",
        output_class=LookupAsnOutput,
        description="Lookup the details of an Autonomous System Number",
        action_type="investigate",
        read_only=True,
        summary_type=LookupAsnSummary,
        render_as="table",
    )
    return app
