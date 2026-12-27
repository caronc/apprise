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

# Every request in this file is mocked; beepo.dev is never contacted

import json
import logging
import os
from unittest import mock

from helpers import AppriseURLTester
import pytest
import requests
from requests.structures import CaseInsensitiveDict

import apprise
from apprise import AppriseAttachment, NotifyType
from apprise.exception import AppriseImproperlyConfigured
from apprise.plugins.beepo import NotifyBeepo

# Disable logging for a cleaner testing output
logging.disable(logging.CRITICAL)

# Attachment Directory
TEST_VAR_DIR = os.path.join(os.path.dirname(__file__), "var")

KEY = "k3Yq7Rw9-Tz_4LmNpQ2sVbXc8DfGh5Jk"
URL = "https://in.beepo.dev/h/apprise/{}".format(KEY)

ACCEPTED = json.dumps({"id": "evt", "title": "test"})
REFUSED = json.dumps({"error": "unknown webhook URL"})

apprise_url_tests = (
    (
        "beepo://",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "beepo://:@/",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        # Too short
        "beepo://short",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        # A Beepo token is not a key
        "beepo://beepo_tk_{}".format("a" * 32),
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "beepo://{}?priority=invalid".format(KEY),
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "beepo://{}".format(KEY),
        {
            "instance": NotifyBeepo,
            "requests_response_code": requests.codes.accepted,
            "requests_response_text": ACCEPTED,
            "privacy_url": "beepo://k...k/",
        },
    ),
    (
        # A key can start with either of these
        "beepo://_{}".format(KEY[1:]),
        {
            "instance": NotifyBeepo,
            "requests_response_text": ACCEPTED,
            "privacy_url": "beepo://_...k/",
        },
    ),
    (
        "beepo://-{}".format(KEY[1:]),
        {
            "instance": NotifyBeepo,
            "requests_response_text": ACCEPTED,
            "privacy_url": "beepo://-...k/",
        },
    ),
    (
        "beepo://?key={}".format(KEY),
        {
            "instance": NotifyBeepo,
            "requests_response_text": ACCEPTED,
            "privacy_url": "beepo://k...k/",
        },
    ),
    (
        "beepo://{}?priority=HIGH&click=https://example.com"
        "&group=backups&topic=servers".format(KEY),
        {
            "instance": NotifyBeepo,
            "requests_response_text": ACCEPTED,
        },
    ),
    (
        # The URL Beepo shows
        "https://in.beepo.dev/h/hook-backups/{}".format(KEY),
        {
            "instance": NotifyBeepo,
            "requests_response_text": ACCEPTED,
            "privacy_url": "beepo://k...k/",
        },
    ),
    (
        "https://in.beepo.dev/h/{}/?priority=low".format(KEY),
        {
            "instance": NotifyBeepo,
            "requests_response_text": ACCEPTED,
            "privacy_url": "beepo://k...k/",
        },
    ),
    (
        "beepo://{}".format(KEY),
        {
            "instance": NotifyBeepo,
            "response": False,
            "requests_response_code": requests.codes.not_found,
            "requests_response_text": REFUSED,
        },
    ),
    (
        "beepo://{}".format(KEY),
        {
            "instance": NotifyBeepo,
            "response": False,
            "requests_response_code": requests.codes.internal_server_error,
            "requests_response_text": "not json",
        },
    ),
    (
        "beepo://{}".format(KEY),
        {
            "instance": NotifyBeepo,
            "response": False,
            "requests_response_code": 999,
            "requests_response_text": json.dumps(["not", "an", "object"]),
        },
    ),
    (
        "beepo://{}".format(KEY),
        {
            "instance": NotifyBeepo,
            "test_requests_exceptions": True,
        },
    ),
)


def test_plugin_beepo_urls():
    """NotifyBeepo() Apprise URLs."""
    AppriseURLTester(tests=apprise_url_tests).run_all()


