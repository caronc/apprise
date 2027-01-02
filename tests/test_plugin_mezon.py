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

# Every request in this file is mocked; webhook.mezon.ai is never contacted

import json
import logging
from unittest import mock

from helpers import AppriseURLTester
import pytest
import requests

import apprise
from apprise.common import NotifyFormat, OverflowMode
from apprise.exception import AppriseImproperlyConfigured
from apprise.fields import fields_to_url
from apprise.plugins.discord import NotifyDiscord
from apprise.plugins.guilded import NotifyGuilded
from apprise.plugins.mezon import NotifyMezon

# Disable logging for a cleaner testing output
logging.disable(logging.CRITICAL)

CHANNEL_ID = "1234567890123456789"
TOKEN = "abcDEF123_-xyz.987UVW_-456"
WEBHOOK_URL = f"https://webhook.mezon.ai/webhooks/{CHANNEL_ID}/{TOKEN}"

apprise_url_tests = (
    (
        "mezon://",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "mezon://:@/",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        f"mezon://{CHANNEL_ID}",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        f"mezon://{CHANNEL_ID}/",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        f"mezon:///{TOKEN}",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        f"mezon://123abc/{TOKEN}",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        f"mezon://abc/{TOKEN}",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        f"mezon://{CHANNEL_ID}/nodot",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        f"mezon://{CHANNEL_ID}/.onlyright",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        f"mezon://{CHANNEL_ID}/onlyleft.",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        f"mezon://{CHANNEL_ID}/a.b.c",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        f"mezon://{CHANNEL_ID}/bad!tok.en",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        f"mezon://user@{CHANNEL_ID}/{TOKEN}",
        {
            "instance": None,
        },
    ),
    (
        f"mezon://:pass@{CHANNEL_ID}/{TOKEN}",
        {
            "instance": None,
        },
    ),
    (
        f"mezon://{CHANNEL_ID}:443/{TOKEN}",
        {
            "instance": None,
        },
    ),
    (
        f"mezon://{CHANNEL_ID}/{TOKEN}/extra",
        {
            "instance": None,
        },
    ),
    (
        f"mezon://{CHANNEL_ID}/{TOKEN}",
        {
            "instance": NotifyMezon,
            "requests_response_text": "",
            "privacy_url": f"mezon://{CHANNEL_ID}/****/",
        },
    ),
    (
        WEBHOOK_URL,
        {
            "instance": NotifyMezon,
            "requests_response_text": "",
            "privacy_url": f"mezon://{CHANNEL_ID}/****/",
        },
    ),
    (
        f"{WEBHOOK_URL}/",
        {
            "instance": NotifyMezon,
            "requests_response_text": "",
            "privacy_url": f"mezon://{CHANNEL_ID}/****/",
        },
    ),
    (
        f"{WEBHOOK_URL}?overflow=split",
        {
            "instance": NotifyMezon,
            "requests_response_text": "",
            "privacy_url": f"mezon://{CHANNEL_ID}/****/",
        },
    ),
    (
        f"mezon://{CHANNEL_ID}/{TOKEN}",
        {
            "instance": NotifyMezon,
            "response": False,
            "requests_response_code": requests.codes.permanent_redirect,
            "requests_response_text": "",
        },
    ),
    (
        f"mezon://{CHANNEL_ID}/{TOKEN}",
        {
            "instance": NotifyMezon,
            "response": False,
            "requests_response_code": requests.codes.bad_request,
            "requests_response_text": "Invalid token",
        },
    ),
    (
        f"mezon://{CHANNEL_ID}/{TOKEN}",
        {
            "instance": NotifyMezon,
            "response": False,
            "requests_response_code": requests.codes.too_many_requests,
            "requests_response_text": "Rate limit exceeded",
        },
    ),
    (
        f"mezon://{CHANNEL_ID}/{TOKEN}",
        {
            "instance": NotifyMezon,
            "response": False,
            "requests_response_code": requests.codes.internal_server_error,
            "requests_response_text": "",
        },
    ),
    (
        f"mezon://{CHANNEL_ID}/{TOKEN}",
        {
            "instance": NotifyMezon,
            "response": False,
            "requests_response_code": requests.codes.service_unavailable,
            "requests_response_text": "Webhook service unavailable",
        },
    ),
    (
        f"mezon://{CHANNEL_ID}/{TOKEN}",
        {
            "instance": NotifyMezon,
            "response": False,
            "requests_response_code": 999,
            "requests_response_text": "",
        },
    ),
    (
        f"mezon://{CHANNEL_ID}/{TOKEN}",
        {
            "instance": NotifyMezon,
            "test_requests_exceptions": True,
        },
    ),
)


