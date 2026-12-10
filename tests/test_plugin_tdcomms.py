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
import os
from unittest import mock
from urllib.parse import urlparse

from helpers import AppriseURLTester
import pytest
import requests

from apprise import Apprise, AppriseAttachment, NotifyFormat
from apprise.exception import AppriseImproperlyConfigured
from apprise.plugins.tdcomms import (
    TDCOMMS_BASE58,
    NotifyTodoistComms,
    tdcomms_id,
)

logging.disable(logging.CRITICAL)

# Attachment Directory
TEST_VAR_DIR = os.path.join(os.path.dirname(__file__), "var")

# A made up Todoist API token; never a real one
TOKEN = "0123456789abcdef0123456789abcdef01234567"

# Made up channel and thread IDs, written in base58
CHANNEL = "7YpL3oZ4kZ9vP7Q1tR2sX4"
CHANNEL2 = "8ZqM4pA5mA1wQ8R2uS3tY5"
THREAD = "9AbN5qB6nB2xR9S3vT4uZ6"

# A reply that satisfies every call the plugin makes: the workspace
# lookup, a file upload and the post itself
OK_REPLY = {
    "id": THREAD,
    "workspace_id": 12345,
    "attachment_id": "1AbN5qB6nB2xR9S3vT4uZ6",
    "url_type": "file",
    "file_name": "apprise-test.gif",
}

# Our Testing URLs
apprise_url_tests = (
    (
        "tdcomms://",
        {
            # No token specified
            "instance": TypeError,
        },
    ),
    (
        "tdcomms://:@/",
        {
            "instance": TypeError,
        },
    ),
    (
        # A token that is too short
        f"tdcomms://abc/{CHANNEL}",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        # No target; nowhere to send to
        f"tdcomms://{TOKEN}",
        {
            "instance": NotifyTodoistComms,
            "notify_response": False,
        },
    ),
    (
        # An invalid target only
        f"tdcomms://{TOKEN}/bad%21id",
        {
            "instance": NotifyTodoistComms,
            "notify_response": False,
        },
    ),
    (
        # A channel without its # prefix
        f"tdcomms://{TOKEN}/{CHANNEL}",
        {
            "instance": NotifyTodoistComms,
            "requests_response_text": OK_REPLY,
            # Our expected url(privacy=True) startswith() response:
            "privacy_url": f"tdcomms://0...7/%23{CHANNEL}/",
        },
    ),
    (
        # A channel and a thread, each with its prefix
        f"tdcomms://{TOKEN}/#{CHANNEL}/+{THREAD}",
        {
            "instance": NotifyTodoistComms,
            "requests_response_text": OK_REPLY,
            "privacy_url": f"tdcomms://0...7/%23{CHANNEL}/%2B{THREAD}/",
        },
    ),
    (
        # Our token provided as a query argument
        f"tdcomms://{CHANNEL}?token={TOKEN}",
        {
            "instance": NotifyTodoistComms,
            "requests_response_text": OK_REPLY,
            "privacy_url": f"tdcomms://0...7/%23{CHANNEL}/",
        },
    ),
    (
        # Our token and targets both provided as query arguments
        f"tdcomms://?token={TOKEN}&to=%23{CHANNEL},%2B{THREAD}",
        {
            "instance": NotifyTodoistComms,
            "requests_response_text": OK_REPLY,
            "privacy_url": f"tdcomms://0...7/%23{CHANNEL}/%2B{THREAD}/",
        },
    ),
    (
        f"tdcomms://{TOKEN}/{CHANNEL}",
        {
            "instance": NotifyTodoistComms,
            # A success that is not JSON; only attachments need the reply
            "requests_response_text": "<html/>",
            "attach_response": False,
        },
    ),
    (
        f"tdcomms://{TOKEN}/{CHANNEL}",
        {
            "instance": NotifyTodoistComms,
            # Throw a bizarre code forcing us to fail to look it up
            "response": False,
            "requests_response_code": 999,
        },
    ),
    (
        f"tdcomms://{TOKEN}/+{THREAD}",
        {
            "instance": NotifyTodoistComms,
            # Todoist Comms explains what went wrong
            "response": False,
            "requests_response_code": requests.codes.not_found,
            "requests_response_text": {
                "error_code": 104,
                "error_string": "Thread not found",
            },
        },
    ),
    (
        f"tdcomms://{TOKEN}/{CHANNEL}",
        {
            "instance": NotifyTodoistComms,
            # Too many requests
            "response": False,
            "requests_response_code": requests.codes.too_many_requests,
        },
    ),
    (
        f"tdcomms://{TOKEN}/{CHANNEL}",
        {
            "instance": NotifyTodoistComms,
            # Throws a series of i/o exceptions with this flag set and tests
            # that we gracefully handle them
            "test_requests_exceptions": True,
        },
    ),
)


