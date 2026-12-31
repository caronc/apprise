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

import logging
from unittest import mock

from helpers import AppriseURLTester
import requests

from apprise import Apprise
from apprise.exception import AppriseImproperlyConfigured
from apprise.plugins.qq import NotifyQQ

logging.disable(logging.CRITICAL)

apprise_url_tests = (
    (
        "qq://",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "qq://invalid!",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "qq://abc123def456ghi789jkl012mno345pq",
        {
            "instance": NotifyQQ,
            "privacy_url": "qq://****/",
        },
    ),
    (
        "qq://?token=abc123def456ghi789jkl012mno345pq",
        {
            "instance": NotifyQQ,
            "privacy_url": "qq://****/",
        },
    ),
    (
        "https://qmsg.zendee.cn/send/abc123def456ghi789jkl012mno345pq",
        {
            "instance": NotifyQQ,
        },
    ),
    (
        "qq://abc123def456ghi789jkl012mno345pq",
        {
            "instance": NotifyQQ,
            "response": False,
            "requests_response_code": requests.codes.internal_server_error,
        },
    ),
    (
        "qq://abc123def456ghi789jkl012mno345pq",
        {
            "instance": NotifyQQ,
            "response": False,
            "requests_response_code": 999,
        },
    ),
    (
        "qq://ffffffffffffffffffffffffffffffff",
        {
            "instance": NotifyQQ,
            "test_requests_exceptions": True,
        },
    ),
)


def test_plugin_qq_urls():

    AppriseURLTester(tests=apprise_url_tests).run_all()


@mock.patch("requests.post")
def test_plugin_qq_refused_message(mock_request):
    """NotifyQQ() reports a message that QQ Push refused."""

    response = mock.Mock()
    response.status_code = requests.codes.ok
    mock_request.return_value = response

    instance = Apprise.instantiate("qq://{}".format("a" * 32))
    assert isinstance(instance, NotifyQQ)

    # QQ Push answers HTTP 200 even when it refuses a message
    for content in (
        b'{"success": false, "code": 500, "reason": "key"}',
        b'{"success": false}',
    ):
        response.content = content
        assert instance.send(body="body") is False

    # An accepted message, or a reply we can't read, still counts as sent
    for content in (
        b'{"success": true, "code": 0, "reason": ""}',
        b"",
        b"unknown",
        b"[]",
        None,
    ):
        response.content = content
        assert instance.send(body="body") is True


@mock.patch("requests.post")
def test_plugin_qq_refused_warning(mock_post, caplog):
    """NotifyQQ() only shows a number in its warning."""

    response = mock.Mock()
    response.status_code = requests.codes.ok
    mock_post.return_value = response

    instance = Apprise.instantiate("qq://{}".format("a" * 32))

    # Our other tests run with logging turned off
    logging.disable(logging.NOTSET)
    try:
        with caplog.at_level(logging.WARNING, logger="apprise"):
            for content in (
                b'{"success": false, "code": 500, "reason": "SECRET"}',
                b'{"success": false, "code": "SECRET"}',
            ):
                response.content = content
                assert instance.send(body="body") is False

    finally:
        logging.disable(logging.CRITICAL)

    assert "refused the notification: error=500." in caplog.text
    assert "refused the notification: error=None." in caplog.text

    # The reply itself is not repeated
    assert "SECRET" not in caplog.text
