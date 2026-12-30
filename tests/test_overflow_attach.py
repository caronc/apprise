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

"""Tests for overflow=attach and the UNSUPPORTED result."""

import asyncio
from datetime import datetime, timezone
from json import dumps, loads
import logging
import re
from unittest import mock

import pytest
import requests

from apprise import (
    Apprise,
    AppriseAsset,
    AppriseAttachment,
    AppriseResultStatus,
    NotifyBase,
    NotifyFormat,
    NotifyResult,
    OverflowMode,
)
from apprise.attachment.memory import AttachMemory
from apprise.plugins.base import OverflowFile
from apprise.result import NotifyAttempt

logging.disable(logging.CRITICAL)

# One more letter than FileService accepts
LONG = "b" * 101


class FileService(NotifyBase):
    """A service that records what it was asked to send."""

    service_name = "File Service"
    attachment_support = True
    title_maxlen = 20
    body_maxlen = 100

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.overflow_mode = OverflowMode.ATTACH
        self.calls = []

    def url(self, *args, **kwargs):
        return "file-service://"

    def send(self, body, title="", attach=None, **kwargs):
        # Read every file, as a real upload would
        files = []
        for entry in attach or ():
            with entry as fp:
                # Leave out the date and time, which always change
                name = re.sub(r"^\d{14}-", "", entry.name)
                files.append((name, entry.mimetype, fp.read()))

        self.calls.append((title, body, files))
        return True


class TextService(FileService):
    """A service that can only send text."""

    attachment_support = False


class IgnoresFiles(FileService):
    """A service that leaves files out but still reports success."""

    def send(self, body, title="", attach=None, **kwargs):
        self.calls.append((title, body, None))
        return True


def test_text_that_fits_stays_text():
    """Text within the limit is sent as a normal message."""
    obj = FileService()
    assert obj.notify(title="Title", body="b" * 100) is True
    assert obj.calls == [("Title", "b" * 100, [])]


@pytest.mark.parametrize(
    "body_format,name,mimetype",
    [
        (None, "message.txt", "text/plain"),
        ("text", "message.txt", "text/plain"),
        (NotifyFormat.TEXT, "message.txt", "text/plain"),
        (NotifyFormat.HTML, "message.html", "text/html"),
        (NotifyFormat.MARKDOWN, "message.md", "text/markdown"),
    ],
)
def test_long_text_becomes_a_file(body_format, name, mimetype):
    """The file has the right type and the title stays a title."""
    obj = FileService()
    obj.notify_format = (
        NotifyFormat.TEXT,
        NotifyFormat.HTML,
        NotifyFormat.MARKDOWN,
    )
    assert obj.notify(title="Title", body=LONG, body_format=body_format)
    assert obj.calls == [("Title", "", [(name, mimetype, LONG.encode())])]


@pytest.mark.parametrize("tz,hour", [("UTC", "14"), ("Asia/Tokyo", "23")])
def test_file_name_has_the_local_time(tz, hour):
    """Files are named after when they were sent, in the user's timezone."""
    obj = FileService(tz=tz)
    now = datetime(2026, 12, 25, 14, 30, 5, tzinfo=timezone.utc)
    with mock.patch("apprise.plugins.base.datetime") as clock:
        clock.now.side_effect = now.astimezone
        attach = obj._overflow_attachment(LONG, body_format="html")

    assert attach[0].name == f"20261225{hour}3005-message.html"


def test_user_attachments_are_kept():
    """The text file is sent along with the user's own attachments."""
    attach = AppriseAttachment()
    assert attach.add(AttachMemory(content="mine", name="mine.txt"))

    obj = FileService()
    assert obj.notify(body=LONG, attach=attach) is True
    _, _, files = obj.calls[0]
    assert [entry[0] for entry in files] == ["message.txt", "mine.txt"]

    # Other services share the collection, so it must not change
    assert len(attach) == 1


def test_attachment_without_a_body():
    """An attachment sent on its own is left as it is."""
    attach = AppriseAttachment()
    assert attach.add(AttachMemory(content="mine", name="mine.txt"))

    obj = FileService()
    assert obj.notify(body=None, title=None, attach=attach) is True
    assert obj.calls == [("", "", [("mine.txt", "text/plain", b"mine")])]


def test_title_without_a_title_field():
    """A service with no title field gets the title as its message."""

    class NoTitle(FileService):
        title_maxlen = 0

    obj = NoTitle()
    assert obj.notify(title="Title", body=LONG) is True
    title, body, files = obj.calls[0]
    assert (title, body.strip()) == ("", "Title")
    assert files[0][2] == LONG.encode()