def mock_response(status_code, content=ACCEPTED, headers=None):
    response = mock.Mock()
    response.status_code = status_code
    response.content = content.encode("utf-8")
    response.headers = CaseInsensitiveDict(headers or {})
    return response


def test_plugin_beepo_url_case_and_options():
    """NotifyBeepo() keeps the key's case and every option."""
    obj = apprise.Apprise.instantiate(
        "https://in.beepo.dev/h/x/{}?priority=high&click=https://example.com/"
        "?a=b%26c&group=nightly backup&topic=servers".format(KEY)
    )
    assert isinstance(obj, NotifyBeepo)
    assert obj.key == KEY

    again = apprise.Apprise.instantiate(obj.url())
    assert isinstance(again, NotifyBeepo)
    for name in ("key", "priority", "click", "group", "topic"):
        assert getattr(again, name) == getattr(obj, name)

    assert again.priority == "high"
    assert again.group == "nightly backup"
    assert again.topic == "servers"


@mock.patch("requests.post")
def test_plugin_beepo_message(mock_post):
    """NotifyBeepo() request for a message."""
    mock_post.return_value = mock_response(requests.codes.accepted)

    obj = apprise.Apprise.instantiate(
        "beepo://{}?priority=high&click=https://example.com/a"
        "&group=backups&topic=servers".format(KEY)
    )
    assert (
        obj.notify(
            title="Größe\n🎉",
            body="line 1\nZeile 2 ü",
            notify_type=NotifyType.FAILURE,
        )
        is True
    )

    assert mock_post.call_count == 1
    args, kwargs = mock_post.call_args
    assert args[0] == URL
    assert kwargs["data"] == "line 1\nZeile 2 ü".encode()

    headers = kwargs["headers"]
    assert headers["Content-Type"] == "text/plain; charset=utf-8"
    assert headers["Title"] == "Größe 🎉".encode()
    assert headers["Priority"] == b"high"
    assert headers["Status"] == b"error"
    assert headers["Click"] == b"https://example.com/a"
    assert headers["Group"] == b"backups"
    assert headers["Topic"] == b"servers"


@pytest.mark.parametrize(
    "notify_type,status",
    (
        (NotifyType.INFO, None),
        (NotifyType.SUCCESS, b"success"),
        (NotifyType.WARNING, b"warning"),
        (NotifyType.FAILURE, b"error"),
    ),
)
@mock.patch("requests.post")
def test_plugin_beepo_status(mock_post, notify_type, status):
    """NotifyBeepo() maps the notification type to a card color."""
    mock_post.return_value = mock_response(requests.codes.accepted)

    obj = NotifyBeepo(key=KEY)
    assert obj.notify(body="test", notify_type=notify_type) is True

    headers = mock_post.call_args.kwargs["headers"]
    assert headers.get("Status") == status

    # Only what was asked for is sent
    assert headers["Priority"] == b"normal"
    for name in ("Title", "Click", "Group", "Topic"):
        assert name not in headers


@mock.patch("requests.post")
def test_plugin_beepo_html(mock_post):
    """NotifyBeepo() never shows HTML tags, also not with ?format=html."""
    mock_post.return_value = mock_response(requests.codes.accepted)

    for url in ("beepo://{}", "beepo://{}?format=html"):
        obj = apprise.Apprise()
        assert obj.add(url.format(KEY))
        assert bool(
            obj.notify(body="<b>Price</b><br/>&euro;5", body_format="html")
        )
        assert mock_post.call_args.kwargs["data"] == "Price\n€5".encode()


