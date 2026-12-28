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
import logging
from unittest import mock

from helpers import AppriseURLTester
import pytest
import requests

from apprise import Apprise
from apprise.exception import AppriseImproperlyConfigured
from apprise.plugins.pushme import NotifyPushMe

logging.disable(logging.CRITICAL)

# What PushMe answers to a message that it accepted
GOOD_RESPONSE = "success"

# Our Testing URLs
apprise_url_tests = (
    (
        "pushme://",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "pushme://:@/",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    # Token specified
    (
        "pushme://%s" % ("a" * 6),
        {
            "instance": NotifyPushMe,
            "requests_response_text": GOOD_RESPONSE,
            # Our expected url(privacy=True) startswith() response:
            "privacy_url": "pushme://a...a/",
        },
    ),
    # Token specified
    (
        "pushme://?token=%s&status=yes" % ("b" * 6),
        {
            "instance": NotifyPushMe,
            "requests_response_text": GOOD_RESPONSE,
            # Our expected url(privacy=True) startswith() response:
            "privacy_url": "pushme://b...b/",
        },
    ),
    # Status setting
    (
        "pushme://?token=%s&status=no" % ("b" * 6),
        {
            "instance": NotifyPushMe,
            "requests_response_text": GOOD_RESPONSE,
            # Our expected url(privacy=True) startswith() response:
            "privacy_url": "pushme://b...b/",
        },
    ),
    # Status setting
    (
        "pushme://?token=%s&status=True" % ("b" * 6),
        {
            "instance": NotifyPushMe,
            "requests_response_text": GOOD_RESPONSE,
            # Our expected url(privacy=True) startswith() response:
            "privacy_url": "pushme://b...b/",
        },
    ),
    # Token specified
    (
        "pushme://?push_key=%s&status=no" % ("p" * 6),
        {
            "instance": NotifyPushMe,
            "requests_response_text": GOOD_RESPONSE,
            # Our expected url(privacy=True) startswith() response:
            "privacy_url": "pushme://p...p/",
        },
    ),
    (
        "pushme://%s" % ("c" * 6),
        {
            "instance": NotifyPushMe,
            # force a failure
            "response": False,
            "requests_response_code": requests.codes.internal_server_error,
        },
    ),
    (
        "pushme://%s" % ("d" * 7),
        {
            "instance": NotifyPushMe,
            # throw a bizarre code forcing us to fail to look it up
            "response": False,
            "requests_response_code": 999,
        },
    ),
    (
        "pushme://%s" % ("e" * 8),
        {
            "instance": NotifyPushMe,
            # Throws a series of i/o exceptions with this flag
            # is set and tests that we gracefully handle them
            "test_requests_exceptions": True,
        },
    ),
)


def test_plugin_pushme_urls():
    """NotifyPushMe() Apprise URLs."""

    # Run our general tests
    AppriseURLTester(tests=apprise_url_tests).run_all()


@pytest.mark.parametrize(
    "content,expected",
    [
        (b"success", True),
        (b"success\n", True),
        # Nothing that confirms the delivery
        (b"", False),
        # The reason of the failure (this is the answer to an invalid key)
        ("请检查push_key是否正确!".encode(), False),
        (b"\xff\xfe", False),
    ],
)
@mock.patch("requests.post")
def test_plugin_pushme_refused(mock_post, content, expected):
    """NotifyPushMe() reports messages refused with an HTTP 200."""

    mock_post.return_value = mock.Mock(
        content=content, status_code=requests.codes.ok
    )

    obj = Apprise.instantiate("pushme://abcdefgh")
    assert isinstance(obj, NotifyPushMe)
    assert obj.send(body="test") is expected


@pytest.mark.parametrize(
    "content,reason",
    [
        # The answer to an invalid key
        ("请检查push_key是否正确!".encode(), "Invalid push key"),
        # A reply that repeats our key and tries to start a new log line
        (b"my-secret-key\nfake", "Unknown reason"),
    ],
)
@mock.patch("requests.post")
def test_plugin_pushme_refused_log(mock_post, caplog, content, reason):
    """NotifyPushMe() explains a refused message in its own words."""

    mock_post.return_value = mock.Mock(
        content=content, status_code=requests.codes.ok
    )

    obj = Apprise.instantiate("pushme://my-secret-key")
    logging.disable(logging.NOTSET)
    try:
        with caplog.at_level(logging.DEBUG, logger="apprise"):
            assert obj.send(body="test") is False

    finally:
        logging.disable(logging.CRITICAL)

    # One warning, holding nothing that came from the service
    warnings = [
        r.getMessage() for r in caplog.records if r.levelno == logging.WARNING
    ]
    assert warnings == [f"PushMe refused the notification: {reason}."]

    # The reply is still there for those who need to debug
    assert "Response Details" in caplog.text


@mock.patch("requests.post")
def test_plugin_pushme_payload_log(mock_post, caplog):
    """NotifyPushMe() leaves the push key out of its payload log."""

    mock_post.return_value = mock.Mock(
        content=b"success", status_code=requests.codes.ok
    )

    obj = Apprise.instantiate("pushme://my-secret-key")
    logging.disable(logging.NOTSET)
    try:
        with caplog.at_level(logging.DEBUG, logger="apprise"):
            assert obj.send(body="my message") is True

    finally:
        logging.disable(logging.CRITICAL)

    # The message is there to debug with, but not the key
    assert "my message" in caplog.text
    assert "my-secret-key" not in caplog.text

    # The key is still sent to the service
    assert mock_post.call_args[1]["params"]["push_key"] == "my-secret-key"