def test_line_limit_becomes_a_file():
    """Lines past the service's line limit are not lost."""

    class FewLines(FileService):
        body_max_line_count = 2

    obj = FewLines()
    assert obj.notify(body="a\nb\n") is True
    assert obj.notify(body="a\nb\nc") is True
    assert obj.calls[0][2] == []
    assert obj.calls[1][2][0][2] == b"a\nb\nc"


@pytest.mark.parametrize("overflow", list(OverflowMode))
def test_line_endings_are_tidied(overflow):
    """Extra carriage returns do not count as lines or slow things down."""

    class FewLines(FileService):
        body_maxlen = 1000000
        body_max_line_count = 2

    obj = FewLines()
    assert obj.notify(body="a\r\r\nb", overflow=overflow) is True
    assert obj.calls == [("", "a\r\nb", [])]

    # A long run of \r is handled quickly
    body = "\r" * 500000 + "b"
    assert obj.notify(body=body, overflow=overflow) is True
    assert len(obj.calls) == 2


def test_title_uses_the_line_limit():
    """A title placed in the message takes one of its lines."""

    class FewLines(FileService):
        title_maxlen = 0
        body_max_line_count = 2

    obj = FewLines()
    assert obj.notify(title="Title", body="a") is True
    assert obj.notify(title="Title", body="a\nb") is True
    assert obj.calls[0] == ("", "Title\r\na", [])
    assert obj.calls[1][1].strip() == "Title"
    assert obj.calls[1][2][0][2] == b"a\nb"


def test_text_grown_by_escaping_becomes_a_file():
    """Text that only fits before it is escaped is sent as a file."""

    class Escapes(FileService):
        def dialect_convert(self, body, body_format=None, *args, **kwargs):
            return body.replace("*", "\\*")

    obj = Escapes()
    body = "*" * 60
    assert obj.notify(body=body, body_format=NotifyFormat.TEXT) is True

    # The file keeps the text as it was written
    assert obj.calls == [
        ("", "", [("message.txt", "text/plain", body.encode())])
    ]


def test_text_shortened_by_conversion_stays_text():
    """Text that fits once it is converted is not sent as a file."""
    converted = []

    class Shrinks(FileService):
        def dialect_convert(self, body, body_format=None, *args, **kwargs):
            converted.append(body)
            return body.replace("**", "*")

    obj = Shrinks()
    assert obj.notify(body="**" * 100, body_format=NotifyFormat.TEXT) is True
    assert obj.calls == [("", "*" * 100, [])]

    # One more is too long, even after conversion
    body = "**" * 101
    assert obj.notify(body=body, body_format=NotifyFormat.TEXT) is True
    assert obj.calls[1][2][0][2] == body.encode()

    # Markdown far over the limit is not converted just to find that out
    obj.notify_format = NotifyFormat.MARKDOWN
    converted.clear()
    body = "**" * 1000
    assert obj.notify(body=body, body_format=NotifyFormat.MARKDOWN) is True
    assert obj.calls[2][2][0][2] == body.encode()
    assert body not in converted


@mock.patch("requests.post")
def test_short_text_in_long_html_stays_a_message(mock_post):
    """HTML that is mostly markup is measured by the text it shows."""
    mock_post.return_value = mock.Mock(
        status_code=200, content=b'{"status": 1}'
    )
    aobj = Apprise()
    assert aobj.add(f"pover://{'u' * 30}@{'a' * 30}?overflow=attach")
    body = f'<b title="{"x" * 50000}">hello</b>'
    result = aobj.notify(body=body, body_format=NotifyFormat.HTML)
    assert result.status == AppriseResultStatus.SUCCESS
    assert mock_post.call_count == 1
    assert mock_post.call_args[1]["data"]["message"] == "<b>hello</b>"


@mock.patch("requests.post")
def test_waha_markdown_stays_a_message(mock_post):
    """WhatsApp bold text is shorter than Markdown, so more of it fits."""
    mock_post.return_value = mock.Mock(status_code=201, content=b"{}")
    aobj = Apprise()
    assert aobj.add(
        "waha://apikey@localhost/15555550123?overflow=attach&format=markdown"
    )
    body = "**a**\n" * 800
    assert len(body) > aobj[0].body_maxlen
    assert aobj.notify(body=body, body_format=NotifyFormat.MARKDOWN)
    assert mock_post.call_count == 1
    assert mock_post.call_args[0][0].endswith("/api/sendText")
    payload = loads(mock_post.call_args[1]["data"])
    assert payload["text"].count("*a*") == 800


