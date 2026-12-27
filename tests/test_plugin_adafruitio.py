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

"""Offline Adafruit IO feed tests."""

from unittest.mock import patch

import pytest
import requests

from apprise import Apprise, NotifyType

URL = "adafruitio://sample:aio_Demo123@home.it-alerts"


@pytest.fixture
def post():
    with patch("apprise.plugins.adafruitio.requests.post") as mock:
        mock.return_value.status_code = 200
        yield mock


@pytest.mark.parametrize(
    ("opt", "expected"), [("", "Home: Ready"), ("?mode=severity", "success")]
)
def test_publish(post, opt, expected):
    app = Apprise()
    assert app.add(URL + opt)
    obj = app[0]
    assert "aio_Demo123" not in obj.url(privacy=True)
    assert Apprise.instantiate(obj.url()).url() == obj.url()
    assert app.notify(
        title="Home", body="Ready", notify_type=NotifyType.SUCCESS
    )
    post.assert_called_once()
    args, kwargs = post.call_args
    assert args == (
        "https://io.adafruit.com/api/v2/sample/feeds/home.it-alerts/data",
    )
    assert kwargs["headers"]["X-AIO-Key"] == "aio_Demo123"
    assert kwargs["json"] == {"value": expected}
    assert kwargs["verify"] and not kwargs["allow_redirects"]


@pytest.mark.parametrize(
    "url",
    [
        "adafruitio://feed",
        "adafruitio://sample:key@..",
        URL + "/extra",
        URL + ":8080",
        URL + "?mode=other",
        "adafruitio://sample:key@bad%2Fkey",
    ],
)
def test_invalid(url, post):
    assert not Apprise().add(url)
    post.assert_not_called()


@pytest.mark.parametrize("status", [200, 201, 301, 401, 403, 404, 429, 500])
def test_status(post, status):
    post.return_value.status_code = status
    assert Apprise.instantiate(URL).send("ok") == (status in (200, 201))


def test_timeout(post, caplog):
    post.side_effect = requests.Timeout("aio_Demo123")
    assert not Apprise.instantiate(URL).send("msg")
    assert "aio_Demo123" not in caplog.text


def test_bytes(post):
    assert not Apprise.instantiate(URL).send("é" * 513)
    post.assert_not_called()
    assert Apprise.instantiate(URL).send("é" * 512)


@pytest.mark.parametrize("level", list(NotifyType))
def test_severity_only(post, level):
    obj = Apprise.instantiate(URL + "?mode=severity")
    assert obj.send(body="details", title="subject", notify_type=level)
    assert post.call_args.kwargs["json"] == {"value": level.value}


def test_plain_feed_without_title(post):
    obj = Apprise.instantiate("adafruitio://sample:aio_Demo123@alerts")
    assert obj.send(body="Ready")
    assert post.call_args.args[0].endswith("/feeds/alerts/data")
    assert post.call_args.kwargs["json"] == {"value": "Ready"}
