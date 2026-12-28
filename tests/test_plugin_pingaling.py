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

# Every request in this file is mocked; no watcher is ever contacted

import json
import logging
from unittest import mock

from helpers import AppriseURLTester
import pytest
import requests
from requests.structures import CaseInsensitiveDict

import apprise
from apprise.common import NotifyType
from apprise.exception import AppriseImproperlyConfigured
from apprise.plugins.pingaling import NotifyPingaling

# Disable logging for a cleaner testing output
logging.disable(logging.CRITICAL)

HOST = "pingaling.example.workers.dev"
TOKEN = "aB3" * 8
OK = {"requests_response_code": requests.codes.no_content}
PRIVATE = "pingaling://{}/a...3/".format(HOST)

apprise_url_tests = (
    ("pingaling://", {"instance": None}),
    ("pingaling://:@/", {"instance": None}),
    (
        # No token
        "pingaling://{}".format(HOST),
        {"instance": AppriseImproperlyConfigured},
    ),
    (
        # Too short
        "pingaling://{}/{}".format(HOST, TOKEN[:-1]),
        {"instance": AppriseImproperlyConfigured},
    ),
    (
        # Not alphanumeric
        "pingaling://{}/{}-".format(HOST, TOKEN[:-1]),
        {"instance": AppriseImproperlyConfigured},
    ),
    (
        # Not an incoming link's path
        "pingaling://{}/other/{}".format(HOST, TOKEN),
        {"instance": AppriseImproperlyConfigured},
    ),
    (
        "pingaling://{}/{}".format(HOST, TOKEN),
        {"instance": NotifyPingaling, "privacy_url": PRIVATE, **OK},
    ),
    (
        # The app's link with only the schema changed
        "pingaling://{}/in/{}".format(HOST, TOKEN),
        {"instance": NotifyPingaling, "privacy_url": PRIVATE, **OK},
    ),
    (
        "pingaling://{}/?token={}".format(HOST, TOKEN),
        {"instance": NotifyPingaling, "privacy_url": PRIVATE, **OK},
    ),
    (
        # Another port, without checking the certificate
        "pingaling://nas.local:8443/{}?verify=no".format(TOKEN),
        {
            "instance": NotifyPingaling,
            "privacy_url": "pingaling://nas.local:8443/a...3/",
            **OK,
        },
    ),
    (
        # The app's link with a port and an option added
        "pingaling://nas.local:8443/in/{}/?overflow=split".format(TOKEN),
        {
            "instance": NotifyPingaling,
            "privacy_url": "pingaling://nas.local:8443/a...3/",
            **OK,
        },
    ),
    (
        "pingaling://{}/{}".format(HOST, TOKEN),
        {
            "instance": NotifyPingaling,
            "response": False,
            "requests_response_code": requests.codes.internal_server_error,
        },
    ),
    (
        "pingaling://{}/{}".format(HOST, TOKEN),
        {
            "instance": NotifyPingaling,
            # throw a bizarre code forcing us to fail to look it up
            "response": False,
            "requests_response_code": 999,
        },
    ),
    (
        "pingaling://{}/{}".format(HOST, TOKEN),
        {
            "instance": NotifyPingaling,
            # Throws a series of i/o exceptions with this flag
            # is set and tests that we gracefully handle them
            "test_requests_exceptions": True,
        },
    ),
)


def test_plugin_pingaling_urls():
    """NotifyPingaling() Apprise URLs."""
    AppriseURLTester(tests=apprise_url_tests).run_all()


def mock_response(status_code, content="", headers=None):
    response = mock.Mock()
    response.status_code = status_code
    response.content = content.encode("utf-8")
    response.headers = CaseInsensitiveDict(headers or {})
    return response


@pytest.mark.parametrize(
    "notify_type,sent",
    (
        # "info" would be quiet, and it's what an unset type looks like
        (NotifyType.INFO, None),
        (NotifyType.SUCCESS, "success"),
        (NotifyType.WARNING, "warning"),
        (NotifyType.FAILURE, "failure"),
    ),
)
@mock.patch("requests.post")
def test_plugin_pingaling_payload(mock_post, notify_type, sent):
    """NotifyPingaling() address, headers and payload."""
    mock_post.return_value = mock_response(requests.codes.no_content)

    obj = NotifyPingaling(token=TOKEN, host="nas.local", port=8443)
    assert (
        obj.notify(title="Backup", body="Disk full", notify_type=notify_type)
        is True
    )

    assert mock_post.call_count == 1
    args, kwargs = mock_post.call_args
    assert args[0] == "https://nas.local:8443/in/{}".format(TOKEN)
    assert kwargs["headers"]["Content-Type"] == "application/json"

    expected = {"title": "Backup", "message": "Disk full"}
    if sent:
        expected["type"] = sent
    assert json.loads(kwargs["data"]) == expected