def test_payload_cap_applies_to_the_file():
    """The file respects payload_max_size."""
    obj = FileService(asset=AppriseAsset(payload_max_size=150))
    assert obj.notify(body="b" * 500) is True
    assert len(obj.calls[0][2][0][2]) == 150


@pytest.mark.parametrize("service", [TextService, IgnoresFiles])
@pytest.mark.parametrize("use_async", [True, False])
def test_undelivered_text_is_unsupported(service, use_async):
    """Text that could not be sent as a file is never a success."""
    obj = service(retry=2, wait=0)

    # A direct call simply fails
    assert obj.notify(title="Title", body=LONG) is False

    aobj = Apprise()
    assert aobj.add(obj)
    result = (
        asyncio.run(aobj.async_notify(title="Title", body=LONG))
        if use_async
        else aobj.notify(title="Title", body=LONG)
    )

    # Nothing got through at all, so the call is a failure
    assert bool(result) is False
    assert result.status == AppriseResultStatus.FAILURE

    # Trying again would not help
    assert len(result.results[0]) == 1
    assert result.results[0].status == AppriseResultStatus.UNSUPPORTED
    assert result.results[0].attempts[0].status == (
        AppriseResultStatus.UNSUPPORTED
    )
    assert result.failed_count == 1


def test_text_service_is_not_contacted():
    """A service without attachment support is not sent a lone title."""
    obj = TextService()
    assert obj.notify(title="Title", body=LONG) is False
    assert obj.calls == []

    # Shorter text is still sent
    assert obj.notify(title="Title", body="short") is True


def test_one_unsupported_service_is_partial():
    """Other services still deliver, and the result says so."""
    aobj = Apprise()
    assert aobj.add(FileService())
    assert aobj.add(TextService())
    result = aobj.notify(body=LONG)
    assert result.status == AppriseResultStatus.PARTIAL
    assert sorted(entry.status.name for entry in result) == [
        "SUCCESS",
        "UNSUPPORTED",
    ]


def test_attachment_only_is_unsupported():
    """A lone attachment is reported the same way."""
    obj = TextService()
    obj.overflow_mode = OverflowMode.UPSTREAM
    aobj = Apprise()
    assert aobj.add(obj)
    result = aobj.notify(body="", attach=AttachMemory(content="x"))
    assert result.results[0].status == AppriseResultStatus.UNSUPPORTED


def test_optional_unsupported_service_is_forgiven():
    """An optional service does not turn the call into a failure."""
    result = NotifyResult(
        name="Test",
        url="test://",
        optional=True,
        attempts=[NotifyAttempt(status=AppriseResultStatus.UNSUPPORTED)],
    )
    assert result.status == AppriseResultStatus.SUCCESS


def test_retry_remembers_a_file_already_sent():
    """A retry that skips a delivered file is still a success."""

    class SecondTry(FileService):
        def send(self, body, title="", attach=None, **kwargs):
            if self.calls:
                # The file went out the first time
                return True

            super().send(body, title=title, attach=attach, **kwargs)
            return False

    aobj = Apprise()
    assert aobj.add(SecondTry(retry=1, wait=0))
    result = aobj.notify(body=LONG)
    assert result.status == AppriseResultStatus.SUCCESS
    assert len(result.results[0]) == 2


@pytest.mark.parametrize("use_async", [True, False])
def test_broken_characters_are_replaced(use_async):
    """Half of an emoji does not stop the rest of the text."""
    obj = FileService()
    body = LONG + "\ud83d"
    assert (
        asyncio.run(obj.async_notify(body=body))
        if use_async
        else obj.notify(body=body)
    )
    assert obj.calls[0][2][0][2] == LONG.encode() + b"?"


@pytest.mark.parametrize(
    "url",
    [
        "ntfy://localhost/topic",
        "tgram://123456789:abcdefg_hijklmnop/12315544/",
        "form://localhost",
        "discord://" + "a" * 24 + "/" + "b" * 64,
    ],
)
def test_broken_title_does_not_stop_the_file(url):
    """A title with half of an emoji still travels with the file."""

    def upload(*args, **kwargs):
        # Encode the request the way a real one is
        used = ("params", "data", "files", "headers", "json")
        kwargs = {k: v for k, v in kwargs.items() if k in used}
        requests.Request("POST", "http://localhost", **kwargs).prepare()
        return mock.Mock(status_code=200, content=b"{}", headers={})

    obj = Apprise.instantiate(url)
    body = "b" * (obj.body_maxlen + 1)
    with (
        mock.patch("requests.post", side_effect=upload) as post,
        mock.patch("requests.request", side_effect=upload) as request,
    ):
        assert (
            obj.notify(
                title="Title\ud83d", body=body, overflow=OverflowMode.ATTACH
            )
            is True
        )

    sent = str(post.call_args_list + request.call_args_list)
    assert "Title?" in sent