def test_plugin_mezon_urls():
    """NotifyMezon() Apprise URLs."""
    AppriseURLTester(tests=apprise_url_tests).run_all()


def mock_response(status_code, content=""):
    response = mock.Mock()
    response.status_code = status_code
    response.content = (
        content.encode("utf-8") if isinstance(content, str) else content
    )
    return response


@pytest.mark.parametrize(
    "url",
    (
        WEBHOOK_URL,
        f"{WEBHOOK_URL}/",
        f"{WEBHOOK_URL}?overflow=split",
        f"{WEBHOOK_URL}/?overflow=split&verify=no",
        f"HTTPS://WEBHOOK.MEZON.AI/webhooks/{CHANNEL_ID}/{TOKEN}",
    ),
)
def test_plugin_mezon_native_url_valid(url):
    """NotifyMezon.parse_native_url() accepts valid webhook links."""
    parsed = NotifyMezon.parse_native_url(url)
    assert parsed is not None
    assert parsed["channel_id"] == CHANNEL_ID
    assert parsed["token"] == TOKEN

    obj = apprise.Apprise.instantiate(url)
    assert isinstance(obj, NotifyMezon)
    assert obj.channel_id == CHANNEL_ID
    assert obj.token == TOKEN


@pytest.mark.parametrize(
    "url",
    (
        None,
        123,
        f"http://webhook.mezon.ai/webhooks/{CHANNEL_ID}/{TOKEN}",
        f"https://webhook.mezon.ai/clanwebhooks/{CHANNEL_ID}/{TOKEN}",
        f"https://webhook.mezon.ai/webhooks/abc/{TOKEN}",
        f"https://webhook.mezon.ai/webhooks/{CHANNEL_ID}/nodot",
        f"https://webhook.mezon.ai/webhooks/{CHANNEL_ID}/{TOKEN}/extra",
        f"https://webhook.mezon.ai/webhooks/{CHANNEL_ID}/{TOKEN}\n",
        f"https://other.example.com/webhooks/{CHANNEL_ID}/{TOKEN}",
        "https://discord.com/api/webhooks/123456/abc.def",
        "https://media.guilded.gg/webhooks/123456/abc.def",
    ),
)
def test_plugin_mezon_native_url_rejected(url):
    """NotifyMezon.parse_native_url() ignores unsupported URLs."""
    assert NotifyMezon.parse_native_url(url) is None


def test_plugin_mezon_other_services_unaffected():
    """Mezon does not claim Discord or Guilded webhook links."""
    discord_obj = apprise.Apprise.instantiate(
        "https://discord.com/api/webhooks/123456/abcdef"
    )
    assert isinstance(discord_obj, NotifyDiscord)

    guilded_obj = apprise.Apprise.instantiate(
        "https://media.guilded.gg/webhooks/123456/abcdef"
    )
    assert isinstance(guilded_obj, NotifyGuilded)


