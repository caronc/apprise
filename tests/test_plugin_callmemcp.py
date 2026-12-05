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


# Every request in this file is mocked; callmemcp.com is never contacted

# Disable logging for a cleaner testing output
from json import dumps, loads
import logging
from unittest import mock

from helpers import AppriseURLTester
import pytest
import requests

from apprise import Apprise, AppriseConfig, NotifyType
from apprise.exception import AppriseImproperlyConfigured
from apprise.plugins.callmemcp import NotifyCallMeMCP

logging.disable(logging.CRITICAL)

# The /call-me demo line, which answers by itself; nobody's phone
NUMBER = "5550001234"

TEXT_OK = {"ok": True, "message_id": 7, "delivered": True}

# Our Testing URLs
apprise_url_tests = (
    ("callmemcp://", {"instance": AppriseImproperlyConfigured}),
    ("callmemcp://:@/", {"instance": AppriseImproperlyConfigured}),
    # One digit short, and one too many
    ("callmemcp://555000123", {"instance": AppriseImproperlyConfigured}),
    ("callmemcp://55500012345", {"instance": AppriseImproperlyConfigured}),
    # Numbers never start with 0
    ("callmemcp://0550001234", {"instance": AppriseImproperlyConfigured}),
    # Not digits
    ("callmemcp://abcdefghij", {"instance": AppriseImproperlyConfigured}),
    # A telephone number, not a /call-me number
    ("callmemcp://+4791234567", {"instance": AppriseImproperlyConfigured}),
    ("callmemcp://?to=+4791234567", {"instance": AppriseImproperlyConfigured}),
    (
        "callmemcp://{}".format(NUMBER),
        {
            "instance": NotifyCallMeMCP,
            "privacy_url": "callmemcp://5...4/",
            "requests_response_text": TEXT_OK,
        },
    ),
    # The number the way the app shows it
    (
        "callmemcp://555-000-1234",
        {
            "instance": NotifyCallMeMCP,
            "privacy_url": "callmemcp://5...4/",
            "requests_response_text": TEXT_OK,
        },
    ),
    (
        "callmemcp://?to={}".format(NUMBER),
        {"instance": NotifyCallMeMCP, "requests_response_text": TEXT_OK},
    ),
    # The phone was not notified
    (
        "callmemcp://{}".format(NUMBER),
        {
            "instance": NotifyCallMeMCP,
            "response": False,
            "requests_response_code": requests.codes.ok,
            "requests_response_text": {"ok": True, "delivered": False},
        },
    ),
    # An answer we can not read
    (
        "callmemcp://{}".format(NUMBER),
        {
            "instance": NotifyCallMeMCP,
            "response": False,
            "requests_response_code": requests.codes.ok,
            "requests_response_text": "<html></html>",
        },
    ),
    # Lapsed subscription, unknown number, rate limited, unknown
    *(
        (
            "callmemcp://{}".format(NUMBER),
            {
                "instance": NotifyCallMeMCP,
                "response": False,
                "requests_response_code": code,
            },
        )
        for code in (402, 404, 429, 999)
    ),
    (
        "callmemcp://{}".format(NUMBER),
        {"instance": NotifyCallMeMCP, "test_requests_exceptions": True},
    ),
)


def response(content, code=requests.codes.ok):
    """A mocked answer from the server."""
    robj = mock.Mock()
    robj.status_code = code
    robj.content = (
        content.encode("utf-8")
        if isinstance(content, str)
        else dumps(content).encode("utf-8")
    )
    return robj


def test_plugin_callmemcp_urls():
    """NotifyCallMeMCP() Apprise URLs."""

    # Run our general tests
    AppriseURLTester(tests=apprise_url_tests).run_all()


def test_plugin_callmemcp_init():
    """NotifyCallMeMCP() defaults, round trips and rejected values."""

    obj = NotifyCallMeMCP(number="(555) 000-1234")
    assert obj.number == NUMBER
    assert len(obj) == 1
    assert obj.url_identifier == ("callmemcp", NUMBER)

    # The number survives a round trip, and is hidden when asked
    assert Apprise.instantiate(obj.url()).number == NUMBER
    assert NUMBER not in obj.url(privacy=True)

    for number in (None, "", 555000123, True, ["5550001234"]):
        with pytest.raises(AppriseImproperlyConfigured):
            NotifyCallMeMCP(number=number)

    # CallMeBot is a different service
    assert not isinstance(
        Apprise.instantiate("callmebot://@someone?mode=call"),
        NotifyCallMeMCP,
    )


def test_plugin_callmemcp_yaml_number():
    """NotifyCallMeMCP() loads an unquoted number from a YAML file."""

    # YAML reads an unquoted 5550001234 as an int, not a string
    config = AppriseConfig()
    assert config.add_config(
        "urls:\n  - callmemcp://:\n      number: {}\n".format(NUMBER),
        format="yaml",
    )

    apobj = Apprise()
    apobj.add(config)
    assert len(apobj) == 1
    assert apobj[0].number == NUMBER


@mock.patch("requests.post")
def test_plugin_callmemcp_text(mock_post):
    """NotifyCallMeMCP() builds the expected text request."""

    mock_post.return_value = response(TEXT_OK)

    obj = Apprise.instantiate("callmemcp://{}".format(NUMBER))
    assert obj.notify(
        title="db1", body="Disk is full", notify_type=NotifyType.FAILURE
    )

    assert mock_post.call_count == 1
    assert mock_post.call_args[0][0] == "https://callmemcp.com/text"
    # The title is kept
    assert loads(mock_post.call_args[1]["data"]) == {
        "to": NUMBER,
        "body": "db1\r\nDisk is full",
        "from": "Apprise",
    }
    headers = mock_post.call_args[1]["headers"]
    assert headers["Content-Type"] == "application/json"

    # A text keeps the Apprise default timeouts
    assert mock_post.call_args[1]["timeout"] == (4.0, 4.0)


@mock.patch("requests.post")
def test_plugin_callmemcp_secrets_never_logged(mock_post):
    """NotifyCallMeMCP() keeps the number out of its logs."""

    with mock.patch.object(NotifyCallMeMCP, "logger") as mock_logger:
        # A mistyped number is still most of a secret one
        with pytest.raises(AppriseImproperlyConfigured):
            NotifyCallMeMCP(number=NUMBER + "9")

        obj = NotifyCallMeMCP(number=NUMBER)

        mock_post.return_value = response(TEXT_OK)
        assert obj.notify(body="body")

        mock_post.return_value = response(
            {"delivered": False, "notice": "{} is muted".format(NUMBER)}
        )
        assert not obj.notify(body="body")

        mock_post.return_value = response({"delivered": False})
        assert not obj.notify(body="body")

        # The server names the number in some of its errors
        mock_post.return_value = response(
            {"detail": "{} is not a /call-me number".format(NUMBER)}, 404
        )
        assert not obj.notify(body="body")

        mock_post.side_effect = requests.ConnectionError(NUMBER)
        assert not obj.notify(body="body")

    assert mock_logger.mock_calls
    for entry in mock_logger.mock_calls:
        assert NUMBER not in str(entry)

    # Text is masked as well as bytes
    assert obj._redact("to={}".format(NUMBER)) == "to=5...4"
