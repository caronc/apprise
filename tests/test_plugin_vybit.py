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

"""Offline Vybit integration tests."""

from unittest.mock import patch

import pytest
import requests

import apprise
from apprise.exception import AppriseImproperlyConfigured
from apprise.plugins.vybit import NotifyVybit

KEY = "TESTonly00000000"


@pytest.mark.parametrize("prefix", ["vybit://", "https://vybit.net/trigger/"])
def test_vybit_route(prefix):
    app = apprise.Apprise()
    assert app.add(prefix + KEY)
    (bot,) = app.find(tag="all")
    assert isinstance(bot, NotifyVybit)
    assert KEY not in bot.url(privacy=True)
    assert NotifyVybit.parse_url(bot.url())["token"] == KEY
    with patch("requests.post") as post:
        post.return_value.status_code = 200
        post.return_value.json.return_value = {"result": "1"}
        assert app.notify(title="Home IT", body="Backup finished")
        post.assert_called_once()
        assert post.call_args.args[0] == "https://vybit.net/trigger/" + KEY
        assert post.call_args.kwargs["json"] == {
            "message": "Home IT\r\nBackup finished"
        }
        assert post.call_args.kwargs["allow_redirects"] is False


@pytest.mark.parametrize(
    "status,data,ok",
    [
        (200, {"result": 1}, True),
        (200, {"result": 0, "reason": "vybit_off"}, False),
        (200, {"result": "0", "warn": KEY}, False),
        (200, {"result": 0, "reason": "monthly_limit"}, False),
        (404, {"result": 1}, False),
        (200, [], False),
        (200, ValueError(KEY), False),
        (200, requests.Timeout(KEY), False),
    ],
)
def test_vybit_result(status, data, ok, caplog):
    with patch("requests.post") as post:
        post.return_value.status_code = status
        if isinstance(data, requests.Timeout):
            post.side_effect = data
        elif isinstance(data, ValueError):
            post.return_value.json.side_effect = data
        else:
            post.return_value.json.return_value = data
        assert NotifyVybit(token=KEY).send("Message") is ok
        assert KEY not in caplog.text


def test_vybit_invalid():
    with pytest.raises(AppriseImproperlyConfigured):
        NotifyVybit(token="bad/key")
    assert not NotifyVybit.parse_native_url(
        "https://vybit.net.example.org/trigger/" + KEY
    )
    assert not NotifyVybit.parse_url("vybit://key/unexpected")


def test_vybit_links():
    """Pass encoded URL parameters to Vybit exactly once."""
    click = "https://example.org/details?id=3&key=a%2Fb"
    image = "https://example.org/test.PNG?size=12"
    bot = NotifyVybit(token=KEY, click=click, imageurl=image)
    assert "example.org" not in bot.url(privacy=True)
    app = apprise.Apprise()
    assert app.add(bot.url())
    with patch("requests.post") as post:
        post.return_value.status_code = 200
        post.return_value.json.return_value = {"result": 1}
        assert app.notify(body="Check")
        assert post.call_args.kwargs["json"] == {
            "message": "Check",
            "linkUrl": click,
            "imageUrl": image,
        }


@pytest.mark.parametrize(
    "options",
    [
        {"click": "file:///etc/hosts"},
        {"imageurl": "https://example.org/page"},
        {"click": "https://user:pass@example.org"},
        {"click": "https://[invalid"},
        {"imageurl": "http://example.org/image.png"},
        {"click": "https://example.org/a b"},
    ],
)
def test_bad_vybit_links(options):
    """Reject invalid or unsupported URLs."""
    with pytest.raises(AppriseImproperlyConfigured):
        NotifyVybit(token=KEY, **options)


def test_vybit_direct_send():
    """Direct calls preserve the title on its own line."""
    with patch("requests.post") as post:
        post.return_value.status_code = 200
        post.return_value.json.return_value = {"result": 1}
        assert NotifyVybit(token=KEY).send("Body", title="Title")
        assert post.call_args.kwargs["json"] == {"message": "Title\nBody"}
