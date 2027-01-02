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

from apprise import Apprise, AppriseConfig, NotifyType
from apprise.exception import AppriseImproperlyConfigured
from apprise.plugins.itoc360 import (
    ITOC360Action,
    ITOC360Severity,
    NotifyITOC360,
)

logging.disable(logging.CRITICAL)

# A made up token
TOKEN = "abc123-DEF456_ghi789"

# The only URL notifications are ever sent to
NOTIFY_URL = "https://api.itoc360.app/functions/v1/events"

# Our Testing URLs
apprise_url_tests = (
    (
        "itoc360://",
        {
            # No token specified
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "itoc360://:@/",
        {
            # No token specified
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "itoc360://%20%20/",
        {
            # A blank token
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "itoc360://{}".format(TOKEN),
        {
            # A valid token
            "instance": NotifyITOC360,
            "privacy_url": "itoc360://a...9/",
        },
    ),
    (
        "itoc360://?token={}".format(TOKEN),
        {
            # The token supplied as an argument
            "instance": NotifyITOC360,
            "privacy_url": "itoc360://a...9/",
        },
    ),
    (
        "itoc360://{}?action=resolve&severity=high&dedup=disk-full".format(
            TOKEN
        ),
        {
            # Every option in use
            "instance": NotifyITOC360,
        },
    ),
    (
        "itoc360://{}?action=invalid".format(TOKEN),
        {
            # An invalid action
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "itoc360://{}?severity=invalid".format(TOKEN),
        {
            # An invalid severity
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "{}?token={}".format(NOTIFY_URL, TOKEN),
        {
            # The webhook URL ITOC360 documents
            "instance": NotifyITOC360,
            "privacy_url": "itoc360://a...9/",
        },
    ),
    (
        "itoc360://{}".format(TOKEN),
        {
            "instance": NotifyITOC360,
            # A failure has been returned by the server
            "response": False,
            "requests_response_code": requests.codes.internal_server_error,
        },
    ),
    (
        "itoc360://{}".format(TOKEN),
        {
            "instance": NotifyITOC360,
            # An unknown response code
            "response": False,
            "requests_response_code": 999,
        },
    ),
    (
        "itoc360://{}".format(TOKEN),
        {
            "instance": NotifyITOC360,
            # Socket errors are handled
            "test_requests_exceptions": True,
        },
    ),
)


def _response(code=requests.codes.ok):
    """Prepares a response our mocked server can return."""
    response = mock.Mock()
    response.status_code = code
    response.content = b""
    return response


def test_plugin_itoc360_urls():
    """NotifyITOC360() Apprise URLs."""

    # Run our general tests
    AppriseURLTester(tests=apprise_url_tests).run_all()


@mock.patch("requests.post")
def test_plugin_itoc360_payload(mock_post):
    """NotifyITOC360() builds the alert it sends."""

    mock_post.return_value = _response()

    obj = Apprise.instantiate(
        "itoc360://{}?action=res&severity=H&dedup=disk-full".format(TOKEN)
    )
    assert isinstance(obj, NotifyITOC360)
    assert obj.action == ITOC360Action.RESOLVE
    assert obj.severity == ITOC360Severity.HIGH

    assert obj.notify(title="Disk full", body="db01 is at 95%")

    # One post to our URL; the token is only found in the header
    assert mock_post.call_count == 1
    assert mock_post.call_args[0][0] == NOTIFY_URL
    headers = mock_post.call_args[1]["headers"]
    assert headers["Authorization"] == "Bearer {}".format(TOKEN)
    assert headers["Content-Type"] == "application/json"
    assert json.loads(mock_post.call_args[1]["data"]) == {
        "id": "disk-full",
        "title": "Disk full",
        "status": "resolve",
        "severity": "high",
        "message": "db01 is at 95%",
    }

    # Without a title, the first line of the message is used and capped
    obj = NotifyITOC360(token=TOKEN)
    assert obj.notify(body="Server down\nIt stopped answering")
    payload = json.loads(mock_post.call_args[1]["data"])
    assert payload["title"] == "Server down"
    assert payload["message"] == "Server down\nIt stopped answering"

    assert obj.notify(body="x" * 300)
    payload = json.loads(mock_post.call_args[1]["data"])
    assert payload["title"] == "x" * obj.title_maxlen
    assert payload["message"] == "x" * 300

    # ITOC360 requires a title, so there is always one
    assert obj.send(body="  ")
    payload = json.loads(mock_post.call_args[1]["data"])
    assert payload["title"] == obj.app_desc


@mock.patch("requests.post")
def test_plugin_itoc360_severity(mock_post):
    """NotifyITOC360() maps the notification type to a severity."""

    mock_post.return_value = _response()

    def sent():
        return json.loads(mock_post.call_args[1]["data"])

    obj = NotifyITOC360(token=TOKEN)
    assert obj.severity is None
    for notify_type, severity in (
        (NotifyType.INFO, "low"),
        (NotifyType.SUCCESS, "low"),
        (NotifyType.WARNING, "medium"),
        (NotifyType.FAILURE, "critical"),
    ):
        assert obj.notify(body="test", notify_type=notify_type)
        assert sent()["severity"] == severity

    # Our own severity always wins
    obj = NotifyITOC360(token=TOKEN, severity="medium")
    assert obj.notify(body="test", notify_type=NotifyType.FAILURE)
    assert sent()["severity"] == "medium"


@mock.patch("requests.post")
def test_plugin_itoc360_actions(mock_post):
    """NotifyITOC360() resolves on success and triggers otherwise."""

    mock_post.return_value = _response(requests.codes.accepted)

    def sent():
        return json.loads(mock_post.call_args[1]["data"])

    # The default action maps the notification type
    obj = NotifyITOC360(token=TOKEN)
    assert obj.action == ITOC360Action.MAP
    for notify_type, status in (
        (NotifyType.INFO, "trigger"),
        (NotifyType.WARNING, "trigger"),
        (NotifyType.FAILURE, "trigger"),
        (NotifyType.SUCCESS, "resolve"),
    ):
        assert obj.notify(
            title="Disk full", body="db01", notify_type=notify_type
        )
        assert sent()["status"] == status

    # The same title always produces the same ID, so a success resolves
    # the alert a failure triggered
    assert obj.notify(
        title="Disk full", body="a", notify_type=NotifyType.FAILURE
    )
    raised = sent()["id"]
    assert obj.notify(
        title="Disk full", body="b", notify_type=NotifyType.SUCCESS
    )
    assert sent()["id"] == raised

    # A different title is a different alert
    assert obj.notify(title="CPU hot", body="a")
    assert sent()["id"] != raised

    # Without a title, the first line of the message is used
    assert obj.notify(body="Disk full\nat 95%")
    assert sent()["id"] == raised

    # Trigger ignores the notification type and triggers a new alert
    # every time, even with the same title
    obj = NotifyITOC360(token=TOKEN, action="trigger")
    assert obj.notify(
        title="Disk full", body="ok", notify_type=NotifyType.SUCCESS
    )
    assert sent()["status"] == "trigger"
    first = sent()["id"]
    assert obj.notify(title="Disk full", body="ok")
    assert sent()["id"] != first

    # Resolve ignores the notification type too
    obj = NotifyITOC360(token=TOKEN, action="RESOLVE")
    assert obj.notify(
        title="Disk full", body="bad", notify_type=NotifyType.FAILURE
    )
    assert sent()["status"] == "resolve"
    assert sent()["id"] == raised


def test_plugin_itoc360_init():
    """NotifyITOC360() init and url round trip."""

    obj = NotifyITOC360(
        token=TOKEN, action="trigger", severity="low", dedup="  key  "
    )
    assert obj.dedup == "key"
    assert len(obj) == 1

    # The URL survives a round trip
    result = NotifyITOC360.parse_url(obj.url())
    obj2 = NotifyITOC360(**result)
    assert obj.url_identifier == obj2.url_identifier
    assert obj2.token == TOKEN
    assert obj2.action == ITOC360Action.TRIGGER
    assert obj2.severity == ITOC360Severity.LOW
    assert obj2.dedup == "key"

    # So does a token holding characters that are special to a URL
    obj = NotifyITOC360(token="a/b+c=d%20&e?f#g:h@i")
    obj2 = Apprise.instantiate(obj.url())
    assert obj2.token == obj.token

    # Blank options are treated as unset
    obj = NotifyITOC360(token=TOKEN, action="  ", severity="  ", dedup="  ")
    assert obj.action == ITOC360Action.MAP
    assert obj.severity is None
    assert obj.dedup is None

    # A number in a YAML configuration is a valid key
    config = AppriseConfig()
    assert config.add_config(
        "urls:\n  - itoc360://{}:\n      dedup: 1234\n".format(TOKEN),
        format="yaml",
    )
    assert len(config.services()) == 1
    assert config.services()[0].dedup == "1234"

    # A token that is missing or can not be sent as a header is refused
    for token in (None, "", "  ", "a b", "a\r\nb", "tok\u00e9n"):
        with pytest.raises(AppriseImproperlyConfigured):
            NotifyITOC360(token=token)

    # The documented webhook URL keeps its options
    result = NotifyITOC360.parse_native_url(
        "{}?token={}&severity=high".format(NOTIFY_URL, TOKEN)
    )
    assert result["token"] == TOKEN
    assert result["severity"] == "high"

    # Any other URL is not ours
    for url in (
        NOTIFY_URL,
        "https://api.itoc360.app/other?token={}".format(TOKEN),
        "https://example.com/functions/v1/events?token={}".format(TOKEN),
    ):
        assert NotifyITOC360.parse_native_url(url) is None


@mock.patch("requests.post")
def test_plugin_itoc360_retry_key(mock_post):
    """NotifyITOC360() keeps its trigger ID across retries."""

    mock_post.side_effect = [
        _response(requests.codes.internal_server_error),
        _response(),
    ]

    aobj = Apprise()
    assert aobj.add("itoc360://{}?action=trigger&retry=1&wait=0".format(TOKEN))
    with mock.patch("apprise.apprise.time.sleep"):
        assert aobj.notify(body="Server down")

    # The retry reused the ID so ITOC360 sees one alert
    assert mock_post.call_count == 2
    ids = {json.loads(c[1]["data"])["id"] for c in mock_post.call_args_list}
    assert len(ids) == 1
