# SPDX-License-Identifier: BSD-2-Clause
"""EchoNotify URLs, payloads and service responses."""

import hashlib
import hmac
import json
import logging

import pytest
import requests

from apprise import Apprise
from apprise.exception import AppriseImproperlyConfigured
from apprise.fields import fields_to_url
from apprise.plugins.echonotify import NotifyEchoNotify

PUSH_ID = "DemoChannel_AbC-123"
KEY = "aB" * 32
URL = f"echonotify://{PUSH_ID}/"
OK = {"code": 200, "result": {"message_id": "example", "status": "queued"}}


@pytest.fixture
def post(mocker):
    """Never send the examples to EchoNotify."""
    sender = mocker.patch("apprise.plugins.echonotify.requests.post")
    sender.return_value.status_code = 200
    sender.return_value.json.return_value = OK
    return sender


@pytest.mark.parametrize("secret", [None, KEY])
def test_url_roundtrip(secret):
    """Preserve case, options and private fields on a round trip."""
    url = URL + "?overflow=split" + (f"&secret={secret}" if secret else "")
    plugin = Apprise.instantiate(url)
    assert isinstance(plugin, NotifyEchoNotify)
    for target in (plugin.url(), fields_to_url(plugin.url_fields())):
        obj = Apprise.instantiate(target)
        assert obj.push_id == PUSH_ID
        assert obj.secret == secret
        assert obj.overflow_mode.value == "split"
        assert obj.url_identifier == ("echonotify", PUSH_ID)
    for output in [
        plugin.url(privacy=True),
        str(plugin.url_fields(privacy=True)),
    ]:
        assert PUSH_ID not in output
        assert KEY not in output


@pytest.mark.parametrize(
    "url",
    [
        "echonotify://",
        "echonotify://user@channel",
        "echonotify://channel:123",
        "echonotify://channel/extra",
        URL + "?secret=",
        URL + "?secret=bad",
        URL + "?secret=" + "z" * 64,
    ],
)
def test_reject_invalid_urls(url, post):
    assert Apprise.instantiate(url) is None
    post.assert_not_called()


@pytest.mark.parametrize(
    "bad_id", [None, "", " ", "a/b", "https://example.org/x"]
)
def test_invalid_push_id(bad_id):
    with pytest.raises(AppriseImproperlyConfigured):
        NotifyEchoNotify(push_id=bad_id)


def test_signed_message(post, mocker):
    """Use the raw UTF-8 bytes without reserializing or including the key."""
    mocker.patch(
        "apprise.plugins.echonotify.time.time", return_value=1730000012
    )
    obj = Apprise.instantiate(URL + "?secret=" + KEY)
    body = '构建完成 "main"\n路径 C:\\tmp 🐦'
    assert obj.send(title="构建", body=body)
    args, kwargs = post.call_args
    assert args == (f"https://echo.dorimu.cn/push/{PUSH_ID}",)
    assert kwargs["allow_redirects"] is False
    assert kwargs["verify"] is True
    assert kwargs["timeout"] == obj.request_timeout
    raw = kwargs["data"]
    assert json.loads(raw) == {"title": "构建", "content": body}
    headers = kwargs["headers"]
    assert headers["Content-Type"] == "application/json"
    assert headers["X-Timestamp"] == "1730000012"
    expected = hmac.new(b"\xab" * 32, b"1730000012." + raw, hashlib.sha256)
    assert headers["X-Signature-256"] == "sha256=" + expected.hexdigest()


@pytest.mark.parametrize(
    "title,body,expected_title,expected_body",
    [
        ("", "Server down", "Apprise", "Server down"),
        ("Recovery", "", "Recovery", "Recovery"),
        ("✅" * 129, "恢复" * 2088, "✅" * 120, "恢复" * 2000),
    ],
)
def test_unsigned_messages(post, title, body, expected_title, expected_body):
    obj = Apprise.instantiate(URL)
    assert obj.send(body=body, title=title)
    kwargs = post.call_args.kwargs
    assert kwargs["headers"] == {"Content-Type": "application/json"}
    assert json.loads(kwargs["data"]) == {
        "title": expected_title,
        "content": expected_body,
    }


def test_empty_message(post):
    assert not Apprise.instantiate(URL).send(body=" ", title="")
    post.assert_not_called()


@pytest.mark.parametrize("status", [301, 400, 401, 403, 429, 500])
def test_rejected_requests(post, status):
    post.return_value.status_code = status
    assert not Apprise.instantiate(URL).send(body="Unreachable")
    post.assert_called_once()


@pytest.mark.parametrize(
    "reply",
    [None, [], {}, {"code": 403}, {"code": 200}, {"code": 200, "result": {}}],
)
def test_missing_acknowledgment(post, reply):
    post.return_value.json.return_value = reply
    assert not Apprise.instantiate(URL).send(body="Test")


def test_invalid_json(post):
    post.return_value.json.side_effect = ValueError("Invalid response")
    assert not Apprise.instantiate(URL).send(body="Test")


def test_connection_error(post, caplog):
    post.side_effect = requests.ConnectionError(f"{PUSH_ID}:{KEY}")
    obj = Apprise.instantiate(URL + "?secret=" + KEY)
    with caplog.at_level(logging.DEBUG):
        assert not obj.send(body="private notification")
    for item in (PUSH_ID, KEY, "private notification"):
        assert item not in caplog.text
    post.assert_called_once()


def test_apprise_integration(post):
    apprise = Apprise()
    assert apprise.add(URL)
    assert apprise.notify(body="backup finished")
    post.assert_called_once()
    assert (
        json.loads(post.call_args.kwargs["data"])["content"]
        == "backup finished"
    )
