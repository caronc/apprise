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
import json
import logging
from unittest import mock

from helpers import AppriseURLTester
import pytest
import requests

from apprise import Apprise, NotifyFormat
from apprise.exception import AppriseImproperlyConfigured
from apprise.plugins.notifyme import NotifyNotifyMe

logging.disable(logging.CRITICAL)

UUID = "CWYMVYWQHoPGXEkh9yP5Nd"
OK_RESPONSE = b'{"isSuccess": true, "msgCloudId": "12345"}'

# Our Testing URLs
apprise_url_tests = (
    (
        "notifyme://",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "notifymes://",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        f"notifyme://{UUID}",
        {
            "instance": NotifyNotifyMe,
            "requests_response_text": OK_RESPONSE,
        },
    ),
    (
        f"notifymes://{UUID}",
        {
            "instance": NotifyNotifyMe,
            "requests_response_text": OK_RESPONSE,
        },
    ),
    (
        f"notifyme://{UUID}?ttl=0&priority=normal&urgent=yes&bigtext=yes",
        {
            "instance": NotifyNotifyMe,
            "requests_response_text": OK_RESPONSE,
        },
    ),
    (
        f"notifyme://{UUID}?encryption=yes&aeskey=0123456789abcdef",
        {
            "instance": NotifyNotifyMe,
            "requests_response_text": OK_RESPONSE,
        },
    ),
    (
        f"notifyme://{UUID}",
        {
            "instance": NotifyNotifyMe,
            "requests_response_text": b'{"isSuccess": false}',
            "response": False,
        },
    ),
    (
        f"notifyme://{UUID}",
        {
            "instance": NotifyNotifyMe,
            "requests_response_code": requests.codes.internal_server_error,
            "response": False,
        },
    ),
    (
        f"notifyme://{UUID}",
        {
            "instance": NotifyNotifyMe,
            "test_requests_exceptions": True,
            "response": False,
        },
    ),
)


def test_plugin_notifyme_urls():
    """NotifyNotifyMe() Apprise URLs."""
    AppriseURLTester(tests=apprise_url_tests).run_all()


@mock.patch("requests.post")
def test_plugin_notifyme_general(mock_post):
    """NotifyNotifyMe() payload and defaults."""
    response = mock.Mock()
    response.content = OK_RESPONSE
    response.status_code = requests.codes.ok
    mock_post.return_value = response

    obj = Apprise.instantiate(f"notifyme://{UUID}")
    assert isinstance(obj, NotifyNotifyMe)
    assert isinstance(obj.url(), str)
    assert len(obj) == 1

    assert obj.send(body="test") is True
    assert mock_post.call_count == 1
    assert mock_post.call_args[0][0] == NotifyNotifyMe.notify_url

    payload = json.loads(
        mock_post.call_args[1]["data"].decode("utf-8")
        if isinstance(mock_post.call_args[1]["data"], bytes)
        else mock_post.call_args[1]["data"]
    )
    assert payload["data"]["uuid"] == UUID
    assert payload["data"]["ttl"] == 86400
    assert payload["data"]["priority"] == "high"
    assert payload["data"]["data"]["body"] == "test"
    assert payload["data"]["data"]["bigText"] is False
    assert "title" not in payload["data"]["data"]


@mock.patch("requests.post")
def test_plugin_notifyme_options(mock_post):
    """NotifyNotifyMe() supports the NotifyMe API fields."""
    mock_post.return_value = mock.Mock(
        content=OK_RESPONSE, status_code=requests.codes.ok
    )
    url = (
        f"notifyme://{UUID}/UUID2?ttl=3600&priority=normal&group=Alarms"
        "&subgroup=Disk&bigText=yes&iconType=6&smallIcon=Lena"
        "&largeIcon=BigOne&smallToLarge=yes&actionType=1"
        "&action=https://example.com&channel=ring&record=-1.1"
        "&urgent=yes&callback=https://cb.example.com&invisible=yes"
        "&id=alarm-1&markdown=**detail**"
        '&button={"button_1":{"actionType":6,"name":"Read"}}'
    )
    obj = Apprise.instantiate(url)
    assert isinstance(obj, NotifyNotifyMe)
    assert len(obj) == 2

    assert obj.send(title="Disk", body="Almost full") is True
    assert mock_post.call_count == 2

    for call in mock_post.call_args_list:
        data = json.loads(call[1]["data"])["data"]
        content = data["data"]
        assert data["uuid"] in (UUID, "UUID2")
        assert data["ttl"] == 3600
        assert data["priority"] == "normal"
        assert content["title"] == "Disk"
        assert content["body"] == "Almost full"
        assert content["markdown"] == "**detail**"
        assert content["bigText"] is True
        assert content["group"] == "Alarms"
        assert content["subgroup"] == "Disk"
        assert content["iconType"] == 6
        assert content["smallIcon"] == "Lena"
        assert content["largeIcon"] == "BigOne"
        assert content["smallToLarge"] is True
        assert content["actionType"] == 1
        assert content["action"] == "https://example.com"
        assert content["channel"] == "ring"
        assert content["record"] == -1.1
        assert content["urgent"] is True
        assert content["invisible"] is True
        assert content["callback"] == "https://cb.example.com"
        assert content["id"] == "alarm-1"
        assert content["button"]["button_1"]["name"] == "Read"