@pytest.mark.parametrize(
    "url",
    [
        "discord://" + "a" * 24 + "/" + "b" * 64,
        "discord://" + "a" * 24 + "/" + "b" * 64 + "?format=markdown",
        "fluxer://" + "0" * 10 + "/" + "b" * 40,
        "pbul://" + "a" * 32,
    ],
)
@mock.patch("requests.request")
@mock.patch("requests.post")
def test_title_is_sent_without_a_body(mock_post, mock_request, url):
    """The title is not lost when the text moves to a file."""
    response = requests.Response()
    response.status_code = 200
    response._content = dumps(
        {
            "file_name": "message.txt",
            "file_type": "text/plain",
            "file_url": "http://localhost/f",
            "upload_url": "http://localhost/u",
        }
    ).encode()
    mock_post.return_value = mock_request.return_value = response

    obj = Apprise.instantiate(url)
    body = "b" * (obj.body_maxlen + 1)
    assert obj.notify(
        title="My Title", body=body, overflow=OverflowMode.ATTACH
    )
    calls = mock_post.call_args_list + mock_request.call_args_list
    assert "My Title" in "".join(str(call.kwargs) for call in calls)


def test_long_text_is_not_split():
    """Text that can not fit is never split just to find that out."""
    obj = FileService()
    with mock.patch("apprise.plugins.base.smart_split") as split:
        assert obj.notify(title="Title", body="b" * 10000) is True

    assert not split.called
    assert len(obj.calls[0][2]) == 1


