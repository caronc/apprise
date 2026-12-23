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

import hashlib
import hmac
from json import dumps, loads
import logging
from unittest import mock
from urllib.parse import urlparse

from helpers import AppriseURLTester
import pytest
import requests

from apprise import Apprise
from apprise.exception import AppriseImproperlyConfigured
from apprise.fields import fields_to_url
from apprise.plugins.echonotify import NotifyEchoNotify

# Disable logging for a cleaner testing output
logging.disable(logging.CRITICAL)

# A Push ID in mixed case, since the service treats it as case-sensitive
PUSH_ID = "DemoChannel_AbC-123"

# A 64-character hexadecimal signing key
KEY = "aB" * 32

# What EchoNotify returns once a message is queued
OK_REPLY = {
    "code": 200,
    "result": {"message_id": "example", "status": "queued"},
}

# Our Testing URLs
apprise_url_tests = (
    (
        "echonotify://",
        {
            # No Push ID
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "echonotify://%20",
        {
            # A Push ID made only of a space
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "echonotify://user@{}".format(PUSH_ID),
        {
            # A Push ID URL never carries a user
            "instance": None,
        },
    ),
    (
        "echonotify://{}:8080".format(PUSH_ID),
        {
            # A Push ID URL never carries a port
            "instance": None,
        },
    ),
    (
        "echonotify://{}/extra".format(PUSH_ID),
        {
            # A Push ID URL never carries a path
            "instance": None,
        },
    ),
    (
        "echonotify://{}/?secret=".format(PUSH_ID),
        {
            # An empty signing key
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "echonotify://{}/?secret=bad".format(PUSH_ID),
        {
            # A signing key that is too short
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "echonotify://{}/?secret={}".format(PUSH_ID, "z" * 64),
        {
            # A signing key that is not hexadecimal
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "echonotify://{}".format(PUSH_ID),
        {
            "instance": NotifyEchoNotify,
            "requests_response_text": OK_REPLY,
            # The Push ID is hidden in the privacy URL
            "privacy_url": "echonotify://****/",
        },
    ),
    (
        "echonotify://{}/?secret={}".format(PUSH_ID, KEY),
        {
            "instance": NotifyEchoNotify,
            "requests_response_text": OK_REPLY,
            # The signing key is hidden in the privacy URL as well
            "privacy_url": "echonotify://****/",
        },
    ),
    (
        "echonotify://{}".format(PUSH_ID),
        {
            "instance": NotifyEchoNotify,
            # A reply that is not JSON confirms nothing
            "requests_response_text": "garbage",
            "notify_response": False,
        },
    ),
    (
        "echonotify://{}".format(PUSH_ID),
        {
            "instance": NotifyEchoNotify,
            # A JSON reply without a message id confirms nothing
            "requests_response_text": {"code": 200, "result": {}},
            "notify_response": False,
        },
    ),
    (
        "echonotify://{}".format(PUSH_ID),
        {
            "instance": NotifyEchoNotify,
            # A JSON reply that is not an object confirms nothing
            "requests_response_text": [],
            "notify_response": False,
        },
    ),
    (
        "echonotify://{}".format(PUSH_ID),
        {
            "instance": NotifyEchoNotify,
            # A documented error code
            "response": False,
            "requests_response_code": 401,
            "requests_response_text": {"code": 401, "message": "denied"},
        },
    ),
    (
        "echonotify://{}".format(PUSH_ID),
        {
            "instance": NotifyEchoNotify,
            # Throws a series of i/o exceptions with this flag set and
            # tests that we gracefully handle them
            "test_requests_exceptions": True,
        },
    ),
    (
        "echonotify://{}".format(PUSH_ID),
        {
            "instance": NotifyEchoNotify,
            # An unknown error code
            "response": False,
            "requests_response_code": 999,
        },
    ),
)


def test_plugin_echonotify_urls():
    """NotifyEchoNotify() Apprise URLs."""
    # Run our general tests
    AppriseURLTester(tests=apprise_url_tests).run_all()


@pytest.mark.parametrize("secret", [None, KEY])
def test_plugin_echonotify_round_trip(secret):
    """The Push ID keeps its case and the key survives a round trip."""
    url = "echonotify://{}/?overflow=split".format(PUSH_ID)
    if secret:
        url += "&secret={}".format(secret)

    obj = Apprise.instantiate(url)
    assert isinstance(obj, NotifyEchoNotify)

    # Reload from the URL and from the fields a URL builder shows
    assert obj.url_identifier == ("echonotify", PUSH_ID)
    for url in (obj.url(), fields_to_url(obj.url_fields())):
        obj2 = Apprise.instantiate(url)
        assert isinstance(obj2, NotifyEchoNotify)
        assert obj2.push_id == PUSH_ID
        assert obj2.secret == secret
        assert obj2.overflow_mode.value == "split"
        assert obj2.url_identifier == obj.url_identifier

    # Neither the Push ID nor the key appears in the private forms
    for output in (obj.url(privacy=True), str(obj.url_fields(True))):
        assert PUSH_ID not in output
        assert KEY not in output


@pytest.mark.parametrize(
    "bad_id", [None, "", " ", "a/b", "a" * 129, "https://example.org/x"]
)
def test_plugin_echonotify_bad_push_id(bad_id):
    """An invalid Push ID is refused."""
    with pytest.raises(AppriseImproperlyConfigured):
        NotifyEchoNotify(push_id=bad_id)


@mock.patch("requests.post")
def test_plugin_echonotify_signed(mock_post):
    """A signed channel signs the exact bytes that are sent."""
    mock_post.return_value = mock.Mock(
        status_code=requests.codes.ok, content=dumps(OK_REPLY).encode()
    )

    obj = Apprise.instantiate(
        "echonotify://{}/?secret={}".format(PUSH_ID, KEY)
    )
    body = '构建完成 "main"\n路径 C:\\tmp 🐦'
    with mock.patch(
        "apprise.plugins.echonotify.time.time", return_value=1730000012
    ):
        assert obj.send(title="构建", body=body) is True

    # The request goes to the channel's push address
    assert mock_post.call_count == 1
    url = mock_post.call_args[0][0]
    assert urlparse(url).hostname == "echo.dorimu.cn"
    assert urlparse(url).path == "/push/{}".format(PUSH_ID)

    # Redirects follow the URL's redirect= setting
    kwargs = mock_post.call_args[1]
    assert kwargs["allow_redirects"] is obj.redirects

    # The body is UTF-8 JSON with the characters kept as written
    raw = kwargs["data"]
    assert loads(raw) == {"title": "构建", "content": body}
    assert "构建".encode() in raw

    # The signature covers the timestamp, a period and the raw body
    headers = kwargs["headers"]
    assert headers["Content-Type"] == "application/json"
    assert headers["X-Timestamp"] == "1730000012"
    expected = hmac.new(b"\xab" * 32, b"1730000012." + raw, hashlib.sha256)
    assert headers["X-Signature-256"] == "sha256=" + expected.hexdigest()

    # The signing key itself never leaves with the request
    sent = url + str(headers) + raw.decode("utf-8")
    assert KEY not in sent
    assert KEY.lower() not in sent


@mock.patch("requests.post")
def test_plugin_echonotify_payload(mock_post):
    """Titles, empty bodies and long messages fill the payload correctly."""
    mock_post.return_value = mock.Mock(
        status_code=requests.codes.ok, content=dumps(OK_REPLY).encode()
    )

    obj = Apprise.instantiate("echonotify://{}".format(PUSH_ID))

    # An unsigned channel sends no signing headers
    assert obj.send(body="Server down") is True
    headers = mock_post.call_args[1]["headers"]
    assert "X-Signature-256" not in headers
    assert "X-Timestamp" not in headers

    # The service requires a title, so our app name fills a missing one
    assert loads(mock_post.call_args[1]["data"]) == {
        "title": "Apprise",
        "content": "Server down",
    }

    # A body of only spaces is replaced by the title
    mock_post.reset_mock()
    assert obj.send(body=" ", title="Recovery") is True
    assert loads(mock_post.call_args[1]["data"]) == {
        "title": "Recovery",
        "content": "Recovery",
    }

    # Nothing to send at all makes no request
    mock_post.reset_mock()
    assert obj.send(body=" ", title=" ") is False
    assert mock_post.call_count == 0

    # Long messages are shortened to the service limits by default
    mock_post.reset_mock()
    assert obj.notify(body="恢复" * 2088, title="✅" * 129) is True
    payload = loads(mock_post.call_args[1]["data"])
    assert payload["title"] == "✅" * 120
    assert payload["content"] == "恢复" * 2000

    # overflow=upstream passes them along untouched
    mock_post.reset_mock()
    obj = Apprise.instantiate(
        "echonotify://{}/?overflow=upstream".format(PUSH_ID)
    )
    assert obj.notify(body="恢复" * 2088, title="✅" * 129) is True
    payload = loads(mock_post.call_args[1]["data"])
    assert payload["title"] == "✅" * 129
    assert payload["content"] == "恢复" * 2088


@mock.patch("requests.post")
def test_plugin_echonotify_secrets_hidden(mock_post, caplog):
    """The Push ID and key never reach the logs."""
    # The connection error quotes the push address back to us
    mock_post.side_effect = requests.ConnectionError(
        "https://echo.dorimu.cn/push/{}".format(PUSH_ID)
    )
    obj = Apprise.instantiate(
        "echonotify://{}/?secret={}".format(PUSH_ID, KEY)
    )

    # Turn logging back on for this test only
    logging.disable(logging.NOTSET)
    try:
        with caplog.at_level(logging.DEBUG, logger="apprise"):
            assert obj.send(body="private notification") is False

    finally:
        logging.disable(logging.CRITICAL)

    # The exception was logged, but with the Push ID masked
    assert "Socket Exception" in caplog.text
    assert PUSH_ID not in caplog.text
    assert KEY not in caplog.text
    assert mock_post.call_count == 1
