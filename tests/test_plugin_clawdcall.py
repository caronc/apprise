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

# Every request in this file is mocked; no phone call is ever placed

# Disable logging for a cleaner testing output
from json import dumps, loads
import logging
from unittest import mock
from urllib.parse import urlparse

from helpers import AppriseURLTester
import pytest
import requests

from apprise import Apprise, AppriseConfig, NotifyType
from apprise.exception import AppriseImproperlyConfigured
from apprise.plugins.clawdcall import CLAWDCALL_TASKS, NotifyClawdCall

logging.disable(logging.CRITICAL)

# A made up API Key
APIKEY = "sk_live_abcdef123456"

# The answer ClawdCall gives once a call is accepted
CALL_OK = {"callId": "call_123"}

# Our Testing URLs
apprise_url_tests = (
    ("clawdcall://", {"instance": TypeError}),
    ("clawdcall://:@/", {"instance": TypeError}),
    # A key holding a space
    (
        "clawdcall://?key=abc%20def&to=+15551234567",
        {"instance": AppriseImproperlyConfigured},
    ),
    # No phone numbers; loads, but there is nobody to call
    (
        "clawdcall://{}".format(APIKEY),
        {
            "instance": NotifyClawdCall,
            "notify_response": False,
            "privacy_url": "clawdcall://s...6/",
        },
    ),
    # Only an invalid phone number
    (
        "clawdcall://{}/123".format(APIKEY),
        {"instance": NotifyClawdCall, "notify_response": False},
    ),
    (
        "clawdcall://{}/+15551234567".format(APIKEY),
        {
            "instance": NotifyClawdCall,
            "privacy_url": "clawdcall://s...6/+15551234567",
            "requests_response_text": CALL_OK,
        },
    ),
    # Two phone numbers and an opening line
    (
        "clawdcall://{}/+15551234567/+15557654321?intro=Hello".format(APIKEY),
        {"instance": NotifyClawdCall, "requests_response_text": CALL_OK},
    ),
    # The key and phone numbers given as arguments
    (
        "clawdcall://?key={}&to=+15551234567".format(APIKEY),
        {"instance": NotifyClawdCall, "requests_response_text": CALL_OK},
    ),
    # The key as an argument, so the host is a phone number
    (
        "clawdcall://15551234567?key={}".format(APIKEY),
        {"instance": NotifyClawdCall, "requests_response_text": CALL_OK},
    ),
    # Accepted with no answer body
    (
        "clawdcall://{}/+15551234567".format(APIKEY),
        {
            "instance": NotifyClawdCall,
            "requests_response_code": requests.codes.accepted,
            "requests_response_text": "",
        },
    ),
    # An answer that is not a JSON object
    (
        "clawdcall://{}/+15551234567".format(APIKEY),
        {"instance": NotifyClawdCall, "requests_response_text": "[1, 2]"},
    ),
    # A refused call reported with a success code
    (
        "clawdcall://{}/+15551234567".format(APIKEY),
        {
            "instance": NotifyClawdCall,
            "response": False,
            "requests_response_code": requests.codes.ok,
            "requests_response_text": {
                "status": False,
                "message": "Insufficient balance.",
            },
        },
    ),
    (
        "clawdcall://{}/+15551234567".format(APIKEY),
        {
            "instance": NotifyClawdCall,
            "response": False,
            "requests_response_code": requests.codes.ok,
            "requests_response_text": {"status": False},
        },
    ),
    # Bad key, unknown error
    *(
        (
            "clawdcall://{}/+15551234567".format(APIKEY),
            {
                "instance": NotifyClawdCall,
                "response": False,
                "requests_response_code": code,
            },
        )
        for code in (401, 999)
    ),
    (
        "clawdcall://{}/+15551234567".format(APIKEY),
        {"instance": NotifyClawdCall, "test_requests_exceptions": True},
    ),
)


def response(content, code=requests.codes.ok):
    """A mocked answer from the server."""
    robj = mock.Mock()
    robj.status_code = code
    robj.content = dumps(content).encode("utf-8")
    return robj


def test_plugin_clawdcall_urls():
    """NotifyClawdCall() Apprise URLs."""

    # Run our general tests
    AppriseURLTester(tests=apprise_url_tests).run_all()


