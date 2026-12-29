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

import apprise
from apprise import NotifyFormat, NotifyType
from apprise.exception import AppriseImproperlyConfigured
from apprise.plugins.nextmsg import NotifyNextMsg

logging.disable(logging.CRITICAL)

# Keys as the NextMsg app hands them out
SEND_KEY = "nextmsg_live_" + "0123456789abcdef" * 3
OTHER_KEY = "nextmsg_live_" + "fedcba9876543210" * 3
OLD_AGENT_KEY = "nextmsg_agent_" + "fedcba9876543210" * 3

# Our Testing URLs
apprise_url_tests = (
    (
        "nextmsg://",
        {
            # No key specified
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "nextmsg://:@/",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "nextmsg://invalid_key",
        {
            # A key that is not a NextMsg key
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "nextmsg://nextmsg_live_0123",
        {
            # A key that is too short
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "nextmsg://{}".format(OLD_AGENT_KEY),
        {
            # The retired nextmsg_agent_ format
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "nextmsg://{}".format(SEND_KEY),
        {
            "instance": NotifyNextMsg,
            # Our expected url(privacy=True) startswith() response:
            "privacy_url": "nextmsg://n...f/",
        },
    ),
    (
        # Another key and a channel
        "nextmsg://{}/deploys".format(OTHER_KEY),
        {
            "instance": NotifyNextMsg,
            "privacy_url": "nextmsg://n...0/deploys",
        },
    ),
    (
        # An invalid channel loads, but there is nothing valid to send to
        "nextmsg://{}/bad!chan".format(SEND_KEY),
        {
            "instance": NotifyNextMsg,
            "notify_response": False,
            "privacy_url": "nextmsg://n...f/bad%21chan",
        },
    ),
    (
        # Several channels, mixed with ?to=
        "nextmsg://{}/ci/deploys?to=backups".format(SEND_KEY),
        {
            "instance": NotifyNextMsg,
            "privacy_url": "nextmsg://n...f/backups/ci/deploys",
        },
    ),
    (
        # Our key and channel provided as query arguments
        "nextmsg://?key={}&channel=ci".format(SEND_KEY),
        {
            "instance": NotifyNextMsg,
            "privacy_url": "nextmsg://n...f/ci",
        },
    ),
    (
        # Native URL
        "https://api.nextmsg.app/p/{}".format(SEND_KEY),
        {
            "instance": NotifyNextMsg,
        },
    ),
    (
        # Native URL with a channel
        "https://api.nextmsg.app/p/{}/?channel=backups".format(SEND_KEY),
        {
            "instance": NotifyNextMsg,
        },
    ),
    (
        "nextmsg://{}".format(SEND_KEY),
        {
            "instance": NotifyNextMsg,
            # Throw a bizarre code forcing us to fail to look it up
            "response": False,
            "requests_response_code": 999,
        },
    ),
    (
        "nextmsg://{}".format(SEND_KEY),
        {
            "instance": NotifyNextMsg,
            # A revoked key
            "response": False,
            "requests_response_code": requests.codes.unauthorized,
        },
    ),
    (
        "nextmsg://{}".format(SEND_KEY),
        {
            "instance": NotifyNextMsg,
            # Throws a series of i/o exceptions with this flag set and tests
            # that we gracefully handle them
            "test_requests_exceptions": True,
        },
    ),
)


def test_plugin_nextmsg_urls():
    """NotifyNextMsg() Apprise URLs."""

    # Run our general tests
    AppriseURLTester(tests=apprise_url_tests).run_all()


def test_plugin_nextmsg_init():
    """NotifyNextMsg() rejects a bad key or channel."""

    # A missing key
    result = NotifyNextMsg.parse_url(f"nextmsg://{SEND_KEY}")
    result["apikey"] = None
    assert apprise.Apprise.instantiate(result) is None

    # A channel that is too long is refused
    obj = apprise.Apprise.instantiate(f"nextmsg://{SEND_KEY}/{'a' * 33}")
    assert obj.targets == []
    assert obj.invalid_targets == ["a" * 33]

    # A key typed in uppercase still works and is sent in lowercase
    obj = apprise.Apprise.instantiate(f"nextmsg://{SEND_KEY.upper()}/CI")
    assert isinstance(obj, NotifyNextMsg)
    assert obj.apikey == SEND_KEY
    assert obj.targets == ["ci"]
    assert len(obj) == 1

    # Without a channel, one message still counts
    obj = apprise.Apprise.instantiate(f"nextmsg://{SEND_KEY}")
    assert obj.targets == []
    assert len(obj) == 1


def test_plugin_nextmsg_key_not_logged(caplog):
    """NotifyNextMsg() never logs a key that failed validation."""

    # A real key with a stray character is still a real key
    bad_key = SEND_KEY + "!"

    logging.disable(logging.NOTSET)
    try:
        with (
            caplog.at_level(logging.DEBUG),
            pytest.raises(AppriseImproperlyConfigured) as exc,
        ):
            NotifyNextMsg(apikey=bad_key)

    finally:
        logging.disable(logging.CRITICAL)

    assert SEND_KEY not in str(exc.value)
    assert SEND_KEY not in caplog.text


def test_plugin_nextmsg_invalid_channels_kept():
    """NotifyNextMsg() never turns refused channels into general."""

    # All channels refused: nothing to send, before and after a round trip
    obj = apprise.Apprise.instantiate(f"nextmsg://{SEND_KEY}/bad!/no.dot")
    assert obj.targets == []
    assert sorted(obj.invalid_targets) == ["bad!", "no.dot"]
    assert obj.notify(body="body") is False

    obj2 = apprise.Apprise.instantiate(obj.url())
    assert obj2.targets == []
    assert sorted(obj2.invalid_targets) == ["bad!", "no.dot"]
    assert obj2.notify(body="body") is False

    # Only separators name no channel at all
    obj = NotifyNextMsg(apikey=SEND_KEY, targets=", ,")
    assert obj.targets == []
    assert obj.invalid_targets == []

    # A mix keeps the valid channels, before and after a round trip
    obj = apprise.Apprise.instantiate(f"nextmsg://{SEND_KEY}/ci/bad!")
    assert obj.targets == ["ci"]
    obj2 = apprise.Apprise.instantiate(obj.url())
    assert obj2.targets == ["ci"]
    assert obj2.invalid_targets == ["bad!"]


@mock.patch("requests.post")
def test_plugin_nextmsg_payload(mock_post):
    """NotifyNextMsg() builds the expected request."""

    # Prepare our response
    response = mock.Mock()
    response.status_code = requests.codes.ok
    response.content = dumps(
        {"success": True, "id": "0196...", "status": "queued"}
    ).encode("utf-8")
    mock_post.return_value = response

    obj = apprise.Apprise.instantiate(f"nextmsg://{OTHER_KEY}/deploys")
    assert isinstance(obj, NotifyNextMsg)

    # The title is sent in bold on the first line
    assert obj.notify(
        title="Deploy",
        body="Version 2.4 is *live*",
        notify_type=NotifyType.SUCCESS,
    )

    assert mock_post.call_count == 1
    assert mock_post.call_args[0][0] == "https://api.nextmsg.app/v1/send"
    headers = mock_post.call_args[1]["headers"]
    assert headers["Authorization"] == f"Bearer {OTHER_KEY}"
    assert headers["Content-Type"] == "application/json"

    payload = loads(mock_post.call_args[1]["data"])
    assert payload == {
        "message": "**Deploy**\nVersion 2.4 is *live*",
        "channel": "deploys",
    }

    # Our settings survive a round trip
    obj2 = apprise.Apprise.instantiate(obj.url())
    assert obj2.url_identifier == obj.url_identifier
    assert obj2.targets == ["deploys"]

    mock_post.reset_mock()

    # Without a title or a channel, only the message is sent
    obj = apprise.Apprise.instantiate(f"nextmsg://{SEND_KEY}")
    assert obj.notify(body="body")

    payload = loads(mock_post.call_args[1]["data"])
    assert payload == {"message": "body"}

    # Our settings survive a round trip
    obj2 = apprise.Apprise.instantiate(obj.url())
    assert obj2.targets == []
    assert obj2.apikey == SEND_KEY


@mock.patch("requests.post")
def test_plugin_nextmsg_channels(mock_post):
    """NotifyNextMsg() sends one message to each channel."""

    response = mock.Mock()
    response.status_code = requests.codes.ok
    response.content = b"{}"
    mock_post.return_value = response

    obj = apprise.Apprise.instantiate(
        f"nextmsg://{SEND_KEY}/ci?channel=deploys"
    )
    assert len(obj) == 2
    assert obj.notify(body="body")
    assert mock_post.call_count == 2
    sent = sorted(
        loads(call[1]["data"])["channel"] for call in mock_post.call_args_list
    )
    assert sent == ["ci", "deploys"]

    # One failing channel fails the notification, the other still sends
    mock_post.reset_mock()
    bad = mock.Mock()
    bad.status_code = requests.codes.internal_server_error
    bad.content = b"{}"
    mock_post.side_effect = (bad, response)
    assert not obj.notify(body="body")
    assert mock_post.call_count == 2


@mock.patch("requests.post")
def test_plugin_nextmsg_formats(mock_post):
    """NotifyNextMsg() sends Markdown as is and converts HTML."""

    response = mock.Mock()
    response.status_code = requests.codes.ok
    response.content = b"{}"
    mock_post.return_value = response

    obj = apprise.Apprise.instantiate(f"nextmsg://{SEND_KEY}")
    assert obj.notify_format == NotifyFormat.MARKDOWN

    # Markdown arrives as typed
    assert obj.notify(
        body="**bold** and `code`", body_format=NotifyFormat.MARKDOWN
    )
    payload = loads(mock_post.call_args[1]["data"])
    assert payload["message"] == "**bold** and `code`"

    # Plain text keeps its asterisks: they are escaped, not made bold
    assert obj.notify(body="2 * 3 = **6**", body_format=NotifyFormat.TEXT)
    payload = loads(mock_post.call_args[1]["data"])
    assert payload["message"] == "2 \\* 3 = \\*\\*6\\*\\*"

    # Other punctuation arrives without the backslashes CommonMark adds
    assert obj.notify(
        body="v1.2-beta done! (see #42) a_b", body_format=NotifyFormat.TEXT
    )
    payload = loads(mock_post.call_args[1]["data"])
    assert payload["message"] == "v1.2-beta done! (see #42) a_b"

    # A backslash in plain text stays one backslash on the phone
    assert obj.notify(body="C:\\temp", body_format=NotifyFormat.TEXT)
    payload = loads(mock_post.call_args[1]["data"])
    assert payload["message"] == "C:\\\\temp"

    # Markers in the title are shown as typed, inside the bold
    assert obj.notify(
        title="2*3", body="ok", body_format=NotifyFormat.MARKDOWN
    )
    payload = loads(mock_post.call_args[1]["data"])
    assert payload["message"] == "**2\\*3**\nok"

    # HTML is converted, so no tags reach the phone
    assert obj.notify(body="<b>bold</b>", body_format=NotifyFormat.HTML)
    payload = loads(mock_post.call_args[1]["data"])
    assert "<b>" not in payload["message"]
    assert "bold" in payload["message"]

    # With no format given, the body is sent exactly as written
    assert obj.notify(body="v1\\.2 \\# raw")
    payload = loads(mock_post.call_args[1]["data"])
    assert payload["message"] == "v1\\.2 \\# raw"


@pytest.mark.parametrize("overflow", ["split", "truncate"])
@mock.patch("requests.post")
def test_plugin_nextmsg_body_only_limit(mock_post, overflow):
    """NotifyNextMsg() uses the whole limit when there is no title."""

    mock_post.return_value = requests.Response()
    mock_post.return_value.status_code = requests.codes.ok

    obj = NotifyNextMsg(apikey=SEND_KEY, overflow=overflow)
    assert obj.notify(body="a" * 640)
    assert mock_post.call_count == 1
    assert "a" * 640 in mock_post.call_args.kwargs["data"]

    # One more character no longer fits
    mock_post.reset_mock()
    assert obj.notify(body="a" * 641)
    assert mock_post.call_count == (2 if overflow == "split" else 1)
    assert "a" * 641 not in mock_post.call_args_list[0].kwargs["data"]


@mock.patch("requests.post")
def test_plugin_nextmsg_errors(mock_post):
    """NotifyNextMsg() fails on every NextMsg error."""

    obj = apprise.Apprise.instantiate(f"nextmsg://{SEND_KEY}")

    for code in (400, 401, 402, 413, 429, 500, 503):
        response = mock.Mock()
        response.status_code = code
        response.content = dumps({"error": "nope"}).encode("utf-8")
        mock_post.return_value = response
        assert not obj.notify(body="body")


def test_plugin_nextmsg_native_url():
    """NotifyNextMsg() reads the quick URL from the app."""

    result = NotifyNextMsg.parse_native_url(
        f"https://api.nextmsg.app/p/{SEND_KEY}?channel=ci#fragment"
    )
    assert result["apikey"] == SEND_KEY
    assert result["targets"] == ["ci"]

    # The retired nextmsg_agent_ format is not a NextMsg key
    assert (
        NotifyNextMsg.parse_native_url(
            f"https://api.nextmsg.app/p/{OLD_AGENT_KEY}"
        )
        is None
    )

    # Another host is not ours
    assert (
        NotifyNextMsg.parse_native_url(f"https://example.com/p/{SEND_KEY}")
        is None
    )


def test_plugin_nextmsg_unescape():
    """NotifyNextMsg() keeps only the escapes NextMsg understands."""

    obj = NotifyNextMsg(apikey=SEND_KEY)

    def nextmsg_unescape(body):
        # Run the body through the Markdown dialect step
        return obj.dialect_convert(body, NotifyFormat.MARKDOWN)

    # Other formats are left alone
    assert obj.dialect_convert(r"a\.b", NotifyFormat.TEXT) == r"a\.b"

    # Escapes NextMsg doesn't know are removed
    assert nextmsg_unescape(r"v1\.2\-beta \_x\_ \[a\](b) \#1 \!") == (
        "v1.2-beta _x_ [a](b) #1 !"
    )

    # Escapes NextMsg understands stay
    assert nextmsg_unescape(r"\*a\* \~\~b\~\~ \`c\` \\") == (
        r"\*a\* \~\~b\~\~ \`c\` \\"
    )

    # An escaped backslash followed by an escaped dot
    assert nextmsg_unescape(r"a \\\. b") == r"a \\. b"

    # A backslash before a letter is not an escape
    assert nextmsg_unescape(r"C:\temp") == r"C:\temp"
