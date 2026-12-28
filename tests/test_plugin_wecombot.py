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
from json import dumps, loads
import logging
from unittest import mock

from helpers import AppriseURLTester
import pytest
import requests

from apprise import Apprise
from apprise.exception import AppriseImproperlyConfigured
from apprise.plugins.wecombot import NotifyWeComBot

logging.disable(logging.CRITICAL)

# Our Testing URLs
apprise_url_tests = (
    (
        "wecombot://",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "wecombot://:@/",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "wecombot://botkey",
        {
            # Minimum requirements met
            "instance": NotifyWeComBot,
        },
    ),
    (
        "wecombot://?key=botkey",
        {
            # Test ?key=
            "instance": NotifyWeComBot,
        },
    ),
    # Support Native URLs
    (
        "https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=BOTKEY",
        {
            "instance": NotifyWeComBot,
        },
    ),
    (
        "https://qyapi.weixin.qq.com/cgi-bin/webhook/send/?key=BOTKEY&data=123",
        {
            # another variation (more parameters don't obstruct our key)
            "instance": NotifyWeComBot,
        },
    ),
    (
        "wecombot://botkey",
        {
            "instance": NotifyWeComBot,
            # force a failure
            "response": False,
            "requests_response_code": requests.codes.internal_server_error,
        },
    ),
    (
        "wecombot://botkey",
        {
            "instance": NotifyWeComBot,
            # throw a bizarre code forcing us to fail to look it up
            "response": False,
            "requests_response_code": 999,
        },
    ),
    (
        "wecombot://botkey",
        {
            "instance": NotifyWeComBot,
            # Throws a series of i/o exceptions with this flag
            # is set and tests that we gracefully handle them
            "test_requests_exceptions": True,
        },
    ),
)


def test_plugin_wecombot_urls():
    """NotifyWeComBot() Apprise URLs."""

    # Run our general tests
    AppriseURLTester(tests=apprise_url_tests).run_all()


@pytest.mark.parametrize("overflow,count", [("split", 3), ("truncate", 1)])
def test_plugin_wecombot_message_limit_in_bytes(mocker, overflow, count):
    """WeCom counts bytes; a Chinese character takes three of them."""
    response = mock.Mock()
    response.content = b""
    response.status_code = requests.codes.ok
    mock_post = mocker.patch("requests.post", return_value=response)

    obj = Apprise.instantiate(f"wecombot://{'a' * 36}?overflow={overflow}")
    assert isinstance(obj, NotifyWeComBot)
    body = "备份已完成。" * 250
    assert obj.notify(body=body) is True

    messages = [
        loads(call.kwargs["data"])["text"]["content"]
        for call in mock_post.call_args_list
    ]
    assert len(messages) == count
    assert all(len(message.encode("utf-8")) <= 2048 for message in messages)
    # 682 characters of 3 bytes fit
    assert messages[0] == body[:682]
    if overflow == "split":
        assert "".join(messages) == body


@pytest.mark.parametrize(
    "content,expected",
    [
        (
            dumps({"errcode": 93000, "errmsg": "invalid webhook url"}).encode(
                "utf-8"
            ),
            False,
        ),
        (dumps({"errcode": 0, "errmsg": "ok"}).encode("utf-8"), True),
        (b"[]", True),
        (b"not json", True),
        # Nested too deeply to be read
        pytest.param(b"[" * 200000, True, id="deep"),
        (None, True),
    ],
)
@mock.patch("requests.post")
def test_plugin_wecombot_response_code(mock_post, content, expected):
    """NotifyWeComBot(): a non-zero errcode in an HTTP 200 is a failure."""

    response = requests.Response()
    response.status_code = requests.codes.ok
    response._content = content
    mock_post.return_value = response

    obj = Apprise.instantiate("wecombot://botkey")
    assert obj.notify(body="body") is expected


@pytest.mark.parametrize(
    "content,error",
    [
        # The message repeats our key and tries to start a new log line
        (b'{"errcode": 93000, "errmsg": "botkey\\nfake"}', 93000),
        # A code that is not a number is not shown either
        (b'{"errcode": "botkey\\nfake"}', None),
        (b'{"errcode": ["botkey"]}', None),
        (b'{"errcode": Infinity}', None),
    ],
)
@mock.patch("requests.post")
def test_plugin_wecombot_refused_log(mock_post, caplog, content, error):
    """NotifyWeComBot() keeps a refused reply out of warnings."""

    mock_post.return_value = mock.Mock(
        content=content, status_code=requests.codes.ok
    )

    obj = Apprise.instantiate("wecombot://botkey")
    logging.disable(logging.NOTSET)
    try:
        with caplog.at_level(logging.DEBUG, logger="apprise"):
            assert obj.send(body="test") is False

    finally:
        logging.disable(logging.CRITICAL)

    # One warning, holding only the error number
    warnings = [
        r.getMessage() for r in caplog.records if r.levelno == logging.WARNING
    ]
    assert warnings == [f"WeCom Bot refused the notification: error={error}."]

    # The reply is still there for those who need to debug
    assert "Response Details" in caplog.text
