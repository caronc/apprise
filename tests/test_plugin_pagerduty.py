# BSD 2-Clause License
#
# Apprise - Push Notification Library.
# Copyright (c) 2026, Chris Caron <lead2gold@gmail.com>
#
# Redistribution and use in source and binary forms, with or without
# modification, are permitted provided that the following conditions are met:
#
# 1. Redistributions of source code must retain the above copyright notice,
#    this list of conditions and the following disclaimer.
#
# 2. Redistributions in binary form must reproduce the above copyright notice,
#    this list of conditions and the following disclaimer in the documentation
#    and/or other materials provided with the distribution.
#
# THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS"
# AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE
# IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE
# ARE DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR CONTRIBUTORS BE
# LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR
# CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF
# SUBSTITUTE GOODS OR SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS
# INTERRUPTION) HOWEVER CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN
# CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE)
# ARISING IN ANY WAY OUT OF THE USE OF THIS SOFTWARE, EVEN IF ADVISED OF THE
# POSSIBILITY OF SUCH DAMAGE.

# Disable logging for a cleaner testing output
import json
import logging
from unittest import mock

from helpers import AppriseURLTester
import pytest
import requests

from apprise import Apprise, NotifyType
from apprise.exception import AppriseImproperlyConfigured
from apprise.plugins.pagerduty import NotifyPagerDuty, PagerDutyAction

logging.disable(logging.CRITICAL)