@mock.patch("requests.post")
def test_plugin_mezon_payload_and_edge_cases(mock_post):
    """NotifyMezon() sends expected UTF-8 JSON payloads."""
    mock_post.return_value = mock_response(requests.codes.ok)

    obj = apprise.Apprise.instantiate(f"mezon://{CHANNEL_ID}/{TOKEN}")
    assert isinstance(obj, NotifyMezon)

    assert (
        obj.notify(
            title="Backup",
            body="Nightly backup finished",
            notify_type=apprise.NotifyType.SUCCESS,
        )
        is True
    )
    assert mock_post.call_count == 1
    args, kwargs = mock_post.call_args
    assert args[0] == WEBHOOK_URL
    assert kwargs["headers"]["Content-Type"] == "application/json"
    assert kwargs["allow_redirects"] is obj.redirects
    assert kwargs["verify"] is obj.verify_certificate
    assert kwargs["timeout"] == obj.request_timeout
    assert json.loads(kwargs["data"]) == {
        "content": "Backup\r\nNightly backup finished"
    }

    mock_post.reset_mock()
    assert obj.notify(body="Body only") is True
    assert json.loads(mock_post.call_args.kwargs["data"]) == {
        "content": "Body only"
    }

    mock_post.reset_mock()
    assert obj.send(body="", title="Title only") is True
    assert json.loads(mock_post.call_args.kwargs["data"]) == {
        "content": "Title only"
    }

    mock_post.reset_mock()
    assert obj.notify(body=" ", title="Title only") is True
    assert json.loads(mock_post.call_args.kwargs["data"]) == {
        "content": "Title only"
    }

    mock_post.reset_mock()
    assert obj.notify(body="   ") is False
    assert obj.send(body="", title="") is False
    assert mock_post.call_count == 0

    apobj = apprise.Apprise()
    assert apobj.add(f"mezon://{CHANNEL_ID}/{TOKEN}") is True
    assert bool(apobj.notify(body="")) is False
    assert bool(apobj.notify(body="", title="Title only")) is False
    assert mock_post.call_count == 0

    special = "<tag> & \"quotes\" 'single'\nline2\r\nline3"
    assert obj.notify(body=special) is True
    raw = mock_post.call_args.kwargs["data"]
    assert isinstance(raw, bytes)
    assert json.loads(raw.decode("utf-8")) == {"content": special}
    assert b"<tag>" in raw


@mock.patch("requests.post")
def test_plugin_mezon_formats(mock_post):
    """NotifyMezon() keeps Markdown as typed and converts HTML to text."""
    mock_post.return_value = mock_response(requests.codes.ok)

    apobj = apprise.Apprise()
    assert apobj.add(f"mezon://{CHANNEL_ID}/{TOKEN}") is True

    assert (
        bool(
            apobj.notify(
                title="Status",
                body="**done** see [site](https://example.com/x)",
                body_format=NotifyFormat.MARKDOWN,
            )
        )
        is True
    )
    content = json.loads(mock_post.call_args.kwargs["data"])["content"]
    assert content == "Status\r\n**done** see [site](https://example.com/x)"

    mock_post.reset_mock()
    assert (
        bool(
            apobj.notify(
                title="Alert",
                body="<b>Down</b> &amp; retrying",
                body_format=NotifyFormat.HTML,
            )
        )
        is True
    )
    content = json.loads(mock_post.call_args.kwargs["data"])["content"]
    assert content == "Alert\r\nDown & retrying"

    mock_post.reset_mock()
    obj_md = apprise.Apprise.instantiate(
        f"mezon://{CHANNEL_ID}/{TOKEN}?format=markdown"
    )
    assert NotifyMezon.notify_format == NotifyFormat.TEXT
    assert obj_md.notify_format == NotifyFormat.MARKDOWN
    assert obj_md.notify(body="plain from md option") is True
    assert json.loads(mock_post.call_args.kwargs["data"]) == {
        "content": "plain from md option"
    }

    mock_post.reset_mock()
    obj_html = apprise.Apprise.instantiate(
        f"mezon://{CHANNEL_ID}/{TOKEN}?format=html"
    )
    assert obj_html.notify_format == NotifyFormat.HTML
    assert obj_html.notify(body="plain from html option") is True
    assert json.loads(mock_post.call_args.kwargs["data"]) == {
        "content": "plain from html option"
    }