def test_plugin_clawdcall_init():
    """NotifyClawdCall() defaults, round trips and rejected values."""

    obj = NotifyClawdCall(
        apikey=APIKEY, targets=["+1 (555) 123-4567", "+15557654321"]
    )
    assert obj.targets == ["15551234567", "15557654321"]
    assert obj.intro == ""
    assert len(obj) == 2
    assert obj.url_identifier == ("clawdcall", APIKEY)

    # Everything survives a round trip
    obj2 = Apprise.instantiate(obj.url())
    assert obj2.url_identifier == obj.url_identifier
    assert obj2.targets == obj.targets

    # The key is hidden when asked
    assert APIKEY not in obj.url(privacy=True)

    # The opening line survives a round trip
    obj = NotifyClawdCall(apikey=APIKEY, targets="+15551234567", intro=" Hi ")
    assert obj.intro == "Hi"
    assert Apprise.instantiate(obj.url()).intro == "Hi"

    for apikey in (None, "", "abc def", "a" * 129):
        with pytest.raises(AppriseImproperlyConfigured):
            NotifyClawdCall(apikey=apikey, targets="+15551234567")


def test_plugin_clawdcall_invalid_recipients_kept():
    """NotifyClawdCall() keeps refused phone numbers across a round trip."""

    # None given
    obj = NotifyClawdCall(apikey=APIKEY)
    assert obj.targets == []
    assert len(obj) == 1
    assert Apprise.instantiate(obj.url()).targets == []

    # Only separators
    obj = NotifyClawdCall(apikey=APIKEY, targets=", ,")
    assert obj.targets == []
    assert obj.invalid_targets == []

    # All invalid
    obj = NotifyClawdCall(apikey=APIKEY, targets=["123", "abc"])
    assert obj.targets == []
    assert obj.invalid_targets == ["123", "abc"]
    obj2 = Apprise.instantiate(obj.url())
    assert obj2.targets == []
    assert obj2.invalid_targets == ["123", "abc"]

    # A mix keeps only the valid ones
    obj = NotifyClawdCall(apikey=APIKEY, targets=["123", "+15551234567"])
    obj2 = Apprise.instantiate(obj.url())
    assert obj2.targets == ["15551234567"]
    assert obj2.invalid_targets == ["123"]

    # Nobody valid means nothing is sent
    with mock.patch("requests.post") as mock_post:
        assert not NotifyClawdCall(apikey=APIKEY, targets="123").notify("x")
        assert mock_post.call_count == 0


def test_plugin_clawdcall_yaml():
    """NotifyClawdCall() loads its key and numbers from a YAML file."""

    config = AppriseConfig()
    assert config.add_config(
        "urls:\n"
        "  - clawdcall://:\n"
        "      key: {}\n"
        '      to: "+15551234567"\n'
        "      intro: Hello there\n".format(APIKEY),
        format="yaml",
    )

    apobj = Apprise()
    apobj.add(config)
    assert len(apobj) == 1
    assert apobj[0].apikey == APIKEY
    assert apobj[0].targets == ["15551234567"]
    assert apobj[0].intro == "Hello there"


@mock.patch("requests.post")
def test_plugin_clawdcall_call(mock_post):
    """NotifyClawdCall() builds the expected call request."""

    mock_post.return_value = response(CALL_OK)

    obj = Apprise.instantiate(
        "clawdcall://{}/+15551234567?intro=Hello".format(APIKEY)
    )
    assert obj.notify(
        title="db1 & <db2>",
        body="Disk is full_ . ! * #",
        notify_type=NotifyType.FAILURE,
    )

    assert mock_post.call_count == 1
    url = urlparse(mock_post.call_args[0][0])
    assert url.hostname == "api.clawdcall.com"
    assert url.path == "/external/v1/agent/outbound"
    assert url.query == "conversionFlag=1"

    # The title is kept and nothing is escaped
    assert loads(mock_post.call_args[1]["data"]) == {
        "target": "+15551234567",
        "tasks": CLAWDCALL_TASKS + "db1 & <db2>\r\nDisk is full_ . ! * #",
        "raw": {"introMessage": "Hello"},
    }

    headers = mock_post.call_args[1]["headers"]
    assert headers["Authorization"] == "Bearer {}".format(APIKEY)
    assert headers["Content-Type"] == "application/json"

    # No opening line leaves raw out
    mock_post.reset_mock()
    obj = Apprise.instantiate("clawdcall://{}/+15551234567".format(APIKEY))
    assert obj.notify(body="body")
    assert "raw" not in loads(mock_post.call_args[1]["data"])