@pytest.mark.parametrize(
    "letter,size", [("b", 1), ("\u0436", 2), ("\u4e2d", 3)]
)
def test_limit_in_bytes(letter, size):
    """A service that counts bytes gets a file once the bytes run out."""

    class Bytes(FileService):
        maxlen_in_bytes = True

    fits = letter * (100 // size)
    obj = Bytes()
    assert obj.notify(body=fits) is True
    assert obj.notify(body=fits + letter) is True
    assert obj.calls[0] == ("", fits, [])
    assert obj.calls[1][2][0][2] == (fits + letter).encode()


def test_title_shares_the_limit():
    """A title that shares the limit leaves less room for the text."""

    class Shared(FileService):
        overflow_amalgamate_title = True
        maxlen_in_bytes = True

    obj = Shared()
    assert obj.notify(title="\u4e2d" * 5, body="\u4e2d" * 30) is True
    assert len(obj.calls[0][2]) == 1

    # Together they may fill the limit completely
    assert obj.notify(title="Title", body="b" * 95) is True
    assert obj.notify(title="Title", body="b" * 96) is True
    assert obj.calls[1] == ("Title", "b" * 95, [])
    assert len(obj.calls[2][2]) == 1


@pytest.mark.parametrize("letter,size", [("a", 1), ("\u4e2d", 3)])
def test_title_limit_in_bytes(letter, size):
    """A service that counts bytes gets a title that fits in bytes."""

    class Bytes(FileService):
        maxlen_in_bytes = True

    obj = Bytes()
    assert obj.notify(title=letter * 100, body="b" * 101) is True
    title, body, files = obj.calls[0]
    assert title == letter * (obj.title_maxlen // size)
    assert body == ""
    assert len(files) == 1

    # The title is cut the same way when the text fits
    assert obj.notify(title=letter * 100, body="short") is True
    assert obj.calls[1] == (title, "short", [])


def test_title_that_disappears_uses_no_room():
    """A Markdown title of only # signs takes no line of the message."""

    class FewLines(FileService):
        title_maxlen = 0
        body_max_line_count = 2
        notify_format = NotifyFormat.MARKDOWN

    obj = FewLines()
    assert obj.notify(title="###", body="a\nb", body_format="markdown")
    assert obj.calls == [("", "a\r\nb", [])]


@pytest.mark.parametrize("overflow", list(OverflowMode))
def test_long_title_is_shortened(overflow):
    """Only upstream leaves a long title as it is."""
    obj = FileService()
    assert obj.notify(title="t" * 30, body="b", overflow=overflow) is True
    size = 30 if overflow == OverflowMode.UPSTREAM else 20
    assert obj.calls == [("t" * size, "b", [])]


@pytest.mark.parametrize(
    "url",
    [
        "tgram://123456789:abcdefg_hijklmnop/12315544/",
        "ses://user@example.com/T1JJ3T3L2/A1BRTD4JD/TIiajkdnl/us-west-2/",
        "matrix://user:token@localhost/#room?e2ee=no",
        "form://localhost",
        "apprise://localhost/token1234",
        "mailgun://user@localhost.localdomain/"
        + "-".join(("a" * 32, "b" * 8, "c" * 8)),
    ],
)
@mock.patch("requests.request")
@mock.patch("requests.put")
@mock.patch("requests.get")
@mock.patch("requests.post")
def test_long_text_is_uploaded(
    mock_post, mock_get, mock_put, mock_request, url
):
    """Services that take files read the text they are given."""
    reply = {
        "user_id": "@user:localhost",
        "home_server": "localhost",
        "access_token": "abc",
        "room_id": "!room:localhost",
        "content_uri": "mxc://localhost/file",
    }
    response = requests.Response()
    response.status_code = 200
    response._content = dumps(reply).encode()
    response._content_consumed = True
    for method in (mock_post, mock_get, mock_put, mock_request):
        method.return_value = response

    obj = Apprise.instantiate(url)
    body = "b" * (obj.body_maxlen + 1)
    assert obj.notify(body=body, overflow=OverflowMode.ATTACH) is True


@mock.patch("requests.post")
def test_trigv_always_cuts_its_title(mock_post):
    """Trigv shortens a long title in every mode, but never the body."""
    mock_post.return_value = mock.Mock(status_code=202, content=b"{}")
    obj = Apprise.instantiate(
        "trigv://trgv_a1b2c3d4_0123456789abcdef0123456789abcdef/alerts"
        "?overflow=upstream"
    )
    assert obj.notify(title="t" * 300, body="b" * 2000) is True
    payload = loads(mock_post.call_args[1]["data"])
    assert payload["title"] == "t" * 255
    assert payload["description"] == "b" * 2000


def test_long_title_without_a_body():
    """A long title sent as the message is split, not dropped."""

    class NoTitle(FileService):
        title_maxlen = 0

    attach = AppriseAttachment()
    assert attach.add(AttachMemory(content="mine", name="mine.txt"))

    obj = NoTitle()
    assert obj.notify(title="t" * 150, attach=attach) is True
    assert "".join(call[1] for call in obj.calls).strip() == "t" * 150
    assert [len(call[2]) for call in obj.calls] == [1, 0]


def test_overflow_file_base64():
    """Encoding the content counts as reading it."""
    entry = OverflowFile(content="abc", name="message.txt")
    assert entry.base64() == "YWJj"
    assert entry.used is True


def test_overflow_attach_is_logged():
    """The log explains why the text became a file."""
    obj = FileService()
    with mock.patch.object(obj.logger, "info") as info:
        assert obj.notify(body="short") is True
        assert not info.called
        assert obj.notify(body=LONG) is True

    message = info.call_args.args[0] % info.call_args.args[1:]
    assert "message.txt (text/plain)" in message
    assert "overflow=attach" in message


def test_overflow_attach_url():
    """The mode is read from a URL and written back."""
    obj = Apprise.instantiate("json://localhost/?overflow=attach")
    assert obj.overflow_mode == OverflowMode.ATTACH
    assert "overflow=attach" in obj.url()


@pytest.mark.parametrize(
    "url",
    [
        "amonit://abcdefghijklmnopqrstuvwxyz123456@acme",
        "echonotify://DemoChannel_AbC-123",
        "strmlabs://" + "a" * 40 + "/?call=donations",
        "trigv://trgv_a1b2c3d4_0123456789abcdef0123456789abcdef/alerts",
    ],
)
@mock.patch("requests.post")
def test_services_that_truncate_by_default(mock_post, url):
    """Services that refuse long text shorten it unless told otherwise."""
    mock_post.return_value = mock.Mock(
        status_code=200,
        content=b'{"code": 200, "result": {"message_id": "1"}}',
    )
    obj = Apprise.instantiate(url)
    assert obj.overflow_mode == OverflowMode.TRUNCATE

    # Only the part that fits is sent
    body = "b" * 5000
    assert obj.notify(body=body) is True
    assert body not in str(mock_post.call_args)

    # Upstream leaves the whole text for the service to decide on
    assert obj.notify(body=body, overflow=OverflowMode.UPSTREAM) is True
    assert body in str(mock_post.call_args)

    # The user's choice wins
    joiner = "&" if "?" in url else "?"
    obj = Apprise.instantiate(f"{url}{joiner}overflow=split")
    assert obj.overflow_mode == OverflowMode.SPLIT