@mock.patch("requests.post")
def test_plugin_beepo_attachments(mock_post):
    """NotifyBeepo() sends the message with the first file."""
    sent = []

    def post(url, data, headers, **kwargs):
        sent.append(
            (data if isinstance(data, bytes) else data.read(), headers)
        )
        return mock_response(requests.codes.accepted)

    mock_post.side_effect = post

    gif = os.path.join(TEST_VAR_DIR, "apprise-test.gif")
    png = os.path.join(TEST_VAR_DIR, "apprise-test.png")
    attach = AppriseAttachment([gif, png])

    obj = apprise.Apprise.instantiate("beepo://{}?priority=high".format(KEY))
    assert obj.notify(title="Motion", body="Front door", attach=attach) is True

    assert len(sent) == 2
    data, headers = sent[0]
    with open(gif, "rb") as fp:
        assert data == fp.read()
    assert headers["Title"] == b"Motion"
    assert headers["Message"] == b"Front door"
    assert headers["Filename"] == b"apprise-test.gif"
    assert headers["Priority"] == b"high"

    # The others arrive without a sound
    data, headers = sent[1]
    with open(png, "rb") as fp:
        assert data == fp.read()
    assert "Title" not in headers
    assert "Message" not in headers
    assert headers["Filename"] == b"apprise-test.png"
    assert headers["Priority"] == b"low"

    # A header can not hold line breaks, so the message goes out first
    sent.clear()
    assert obj.notify(body="line 1\nline 2", attach=attach) is True
    assert len(sent) == 3
    assert sent[0][0] == b"line 1\nline 2"
    assert "Filename" not in sent[0][1]
    assert sent[0][1]["Priority"] == b"high"
    assert [h["Priority"] for _, h in sent[1:]] == [b"low", b"low"]
    assert all("Message" not in h for _, h in sent)


@mock.patch("requests.post")
def test_plugin_beepo_attachment_errors(mock_post):
    """NotifyBeepo() attachment failures."""
    mock_post.return_value = mock_response(requests.codes.accepted)
    obj = NotifyBeepo(key=KEY)

    gif = os.path.join(TEST_VAR_DIR, "apprise-test.gif")
    missing = os.path.join(TEST_VAR_DIR, "does-not-exist.gif")

    # The message still goes out with the file that is there
    attach = AppriseAttachment([missing, gif])
    assert obj.notify(body="test", attach=attach) is False
    assert mock_post.call_count == 1
    assert mock_post.call_args.kwargs["headers"]["Message"] == b"test"

    # The file can not be read
    mock_post.reset_mock()
    attach = AppriseAttachment(gif)
    with mock.patch("builtins.open", side_effect=OSError("denied")):
        assert obj.notify(body="test", attach=attach) is False
    assert mock_post.call_count == 0

    # The message is refused, so no file is sent
    mock_post.return_value = mock_response(
        requests.codes.too_many_requests, REFUSED, {"Retry-After": "10"}
    )
    assert obj.notify(body="line 1\nline 2", attach=attach) is False
    assert mock_post.call_count == 1


@pytest.mark.parametrize(
    "body,expected",
    (
        # The message comes with the first file
        ("test", ["apprise-test.gif", "apprise-test.png"]),
        # The message is a request of its own
        ("line 1\nline 2", [None, "apprise-test.gif", "apprise-test.png"]),
    ),
)
@mock.patch("requests.post")
def test_plugin_beepo_retry(mock_post, body, expected):
    """NotifyBeepo() only sends again what did not arrive."""
    attach = AppriseAttachment(
        [
            os.path.join(TEST_VAR_DIR, "apprise-test.gif"),
            os.path.join(TEST_VAR_DIR, "apprise-test.png"),
        ]
    )
    failed = []
    sent = []

    def post(url, headers, **kwargs):
        name = headers.get("Filename")
        name = name.decode() if name else None
        if name == "apprise-test.png" and not failed:
            failed.append(name)
            return mock_response(requests.codes.service_unavailable, REFUSED)
        sent.append(name)
        return mock_response(requests.codes.accepted)

    mock_post.side_effect = post

    obj = apprise.Apprise()
    assert obj.add("beepo://{}?retry=1&retry_wait=0".format(KEY))
    assert bool(obj.notify(body=body, attach=attach)) is True
    assert failed == ["apprise-test.png"]
    assert sent == expected