@mock.patch("requests.post")
def test_plugin_pingaling_no_title(mock_post):
    """NotifyPingaling() sends only the fields given."""
    mock_post.return_value = mock_response(requests.codes.no_content)

    obj = NotifyPingaling(token=TOKEN, host=HOST)
    assert obj.notify(body="Hello") is True
    assert json.loads(mock_post.call_args.kwargs["data"]) == {
        "message": "Hello"
    }


@mock.patch("requests.post")
def test_plugin_pingaling_limits(mock_post):
    """NotifyPingaling() truncates to the watcher's own limits."""
    mock_post.return_value = mock_response(requests.codes.no_content)

    obj = apprise.Apprise.instantiate(
        "pingaling://{}/{}?overflow=truncate".format(HOST, TOKEN)
    )
    assert obj.notify(title="t" * 200, body="x" * 2000) is True

    payload = json.loads(mock_post.call_args.kwargs["data"])
    assert len(payload["title"]) == NotifyPingaling.title_maxlen == 80
    assert len(payload["message"]) == NotifyPingaling.body_maxlen == 400


@pytest.mark.parametrize("retry_after", (None, "1800"))
@mock.patch("requests.post")
def test_plugin_pingaling_rate_limited(mock_post, retry_after):
    """NotifyPingaling() passes on when to try again."""
    mock_post.return_value = mock_response(
        requests.codes.too_many_requests,
        "This link sends at most 10 alerts an hour. Try again later.\n",
        {"Retry-After": retry_after} if retry_after else None,
    )

    obj = NotifyPingaling(token=TOKEN, host=HOST)
    with mock.patch.object(obj, "logger") as mock_logger:
        assert obj.notify(body="test") is False

    call = mock_logger.warning.call_args
    assert "error=429" in call.args[0] % call.args[1:]
    infos = " ".join(str(c.args) for c in mock_logger.info.call_args_list)
    assert ("1800" in infos) is bool(retry_after)


def test_plugin_pingaling_invalid_token():
    """NotifyPingaling() rejects malformed tokens."""
    for token in (None, "", "short", TOKEN + "0", "-" * 24):
        with pytest.raises(AppriseImproperlyConfigured):
            NotifyPingaling(token=token, host=HOST)


@pytest.mark.parametrize(
    "tail",
    (
        # Line breaks, another folder, and an address in front of the token
        "%0d%0aX-Test:1",
        "..%2f{}".format(TOKEN),
        "@example.com/{}".format(TOKEN),
        # The same tricks by way of an option
        "?token=../{}".format(TOKEN),
        "?token={}%2f..".format(TOKEN),
        # Digits from another alphabet, and a very long value
        "%D9%A1" * 24,
        "?token={}".format("a" * 100000),
    ),
)
def test_plugin_pingaling_unsafe_token(tail):
    """A token can not change where a notification is sent."""
    url = "pingaling://{}/{}".format(HOST, tail)
    assert apprise.Apprise.instantiate(url) is None


def test_plugin_pingaling_shared_hosts():
    """An https:// link on a shared hosting domain is not claimed."""
    for host in (HOST, "my-watcher.fly.dev", "pingaling.example.ts.net"):
        url = "https://{}/in/{}".format(host, TOKEN)
        assert NotifyPingaling.parse_native_url(url) is None


@pytest.mark.parametrize(
    "code,reason",
    (
        (404, "unknown or was revoked"),
        (413, "too large"),
        (429, "limit was reached"),
    ),
)
@mock.patch("requests.post")
def test_plugin_pingaling_error_reason(mock_post, code, reason):
    """A refused notification says why in the warning."""
    mock_post.return_value = mock_response(code)

    obj = NotifyPingaling(token=TOKEN, host=HOST)
    with mock.patch.object(obj, "logger") as mock_logger:
        assert obj.notify(body="test") is False

    call = mock_logger.warning.call_args
    assert reason in call.args[0] % call.args[1:]


def test_plugin_pingaling_token_not_logged(caplog):
    """The token never appears in the log, even in a connection error."""
    obj = NotifyPingaling(token=TOKEN, host=HOST)

    logging.disable(logging.NOTSET)
    try:
        with caplog.at_level(logging.DEBUG):
            with mock.patch(
                "requests.post",
                side_effect=requests.ConnectionError(
                    "Max retries exceeded with url: /in/{}".format(TOKEN)
                ),
            ):
                assert obj.notify(body="test") is False

            with mock.patch(
                "requests.post",
                return_value=mock_response(requests.codes.no_content),
            ):
                assert obj.notify(body="test") is True

    finally:
        logging.disable(logging.CRITICAL)

    assert "Max retries exceeded" in caplog.text
    assert TOKEN not in caplog.text
    assert TOKEN not in obj.url(privacy=True)


def test_plugin_pingaling_url_roundtrip():
    """NotifyPingaling() url() and parse_url() agree."""
    obj = NotifyPingaling(token=TOKEN, host="nas.local", port=8443)
    again = apprise.Apprise.instantiate(obj.url())
    assert isinstance(again, NotifyPingaling)
    assert again.url_identifier == obj.url_identifier
    assert again.url() == obj.url()
