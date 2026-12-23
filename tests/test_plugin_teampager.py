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
from urllib.parse import urlparse

from helpers import AppriseURLTester
import pytest
import requests

from apprise import Apprise, NotifyFormat, NotifyType
from apprise.exception import AppriseImproperlyConfigured
from apprise.plugins.teampager import NotifyTeamPager, TeamPagerAction

logging.disable(logging.CRITICAL)

# A realistic organization ID, webhook secret and board ID
ORG = "01KC8Z3M5QF7N2R4T6V8W0XY9Z"
SECRET = "tpwh_" + "0123456789abcdef" * 4
BOARD = "97631489-168c-4292-bdc5-e0c13b0b0fa3"

# Our Testing URLs
apprise_url_tests = (
    (
        "teampager://",
        {
            # No organization ID specified
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "teampager://{}".format(ORG),
        {
            # No webhook secret specified
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "teampager://invalid-org/{}".format(SECRET),
        {
            # An invalid organization ID
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "teampager://{}/not-a-secret".format(ORG),
        {
            # An invalid webhook secret
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "teampager://{}/tpwh_{}".format(ORG, "a" * 129),
        {
            # A webhook secret that is far too long
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "teampager://{}/{}/not-a-board".format(ORG, SECRET),
        {
            # An invalid board ID
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "teampager://{}/{}".format(ORG, SECRET),
        {
            # A valid organization ID and secret
            "instance": NotifyTeamPager,
            "requests_response_code": requests.codes.accepted,
            "privacy_url": "teampager://{}/t...f/".format(ORG),
        },
    ),
    (
        "teampager://{}/{}/{}".format(ORG, SECRET, BOARD),
        {
            # A specific board
            "instance": NotifyTeamPager,
            "requests_response_code": requests.codes.accepted,
            "privacy_url": "teampager://{}/t...f/{}/".format(ORG, BOARD),
        },
    ),
    (
        "teampager://{}?secret={}&board={}".format(ORG, SECRET, BOARD),
        {
            # The secret and the board supplied as arguments
            "instance": NotifyTeamPager,
            "requests_response_code": requests.codes.accepted,
        },
    ),
    (
        "teampager://1234567890123/{}?action=resolve&dedup=disk-full".format(
            SECRET
        ),
        {
            # A numeric organization ID and every option in use
            "instance": NotifyTeamPager,
            "requests_response_code": requests.codes.accepted,
        },
    ),
    (
        "teampager://{}/{}?action=invalid".format(ORG, SECRET),
        {
            # An invalid action
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "teampager://{}/{}".format(ORG, SECRET),
        {
            "instance": NotifyTeamPager,
            # The secret was refused
            "response": False,
            "requests_response_code": requests.codes.unauthorized,
        },
    ),
    (
        "teampager://{}/{}".format(ORG, SECRET),
        {
            "instance": NotifyTeamPager,
            # A failure has been returned by the server
            "response": False,
            "requests_response_code": requests.codes.internal_server_error,
        },
    ),
    (
        "teampager://{}/{}".format(ORG, SECRET),
        {
            "instance": NotifyTeamPager,
            # An unknown response code
            "response": False,
            "requests_response_code": 999,
        },
    ),
    (
        "teampager://{}/{}".format(ORG, SECRET),
        {
            "instance": NotifyTeamPager,
            # Socket errors are handled
            "test_requests_exceptions": True,
        },
    ),
)


def test_plugin_teampager_urls():
    """NotifyTeamPager() Apprise URLs."""

    # Run our general tests
    AppriseURLTester(tests=apprise_url_tests).run_all()


@mock.patch("requests.post")
def test_plugin_teampager_payload(mock_post):
    """NotifyTeamPager() builds the page it sends."""

    response = mock.Mock()
    response.status_code = requests.codes.accepted
    response.content = b""
    mock_post.return_value = response

    obj = Apprise.instantiate(
        "teampager://{}/{}/{}?action=res&dedup=disk-full".format(
            ORG.lower(), SECRET, BOARD.upper()
        )
    )
    assert isinstance(obj, NotifyTeamPager)
    assert obj.action == TeamPagerAction.RESOLVE
    assert obj.org_id == ORG
    assert obj.board == BOARD

    assert obj.notify(title="Disk & <db01>", body="Usage at 95% on db01.")

    # One post to our organization, with the secret in its header and
    # the board in the query string
    assert mock_post.call_count == 1
    url = mock_post.call_args[0][0]
    assert urlparse(url).hostname == "hooks.teampager.io"
    assert urlparse(url).path == "/webhooks/{}".format(ORG)
    assert mock_post.call_args[1]["params"] == {"scheduleId": BOARD}
    headers = mock_post.call_args[1]["headers"]
    assert headers["Content-Type"] == "application/json"
    assert headers["X-Webhook-Key"] == SECRET

    payload = json.loads(mock_post.call_args[1]["data"])
    assert payload == {
        "summary": "Disk & <db01>",
        "description": "Usage at 95% on db01.",
        "dedupKey": "disk-full",
        "status": "resolved",
    }

    # Without a board, no query string is sent
    mock_post.reset_mock()
    obj = NotifyTeamPager(org_id=ORG, secret=SECRET)
    assert obj.notify(body="Server_1 is *down*", body_format=NotifyFormat.TEXT)
    assert mock_post.call_args[1]["params"] is None
    payload = json.loads(mock_post.call_args[1]["data"])
    assert payload["summary"] == "Server_1 is *down*"
    # The description would only repeat the title
    assert "description" not in payload
    assert payload["status"] == "firing"

    # A long body is capped in the summary but sent whole as the description
    mock_post.reset_mock()
    assert obj.notify(body="x" * 300)
    payload = json.loads(mock_post.call_args[1]["data"])
    assert payload["summary"] == "x" * obj.title_maxlen
    assert payload["description"] == "x" * 300


@mock.patch("requests.post")
def test_plugin_teampager_action_map(mock_post):
    """NotifyTeamPager() resolves on success and fires otherwise."""

    response = mock.Mock()
    response.status_code = requests.codes.accepted
    response.content = b""
    mock_post.return_value = response

    def sent():
        return json.loads(mock_post.call_args[1]["data"])

    # The default action maps the notification type
    obj = NotifyTeamPager(org_id=ORG, secret=SECRET)
    assert obj.action == TeamPagerAction.MAP
    for notify_type, status in (
        (NotifyType.INFO, "firing"),
        (NotifyType.WARNING, "firing"),
        (NotifyType.FAILURE, "firing"),
        (NotifyType.SUCCESS, "resolved"),
    ):
        assert obj.notify(
            title="Disk full", body="db01", notify_type=notify_type
        )
        assert sent()["status"] == status

    # The same title always produces the same key, so a success
    # resolves the page a failure opened
    assert obj.notify(
        title="Disk full", body="a", notify_type=NotifyType.FAILURE
    )
    opened = sent()["dedupKey"]
    assert obj.notify(
        title="Disk full", body="b", notify_type=NotifyType.SUCCESS
    )
    assert sent()["dedupKey"] == opened

    # A different title is a different page
    assert obj.notify(title="CPU hot", body="a")
    assert sent()["dedupKey"] != opened

    # Without a title, the first line of the message is used
    assert obj.notify(body="Disk full\nat 95%")
    assert sent()["dedupKey"] == opened

    # Trigger ignores the notification type and opens a new page every
    # time, even with the same title
    obj = NotifyTeamPager(org_id=ORG, secret=SECRET, action="trigger")
    assert obj.notify(
        title="Disk full", body="ok", notify_type=NotifyType.SUCCESS
    )
    assert sent()["status"] == "firing"
    first = sent()["dedupKey"]
    assert obj.notify(title="Disk full", body="ok")
    assert sent()["dedupKey"] != first

    # Resolve ignores the notification type too
    obj = NotifyTeamPager(org_id=ORG, secret=SECRET, action="RESOLVE")
    assert obj.notify(body="bad", notify_type=NotifyType.FAILURE)
    assert sent()["status"] == "resolved"


def test_plugin_teampager_init():
    """NotifyTeamPager() init and url round trip."""

    obj = NotifyTeamPager(
        org_id=ORG,
        secret=SECRET,
        board="  {}  ".format(BOARD),
        action="trigger",
        dedup="  key  ",
    )
    assert obj.board == BOARD
    assert obj.action == TeamPagerAction.TRIGGER
    assert obj.dedup == "key"
    assert len(obj) == 1

    # A blank action, board or key is treated as unset
    blank = NotifyTeamPager(
        org_id=ORG, secret=SECRET, board="  ", action="  ", dedup="  "
    )
    assert blank.action == TeamPagerAction.MAP
    assert blank.board is None
    assert blank.dedup is None

    # A number, as an unquoted YAML value gives us, is kept as text
    assert NotifyTeamPager(org_id=ORG, secret=SECRET, dedup=1234).dedup == (
        "1234"
    )

    # The URL survives a round trip
    result = NotifyTeamPager.parse_url(obj.url())
    obj2 = NotifyTeamPager(**result)
    assert obj.url_identifier == obj2.url_identifier
    assert obj2.board == BOARD
    assert obj2.dedup == "key"
    assert obj2.action == TeamPagerAction.TRIGGER

    # The secret is hidden in a privacy URL
    assert SECRET not in obj.url(privacy=True)

    # A missing or blank organization ID or secret is refused
    with pytest.raises(AppriseImproperlyConfigured):
        NotifyTeamPager(org_id="  ", secret=SECRET)

    with pytest.raises(AppriseImproperlyConfigured):
        NotifyTeamPager(org_id=None, secret=SECRET)

    with pytest.raises(AppriseImproperlyConfigured):
        NotifyTeamPager(org_id=ORG, secret=None)

    # Another organization is a different connection
    assert (
        NotifyTeamPager(org_id=ORG, secret=SECRET).url_identifier
        != NotifyTeamPager(
            org_id="1234567890123", secret=SECRET
        ).url_identifier
    )


@mock.patch("requests.post")
def test_plugin_teampager_retry_key(mock_post):
    """NotifyTeamPager() keeps its trigger key across retries."""

    bad = mock.Mock()
    bad.status_code = requests.codes.internal_server_error
    bad.content = b""
    good = mock.Mock()
    good.status_code = requests.codes.accepted
    good.content = b""
    mock_post.side_effect = [bad, good]

    aobj = Apprise()
    assert aobj.add(
        "teampager://{}/{}?action=trigger&retry=1&wait=0".format(ORG, SECRET)
    )
    with mock.patch("apprise.apprise.time.sleep"):
        assert aobj.notify(body="Server down")

    # The retry reused the key so TeamPager opens one page
    assert mock_post.call_count == 2
    keys = {
        json.loads(c[1]["data"])["dedupKey"] for c in mock_post.call_args_list
    }
    assert len(keys) == 1