@mock.patch("requests.post")
def test_plugin_clawdcall_retry(mock_post):
    """NotifyClawdCall() never calls the same number twice on a retry."""

    def handler(url, data=None, **kwargs):
        # The second number always fails
        return response(
            CALL_OK,
            code=500 if "+15557654321" in data else requests.codes.ok,
        )

    mock_post.side_effect = handler

    with mock.patch("apprise.apprise.time.sleep"):
        apobj = Apprise()
        assert apobj.add(
            "clawdcall://{}/+15551234567/+15557654321?retry=2".format(APIKEY)
        )
        assert not apobj.notify(body="body")

    targets = [
        loads(call[1]["data"])["target"] for call in mock_post.call_args_list
    ]
    assert targets.count("+15551234567") == 1
    assert targets.count("+15557654321") == 3


@mock.patch("requests.post")
def test_plugin_clawdcall_secrets_never_logged(mock_post):
    """NotifyClawdCall() keeps the API Key out of its logs."""

    with mock.patch.object(NotifyClawdCall, "logger") as mock_logger:
        # A mistyped key is still most of a secret one
        with pytest.raises(AppriseImproperlyConfigured):
            NotifyClawdCall(apikey=APIKEY + " x", targets="+15551234567")

        obj = NotifyClawdCall(apikey=APIKEY, targets="+15551234567")

        mock_post.return_value = response(CALL_OK)
        assert obj.notify(body="body")

        mock_post.return_value = response({"status": False}, 401)
        assert not obj.notify(body="body")

        mock_post.side_effect = requests.ConnectionError("failed")
        assert not obj.notify(body="body")

    assert mock_logger.mock_calls
    for entry in mock_logger.mock_calls:
        assert APIKEY not in str(entry)


@mock.patch("requests.post")
def test_plugin_clawdcall_refused_log(mock_post, caplog):
    """NotifyClawdCall() keeps a refused reply out of warnings."""

    # A reply that repeats our key and tries to start a new log line
    mock_post.return_value = response(
        {"status": False, "message": f"{APIKEY}\nfake"}
    )

    obj = NotifyClawdCall(apikey=APIKEY, targets="+15551234567")
    logging.disable(logging.NOTSET)
    try:
        with caplog.at_level(logging.DEBUG, logger="apprise"):
            assert obj.send(body="test") is False

    finally:
        logging.disable(logging.CRITICAL)

    # One warning, holding only the phone number
    warnings = [
        r.getMessage() for r in caplog.records if r.levelno == logging.WARNING
    ]
    assert warnings == [f"ClawdCall refused the call to {obj.targets[0]}."]

    # The reply is still there for those who need to debug
    assert "Response Details" in caplog.text


@pytest.mark.parametrize(
    "code,expected",
    [
        # Nothing says that the call was refused
        (requests.codes.ok, True),
        (requests.codes.internal_server_error, False),
    ],
)
@mock.patch("requests.post")
def test_plugin_clawdcall_deep_reply(mock_post, code, expected):
    """NotifyClawdCall() calls every number when a reply is too deep."""

    mock_post.return_value = mock.Mock(content=b"[" * 200000, status_code=code)

    obj = NotifyClawdCall(
        apikey=APIKEY, targets=["+15551234567", "+15557654321"]
    )
    assert obj.send(body="test") is expected
    assert mock_post.call_count == 2


@mock.patch("requests.post")
def test_plugin_clawdcall_id_log(mock_post, caplog):
    """NotifyClawdCall() keeps the call id on a single log line."""

    mock_post.return_value = response({"callId": "call_123\nfake"})

    obj = NotifyClawdCall(apikey=APIKEY, targets="+15551234567")
    logging.disable(logging.NOTSET)
    try:
        with caplog.at_level(logging.INFO, logger="apprise"):
            assert obj.send(body="test") is True

    finally:
        logging.disable(logging.CRITICAL)

    messages = [r.getMessage() for r in caplog.records]
    assert len(messages) == 1
    assert "call_123" in messages[0]
    assert "\n" not in messages[0]
