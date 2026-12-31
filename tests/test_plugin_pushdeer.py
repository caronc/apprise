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

from apprise import Apprise, NotifyFormat
from apprise.exception import AppriseImproperlyConfigured
from apprise.plugins.pushdeer import NotifyPushDeer

logging.disable(logging.CRITICAL)

# Our Testing URLs
apprise_url_tests = (
    (
        "pushdeer://",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "pushdeers://",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "pushdeer://localhost/{}".format("a" * 8),
        {
            "instance": NotifyPushDeer,
            # throw a bizarre code forcing us to fail to look it up
            "response": False,
            "requests_response_code": 999,
        },
    ),
    (
        "pushdeer://localhost/{}".format("a" * 8),
        {
            "instance": NotifyPushDeer,
            # Throws a series of i/o exceptions with this flag
            # is set and tests that we gracefully handle them
            "test_requests_exceptions": True,
        },
    ),
    (
        "pushdeer://localhost:80/{}".format("a" * 8),
        {
            "instance": NotifyPushDeer,
            # throw a bizarre code forcing us to fail to look it up
            "response": False,
            "requests_response_code": 999,
        },
    ),
    (
        "pushdeer://localhost:80/{}".format("a" * 8),
        {
            "instance": NotifyPushDeer,
            # Throws a series of i/o exceptions with this flag
            # is set and tests that we gracefully handle them
            "test_requests_exceptions": True,
        },
    ),
    (
        "pushdeer://{}".format("a" * 8),
        {
            "instance": NotifyPushDeer,
            # throw a bizarre code forcing us to fail to look it up
            "response": False,
            "requests_response_code": requests.codes.internal_server_error,
        },
    ),
    (
        "pushdeer://{}".format("a" * 8),
        {
            "instance": NotifyPushDeer,
            # Throws a series of i/o exceptions with this flag
            # is set and tests that we gracefully handle them
            "test_requests_exceptions": True,
        },
    ),
)


def test_plugin_pushdeer_urls():
    """NotifyPushDeer() Apprise URLs."""

    # Run our general tests
    AppriseURLTester(tests=apprise_url_tests).run_all()


@mock.patch("requests.post")
def test_plugin_pushdeer_general(mock_post):
    """NotifyPushDeer() General Checks."""

    response = mock.Mock()
    response.content = b'{"code": 0}'
    response.status_code = requests.codes.ok

    # Prepare Mock
    mock_post.return_value = response

    # Variation Initializations
    obj = Apprise.instantiate("pushdeer://localhost/pushKey")
    assert isinstance(obj, NotifyPushDeer)
    assert isinstance(obj.url(), str)

    # Send Notification
    assert obj.send(body="test") is True

    assert mock_post.call_count == 1
    assert (
        mock_post.call_args_list[0][0][0]
        == "http://localhost:80/message/push?pushkey=pushKey"
    )


@mock.patch("requests.post")
def test_plugin_pushdeer_verify(mock_post):
    """NotifyPushDeer() verify= is applied to the request."""

    mock_post.return_value = mock.Mock(
        content=b'{"code": 0}', status_code=requests.codes.ok
    )

    for value, expected in (("no", False), ("yes", True)):
        obj = Apprise.instantiate(
            f"pushdeers://localhost/pushKey?verify={value}"
        )
        assert isinstance(obj, NotifyPushDeer)
        assert obj.send(body="test") is True
        assert mock_post.call_args[1]["verify"] is expected


def test_plugin_pushdeer_url_options():
    """NotifyPushDeer() shared options survive a URL round trip."""

    options = "verify=no&redirect=no&cto=8&rto=9&format=markdown"
    for url in (
        f"pushdeer://pushKey?{options}",
        f"pushdeers://localhost:8080/pushKey?{options}",
    ):
        obj = Apprise.instantiate(url)
        assert isinstance(obj, NotifyPushDeer)

        obj2 = Apprise.instantiate(obj.url())
        assert isinstance(obj2, NotifyPushDeer)
        assert obj2.url_identifier == obj.url_identifier
        assert obj2.verify_certificate is False
        assert obj2.redirects is False
        assert obj2.request_timeout == (8.0, 9.0)
        assert obj2.notify_format is NotifyFormat.MARKDOWN


@pytest.mark.parametrize(
    "content,expected",
    [
        (b'{"code": 0, "content": {"result": []}}', True),
        (b'{"code": "0"}', True),
        # Nothing that confirms the delivery
        (b"", False),
        (b"{}", False),
        (b"[]", False),
        (b"not json", False),
        (b'{"code": null}', False),
        (b'{"code": false}', False),
        # Nested too deeply to read
        pytest.param(b"[" * 200000, False, id="deep"),
        # The answer to an invalid key
        ('{"code": 80501, "error": "错误的Key"}'.encode(), False),
        (b'{"code": "80501"}', False),
        # Not a number, but not a success either
        (b'{"code": "refused"}', False),
        (b'{"code": [1]}', False),
        (b'{"code": Infinity}', False),
    ],
)
@mock.patch("requests.post")
def test_plugin_pushdeer_refused(mock_post, content, expected):
    """NotifyPushDeer() reports messages refused with an HTTP 200."""

    mock_post.return_value = mock.Mock(
        content=content, status_code=requests.codes.ok
    )

    obj = Apprise.instantiate("pushdeer://pushKey")
    assert isinstance(obj, NotifyPushDeer)
    assert obj.send(body="test") is expected


@mock.patch("requests.post")
def test_plugin_pushdeer_refused_log(mock_post, caplog):
    """NotifyPushDeer() only shows a number from a refusal in its warning."""

    # A reply that repeats our key and tries to start a new log line
    mock_post.return_value = mock.Mock(
        content=b'{"code": "mySecretKey\\nfake", "error": "mySecretKey"}',
        status_code=requests.codes.ok,
    )

    obj = Apprise.instantiate("pushdeers://mySecretKey")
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
    assert len(warnings) == 1
    assert "mySecretKey" not in warnings[0]
    assert "fake" not in warnings[0]

    # The reply is still there for those who need to debug
    assert "Response Details" in caplog.text
