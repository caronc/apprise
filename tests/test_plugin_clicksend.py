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

from json import dumps, loads

# Disable logging for a cleaner testing output
import logging
from unittest import mock

from helpers import AppriseURLTester
import pytest
import requests

from apprise import Apprise
from apprise.exception import AppriseImproperlyConfigured
from apprise.plugins.clicksend import NotifyClickSend

logging.disable(logging.CRITICAL)

# Our Testing URLs
apprise_url_tests = (
    (
        "clicksend://",
        {
            # We failed to identify any valid authentication
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "clicksend://:@/",
        {
            # We failed to identify any valid authentication
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "clicksend://user:pass@{}/{}/{}".format("1" * 9, "2" * 15, "a" * 13),
        {
            # invalid target numbers; we'll fail to notify anyone
            "instance": NotifyClickSend,
            "notify_response": False,
        },
    ),
    (
        "clicksend://user:pass@{}?batch=yes".format("3" * 14),
        {
            # valid number
            "instance": NotifyClickSend,
        },
    ),
    (
        "clicksend://user:pass@{}?batch=yes&to={}".format("3" * 14, "6" * 14),
        {
            # valid number but using the to= variable
            "instance": NotifyClickSend,
            # Our expected url(privacy=True) startswith() response:
            "privacy_url": "clicksend://user:****",
        },
    ),
    (
        "clicksend://user:pass@{}?batch=no".format("3" * 14),
        {
            # valid number - no batch
            "instance": NotifyClickSend,
        },
    ),
    (
        "clicksend://user@{}?batch=no&key=abc123".format("3" * 14),
        {
            # valid number - no batch
            "instance": NotifyClickSend,
        },
    ),
    (
        "clicksend://user:pass@{}".format("3" * 14),
        {
            "instance": NotifyClickSend,
            # throw a bizarre code forcing us to fail to look it up
            "response": False,
            "requests_response_code": 999,
        },
    ),
    (
        "clicksend://user:pass@{}".format("3" * 14),
        {
            "instance": NotifyClickSend,
            # Throws a series of i/o exceptions with this flag
            # is set and tests that we gracefully handle them
            "test_requests_exceptions": True,
        },
    ),
)


def test_plugin_clicksend_urls():
    """NotifyClickSend() Apprise URLs."""

    # Run our general tests
    AppriseURLTester(tests=apprise_url_tests).run_all()


def clicksend_response(content):
    """Return the HTTP 200 reply ClickSend sends for these messages."""
    response = requests.Response()
    response.status_code = requests.codes.ok
    response._content = (
        content
        if isinstance(content, bytes)
        else dumps(
            {
                "http_code": 200,
                "response_code": "SUCCESS",
                "response_msg": "Messages queued for delivery.",
                "data": {"messages": content},
            }
        ).encode()
    )
    return response


@pytest.mark.parametrize(
    "content, expected",
    [
        ([{"to": "+15551234567", "status": "SUCCESS"}], True),
        # Refused, even though the reply is an HTTP 200
        ([{"to": "+15551234567", "status": "INSUFFICIENT_CREDIT"}], False),
        ([{"to": "+15551234567", "status": "COUNTRY_NOT_ENABLED"}], False),
        # We can still tell that our only message was refused
        ([{"status": "INVALID_RECIPIENT"}], False),
        ([{"to": None, "status": "INVALID_RECIPIENT"}], False),
        # Only SUCCESS means that the message was accepted
        ([{"to": "+15551234567", "status": "SOMETHING_NEW"}], False),
        # These do not say that the message was refused
        ([{"to": "+15551234567", "status": ["THROTTLED"]}], True),
        ([{"to": "+15551234567", "status": None}], True),
        ([{"to": "+15551234567"}], True),
        ([None, "INVALID_RECIPIENT"], True),
        ([], True),
        (None, True),
        (b'{"data": []}', True),
        (b"[]", True),
        (b"not json", True),
        (b"", True),
    ],
)
@mock.patch("requests.post")
def test_plugin_clicksend_refused(mock_post, content, expected):
    """NotifyClickSend() reports a message ClickSend refused."""
    mock_post.return_value = clicksend_response(content)

    obj = Apprise.instantiate("clicksend://user:pass@15551234567")
    assert obj.send(body="test") is expected
    assert mock_post.call_count == 1


def sent_to(call):
    """Return the numbers a request was sent to."""
    return [m["to"] for m in loads(call.kwargs["data"])["messages"]]


@pytest.mark.parametrize(
    "refused, retried",
    [
        # Only the number that was refused is tried again
        (
            {"to": "+15551234568", "status": "THROTTLED"},
            ["+15551234568"],
        ),
        # A status that is not documented is a refusal too
        (
            {"to": "+15551234568", "status": "SOMETHING_NEW"},
            ["+15551234568"],
        ),
        # ClickSend did not say which one it was, but the others were accepted
        (
            {"status": "THROTTLED"},
            ["+15551234568"],
        ),
    ],
)
@mock.patch("requests.post")
def test_plugin_clicksend_refused_batch(mock_post, refused, retried):
    """NotifyClickSend() retries only the refused numbers of a batch."""
    mock_post.side_effect = [
        clicksend_response(
            [
                {"to": "+15551234567", "status": "SUCCESS"},
                refused,
                {"to": "+15551234569", "status": "SUCCESS"},
            ]
        ),
        clicksend_response([{"to": "+15551234568", "status": "SUCCESS"}]),
    ]

    aobj = Apprise()
    aobj.add(
        "clicksend://user:pass@15551234567/15551234568/15551234569"
        "?batch=yes&retry=1&wait=0"
    )
    assert aobj.notify(body="test")

    assert mock_post.call_count == 2
    assert sent_to(mock_post.call_args_list[0]) == [
        "+15551234567",
        "+15551234568",
        "+15551234569",
    ]
    assert sent_to(mock_post.call_args_list[1]) == retried


@mock.patch("requests.post")
def test_plugin_clicksend_refused_without_batch(mock_post):
    """NotifyClickSend() still sends to the numbers after a refused one."""
    mock_post.side_effect = [
        clicksend_response([{"to": "+15551234567", "status": "THROTTLED"}]),
        clicksend_response([{"to": "+15551234568", "status": "SUCCESS"}]),
    ]

    obj = Apprise.instantiate("clicksend://user:pass@15551234567/15551234568")
    assert obj.send(body="test") is False
    assert mock_post.call_count == 2


@pytest.mark.parametrize("batch", ["yes", "no"])
@pytest.mark.parametrize("retry", [0, 1])
@pytest.mark.parametrize(
    "targets",
    [
        "15551234567/15551234567?",
        "15551234567/1-(555) 123-4567?",
        "15551234567/?to=15551234567&",
    ],
)
@mock.patch("requests.post")
def test_plugin_clicksend_repeated_target(mock_post, targets, retry, batch):
    """NotifyClickSend() sends once to a number that is listed twice."""
    mock_post.return_value = clicksend_response(
        [{"to": "+15551234567", "status": "SUCCESS"}]
    )

    aobj = Apprise()
    aobj.add(
        f"clicksend://user:pass@{targets}batch={batch}&retry={retry}&wait=0"
    )
    assert aobj.notify(body="test")

    # Our number was only sent to once
    assert mock_post.call_count == 1
    assert sent_to(mock_post.call_args) == ["+15551234567"]


@mock.patch("requests.post")
def test_plugin_clicksend_refused_warning(mock_post, caplog):
    """NotifyClickSend() never repeats an unknown status in a warning."""
    mock_post.return_value = clicksend_response(
        [
            {"to": "+15551234567", "status": "INSUFFICIENT_CREDIT"},
            {"to": "+15551234568", "status": "pass\nFAKE"},
        ]
    )

    obj = Apprise.instantiate(
        "clicksend://user:pass@15551234567/15551234568?batch=yes"
    )

    # Our other tests run with logging turned off
    logging.disable(logging.NOTSET)
    try:
        with caplog.at_level(logging.WARNING, logger="apprise"):
            assert obj.send(body="test") is False

    finally:
        logging.disable(logging.CRITICAL)

    # The status we know is explained
    assert "15551234567: The account is out of credit." in caplog.text

    # The one we do not know is not repeated
    assert "15551234568: Unknown reason." in caplog.text
    assert "FAKE" not in caplog.text