def test_plugin_beepo_invalid():
    """NotifyBeepo() rejects malformed keys and priorities."""
    for key in (None, "", "short", "a" * 65, "a b" * 10, "beepo_pk_" + KEY):
        with pytest.raises(AppriseImproperlyConfigured):
            NotifyBeepo(key=key)

    with pytest.raises(AppriseImproperlyConfigured):
        NotifyBeepo(key=KEY, priority="loud")

    # Not the address of a script chat
    assert NotifyBeepo.parse_native_url("https://in.beepo.dev/c/x") is None

    # A number is refused instead of being read as the default
    with pytest.raises(AppriseImproperlyConfigured):
        NotifyBeepo(key=KEY, priority=5)

    assert NotifyBeepo(key=KEY, priority="").priority == "normal"
    assert NotifyBeepo(key=KEY, priority="Low").priority == "low"


@pytest.mark.parametrize(
    "outcome",
    (
        {"return_value": mock_response(requests.codes.accepted)},
        {"return_value": mock_response(requests.codes.not_found, REFUSED)},
        {
            "side_effect": requests.ConnectionError(
                "Max retries exceeded with url: /h/apprise/{}".format(KEY)
            )
        },
    ),
)
def test_plugin_beepo_key_not_logged(caplog, outcome):
    """The key never appears in the log or a private URL."""
    obj = NotifyBeepo(key=KEY)

    logging.disable(logging.NOTSET)
    try:
        with (
            caplog.at_level(logging.DEBUG),
            mock.patch("requests.post", **outcome),
        ):
            obj.notify(body="test")

    finally:
        logging.disable(logging.CRITICAL)

    assert "Beepo" in caplog.text
    assert KEY not in caplog.text
    assert KEY not in obj.url(privacy=True)


@mock.patch("requests.post")
def test_plugin_beepo_attachment_text(mock_post):
    """NotifyBeepo() keeps the spacing of a message sent with a file."""
    mock_post.return_value = mock_response(requests.codes.accepted)
    attach = AppriseAttachment(os.path.join(TEST_VAR_DIR, "apprise-test.gif"))

    obj = NotifyBeepo(key=KEY)
    assert obj.notify(title="a   b\r\nX: y", body="c    d", attach=attach)

    headers = mock_post.call_args.kwargs["headers"]
    assert headers["Message"] == b"c    d"

    # A line break can not start a header of its own
    assert headers["Title"] == b"a   b X: y"

    # The file is closed once it was sent
    assert mock_post.call_args.kwargs["data"].closed is True


@mock.patch("requests.post")
def test_plugin_beepo_invalid_unicode(mock_post):
    """NotifyBeepo() still sends text holding a broken character."""
    mock_post.return_value = mock_response(requests.codes.accepted)
    attach = AppriseAttachment(os.path.join(TEST_VAR_DIR, "apprise-test.gif"))

    obj = NotifyBeepo(key=KEY)
    assert obj.notify(body="a\udcffb") is True
    assert mock_post.call_args.kwargs["data"] == b"a?b"

    assert obj.notify(body="a\udcffb", attach=attach) is True
    assert mock_post.call_args.kwargs["headers"]["Message"] == b"a?b"


@mock.patch("requests.post")
def test_plugin_beepo_error_reply(mock_post, caplog):
    """NotifyBeepo() explains an error without repeating the reply."""
    mock_post.return_value = mock_response(
        requests.codes.too_many_requests, json.dumps({"error": KEY})
    )

    logging.disable(logging.NOTSET)
    try:
        with caplog.at_level(logging.WARNING):
            assert NotifyBeepo(key=KEY).notify(body="test") is False

    finally:
        logging.disable(logging.CRITICAL)

    assert "monthly allowance" in caplog.text
    assert KEY not in caplog.text
