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

from apprise import Apprise, NotifyType
from apprise.exception import AppriseImproperlyConfigured
from apprise.plugins.callmemcp import CallMeMCPMode, NotifyCallMeMCP

logging.disable(logging.CRITICAL)

# The /call-me demo line, which answers by itself; nobody's phone
NUMBER = "5550001234"

# A made up session token; never a real one
TOKEN = "curl_not-a-real-token"

TEXT_OK = {"ok": True, "message_id": 7, "delivered": True}
CALL_OK = {
    "call_id": 42,
    "status": "completed",
    "transcript": "On it",
    "open": True,
    "session_token": TOKEN,
}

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
    # An unknown mode
    (
        "callmemcp://{}?mode=fax".format(NUMBER),
        {"instance": AppriseImproperlyConfigured},
    ),
    (
        "callmemcp://{}".format(NUMBER),
        {
            "instance": NotifyCallMeMCP,
            "privacy_url": "callmemcp://5...4/?mode=text",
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
    (
        "callmemcp://{}?mode=call".format(NUMBER),
        {
            "instance": NotifyCallMeMCP,
            "privacy_url": "callmemcp://5...4/?mode=call",
            "requests_response_text": CALL_OK,
        },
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
    # Nobody picked up
    (
        "callmemcp://{}?mode=call".format(NUMBER),
        {
            "instance": NotifyCallMeMCP,
            "response": False,
            "requests_response_code": requests.codes.ok,
            "requests_response_text": {"status": "missed", "open": False},
        },
    ),
    # Lapsed subscription, unknown number, busy, rate limited, unknown
    *(
        (
            "callmemcp://{}{}".format(NUMBER, mode),
            {
                "instance": NotifyCallMeMCP,
                "response": False,
                "requests_response_code": code,
            },
        )
        for mode in ("", "?mode=call")
        for code in (402, 404, 409, 429, 999)
    ),
    (
        "callmemcp://{}".format(NUMBER),
        {"instance": NotifyCallMeMCP, "test_requests_exceptions": True},
    ),
    (
        "callmemcp://{}?mode=call".format(NUMBER),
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
    assert obj.mode == CallMeMCPMode.TEXT
    assert len(obj) == 1
    assert obj.url_identifier == ("callmemcp", NUMBER)

    # A few letters of a mode are enough, and it survives a round trip
    obj = Apprise.instantiate("callmemcp://{}?mode=c".format(NUMBER))
    assert obj.mode == CallMeMCPMode.CALL
    assert Apprise.instantiate(obj.url()).mode == CallMeMCPMode.CALL
    assert NUMBER not in obj.url(privacy=True)

    for number in (None, "", 5550001234):
        with pytest.raises(AppriseImproperlyConfigured):
            NotifyCallMeMCP(number=number)

    # CallMeBot is a different service
    assert not isinstance(
        Apprise.instantiate("callmebot://@someone?mode=call"),
        NotifyCallMeMCP,
    )


def test_plugin_callmemcp_timeouts():
    """NotifyCallMeMCP() waits long enough for a call to be answered."""

    # A text keeps the Apprise defaults
    obj = Apprise.instantiate("callmemcp://{}".format(NUMBER))
    assert obj.request_timeout == (4.0, 4.0)

    # A call outlasts the wait the server was asked for
    obj = Apprise.instantiate("callmemcp://{}?mode=call".format(NUMBER))
    assert obj.request_timeout == (4.0, obj.call_wait + 10.0)

    # A longer rto is respected
    obj = Apprise.instantiate(
        "callmemcp://{}?mode=call&rto=600".format(NUMBER)
    )
    assert obj.request_timeout == (4.0, 600.0)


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


@mock.patch("requests.post")
def test_plugin_callmemcp_call(mock_post):
    """NotifyCallMeMCP() rings, then hangs up the open line."""

    mock_post.side_effect = [response(CALL_OK), response({"open": False})]

    obj = Apprise.instantiate("callmemcp://{}?mode=call".format(NUMBER))
    assert obj.notify(body="The server is down")

    assert mock_post.call_count == 2
    ring, hangup = mock_post.call_args_list
    assert ring[0][0] == "https://callmemcp.com/ring"
    assert loads(ring[1]["data"]) == {
        "to": NUMBER,
        "text": "The server is down",
        "from": "Apprise",
        "timeout_s": 300,
    }
    assert ring[1]["timeout"] == (4.0, 310.0)

    assert hangup[0][0] == "https://callmemcp.com/aiphone/calls/42/hangup"
    assert loads(hangup[1]["data"]) == {"session_token": TOKEN}
    assert hangup[1]["timeout"] == (4.0, 4.0)


@pytest.mark.parametrize(
    "answer, expected",
    (
        # They picked up and hung up before we were answered
        ({"status": "ended", "open": False}, True),
        ({"status": "completed", "open": False}, True),
        # The server texted instead of ringing
        (
            {
                "status": "missed",
                "open": False,
                "texted": True,
                "delivered": True,
            },
            True,
        ),
        (
            {
                "status": "missed",
                "open": False,
                "texted": True,
                "delivered": False,
            },
            False,
        ),
        ({"status": "missed", "open": False}, False),
        ({"status": "declined", "open": False}, False),
        ({"status": "timeout", "open": False}, False),
        ({"status": "failed", "open": False}, False),
        ({}, False),
    ),
)
@mock.patch("requests.post")
def test_plugin_callmemcp_call_status(mock_post, answer, expected):
    """NotifyCallMeMCP() succeeds only when the message got through."""

    mock_post.return_value = response(answer)

    obj = Apprise.instantiate("callmemcp://{}?mode=call".format(NUMBER))
    assert obj.notify(body="body") is expected

    # A closed line is not hung up
    assert mock_post.call_count == 1


@pytest.mark.parametrize(
    "hangup",
    (
        response({"detail": "no"}, requests.codes.internal_server_error),
        requests.ConnectionError("down"),
    ),
)
@mock.patch("requests.post")
def test_plugin_callmemcp_hangup_failure(mock_post, hangup):
    """NotifyCallMeMCP() keeps its success when the hang up fails."""

    mock_post.side_effect = [response(CALL_OK), hangup]

    obj = Apprise.instantiate("callmemcp://{}?mode=call".format(NUMBER))
    assert obj.notify(body="body")
    assert mock_post.call_count == 2


@mock.patch("requests.post")
def test_plugin_callmemcp_open_without_ids(mock_post):
    """NotifyCallMeMCP() skips the hang up when it can not name the call."""

    mock_post.return_value = response({"status": "completed", "open": True})

    obj = Apprise.instantiate("callmemcp://{}?mode=call".format(NUMBER))
    assert obj.notify(body="body")
    assert mock_post.call_count == 1


@mock.patch("requests.post")
def test_plugin_callmemcp_secrets_never_logged(mock_post):
    """NotifyCallMeMCP() keeps the number and the token out of its logs."""

    with mock.patch.object(NotifyCallMeMCP, "logger") as mock_logger:
        # A mistyped number is still most of a secret one
        with pytest.raises(AppriseImproperlyConfigured):
            NotifyCallMeMCP(number=NUMBER + "9")

        text = NotifyCallMeMCP(number=NUMBER)
        call = NotifyCallMeMCP(number=NUMBER, mode="call")

        mock_post.return_value = response(TEXT_OK)
        assert text.notify(body="body")

        mock_post.return_value = response(
            {"delivered": False, "notice": "{} is muted".format(NUMBER)}
        )
        assert not text.notify(body="body")

        mock_post.return_value = response({"delivered": False})
        assert not text.notify(body="body")

        # The server names the number in some of its errors
        mock_post.return_value = response(
            {"detail": "{} is not a /call-me number".format(NUMBER)}, 404
        )
        assert not text.notify(body="body")

        mock_post.side_effect = requests.ConnectionError(NUMBER)
        assert not text.notify(body="body")

        mock_post.side_effect = [
            response(CALL_OK),
            requests.ConnectionError(NUMBER),
        ]
        assert call.notify(body="body")

    assert mock_logger.mock_calls
    for entry in mock_logger.mock_calls:
        assert NUMBER not in str(entry)
        assert TOKEN not in str(entry)
        # What was said back is private too
        assert CALL_OK["transcript"] not in str(entry)

    # Text is masked as well as bytes
    assert text._redact("to={}".format(NUMBER)) == "to=5...4"