def _decode(value):
    """Return the bytes a base58 Todoist Comms ID stands for."""
    number = 0
    for ch in value:
        number = number * 58 + TDCOMMS_BASE58.index(ch)

    zeros = len(value) - len(value.lstrip("1"))
    return b"\0" * zeros + (
        number.to_bytes((number.bit_length() + 7) // 8, "big")
        if number
        else b""
    )


def _mk_resp(data, code=requests.codes.ok):
    """Return a mocked response holding ``data`` as JSON."""
    r = mock.Mock()
    r.status_code = code
    r.content = dumps(data).encode("utf-8")
    return r


def test_plugin_tdcomms_urls():
    """NotifyTodoistComms() Apprise URLs."""

    # Run our general tests
    AppriseURLTester(tests=apprise_url_tests).run_all()


def test_plugin_tdcomms_new_id():
    """New IDs are base58 UUIDv7 values, with leading zero bytes kept."""

    # A normal ID is 16 bytes marked as version 7 with the UUID variant
    raw = _decode(tdcomms_id())
    assert len(raw) == 16
    assert raw[6] & 0xF0 == 0x70
    assert raw[8] & 0xC0 == 0x80

    # Two IDs are never the same
    assert tdcomms_id() != tdcomms_id()

    # A clock at zero leaves the first six bytes empty; each one is
    # written as a "1" so the ID still reads back as 16 bytes
    with (
        mock.patch("apprise.plugins.tdcomms.time", return_value=0),
        mock.patch(
            "apprise.plugins.tdcomms.os.urandom", return_value=b"\0" * 10
        ),
    ):
        value = tdcomms_id()

    assert value.startswith("111111")
    raw = _decode(value)
    assert len(raw) == 16
    assert raw[6] == 0x70
    assert raw[8] == 0x80


def test_plugin_tdcomms_targets():
    """Channels and threads are kept apart and survive a round trip."""

    obj = Apprise.instantiate(
        f"tdcomms://{TOKEN}/{CHANNEL}/#{CHANNEL2}/+{THREAD}/bad%21id"
    )
    assert isinstance(obj, NotifyTodoistComms)
    assert sorted(obj.targets) == sorted(
        [f"#{CHANNEL}", f"#{CHANNEL2}", f"+{THREAD}"]
    )
    assert obj.invalid_targets == ["bad!id"]
    assert len(obj) == 3

    # A round trip keeps every target, valid or not
    obj2 = Apprise.instantiate(obj.url())
    assert isinstance(obj2, NotifyTodoistComms)
    assert sorted(obj2.targets) == sorted(obj.targets)
    assert obj2.invalid_targets == obj.invalid_targets
    assert obj2.url_identifier == obj.url_identifier

    # With no targets the plugin still counts as one service
    obj = NotifyTodoistComms(token=TOKEN)
    assert len(obj) == 1

    # A token that holds a space is refused
    with pytest.raises(AppriseImproperlyConfigured):
        NotifyTodoistComms(token="abc def ghi")


@mock.patch("requests.get")
@mock.patch("requests.post")
def test_plugin_tdcomms_send(mock_post, mock_get):
    """A channel gets a new thread and a thread gets a comment."""

    mock_post.return_value = _mk_resp(OK_REPLY)

    apobj = Apprise()
    assert apobj.add(f"tdcomms://{TOKEN}/#{CHANNEL}/+{THREAD}")
    assert apobj.notify(
        title="Deploy & <Build>",
        body="The **build** is _done_.",
        body_format=NotifyFormat.MARKDOWN,
    )

    # No attachments, so no workspace lookup
    assert mock_get.call_count == 0
    assert mock_post.call_count == 2

    calls = {
        urlparse(c[0][0]).path.rsplit("/", 2)[-2]: c
        for c in mock_post.call_args_list
    }

    for c in calls.values():
        # Every call goes to Todoist Comms with our token
        assert urlparse(c[0][0]).hostname == "comms.todoist.com"
        assert c[1]["headers"]["Authorization"] == f"Bearer {TOKEN}"
        assert c[1]["headers"]["Content-Type"] == "application/json"

    # A channel starts a new thread that keeps the title on its own
    payload = loads(calls["threads"][1]["data"])
    assert payload["channel_id"] == CHANNEL
    assert payload["title"] == "Deploy & <Build>"
    assert payload["content"] == "The **build** is _done_."
    assert "attachments" not in payload
    assert len(_decode(payload["id"])) == 16

    # A comment has no title field, so the escaped title leads it
    payload = loads(calls["comments"][1]["data"])
    assert payload["thread_id"] == THREAD
    assert payload["content"] == (
        "# Deploy & \\<Build\\>\r\nThe **build** is _done_."
    )
    assert len(_decode(payload["id"])) == 16

    # Plain text is escaped so it shows exactly as written
    mock_post.reset_mock()
    assert apobj.notify(body="5 * 3 = 15", body_format=NotifyFormat.TEXT)
    calls = {
        urlparse(c[0][0]).path.rsplit("/", 2)[-2]: loads(c[1]["data"])
        for c in mock_post.call_args_list
    }

    # Without a title, a thread is named after Apprise
    assert calls["threads"]["title"] == "Apprise Notifications"
    assert calls["threads"]["content"] == "5 \\* 3 \\= 15"
    assert calls["comments"]["content"] == "5 \\* 3 \\= 15"

    # A body with no declared format is sent untouched
    mock_post.reset_mock()
    obj = Apprise.instantiate(f"tdcomms://{TOKEN}/#{CHANNEL}")
    assert obj.notify(body="5 * 3 = 15")
    assert loads(mock_post.call_args[1]["data"])["content"] == "5 * 3 = 15"


@mock.patch("requests.post")
def test_plugin_tdcomms_retry_same_id(mock_post):
    """A retry sends the same ID so a message is never posted twice."""

    # The first attempt fails, the second goes through
    mock_post.side_effect = [
        _mk_resp({}, requests.codes.internal_server_error),
        _mk_resp(OK_REPLY),
    ]

    apobj = Apprise()
    assert apobj.add(f"tdcomms://{TOKEN}/#{CHANNEL}?retry=1&wait=0")
    with mock.patch("apprise.dispatch.time.sleep"):
        assert apobj.notify(body="body")

    assert mock_post.call_count == 2
    first = loads(mock_post.call_args_list[0][1]["data"])["id"]
    second = loads(mock_post.call_args_list[1][1]["data"])["id"]
    assert first == second


@mock.patch("requests.get")
@mock.patch("requests.post")
def test_plugin_tdcomms_attachments(mock_post, mock_get):
    """Files are uploaded once per workspace and added to each message."""

    mock_get.return_value = _mk_resp({"id": CHANNEL, "workspace_id": 12345})
    mock_post.return_value = _mk_resp(OK_REPLY)

    path = os.path.join(TEST_VAR_DIR, "apprise-test.gif")
    attach = AppriseAttachment(path)

    obj = Apprise.instantiate(f"tdcomms://{TOKEN}/#{CHANNEL}/+{THREAD}")
    assert obj.notify(body="body", attach=attach)

    # Each target looked up its workspace once
    assert mock_get.call_count == 2
    paths = sorted(urlparse(c[0][0]).path for c in mock_get.call_args_list)
    assert paths == [
        "/api/v1.0/channels/getone",
        "/api/v1.0/threads/getone",
    ]

    # Both targets share a workspace, so the file was uploaded once
    uploads = [
        c
        for c in mock_post.call_args_list
        if c[0][0].endswith("attachments/upload")
    ]
    assert len(uploads) == 1
    assert uploads[0][1]["data"]["workspace_id"] == 12345
    assert uploads[0][1]["data"]["file_name"] == "apprise-test.gif"
    assert uploads[0][1]["data"]["file_size"] == os.path.getsize(path)
    assert uploads[0][1]["data"]["underlying_type"] == "image/gif"
    assert len(_decode(uploads[0][1]["data"]["attachment_id"])) == 16
    assert "Content-Type" not in uploads[0][1]["headers"]
    assert uploads[0][1]["files"]["file"][0] == "apprise-test.gif"

    # Each message lists the uploaded file
    posts = [
        loads(c[1]["data"])
        for c in mock_post.call_args_list
        if not c[0][0].endswith("attachments/upload")
    ]
    assert len(posts) == 2
    for payload in posts:
        assert payload["attachments"] == [OK_REPLY]

    # The workspace is remembered, so a second message skips the lookup
    mock_get.reset_mock()
    assert obj.notify(body="body", attach=attach)
    assert mock_get.call_count == 0

    # An attachment without a name still gets one
    mock_post.reset_mock()
    with mock.patch(
        "apprise.attachment.base.AttachBase.name",
        new_callable=mock.PropertyMock,
        return_value=None,
    ):
        assert obj.notify(body="body", attach=attach)

    uploads = [
        c
        for c in mock_post.call_args_list
        if c[0][0].endswith("attachments/upload")
    ]
    assert uploads[0][1]["data"]["file_name"] == "file001.dat"


@mock.patch("requests.get")
@mock.patch("requests.post")
def test_plugin_tdcomms_attachment_errors(mock_post, mock_get):
    """A file that can not be read or uploaded fails the message."""

    path = os.path.join(TEST_VAR_DIR, "apprise-test.gif")
    attach = AppriseAttachment(path)

    # The workspace lookup fails
    mock_get.return_value = _mk_resp({}, requests.codes.not_found)
    mock_post.return_value = _mk_resp(OK_REPLY)
    obj = Apprise.instantiate(f"tdcomms://{TOKEN}/#{CHANNEL}")
    assert not obj.notify(body="body", attach=attach)
    assert mock_post.call_count == 0

    # The workspace lookup answers without a workspace
    mock_get.return_value = _mk_resp({"id": CHANNEL})
    obj = Apprise.instantiate(f"tdcomms://{TOKEN}/#{CHANNEL}")
    assert not obj.notify(body="body", attach=attach)
    assert mock_post.call_count == 0

    # From here on the workspace lookup works
    mock_get.return_value = _mk_resp({"id": CHANNEL, "workspace_id": 1})

    # The file can not be found
    obj = Apprise.instantiate(f"tdcomms://{TOKEN}/#{CHANNEL}")
    with mock.patch("os.path.isfile", return_value=False):
        assert not obj.notify(body="body", attach=attach)
    assert mock_post.call_count == 0

    # The file can not be opened
    obj = Apprise.instantiate(f"tdcomms://{TOKEN}/#{CHANNEL}")
    with mock.patch("builtins.open", side_effect=OSError()):
        assert not obj.notify(body="body", attach=attach)
    assert mock_post.call_count == 0

    # The upload is refused, so the message is never posted
    mock_post.return_value = _mk_resp({}, requests.codes.forbidden)
    obj = Apprise.instantiate(f"tdcomms://{TOKEN}/#{CHANNEL}")
    assert not obj.notify(body="body", attach=attach)
    assert mock_post.call_count == 1

    # The upload answers without an attachment
    mock_post.reset_mock()
    mock_post.return_value = _mk_resp({"id": CHANNEL})
    obj = Apprise.instantiate(f"tdcomms://{TOKEN}/#{CHANNEL}")
    assert not obj.notify(body="body", attach=attach)
    assert mock_post.call_count == 1


@mock.patch("requests.get")
@mock.patch("requests.post")
def test_plugin_tdcomms_attach_workspaces(mock_post, mock_get):
    """Files are uploaded again for a target in another workspace."""

    def _lookup(url, **kwargs):
        """Put the channel and the thread in different workspaces."""
        # Each kind of lookup answers with its own workspace
        workspace = 1 if "/channels/" in url else 2
        return _mk_resp({"id": CHANNEL, "workspace_id": workspace})

    mock_get.side_effect = _lookup
    mock_post.return_value = _mk_resp(OK_REPLY)

    attach = AppriseAttachment(os.path.join(TEST_VAR_DIR, "apprise-test.gif"))
    obj = Apprise.instantiate(f"tdcomms://{TOKEN}/#{CHANNEL}/+{THREAD}")
    assert obj.notify(body="body", attach=attach)

    # One upload went to each workspace
    uploads = sorted(
        c[1]["data"]["workspace_id"]
        for c in mock_post.call_args_list
        if c[0][0].endswith("attachments/upload")
    )
    assert uploads == [1, 2]

    # Both messages were still posted
    assert mock_post.call_count == 4


@mock.patch("requests.get")
@mock.patch("requests.post")
def test_plugin_tdcomms_attach_failed_once(mock_post, mock_get):
    """A failed upload is not tried again for each target in a workspace."""

    # Every target lives in the same workspace, and the upload is refused
    mock_get.return_value = _mk_resp({"id": CHANNEL, "workspace_id": 1})
    mock_post.return_value = _mk_resp({}, requests.codes.forbidden)

    attach = AppriseAttachment(os.path.join(TEST_VAR_DIR, "apprise-test.gif"))
    obj = Apprise.instantiate(
        f"tdcomms://{TOKEN}/#{CHANNEL}/#{CHANNEL2}/+{THREAD}"
    )
    assert not obj.notify(body="body", attach=attach)

    # Only one upload was tried and no message was posted
    assert mock_post.call_count == 1
    assert mock_post.call_args[0][0].endswith("attachments/upload")


@mock.patch("requests.get")
@mock.patch("requests.post")
def test_plugin_tdcomms_attach_retry(mock_post, mock_get):
    """A retry uploads the files again and reuses the message ID."""

    mock_get.return_value = _mk_resp({"id": CHANNEL, "workspace_id": 1})

    # The upload works, the post fails, then both work on the retry
    mock_post.side_effect = [
        _mk_resp(OK_REPLY),
        _mk_resp({}, requests.codes.internal_server_error),
        _mk_resp(OK_REPLY),
        _mk_resp(OK_REPLY),
    ]

    attach = AppriseAttachment(os.path.join(TEST_VAR_DIR, "apprise-test.gif"))
    apobj = Apprise()
    assert apobj.add(f"tdcomms://{TOKEN}/#{CHANNEL}?retry=1&wait=0")
    with mock.patch("apprise.dispatch.time.sleep"):
        assert apobj.notify(body="body", attach=attach)

    # The workspace is looked up once and remembered for the retry
    assert mock_get.call_count == 1

    # Upload, failed post, upload again, then the post that went through
    paths = [
        urlparse(c[0][0]).path.rsplit("/", 2)[-2]
        for c in mock_post.call_args_list
    ]
    assert paths == ["attachments", "threads", "attachments", "threads"]

    # Both posts carry the same message ID and list the file
    first = loads(mock_post.call_args_list[1][1]["data"])
    second = loads(mock_post.call_args_list[3][1]["data"])
    assert first["id"] == second["id"]
    assert second["attachments"] == [OK_REPLY]