@mock.patch("requests.post")
def test_plugin_notifyme_markdown_and_bigtext(mock_post):
    """NotifyNotifyMe() forwards Markdown bodies and expands long bodies."""
    mock_post.return_value = mock.Mock(
        content=OK_RESPONSE, status_code=requests.codes.ok
    )
    obj = Apprise.instantiate(f"notifyme://{UUID}?format=markdown")
    assert isinstance(obj, NotifyNotifyMe)
    assert obj.notify_format is NotifyFormat.MARKDOWN

    body = "# Heading\n" + "x" * 150
    assert obj.send(body=body) is True
    content = json.loads(mock_post.call_args[1]["data"])["data"]["data"]
    assert content["markdown"] == body
    assert content["bigText"] is True


@pytest.mark.parametrize(
    "content,expected",
    [
        (OK_RESPONSE, True),
        (b'{"isSuccess": false}', False),
        (b'{"isSuccess": true}', True),
        (b"", False),
        (b"[]", False),
        (b"not json", False),
        (b"[" * 200000, False),
    ],
)
@mock.patch("requests.post")
def test_plugin_notifyme_refused(mock_post, content, expected):
    """NotifyNotifyMe() inspects isSuccess in HTTP 200 replies."""
    mock_post.return_value = mock.Mock(
        content=content, status_code=requests.codes.ok
    )
    obj = Apprise.instantiate(f"notifyme://{UUID}")
    assert isinstance(obj, NotifyNotifyMe)
    assert obj.send(body="test") is expected


@mock.patch("requests.post")
def test_plugin_notifyme_encryption(mock_post):
    """NotifyNotifyMe() optionally encrypts title and body."""
    pytest.importorskip("cryptography")
    mock_post.return_value = mock.Mock(
        content=OK_RESPONSE, status_code=requests.codes.ok
    )
    obj = Apprise.instantiate(
        f"notifyme://{UUID}?encryption=yes&aeskey=0123456789abcdef"
        "&iv=UkAjUPykxX1Eu4h7"
    )
    assert isinstance(obj, NotifyNotifyMe)
    assert obj.send(title="Secret", body="Hidden") is True

    content = json.loads(mock_post.call_args[1]["data"])["data"]["data"]
    assert content["encryption"] is True
    assert content["iv"] == "UkAjUPykxX1Eu4h7"
    assert content["title"] != "Secret"
    assert content["body"] != "Hidden"

    # Without a usable key, encryption fails cleanly
    obj = Apprise.instantiate(f"notifyme://{UUID}?encryption=yes")
    assert isinstance(obj, NotifyNotifyMe)
    assert obj.send(body="Hidden") is False


def test_plugin_notifyme_url_options():
    """NotifyNotifyMe() shared options survive a URL round trip."""
    options = "verify=no&redirect=no&cto=8&rto=9&format=markdown"
    obj = Apprise.instantiate(f"notifyme://{UUID}?{options}")
    assert isinstance(obj, NotifyNotifyMe)

    obj2 = Apprise.instantiate(obj.url())
    assert isinstance(obj2, NotifyNotifyMe)
    assert obj2.url_identifier == obj.url_identifier
    assert obj2.verify_certificate is False
    assert obj2.redirects is False
    assert obj2.request_timeout == (8.0, 9.0)
    assert obj2.notify_format is NotifyFormat.MARKDOWN


def test_plugin_notifyme_parse_native_url():
    """NotifyNotifyMe() accepts NotifyMe quick-send URLs."""
    obj = Apprise.instantiate(
        "https://notifyme-server.wzn556.top/"
        f"?uuid={UUID}&title=t&body=b&group=G"
    )
    assert isinstance(obj, NotifyNotifyMe)
    assert obj.targets == [UUID]
    assert obj.group == "G"


@mock.patch("requests.post")
def test_plugin_notifyme_to_alias(mock_post):
    """NotifyNotifyMe() ?to= adds extra device UUIDs."""
    mock_post.return_value = mock.Mock(
        content=OK_RESPONSE, status_code=requests.codes.ok
    )
    obj = Apprise.instantiate(f"notifyme://{UUID}?to=UUID2,UUID3")
    assert isinstance(obj, NotifyNotifyMe)
    assert set(obj.targets) == {UUID, "UUID2", "UUID3"}
    assert obj.send(body="test") is True
    assert mock_post.call_count == 3


@mock.patch("requests.post")
def test_plugin_notifyme_custom_server(mock_post):
    """NotifyNotifyMe() ?server= overrides the endpoint."""
    mock_post.return_value = mock.Mock(
        content=OK_RESPONSE, status_code=requests.codes.ok
    )
    obj = Apprise.instantiate(
        f"notifyme://{UUID}?server=https://notify.example.com/"
    )
    assert isinstance(obj, NotifyNotifyMe)
    assert obj.send(body="test") is True
    assert mock_post.call_args[0][0] == "https://notify.example.com"