@mock.patch("requests.post")
def test_plugin_mezon_byte_limit_and_overflow(mock_post):
    """NotifyMezon() truncates on UTF-8 byte boundaries and supports split."""
    mock_post.return_value = mock_response(requests.codes.ok)

    obj = apprise.Apprise.instantiate(f"mezon://{CHANNEL_ID}/{TOKEN}")
    assert obj.overflow_mode == OverflowMode.TRUNCATE
    assert obj.body_maxlen == 2000
    assert obj.maxlen_in_bytes is True

    # Vietnamese multi-byte text (3-byte chars near the 2000-byte cut)
    vi_text = "Cảnh báo " * 300
    assert obj.notify(body=vi_text) is True
    assert mock_post.call_count == 1
    sent_vi = json.loads(mock_post.call_args.kwargs["data"])["content"]
    assert len(sent_vi.encode("utf-8")) <= 2000
    assert "\ufffd" not in sent_vi
    assert vi_text.startswith(sent_vi)

    # 4-byte emoji crossing the 2000-byte boundary
    mock_post.reset_mock()
    emoji_text = "a" + "🚨" * 600
    assert obj.notify(body=emoji_text) is True
    sent_emoji = json.loads(mock_post.call_args.kwargs["data"])["content"]
    assert len(sent_emoji.encode("utf-8")) <= 2000
    assert "\ufffd" not in sent_emoji
    assert emoji_text.startswith(sent_emoji)
    assert "🚨".encode() in sent_emoji.encode("utf-8")

    # Link crossing the 2000-byte cut
    mock_post.reset_mock()
    link = "https://example.com/path/to/status?service=alpha&state=down"
    link_text = "x" * 1980 + " " + link
    assert obj.notify(body=link_text) is True
    sent_link = json.loads(mock_post.call_args.kwargs["data"])["content"]
    assert len(sent_link.encode("utf-8")) <= 2000
    assert link_text.startswith(sent_link)

    # Split preserves all content in order within 2000 bytes per piece
    mock_post.reset_mock()
    obj_split = apprise.Apprise.instantiate(
        f"mezon://{CHANNEL_ID}/{TOKEN}?overflow=split"
    )
    long_text = ("Line Cảnh báo " + link + "\n") * 70
    assert len(long_text.encode("utf-8")) > 5000
    assert obj_split.notify(body=long_text) is True
    assert mock_post.call_count >= 3
    chunks = []
    for call in mock_post.call_args_list:
        chunk = json.loads(call.kwargs["data"])["content"]
        assert len(chunk.encode("utf-8")) <= 2000
        assert "\ufffd" not in chunk
        chunks.append(chunk)
    assert "".join(c.replace("\r\n", "") for c in chunks).replace(
        "\n", ""
    ) == long_text.replace("\n", "")

    # Explicit overflow=upstream passes content untouched
    mock_post.reset_mock()
    obj_up = apprise.Apprise.instantiate(
        f"mezon://{CHANNEL_ID}/{TOKEN}?overflow=upstream"
    )
    raw_long = "z" * 2500
    assert obj_up.notify(body=raw_long) is True
    assert (
        json.loads(mock_post.call_args.kwargs["data"])["content"] == raw_long
    )


@pytest.mark.parametrize(
    "status_code,body",
    (
        (requests.codes.permanent_redirect, ""),
        (requests.codes.bad_request, "Invalid token"),
        (requests.codes.too_many_requests, "Rate limit exceeded"),
        (requests.codes.internal_server_error, ""),
        (requests.codes.service_unavailable, "Webhook service unavailable"),
    ),
)
@mock.patch("requests.post")
def test_plugin_mezon_http_errors(mock_post, status_code, body):
    """NotifyMezon() logs one warning per non-200 answer without retrying."""
    mock_post.return_value = mock_response(status_code, body)
    obj = NotifyMezon(channel_id=CHANNEL_ID, token=TOKEN)

    with mock.patch.object(obj, "logger") as mock_logger:
        assert obj.notify(body="test") is False

    assert mock_post.call_count == 1
    assert mock_logger.warning.call_count == 1
    call = mock_logger.warning.call_args
    warning = call.args[0] % call.args[1:]
    assert f"error={status_code}" in warning
    if body:
        assert body in warning


