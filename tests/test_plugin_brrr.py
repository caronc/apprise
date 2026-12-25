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

"""Tests for brrr notification delivery."""

from unittest.mock import patch

import pytest
import requests

import apprise
from apprise.exception import AppriseImproperlyConfigured
from apprise.plugins.brrr import NotifyBrrr

SECRET = "br_usr_DummyABC123456789"
WEBHOOK = f"https://api.brrr.now/v1/{SECRET}"


@pytest.mark.parametrize("url", [WEBHOOK, f"brrr://{SECRET}"])
def test_brrr_delivery(url):
    """Both input formats send the same single authenticated request."""
    app = apprise.Apprise()
    assert app.add(url)
    (plugin,) = app
    assert plugin.url_identifier == ("brrr", SECRET)
    assert SECRET not in plugin.url(privacy=True)
    with patch("requests.post") as post:
        post.return_value.status_code = 200
        assert app.notify(
            title="Home IT",
            body="Test",
            notify_type=apprise.NotifyType.FAILURE,
        )
        post.assert_called_once_with(
            "https://api.brrr.now/v1/send",
            json={"title": "Home IT", "message": "Test"},
            headers={
                "Authorization": f"Bearer {SECRET}",
                "User-Agent": plugin.app_id,
            },
            allow_redirects=False,
            verify=True,
            timeout=plugin.request_timeout,
        )


@pytest.mark.parametrize(
    "level", ["passive", "active", "time-sensitive", "critical"]
)
def test_brrr_options(level):
    """Preserve grouping, sound and explicit urgency across URL round trips."""
    url = (
        "brrr://br_dev_ExampleABC123/?sound=upbeat_bells"
        f"&thread_id=IT%20%26%20Home&interruption_level={level}"
    )
    expected = {
        "message": "Test",
        "thread_id": "IT & Home",
        "sound": "upbeat_bells",
        "interruption_level": level,
    }
    if level == "critical":
        url += "&volume=0"
        expected["volume"] = 0.0
    plugin = NotifyBrrr(**NotifyBrrr.parse_url(url))
    restored = NotifyBrrr(**NotifyBrrr.parse_url(plugin.url()))
    with patch("requests.post") as post:
        post.return_value.status_code = 202
        assert restored.send(body="Test")
        assert post.call_args.kwargs["json"] == expected


@pytest.mark.parametrize(
    "kwargs",
    [
        {"token": "invalid"},
        {"sound": "missing"},
        {"interruption_level": "urgent"},
        {"volume": 0.5},
        *(
            {"volume": value, "interruption_level": "critical"}
            for value in ("oops", -1, 1.1, "nan")
        ),
    ],
)
def test_brrr_invalid(kwargs):
    """Reject invalid options before connecting."""
    with pytest.raises(AppriseImproperlyConfigured):
        NotifyBrrr(**{"token": SECRET, **kwargs})


def test_brrr_reject_urls():
    """Reject extra targets and unrelated native URLs."""
    assert NotifyBrrr.parse_url(f"brrr://{SECRET}/extra") is None
    assert NotifyBrrr.parse_native_url(WEBHOOK + "/other") is None
    assert (
        NotifyBrrr.parse_native_url(WEBHOOK.replace("https:", "http:")) is None
    )


def test_brrr_errors(caplog):
    """Do not log credentials in connection errors or response bodies."""
    plugin = NotifyBrrr(token=SECRET)
    with patch("requests.post") as post:
        post.return_value.status_code = 307
        post.return_value.content = SECRET.encode()
        assert not plugin.send("Test")
        post.side_effect = requests.Timeout(SECRET)
        assert not plugin.send("Test")
    assert SECRET not in caplog.text
