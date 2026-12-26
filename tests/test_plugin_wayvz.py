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

import json
import logging
from unittest import mock

from helpers import AppriseURLTester
import pytest
import requests

from apprise import Apprise
from apprise.exception import AppriseImproperlyConfigured
from apprise.plugins.wayvz import NotifyWAYVZ

logging.disable(logging.CRITICAL)

APIKEY = "sk_test_" + "a" * 24

# Our Testing URLs
apprise_url_tests = (
    (
        "wayvz://",
        {
            # No API key specified
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        f"wayvz://{APIKEY}/15551232000",
        {
            # No sender ID specified
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        f"wayvz://WAYVZ@{APIKEY}/15551232000",
        {
            # sender as the user; all is good
            "instance": NotifyWAYVZ,
            "requests_response_code": requests.codes.accepted,
            # Our expected url(privacy=True) startswith() response:
            "privacy_url": "wayvz://WAYVZ@s...a/15551232000",
        },
    ),
    (
        f"wayvz://{APIKEY}/15551232000?from=WAYVZ",
        {
            # sender with from=
            "instance": NotifyWAYVZ,
            "requests_response_code": requests.codes.accepted,
        },
    ),
    (
        f"wayvz://{APIKEY}/?to=15551232000&source=WAYVZ",
        {
            # targets with to=, sender with source=
            "instance": NotifyWAYVZ,
            "requests_response_code": requests.codes.accepted,
        },
    ),
    (
        f"wayvz://WAYVZ@{APIKEY}/15551",
        {
            # target phone number invalid
            "instance": NotifyWAYVZ,
            # Our call to notify() under the hood will fail
            "notify_response": False,
        },
    ),
    (
        f"wayvz://WAYVZ@{APIKEY}/15551232000",
        {
            "instance": NotifyWAYVZ,
            # force a failure
            "response": False,
            "requests_response_code": requests.codes.internal_server_error,
        },
    ),
    (
        f"wayvz://WAYVZ@{APIKEY}/15551232000",
        {
            "instance": NotifyWAYVZ,
            # throw a bizarre code forcing us to fail to look it up
            "response": False,
            "requests_response_code": 999,
        },
    ),
    (
        f"wayvz://WAYVZ@{APIKEY}/15551232000",
        {
            "instance": NotifyWAYVZ,
            # Throws a series of i/o exceptions with this flag
            # is set and tests that we gracefully handle them
            "test_requests_exceptions": True,
        },
    ),
)


def test_plugin_wayvz_urls():
    """NotifyWAYVZ() Apprise URLs."""

    # Run our general tests
    AppriseURLTester(tests=apprise_url_tests).run_all()


def test_plugin_wayvz_url_round_trip():
    """NotifyWAYVZ() url() can be loaded again."""

    obj = Apprise.instantiate(
        f"wayvz://{APIKEY}/15551232000/15551232001?from=WAYVZ&verify=no"
    )
    assert isinstance(obj, NotifyWAYVZ)
    assert obj.source == "WAYVZ"
    assert len(obj.targets) == 2

    url = obj.url()
    obj2 = Apprise.instantiate(url)
    assert isinstance(obj2, NotifyWAYVZ)
    assert obj2.source == "WAYVZ"
    assert obj2.apikey == APIKEY
    assert obj2.targets == obj.targets
    assert obj2.verify_certificate is False
    assert obj2.url() == url


@mock.patch("requests.post")
def test_plugin_wayvz_payload(mock_post):
    """NotifyWAYVZ() sends one request with every destination."""

    response = mock.Mock()
    response.status_code = requests.codes.accepted
    response.content = json.dumps(
        {
            "bulkId": "b1",
            "messages": [
                {
                    "messageId": "m1",
                    "to": "15551232000",
                    "status": {"groupName": "PENDING"},
                },
                {
                    "messageId": "m2",
                    "to": "15551232001",
                    "status": {"groupName": "PENDING"},
                },
            ],
        }
    ).encode()
    mock_post.return_value = response

    obj = NotifyWAYVZ(
        apikey=APIKEY,
        source="WAYVZ",
        targets=["+1 555 123 2000", "15551232001"],
    )
    assert len(obj) == 1
    assert obj.notify(body="Server is down", title="Alert") is True

    assert mock_post.call_count == 1
    args, kwargs = mock_post.call_args
    assert args[0] == "https://api.wayvzgroup.com/v1/messages"
    assert kwargs["headers"]["Authorization"] == f"Bearer {APIKEY}"
    payload = json.loads(kwargs["data"])
    message = payload["messages"][0]
    assert message["sender"] == "WAYVZ"
    assert message["destinations"] == [
        {"to": "15551232000"},
        {"to": "15551232001"},
    ]
    # The title is folded into the body because SMS has no title
    assert "Alert" in message["content"]["text"]
    assert "Server is down" in message["content"]["text"]
    assert payload["options"]["type"] == "transactional"


@mock.patch("requests.post")
def test_plugin_wayvz_rejected_number(mock_post):
    """NotifyWAYVZ() reports a destination the API rejected."""

    response = mock.Mock()
    response.status_code = requests.codes.accepted
    response.content = json.dumps(
        {
            "messages": [
                {"to": "15551232000", "status": {"groupName": "PENDING"}},
                {"to": "15551232001", "status": {"groupName": "REJECTED"}},
            ],
        }
    ).encode()
    mock_post.return_value = response

    obj = NotifyWAYVZ(
        apikey=APIKEY, source="WAYVZ", targets=["15551232000", "15551232001"]
    )
    assert obj.notify(body="test") is False

    # An unreadable body still counts as accepted
    response.content = b"not json"
    obj = NotifyWAYVZ(apikey=APIKEY, source="WAYVZ", targets=["15551232000"])
    assert obj.notify(body="test") is True


@mock.patch("requests.post")
def test_plugin_wayvz_batches(mock_post):
    """NotifyWAYVZ() splits more than 1,000 numbers into batches."""

    response = mock.Mock()
    response.status_code = requests.codes.accepted
    response.content = b"{}"
    mock_post.return_value = response

    targets = [f"1555{n:07d}" for n in range(1500)]
    obj = NotifyWAYVZ(apikey=APIKEY, source="WAYVZ", targets=targets)
    assert len(obj) == 2
    assert obj.notify(body="test") is True
    assert mock_post.call_count == 2
    first = json.loads(mock_post.call_args_list[0][1]["data"])
    second = json.loads(mock_post.call_args_list[1][1]["data"])
    assert len(first["messages"][0]["destinations"]) == 1000
    assert len(second["messages"][0]["destinations"]) == 500


def test_plugin_wayvz_edge_cases():
    """NotifyWAYVZ() Edge Cases."""

    # No API key specified
    with pytest.raises(AppriseImproperlyConfigured):
        NotifyWAYVZ(apikey=None, source="WAYVZ")

    with pytest.raises(AppriseImproperlyConfigured):
        NotifyWAYVZ(apikey="  ", source="WAYVZ")

    # No sender specified
    with pytest.raises(AppriseImproperlyConfigured):
        NotifyWAYVZ(apikey=APIKEY, source=None)

    # No valid targets
    obj = NotifyWAYVZ(apikey=APIKEY, source="WAYVZ", targets=["123"])
    assert len(obj) == 1
    assert obj.notify(body="test") is False

    # Keys must be one unbroken sk_<kind>_ token
    for key in ("abcdef", "sk_live_", "sk_live_abc def", 42):
        with pytest.raises(AppriseImproperlyConfigured):
            NotifyWAYVZ(apikey=key, source="WAYVZ")


def test_plugin_wayvz_invalid_recipients_kept():
    """NotifyWAYVZ() writes refused numbers back in url()."""

    obj = NotifyWAYVZ(
        apikey=APIKEY, source="WAYVZ", targets=["15551232000", "123"]
    )
    assert obj.targets == ["15551232000"]
    assert obj.invalid_targets == ["123"]

    obj2 = Apprise.instantiate(obj.url())
    assert obj2.targets == ["15551232000"]
    assert obj2.invalid_targets == ["123"]

    # A list of only refused numbers still has nobody to send to
    obj = NotifyWAYVZ(apikey=APIKEY, source="WAYVZ", targets=["123"])
    obj2 = Apprise.instantiate(obj.url())
    assert obj2.targets == []
    assert obj2.invalid_targets == ["123"]


def test_plugin_wayvz_key_not_logged(caplog):
    """NotifyWAYVZ() never logs a refused API key."""

    secret = "sk_live_secret value"
    logging.disable(logging.NOTSET)
    try:
        with (
            caplog.at_level(logging.DEBUG),
            pytest.raises(AppriseImproperlyConfigured) as exc,
        ):
            NotifyWAYVZ(apikey=secret, source="WAYVZ")

    finally:
        logging.disable(logging.CRITICAL)

    assert "secret" not in caplog.text
    assert "secret" not in str(exc.value)


@mock.patch("requests.post")
def test_plugin_wayvz_retry_skips_delivered(mock_post):
    """NotifyWAYVZ() retries only the number the API rejected."""

    response = mock.Mock()
    response.status_code = requests.codes.accepted
    response.content = json.dumps(
        {
            "messages": [
                {"to": "15551232000", "status": {"groupName": "PENDING"}},
                {"to": "15551232001", "status": {"groupName": "REJECTED"}},
            ],
        }
    ).encode()
    mock_post.return_value = response

    aobj = Apprise()
    assert aobj.add(
        f"wayvz://WAYVZ@{APIKEY}/15551232000/15551232001?retry=2&wait=0"
    )
    with mock.patch("apprise.apprise.time.sleep"):
        assert bool(aobj.notify(body="test")) is False

    # The first attempt carries both numbers; each retry only the refused one
    assert mock_post.call_count == 3
    sent = [
        [
            d["to"]
            for d in json.loads(c[1]["data"])["messages"][0]["destinations"]
        ]
        for c in mock_post.call_args_list
    ]
    assert sent == [
        ["15551232000", "15551232001"],
        ["15551232001"],
        ["15551232001"],
    ]