@pytest.mark.parametrize(
    "exc",
    (
        requests.ConnectionError("connection refused"),
        requests.Timeout("timed out"),
    ),
)
@mock.patch("requests.post")
def test_plugin_mezon_network_errors(mock_post, exc):
    """NotifyMezon() handles connection errors and timeouts without retry."""
    mock_post.side_effect = exc
    obj = NotifyMezon(channel_id=CHANNEL_ID, token=TOKEN)

    with mock.patch.object(obj, "logger") as mock_logger:
        assert obj.notify(body="test") is False

    assert mock_post.call_count == 1
    assert mock_logger.warning.call_count == 1
    assert "Connection error" in mock_logger.warning.call_args.args[0]


@mock.patch("requests.post")
def test_plugin_mezon_no_token_leak_in_debug_logs(mock_post, caplog):
    """The webhook token and full URL never appear in DEBUG logs."""
    bad_token = "secretBadTokenNoDot"
    obj = NotifyMezon(channel_id=CHANNEL_ID, token=TOKEN)

    logging.disable(logging.NOTSET)
    try:
        with caplog.at_level(logging.DEBUG, logger="apprise"):
            mock_post.return_value = mock_response(requests.codes.ok)
            assert obj.notify(body="ok message") is True

            mock_post.return_value = mock_response(
                requests.codes.bad_request,
                f"Invalid token {WEBHOOK_URL}",
            )
            assert obj.notify(body="bad response") is False

            mock_post.side_effect = requests.ConnectionError(
                f"Failed to connect to {WEBHOOK_URL}"
            )
            assert obj.notify(body="conn fail") is False

            with pytest.raises(AppriseImproperlyConfigured) as exc:
                NotifyMezon(channel_id=CHANNEL_ID, token=bad_token)

    finally:
        logging.disable(logging.CRITICAL)

    assert TOKEN not in caplog.text
    assert WEBHOOK_URL not in caplog.text
    assert bad_token not in caplog.text
    assert bad_token not in str(exc.value)
    assert "****" in caplog.text


def test_plugin_mezon_invalid_channel_id():
    """NotifyMezon() rejects invalid Channel IDs."""
    for channel_id in (None, "", "abc", "123abc", "123/456"):
        with pytest.raises(AppriseImproperlyConfigured):
            NotifyMezon(channel_id=channel_id, token=TOKEN)


def test_plugin_mezon_throttle(mocker):
    """Mezon pauses 0.2s between requests (5 req/s)."""
    mocker.stopall()
    obj = NotifyMezon(channel_id=CHANNEL_ID, token=TOKEN)
    assert obj.request_rate_per_sec == 0.2


def test_plugin_mezon_url_roundtrip():
    """NotifyMezon() url(), url_fields(), and parse_url() round-trip."""
    obj = apprise.Apprise.instantiate(
        f"mezon://{CHANNEL_ID}/{TOKEN}?overflow=split"
    )
    assert isinstance(obj, NotifyMezon)
    assert len(obj) == 1
    assert obj.url_identifier == ("mezon", CHANNEL_ID, TOKEN)

    for url in (obj.url(), fields_to_url(obj.url_fields())):
        obj2 = apprise.Apprise.instantiate(url)
        assert isinstance(obj2, NotifyMezon)
        assert obj2.channel_id == CHANNEL_ID
        assert obj2.token == TOKEN
        assert obj2.overflow_mode == OverflowMode.SPLIT
        assert obj2.url_identifier == obj.url_identifier

    assert TOKEN not in obj.url(privacy=True)
    assert TOKEN not in str(obj.url_fields(True))
