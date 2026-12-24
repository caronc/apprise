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
from base64 import b64decode
from json import dumps, loads
import logging
import os
import time
from unittest import mock
from urllib.parse import urlparse

from helpers import AppriseURLTester
import requests

from apprise import Apprise, AppriseAttachment, NotifyFormat
from apprise.attachment.base import AttachBase
from apprise.conversion import MAX_LINK_DEPTH
from apprise.exception import AppriseImproperlyConfigured
from apprise.plugins.waha import NotifyWAHA

logging.disable(logging.CRITICAL)

# Attachment Directory
TEST_VAR_DIR = os.path.join(os.path.dirname(__file__), "var")

# A WAHA API key
APIKEY = "a1b2c3d4e5f60718293a4b5c6d7e8f90"

# A group ID as WhatsApp reports it
GROUP = "120363042829563251"

# A successful WAHA response (the message that was sent)
OK_RESPONSE = dumps({"id": "true_15551234567@c.us_AAAA"}).encode("utf-8")

# Our Testing URLs
apprise_url_tests = (
    (
        "waha://",
        {
            # No host was specified
            "instance": None,
        },
    ),
    (
        "waha://%20@localhost/15551234567",
        {
            # An invalid API key
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "waha://localhost/15551234567?session=a%2Fb",
        {
            # An invalid session name
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "waha://localhost/",
        {
            # No targets; we load but have nothing to notify
            "instance": NotifyWAHA,
            "notify_response": False,
        },
    ),
    (
        "waha://localhost:3000/15551234567",
        {
            # No API key is needed when WAHA runs without one
            "instance": NotifyWAHA,
            "requests_response_text": OK_RESPONSE,
            "privacy_url": "waha://localhost:3000/15551234567@c.us",
        },
    ),
    (
        f"waha://{APIKEY}@localhost:3000/15551234567",
        {
            "instance": NotifyWAHA,
            "requests_response_text": OK_RESPONSE,
            # Our expected url(privacy=True) startswith() response
            "privacy_url": "waha://a...0@localhost:3000/15551234567@c.us",
        },
    ),
    (
        f"wahas://{APIKEY}@waha.example.com/15551234567/{GROUP}/"
        "abc@newsletter/111111111111111@lid?session=work&preview=no",
        {
            # A phone, a group, a WhatsApp Channel and a user LID
            "instance": NotifyWAHA,
            "requests_response_text": OK_RESPONSE,
            "privacy_url": "wahas://a...0@waha.example.com/15551234567@c.us/"
            f"{GROUP}@g.us/abc@newsletter/111111111111111@lid",
        },
    ),
    (
        f"waha://localhost?apikey={APIKEY}&to=15551234567,{GROUP}"
        "&session=work",
        {
            # Everything given as arguments
            "instance": NotifyWAHA,
            "requests_response_text": OK_RESPONSE,
            "privacy_url": "waha://a...0@localhost/15551234567@c.us/"
            f"{GROUP}@g.us",
        },
    ),
    (
        "waha://localhost/15551234567",
        {
            "instance": NotifyWAHA,
            # Throw a bizzare code forcing us to look it up
            "response": False,
            "requests_response_code": 999,
        },
    ),
    (
        "waha://localhost/15551234567",
        {
            "instance": NotifyWAHA,
            "response": False,
            "requests_response_code": requests.codes.internal_server_error,
        },
    ),
    (
        "waha://localhost/15551234567",
        {
            "instance": NotifyWAHA,
            # Throws a series of i/o exceptions with this flag
            # is set and tests that we gracefully handle them
            "test_requests_exceptions": True,
        },
    ),
)


def _mk_resp(content=OK_RESPONSE, code=requests.codes.created):
    """Return a mocked WAHA response."""
    r = mock.Mock()
    r.status_code = code
    r.content = content
    return r


def test_plugin_waha_urls():
    """Run the shared URL tests against WAHA."""
    # Run our general tests
    AppriseURLTester(tests=apprise_url_tests).run_all()


def test_plugin_waha_targets():
    """Each kind of target is turned into the chat ID WAHA wants."""
    obj = NotifyWAHA(
        host="localhost",
        targets=[
            "+1 (555) 123-4567",
            GROUP,
            "#" + GROUP,
            "1234567890-1234567890",
            f"{GROUP}@g.us",
            "123456789@newsletter",
            "111111111111111@lid",
            "abc",
        ],
    )
    assert obj.targets == [
        "15551234567@c.us",
        f"{GROUP}@g.us",
        f"{GROUP}@g.us",
        "1234567890-1234567890@g.us",
        f"{GROUP}@g.us",
        "123456789@newsletter",
        "111111111111111@lid",
    ]
    assert obj.invalid_targets == ["abc"]
    assert len(obj) == 7

    # No targets still counts as one notification
    assert len(NotifyWAHA(host="localhost")) == 1

    # The default session is used when none is named
    assert NotifyWAHA(host="localhost").session == "default"


def test_plugin_waha_round_trip():
    """A URL rebuilt from url() loads the same connection and targets."""
    obj1 = Apprise.instantiate(
        f"waha://{APIKEY}@localhost:3000/15551234567/{GROUP}/bad"
        "?session=work&preview=no"
    )
    obj2 = Apprise.instantiate(obj1.url())

    assert obj1.url_identifier == obj2.url_identifier
    assert obj1.targets == obj2.targets
    assert obj1.invalid_targets == obj2.invalid_targets == ["bad"]
    assert obj2.session == "work"
    assert obj2.preview is False

    # Default settings are not written out
    obj = Apprise.instantiate(
        "waha://localhost/15551234567?preview=yes&session=default"
    )
    assert obj.preview is True
    assert "preview" not in obj.url()
    assert "session" not in obj.url()

    # The session and the server make up the connection, not the targets
    assert (
        Apprise.instantiate("waha://localhost/15551234567").url_identifier
        != Apprise.instantiate(
            "waha://localhost/15551234567?session=work"
        ).url_identifier
    )
    assert (
        Apprise.instantiate("waha://localhost/15551234567").url_identifier
        == Apprise.instantiate(f"waha://localhost/{GROUP}").url_identifier
    )


@mock.patch("requests.post")
def test_plugin_waha_text_payload(mock_post):
    """A text message carries our key, session, chat ID and formatting."""
    mock_post.return_value = _mk_resp()

    obj = Apprise.instantiate(
        f"waha://{APIKEY}@localhost:3000/15551234567?session=work&preview=no"
    )
    assert (
        obj.notify(
            body="**bold** & <tag> _x_",
            title="A & B <c>",
            body_format=NotifyFormat.MARKDOWN,
        )
        is True
    )

    assert mock_post.call_count == 1
    url = urlparse(mock_post.call_args[0][0])
    assert url.scheme == "http"
    assert url.hostname == "localhost"
    assert url.port == 3000
    assert url.path == "/api/sendText"

    headers = mock_post.call_args[1]["headers"]
    assert headers["X-Api-Key"] == APIKEY
    assert headers["Content-Type"] == "application/json"

    payload = loads(mock_post.call_args[1]["data"])
    assert payload["session"] == "work"
    assert payload["chatId"] == "15551234567@c.us"
    assert payload["linkPreview"] is False
    # The title becomes a bold first line and markdown becomes WhatsApp's
    assert payload["text"] == "*A & B <c>*\n*bold* & <tag> _x_"

    # Plain text keeps every character exactly as typed
    mock_post.reset_mock()
    assert (
        obj.notify(body="1 * 2 _ 3 . 4 ! # <", body_format=NotifyFormat.TEXT)
        is True
    )
    payload = loads(mock_post.call_args[1]["data"])
    assert payload["text"] == "1 * 2 _ 3 . 4 ! # <"

    # Undeclared content is passed along untouched; with no API key none
    # is sent, and https is used for wahas://
    mock_post.reset_mock()
    obj = Apprise.instantiate("wahas://localhost/15551234567")
    assert obj.notify(body="**as is**", body_format=None) is True
    payload = loads(mock_post.call_args[1]["data"])
    assert payload["text"] == "**as is**"
    assert payload["session"] == "default"
    assert payload["linkPreview"] is True
    assert "X-Api-Key" not in mock_post.call_args[1]["headers"]
    assert urlparse(mock_post.call_args[0][0]).scheme == "https"


@mock.patch("requests.post")
def test_plugin_waha_responses(mock_post):
    """WAHA error answers are reported as failures."""
    obj = Apprise.instantiate("waha://localhost/15551234567")

    # An error with WAHA's own explanation
    mock_post.return_value = _mk_resp(
        dumps({"message": "Unauthorized", "statusCode": 401}).encode(),
        code=401,
    )
    assert obj.notify(body="test") is False

    # Errors with an unexpected shape fall back to our own wording
    for content in (b"", b"<html></html>", b"[]", b'{"message": 5}'):
        mock_post.return_value = _mk_resp(content, code=422)
        assert obj.notify(body="test") is False

    # Both 200 and 201 mean the message was sent
    for code in (requests.codes.ok, requests.codes.created):
        mock_post.return_value = _mk_resp(b"", code=code)
        assert obj.notify(body="test") is True


def test_plugin_waha_deeply_nested_links():
    """Deeply nested link labels convert quickly and keep their text."""
    depth = 20000
    body = "[" * depth + "x" + "](u)" * depth

    start = time.monotonic()
    result = NotifyWAHA._commonmark_to_whatsapp(body)
    assert time.monotonic() - start < 5

    # The innermost links still convert; the extra brackets stay as text
    assert result.startswith("[" * (depth - MAX_LINK_DEPTH))
    assert "x (u)" in result


@mock.patch("requests.post")
def test_plugin_waha_partial_failure(mock_post):
    """One failing target does not stop the others."""
    mock_post.side_effect = [
        _mk_resp(code=500),
        _mk_resp(),
    ]
    obj = Apprise.instantiate(f"waha://localhost/15551234567/{GROUP}")
    assert obj.notify(body="test") is False
    assert mock_post.call_count == 2
    assert (
        loads(mock_post.call_args_list[1][1]["data"])["chatId"]
        == f"{GROUP}@g.us"
    )


@mock.patch("requests.post")
def test_plugin_waha_attachments(mock_post):
    """Files are posted as base64 to the call matching their type."""
    mock_post.return_value = _mk_resp()

    paths = [
        os.path.join(TEST_VAR_DIR, "apprise-test.jpeg"),
        os.path.join(TEST_VAR_DIR, "apprise-test.mp4"),
        os.path.join(TEST_VAR_DIR, "apprise-test.png"),
    ]
    obj = Apprise.instantiate(f"waha://localhost/15551234567/{GROUP}")
    assert obj.notify(body="test", attach=AppriseAttachment(paths)) is True

    # Our text to both chats, then each file to both chats
    assert mock_post.call_count == 8
    calls = mock_post.call_args_list
    assert [urlparse(c[0][0]).path for c in calls] == [
        "/api/sendText",
        "/api/sendText",
        "/api/sendImage",
        "/api/sendImage",
        "/api/sendVideo",
        "/api/sendVideo",
        "/api/sendFile",
        "/api/sendFile",
    ]

    # Each file carries its type, its name and its content
    payload = loads(calls[6][1]["data"])
    assert payload["chatId"] == "15551234567@c.us"
    assert payload["session"] == "default"
    assert payload["file"]["mimetype"] == "image/png"
    assert payload["file"]["filename"] == "apprise-test.png"
    with open(paths[2], "rb") as f:
        assert b64decode(payload["file"]["data"]) == f.read()

    # The second chat receives the same file
    payload = loads(calls[7][1]["data"])
    assert payload["chatId"] == f"{GROUP}@g.us"
    assert payload["file"] == loads(calls[6][1]["data"])["file"]

    # Attachments alone send no text
    mock_post.reset_mock()
    assert obj.notify(body="", attach=AppriseAttachment(paths[0])) is True
    assert mock_post.call_count == 2
    assert all(
        urlparse(c[0][0]).path == "/api/sendImage"
        for c in mock_post.call_args_list
    )


@mock.patch("requests.post")
def test_plugin_waha_attach_errors(mock_post):
    """A file that cannot be read or sent fails the notification."""
    mock_post.return_value = _mk_resp()
    path = os.path.join(TEST_VAR_DIR, "apprise-test.png")
    obj = Apprise.instantiate("waha://localhost/15551234567")

    # An inaccessible file is never posted, and neither is the text
    with mock.patch("os.path.isfile", return_value=False):
        assert obj.notify(body="test", attach=AppriseAttachment(path)) is False
    assert mock_post.call_count == 0

    # A file that fails to open is never posted; the text already went out
    with mock.patch("builtins.open", side_effect=OSError):
        assert obj.notify(body="test", attach=AppriseAttachment(path)) is False
    assert mock_post.call_count == 1
    assert urlparse(mock_post.call_args[0][0]).path == "/api/sendText"

    # Nothing is read once every chat is blocked by a refused message
    mock_post.reset_mock()
    mock_post.return_value = _mk_resp(code=500)
    with mock.patch(
        "apprise.attachment.base.AttachBase.base64"
    ) as mock_base64:
        assert obj.notify(body="test", attach=AppriseAttachment(path)) is False
    mock_base64.assert_not_called()
    assert mock_post.call_count == 1
    mock_post.reset_mock()
    mock_post.return_value = _mk_resp()

    # The file call is refused
    mock_post.return_value = _mk_resp(code=500)
    assert obj.notify(body="", attach=AppriseAttachment(path)) is False
    assert mock_post.call_count == 1

    # The file call raises a connection error
    mock_post.reset_mock()
    mock_post.side_effect = requests.RequestException("boom")
    assert obj.notify(body="", attach=AppriseAttachment(path)) is False
    assert mock_post.call_count == 1

    # A refused text message is not followed by its files
    mock_post.reset_mock()
    mock_post.side_effect = None
    mock_post.return_value = _mk_resp(code=500)
    assert obj.notify(body="test", attach=AppriseAttachment(path)) is False
    assert mock_post.call_count == 1


@mock.patch("requests.post")
def test_plugin_waha_attach_one_at_a_time(mock_post):
    """Each file is read once and sent to every chat before the next."""
    events = []

    def post(url, *args, **kwargs):
        """Record which call was made and accept it."""
        events.append(urlparse(url).path)
        return _mk_resp()

    mock_post.side_effect = post
    paths = [
        os.path.join(TEST_VAR_DIR, "apprise-test.jpeg"),
        os.path.join(TEST_VAR_DIR, "apprise-test.png"),
    ]

    # Note every time a file is read
    real_base64 = AttachBase.base64

    def base64(self, *args, **kwargs):
        """Record the read, then read the file for real."""
        events.append(f"read:{self.name}")
        return real_base64(self, *args, **kwargs)

    obj = Apprise.instantiate(f"waha://localhost/15551234567/{GROUP}")
    with mock.patch.object(AttachBase, "base64", base64):
        assert obj.notify(body="test", attach=AppriseAttachment(paths))

    assert events == [
        "/api/sendText",
        "/api/sendText",
        "read:apprise-test.jpeg",
        "/api/sendImage",
        "/api/sendImage",
        "read:apprise-test.png",
        "/api/sendFile",
        "/api/sendFile",
    ]


@mock.patch("requests.post")
def test_plugin_waha_attach_blocked_chat(mock_post):
    """A chat whose file failed gets no later files; others still do."""
    mock_post.side_effect = [
        # Our text reaches both chats
        _mk_resp(),
        _mk_resp(),
        # The first file fails for the phone, but reaches the group
        _mk_resp(code=500),
        _mk_resp(),
        # The second file only goes to the group
        _mk_resp(),
    ]
    paths = [
        os.path.join(TEST_VAR_DIR, "apprise-test.jpeg"),
        os.path.join(TEST_VAR_DIR, "apprise-test.png"),
    ]

    obj = Apprise.instantiate(f"waha://localhost/15551234567/{GROUP}")
    assert obj.notify(body="test", attach=AppriseAttachment(paths)) is False

    sent = [
        (urlparse(c[0][0]).path, loads(c[1]["data"])["chatId"])
        for c in mock_post.call_args_list
    ]
    assert sent == [
        ("/api/sendText", "15551234567@c.us"),
        ("/api/sendText", f"{GROUP}@g.us"),
        ("/api/sendImage", "15551234567@c.us"),
        ("/api/sendImage", f"{GROUP}@g.us"),
        ("/api/sendFile", f"{GROUP}@g.us"),
    ]


@mock.patch("requests.post")
def test_plugin_waha_attach_retry(mock_post):
    """A retry sends only the file that failed, not the text again."""
    mock_post.side_effect = [
        _mk_resp(),
        _mk_resp(),
        _mk_resp(code=500),
        _mk_resp(),
    ]
    attach = [
        os.path.join(TEST_VAR_DIR, "apprise-test.jpeg"),
        os.path.join(TEST_VAR_DIR, "apprise-test.gif"),
    ]

    aobj = Apprise()
    assert aobj.add("waha://localhost/15551234567?retry=1&wait=0")
    with mock.patch("apprise.apprise.time.sleep"):
        assert bool(aobj.notify(body="test", attach=attach)) is True

    paths = [urlparse(c[0][0]).path for c in mock_post.call_args_list]
    assert paths == [
        "/api/sendText",
        "/api/sendImage",
        "/api/sendFile",
        "/api/sendFile",
    ]


@mock.patch("requests.post")
def test_plugin_waha_html_to_whatsapp(mock_post):
    """HTML is delivered in WhatsApp's own formatting."""
    mock_post.return_value = _mk_resp()
    obj = Apprise.instantiate("waha://localhost/15551234567")

    def notify(body):
        """Send one HTML body and return the text WAHA received."""
        assert obj.notify(body=body, body_format=NotifyFormat.HTML) is True
        return loads(mock_post.call_args[1]["data"])["text"]

    assert notify("<b>hello</b> <i>world</i>") == "*hello* _world_"
    assert notify("<code>inline</code>") == "```inline```"
    assert (
        notify('<a href="https://example.com/x">click here</a>')
        == "click here (https://example.com/x)"
    )
    assert notify("<p>literal * asterisk</p>") == "literal * asterisk"

    # Formats WhatsApp does not translate are left alone
    assert obj.dialect_convert("*bold*", NotifyFormat.HTML) == "*bold*"


def test_plugin_waha_markdown_dialect():
    """CommonMark edge cases convert safely to WhatsApp formatting."""
    f = NotifyWAHA._commonmark_to_whatsapp

    # Headings become bold
    assert f("# Heading\nbody") == "*Heading*\nbody"

    # Escapes are removed, but a backslash that escapes nothing is kept
    assert f("5 \\* 3") == "5 * 3"
    assert f("# C:\\Temp\\") == "*C:\\Temp\\*"

    # A backslash at the end of a line only marks a line break
    assert f("a\\\nb") == "a\nb"

    # Unmatched and oversized backtick runs
    assert f("text ``unterminated") == "text ``unterminated"
    assert f("`` code```here ``") == "``` code``here ```"

    # Unmatched emphasis stays literal
    assert f("**unterminated") == "**unterminated"

    # Angle links, including escapes, empty labels and broken ones
    assert f("[click](<https://e/x\\>y>)") == "click (https://e/x>y)"
    assert f("[](<https://example.com/x>)") == "https://example.com/x"
    assert f("[text](<https://e/unterminated") == (
        "[text](<https://e/unterminated"
    )

    # Bare links, including broken ones
    assert f("[click here](https://a*b)") == "click here (https://a*b)"
    assert f("[label](has space)") == "[label](has space)"

    # A nested invalid link keeps the outer one working
    assert f("[OUTER [INNER](<bad)](https://e.com)") == (
        "OUTER [INNER](<bad) (https://e.com)"
    )

    # A stray "]" does not pair with a later, unrelated link
    assert f("[label] and ](https://e.com) end") == (
        "[label] and ](https://e.com) end"
    )

    # Autolinks lose their brackets; anything else stays literal
    assert f("see <https://a*b> now") == "see https://a*b now"
    assert f("a < b") == "a < b"
    assert f("see <https://a*b end") == "see <https://a*b end"