# Our Testing URLs
apprise_url_tests = (
    (
        "pagerduty://",
        {
            # No Access Token or Integration/Routing Key specified
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "pagerduty://%20@%20/",
        {
            # invalid Access Token and Integration/Routing Key
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "pagerduty://%20/",
        {
            # invalid Access Token; no Integration/Routing Key
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "pagerduty://%20@abcd/",
        {
            # Invalid Integration/Routing Key (but valid Access Token)
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "pagerduty://myroutekey@myapikey/%20",
        {
            # bad source
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "pagerduty://myroutekey@myapikey/mysource/%20",
        {
            # bad component
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "pagerduty://myroutekey@myapikey?region=invalid",
        {
            # invalid region
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "pagerduty://myroutekey@myapikey?severity=invalid",
        {
            # invalid severity
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "pagerduty://myroutekey@myapikey",
        {
            # minimum requirements met
            "instance": NotifyPagerDuty,
            # Our expected url(privacy=True) startswith() response:
            "privacy_url": "pagerduty://****@****/A...e/N...n/?",
        },
    ),
    (
        "pagerduty://myroutekey@myapikey?image=no",
        {
            # minimum requirements met and disable images
            "instance": NotifyPagerDuty,
        },
    ),
    (
        "pagerduty://myroutekey@myapikey?region=eu",
        {
            # european region
            "instance": NotifyPagerDuty,
        },
    ),
    (
        "pagerduty://myroutekey@myapikey?severity=critical",
        {
            # Severity over-ride
            "instance": NotifyPagerDuty,
        },
    ),
    (
        "pagerduty://myroutekey@myapikey?severity=err",
        {
            # Severity over-ride (short-form)
            "instance": NotifyPagerDuty,
        },
    ),
    # Custom values
    (
        "pagerduty://myroutekey@myapikey?+key=value&+key2=value2",
        {
            # minimum requirements and support custom key/value pairs
            "instance": NotifyPagerDuty,
        },
    ),
    (
        "pagerduty://myroutekey@myapikey/mysource/mycomponent",
        {
            # a valid url
            "instance": NotifyPagerDuty,
            # Our expected url(privacy=True) startswith() response:
            "privacy_url": "pagerduty://****@****/m...e/m...t/?",
        },
    ),
    (
        "pagerduty://routekey@apikey/ms/mc?group=mygroup&class=myclass",
        {
            # class/group testing
            "instance": NotifyPagerDuty,
        },
    ),
    (
        (
            "pagerduty://?integrationkey=r&apikey=a&source=s&component=c"
            "&group=g&class=c&image=no&click=http://localhost"
        ),
        {
            # all parameters
            "instance": NotifyPagerDuty
        },
    ),
    (
        "pagerduty://routekey@apikey/?action=map&dedup=disk-full",
        {
            # Map our notification type with a fixed key
            "instance": NotifyPagerDuty,
        },
    ),
    (
        "pagerduty://routekey@apikey/?action=resolve",
        {
            # Always resolve
            "instance": NotifyPagerDuty,
        },
    ),
    (
        "pagerduty://routekey@apikey/?action=invalid",
        {
            # An invalid action
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "pagerduty://somerkey@someapikey/bizarre/code",
        {
            "instance": NotifyPagerDuty,
            # throw a bizarre code forcing us to fail to look it up
            "response": False,
            "requests_response_code": 999,
        },
    ),
    (
        "pagerduty://myroutekey@myapikey/mysource/mycomponent",
        {
            "instance": NotifyPagerDuty,
            # Throws a series of i/o exceptions with this flag
            # is set and tests that we gracefully handle them
            "test_requests_exceptions": True,
        },
    ),
)


def test_plugin_pagerduty_urls():
    """NotifyPagerDuty() Apprise URLs."""

    # Run our general tests
    AppriseURLTester(tests=apprise_url_tests).run_all()


@mock.patch("requests.post")
def test_plugin_pagerduty_notify_type_is_string(mock_post):
    """Verify string notification types are accepted and delivered."""
    response = mock.Mock()
    response.status_code = requests.codes.ok
    response.content = ""
    mock_post.return_value = response

    obj = Apprise.instantiate("pagerduty://myroutekey@myapikey")
    assert isinstance(obj, NotifyPagerDuty)

    assert (
        bool(
            obj.notify(body="body", title="title", notify_type=NotifyType.INFO)
        )
        is True
    )
    assert mock_post.call_count == 1

    call = mock_post.call_args_list[0]
    # PagerDuty uses JSON payload
    payload = call[1].get("data") or call[1].get("json")
    payload_text = payload if isinstance(payload, str) else str(payload)

    assert "NotifyType." not in payload_text


@mock.patch("requests.post")
def test_plugin_pagerduty_actions(mock_post):
    """NotifyPagerDuty() raises or resolves incidents by action."""
    response = mock.Mock()
    response.status_code = requests.codes.accepted
    response.content = b""
    mock_post.return_value = response

    def sent():
        return json.loads(mock_post.call_args[1]["data"])

    # The default always raises an incident and sends no key
    obj = Apprise.instantiate("pagerduty://routekey@apikey")
    assert obj.action == PagerDutyAction.TRIGGER
    assert obj.notify(
        title="Disk full", body="db01", notify_type=NotifyType.SUCCESS
    )
    assert sent()["event_action"] == "trigger"
    assert "dedup_key" not in sent()

    # A fixed key is sent with every event
    obj = Apprise.instantiate("pagerduty://routekey@apikey?dedup=disk-full")
    assert obj.notify(body="db01", notify_type=NotifyType.FAILURE)
    assert sent()["event_action"] == "trigger"
    assert sent()["dedup_key"] == "disk-full"

    # Map raises on failure and resolves on success
    obj = Apprise.instantiate("pagerduty://routekey@apikey?action=map")
    assert obj.action == PagerDutyAction.MAP
    for notify_type, event in (
        (NotifyType.INFO, "trigger"),
        (NotifyType.WARNING, "trigger"),
        (NotifyType.FAILURE, "trigger"),
        (NotifyType.SUCCESS, "resolve"),
    ):
        assert obj.notify(
            title="Disk full", body="db01", notify_type=notify_type
        )
        assert sent()["event_action"] == event

    # The same title gives the same key, so the success resolves the
    # incident the failure raised
    assert obj.notify(
        title="Disk full", body="at 95%", notify_type=NotifyType.FAILURE
    )
    raised = sent()["dedup_key"]
    assert sent()["payload"]["summary"].startswith("Disk full")
    assert obj.notify(
        title="Disk full",
        body="back to normal",
        notify_type=NotifyType.SUCCESS,
    )
    assert sent()["dedup_key"] == raised

    # A resolve only names the incident
    assert sent() == {
        "routing_key": "routekey",
        "event_action": "resolve",
        "dedup_key": raised,
    }

    # A different title is a different incident
    assert obj.notify(title="CPU hot", body="db01")
    assert sent()["dedup_key"] != raised

    # Resolve ignores the notification type
    obj = NotifyPagerDuty(
        apikey="apikey", integrationkey="routekey", action="RES"
    )
    assert obj.notify(body="db01", notify_type=NotifyType.FAILURE)
    assert sent()["event_action"] == "resolve"


def test_plugin_pagerduty_action_url():
    """NotifyPagerDuty() keeps its action and key in the URL."""

    obj = NotifyPagerDuty(
        apikey="apikey",
        integrationkey="routekey",
        action="map",
        dedup="  disk-full  ",
    )
    assert obj.dedup == "disk-full"

    # Both survive a round trip
    result = NotifyPagerDuty.parse_url(obj.url())
    obj2 = NotifyPagerDuty(**result)
    assert obj2.action == PagerDutyAction.MAP
    assert obj2.dedup == "disk-full"
    assert obj.url_identifier == obj2.url_identifier

    # The default action is left out of the URL
    obj = NotifyPagerDuty(apikey="apikey", integrationkey="routekey")
    assert "action=" not in obj.url()
    assert "dedup=" not in obj.url()
    assert obj.dedup is None

    # A blank action is treated as unset
    obj = NotifyPagerDuty(
        apikey="apikey", integrationkey="routekey", action="  "
    )
    assert obj.action == PagerDutyAction.TRIGGER


def test_plugin_pagerduty_severity_case():
    """NotifyPagerDuty() accepts severity= in any case."""
    obj = Apprise.instantiate(
        "pagerduty://myroutekey@myapikey/Apprise/Notification"
        "?severity=Critical"
    )
    assert isinstance(obj, NotifyPagerDuty)
    assert obj.severity == "critical"

    # Surrounding whitespace is accepted too
    obj = NotifyPagerDuty(
        apikey="apikey", integrationkey="routekey", severity=" WARNING "
    )
    assert obj.severity == "warning"

    # The normalized value is written back by url()
    obj2 = Apprise.instantiate(obj.url())
    assert isinstance(obj2, NotifyPagerDuty)
    assert obj2.severity == "warning"

    # Unknown values are still rejected
    with pytest.raises(AppriseImproperlyConfigured):
        NotifyPagerDuty(
            apikey="apikey", integrationkey="routekey", severity="invalid"
        )
