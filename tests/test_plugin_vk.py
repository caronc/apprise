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

import json
import logging
import os
from unittest import mock
from urllib.parse import urlparse

from helpers import AppriseURLTester
import pytest
import requests

from apprise import Apprise, AppriseAttachment
from apprise.exception import AppriseImproperlyConfigured
from apprise.plugins.vk import NotifyVK

logging.disable(logging.CRITICAL)

# Attachment Directory
TEST_VAR_DIR = os.path.join(os.path.dirname(__file__), "var")

# A VK community access token
TOKEN = "vk1.a.AbCdEf_GhIjKl-MnOpQrStUvWxYz0123456789"

# A person and a group chat (2000000000 plus the chat number)
USER = "123456"
CHAT = "2000000001"

# The signature VK adds to a picture's upload address
UPLOAD_QUERY = "act=do_add&gid=218252175&hash=2e60ee02a7dd&rhash=eda561bac9"

# Where VK tells us to upload pictures and documents
PHOTO_URL = f"https://pu.vk.com/upload/photo?{UPLOAD_QUERY}"
DOC_URL = "https://pu.vk.com/upload/doc"

# What VK answers each call with when all goes well
RESPONSES = {
    "/method/messages.send": {"response": 1},
    "/method/photos.getMessagesUploadServer": {
        "response": {"upload_url": PHOTO_URL}
    },
    "/method/docs.getMessagesUploadServer": {
        "response": {"upload_url": DOC_URL}
    },
    "/upload/photo": {"server": 7, "photo": '[{"photo":"x"}]', "hash": "h"},
    "/upload/doc": {"file": "FILE"},
    "/method/photos.saveMessagesPhoto": {
        "response": [{"id": 2, "owner_id": -9, "access_key": "KEY"}]
    },
    "/method/docs.save": {
        "response": {"type": "doc", "doc": {"id": 3, "owner_id": -9}}
    },
}

# One response that satisfies every call: a message, an upload address,
# the upload itself and saving it
ANY_RESPONSE = {
    "response": {
        "upload_url": PHOTO_URL,
        "doc": {"id": 3, "owner_id": -9},
    },
    "server": 7,
    "photo": '[{"photo":"x"}]',
    "hash": "h",
    "file": "FILE",
}

# Our Testing URLs
apprise_url_tests = (
    (
        "vk://",
        {
            # No access token specified
            "instance": TypeError,
        },
    ),
    (
        "vk://%20/123",
        {
            # An empty access token
            "instance": TypeError,
        },
    ),
    (
        "vk://bad!token/123",
        {
            # An access token with characters VK never uses
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        f"vk://{TOKEN}/{USER}",
        {
            # A person
            "instance": NotifyVK,
            "requests_response_text": ANY_RESPONSE,
            # Our expected url(privacy=True) startswith() response
            "privacy_url": f"vk://v...9/{USER}",
        },
    ),
    (
        f"vk://{TOKEN}/{USER}/{CHAT}?preview=no",
        {
            # A person and a group chat, without link previews
            "instance": NotifyVK,
            "requests_response_text": ANY_RESPONSE,
            "privacy_url": f"vk://v...9/{USER}/{CHAT}",
        },
    ),
    (
        f"vk://{TOKEN}?to={USER},{CHAT}",
        {
            # Targets given with ?to=
            "instance": NotifyVK,
            "requests_response_text": ANY_RESPONSE,
            "privacy_url": f"vk://v...9/{USER}/{CHAT}",
        },
    ),
    (
        f"vk://{TOKEN}/{USER}/abc",
        {
            # Invalid targets are dropped; the good one still works
            "instance": NotifyVK,
            "requests_response_text": ANY_RESPONSE,
            "privacy_url": f"vk://v...9/{USER}/abc",
        },
    ),
    (
        f"vk://{TOKEN}/abc",
        {
            # Nobody valid to send to
            "instance": NotifyVK,
            "notify_response": False,
        },
    ),
    (
        f"vk://{TOKEN}/{USER}",
        {
            # VK refused the message
            "instance": NotifyVK,
            "requests_response_text": {
                "error": {
                    "error_code": 901,
                    "error_msg": "Can't send messages for users without "
                    "permission",
                }
            },
            "notify_response": False,
        },
    ),
    (
        f"vk://{TOKEN}/{USER}",
        {
            # A bad status code
            "instance": NotifyVK,
            "requests_response_text": ANY_RESPONSE,
            "response": False,
            "requests_response_code": 999,
        },
    ),
    (
        f"vk://{TOKEN}/{USER}",
        {
            # Throws a series of i/o exceptions with this flag
            # is set and tests that we gracefully handle them
            "instance": NotifyVK,
            "requests_response_text": ANY_RESPONSE,
            "test_requests_exceptions": True,
        },
    ),
)


def _resp(content, code=requests.codes.ok):
    """Build a mocked VK response."""
    r = mock.Mock()
    r.status_code = code
    r.content = (
        content if isinstance(content, bytes) else json.dumps(content).encode()
    )
    return r


def _router(changes=None):
    """Answer each call by its path, with ``changes`` replacing answers.

    - A change may be a response, an exception or JSON content.
    """
    answers = dict(RESPONSES, **(changes or {}))

    def answer(url, *args, **kwargs):
        reply = answers[urlparse(url).path]
        if isinstance(reply, Exception):
            raise reply

        return reply if isinstance(reply, mock.Mock) else _resp(reply)

    return answer


def _calls(mock_post, path):
    """The calls made to one path."""
    return [
        c for c in mock_post.call_args_list if urlparse(c[0][0]).path == path
    ]


def test_plugin_vk_urls():
    """NotifyVK() Apprise URLs."""

    # Run our general tests
    AppriseURLTester(tests=apprise_url_tests).run_all()


@mock.patch("requests.post")
def test_plugin_vk_send(mock_post):
    """Messages go to each person and chat."""
    mock_post.side_effect = _router()

    obj = Apprise.instantiate(f"vk://{TOKEN}/{USER}/{CHAT}")
    assert isinstance(obj, NotifyVK)
    assert len(obj) == 2
    assert obj.notify(title="title", body="body") is True
    assert mock_post.call_count == 2

    # Our person
    call = mock_post.call_args_list[0]
    assert call[0][0] == "https://api.vk.ru/method/messages.send"
    assert call[1]["headers"]["Authorization"] == f"Bearer {TOKEN}"

    # The token is never part of the form we send
    data = call[1]["data"]
    assert TOKEN not in data.values()
    assert 1 <= data.pop("random_id") < 2**31
    assert data == {
        "peer_id": USER,
        "message": "title\r\nbody",
        "v": "5.199",
    }

    # Our group chat
    assert mock_post.call_args_list[1][1]["data"]["peer_id"] == CHAT

    # Without a link preview
    mock_post.reset_mock()
    obj = Apprise.instantiate(f"vk://{TOKEN}/{USER}?preview=no")
    assert obj.notify(body="body") is True
    assert mock_post.call_args_list[0][1]["data"]["dont_parse_links"] == 1


@mock.patch("requests.post")
def test_plugin_vk_body_maxlen(mock_post):
    """A message of up to 9000 characters goes out in one piece."""
    mock_post.side_effect = _router()
    obj = Apprise.instantiate(f"vk://{TOKEN}/{USER}?overflow=split")

    # Right at the limit
    assert obj.notify(body="a" * 9000) is True
    assert mock_post.call_count == 1
    assert len(mock_post.call_args[1]["data"]["message"]) == 9000

    # One character past it
    mock_post.reset_mock()
    assert obj.notify(body="a" * 9001) is True
    assert mock_post.call_count == 2


@mock.patch("requests.post")
def test_plugin_vk_send_errors(mock_post):
    """Failed sends are reported, whatever VK answers with."""
    obj = Apprise.instantiate(f"vk://{TOKEN}/{USER}")

    for response in (
        # VK explains the problem itself
        _resp({"error": {"error_code": 5, "error_msg": "Auth failed"}}),
        # An error that is not an object
        _resp({"error": "nope"}),
        # A 200 response without a result
        _resp({}),
        # A response that is not a JSON object
        _resp([1, 2], 500),
        _resp(b"<html/>", 502),
    ):
        mock_post.reset_mock()
        mock_post.side_effect = None
        mock_post.return_value = response
        assert obj.notify(body="body") is False
        assert mock_post.call_count == 1


@mock.patch("requests.post")
def test_plugin_vk_attachments(mock_post):
    """Files are uploaded for each chat and sent with the text."""
    mock_post.side_effect = _router()
    paths = [
        os.path.join(TEST_VAR_DIR, "apprise-test.png"),
        os.path.join(TEST_VAR_DIR, "apprise-archive.zip"),
    ]

    obj = Apprise.instantiate(f"vk://{TOKEN}/{USER}/{CHAT}")
    assert obj.notify(body="test", attach=AppriseAttachment(paths)) is True

    # Our picture's upload address is asked for each chat
    calls = _calls(mock_post, "/method/photos.getMessagesUploadServer")
    assert [c[1]["data"]["peer_id"] for c in calls] == [USER, CHAT]

    # The picture goes to the upload server without our access token
    call = _calls(mock_post, "/upload/photo")[0]
    assert "Authorization" not in call[1]["headers"]
    name, _, mimetype = call[1]["files"]["photo"]
    assert (name, mimetype) == ("apprise-test.png", "image/png")

    # And is then saved
    call = _calls(mock_post, "/method/photos.saveMessagesPhoto")[0]
    assert call[1]["data"] == {
        "photo": '[{"photo":"x"}]',
        "server": 7,
        "hash": "h",
        "v": "5.199",
    }

    # Any other file is uploaded as a document
    call = _calls(mock_post, "/method/docs.getMessagesUploadServer")[0]
    assert call[1]["data"]["type"] == "doc"
    call = _calls(mock_post, "/upload/doc")[0]
    name, _, _ = call[1]["files"]["file"]
    assert name == "apprise-archive.zip"
    call = _calls(mock_post, "/method/docs.save")[0]
    assert call[1]["data"]["file"] == "FILE"
    assert call[1]["data"]["title"] == "apprise-archive.zip"

    # Each chat gets one message holding the text and both files
    calls = _calls(mock_post, "/method/messages.send")
    assert len(calls) == 2
    for call in calls:
        assert call[1]["data"]["message"] == "test"
        assert call[1]["data"]["attachment"] == "photo-9_2_KEY,doc-9_3"

    # A GIF is a document, so VK keeps its animation
    mock_post.reset_mock()
    obj = Apprise.instantiate(f"vk://{TOKEN}/{USER}")
    gif = os.path.join(TEST_VAR_DIR, "apprise-test.gif")
    assert obj.notify(body="test", attach=AppriseAttachment(gif)) is True
    assert not _calls(mock_post, "/method/photos.getMessagesUploadServer")
    name, _, mimetype = _calls(mock_post, "/upload/doc")[0][1]["files"]["file"]
    assert (name, mimetype) == ("apprise-test.gif", "image/gif")


@mock.patch("requests.post")
def test_plugin_vk_attach_batches(mock_post):
    """More files than one message can carry go out in further messages."""
    mock_post.side_effect = _router()
    attach = AppriseAttachment(
        [os.path.join(TEST_VAR_DIR, "apprise-archive.zip")] * 11
    )

    obj = Apprise.instantiate(f"vk://{TOKEN}/{USER}")
    assert obj.notify(body="test", attach=attach) is True

    calls = _calls(mock_post, "/method/messages.send")
    assert len(calls) == 2

    # The text goes with the first ten files
    assert calls[0][1]["data"]["message"] == "test"
    assert calls[0][1]["data"]["attachment"] == ",".join(["doc-9_3"] * 10)

    # The last file follows on its own
    assert "message" not in calls[1][1]["data"]
    assert calls[1][1]["data"]["attachment"] == "doc-9_3"

    # Files can be sent without any text
    mock_post.reset_mock()
    assert obj.notify(body="", attach=attach[0].path) is True
    calls = _calls(mock_post, "/method/messages.send")
    assert "message" not in calls[0][1]["data"]


@mock.patch("requests.post")
def test_plugin_vk_attach_errors(mock_post):
    """A file that cannot be uploaded fails that chat's message."""
    path = os.path.join(TEST_VAR_DIR, "apprise-test.png")
    obj = Apprise.instantiate(f"vk://{TOKEN}/{USER}")

    # An inaccessible file is never uploaded, and the text is not sent
    with mock.patch("os.path.isfile", return_value=False):
        assert obj.notify(body="test", attach=AppriseAttachment(path)) is False
    assert mock_post.call_count == 0

    for changes in (
        # VK gives us nowhere to upload to
        {"/method/photos.getMessagesUploadServer": {"response": {}}},
        {"/method/photos.getMessagesUploadServer": {"response": [1]}},
        {
            "/method/photos.getMessagesUploadServer": {
                "response": {"upload_url": 1}
            }
        },
        {"/method/photos.getMessagesUploadServer": _resp({}, 500)},
        # The upload server refuses the file, or cannot be reached
        {"/upload/photo": _resp(b"", 500)},
        {"/upload/photo": requests.RequestException("boom")},
        # The upload server reports an error of its own
        {"/upload/photo": {"error": "ERR", "error_descr": "Bad file"}},
        {"/upload/photo": {"server": 7, "photo": "[]", "hash": "h"}},
        {"/upload/photo": [1]},
        # The upload was not saved
        {"/method/photos.saveMessagesPhoto": {"response": []}},
        {"/method/photos.saveMessagesPhoto": {"response": [{"id": 2}]}},
        {"/method/photos.saveMessagesPhoto": {"response": 1}},
        {"/method/photos.saveMessagesPhoto": _resp({}, 500)},
    ):
        mock_post.reset_mock()
        mock_post.side_effect = _router(changes)
        assert obj.notify(body="test", attach=AppriseAttachment(path)) is False
        assert not _calls(mock_post, "/method/messages.send")

    # A document the upload server answered with something unreadable
    mock_post.reset_mock()
    mock_post.side_effect = _router({"/upload/doc": _resp(b"<html/>")})
    attach = AppriseAttachment(
        os.path.join(TEST_VAR_DIR, "apprise-archive.zip")
    )
    assert obj.notify(body="test", attach=attach) is False

    # A document upload server that cannot be reached
    mock_post.reset_mock()
    mock_post.side_effect = _router(
        {"/upload/doc": requests.RequestException("boom")}
    )
    assert obj.notify(body="test", attach=attach) is False

    # A document that was not saved
    mock_post.reset_mock()
    mock_post.side_effect = _router(
        {"/method/docs.save": {"response": {"type": "graffiti"}}}
    )
    assert obj.notify(body="test", attach=attach) is False

    # The file cannot be read
    mock_post.reset_mock()
    mock_post.side_effect = _router()
    with mock.patch("builtins.open", side_effect=OSError):
        assert obj.notify(body="", attach=AppriseAttachment(path)) is False
    assert not _calls(mock_post, "/upload/photo")

    # A failed upload for one chat does not stop the next chat
    mock_post.reset_mock()
    mock_post.side_effect = [
        _resp({}, 500),
        *(
            _router()(u)
            for u in (
                "https://api.vk.ru/method/photos.getMessagesUploadServer",
                PHOTO_URL,
                "https://api.vk.ru/method/photos.saveMessagesPhoto",
                "https://api.vk.ru/method/messages.send",
            )
        ),
    ]
    obj = Apprise.instantiate(f"vk://{TOKEN}/{USER}/{CHAT}")
    assert obj.notify(body="", attach=AppriseAttachment(path)) is False
    assert len(_calls(mock_post, "/method/messages.send")) == 1


@mock.patch("requests.post")
def test_plugin_vk_upload_logs(mock_post, caplog):
    """The upload signature never reaches the logs."""
    path = os.path.join(TEST_VAR_DIR, "apprise-test.png")
    obj = Apprise.instantiate(f"vk://{TOKEN}/{USER}")

    logging.disable(logging.NOTSET)
    try:
        with caplog.at_level(logging.DEBUG, logger="apprise"):
            # A good upload
            mock_post.side_effect = _router()
            assert obj.notify(body="test", attach=AppriseAttachment(path))

            # An upload that fails with the address in its error, along
            # with one it was redirected to
            mock_post.side_effect = _router(
                {
                    "/upload/photo": requests.ConnectionError(
                        f"Max retries exceeded with url: {PHOTO_URL} "
                        "(redirected to '/c1/upload.php?hash=a%2Fb&rhash=SIG')"
                    )
                }
            )
            assert not obj.notify(body="test", attach=AppriseAttachment(path))

        # The upload server is still named, without its signature
        assert "pu.vk.com/upload/photo" in caplog.text
        assert "/c1/upload.php?..." in caplog.text
        assert "rhash" not in caplog.text
        assert "SIG" not in caplog.text
        assert UPLOAD_QUERY not in caplog.text

        # A failed address request is reported once
        caplog.clear()
        with caplog.at_level(logging.WARNING, logger="apprise"):
            mock_post.side_effect = _router(
                {"/method/photos.getMessagesUploadServer": _resp({}, 500)}
            )
            assert not obj.notify(body="test", attach=AppriseAttachment(path))

        assert len(caplog.records) == 1

    finally:
        logging.disable(logging.CRITICAL)


@mock.patch("requests.post")
def test_plugin_vk_retry_keeps_random_id(mock_post):
    """A retry reuses the random_id and skips what was delivered."""
    sent = _resp(RESPONSES["/method/messages.send"])
    mock_post.side_effect = [
        # The first chat gets its first message, but not the second
        *(
            _router()(u)
            for u in (
                [
                    "https://api.vk.ru/method/docs.getMessagesUploadServer",
                    DOC_URL,
                    "https://api.vk.ru/method/docs.save",
                ]
                * 10
            )
        ),
        sent,
        _router()("https://api.vk.ru/method/docs.getMessagesUploadServer"),
        _router()(DOC_URL),
        _router()("https://api.vk.ru/method/docs.save"),
        _resp({}, 500),
        # On the retry, only the second message is sent again
        _router()("https://api.vk.ru/method/docs.getMessagesUploadServer"),
        _router()(DOC_URL),
        _router()("https://api.vk.ru/method/docs.save"),
        sent,
    ]

    aobj = Apprise()
    assert aobj.add(f"vk://{TOKEN}/{USER}?retry=1&wait=0")
    with mock.patch("apprise.apprise.time.sleep"):
        assert bool(
            aobj.notify(
                body="test",
                attach=[os.path.join(TEST_VAR_DIR, "apprise-archive.zip")]
                * 11,
            )
        )

    calls = _calls(mock_post, "/method/messages.send")
    assert len(calls) == 3
    assert calls[0][1]["data"]["message"] == "test"

    # The message that failed is sent again with the same random_id
    assert "message" not in calls[1][1]["data"]
    assert calls[1][1]["data"]["random_id"] == calls[2][1]["data"]["random_id"]
    assert calls[0][1]["data"]["random_id"] != calls[1][1]["data"]["random_id"]


def test_plugin_vk_targets():
    """People, chats and refused targets are told apart."""
    obj = NotifyVK(token=TOKEN, targets=[USER, CHAT, "-1", "abc", "1.5"])
    assert obj.targets == ["-1", USER, CHAT]
    assert obj.invalid_targets == ["1.5", "abc"]

    # A bad token is refused without being repeated back
    with pytest.raises(AppriseImproperlyConfigured) as exc:
        NotifyVK(token="bad token", targets=USER)
    assert "bad token" not in str(exc.value)


def test_plugin_vk_round_trip():
    """url() and parse_url() agree, refused targets included."""

    obj = Apprise.instantiate(f"vk://{TOKEN}/{USER}/abc?preview=no&to={CHAT}")
    assert isinstance(obj, NotifyVK)
    assert obj.targets == [USER, CHAT]
    assert obj.invalid_targets == ["abc"]

    # Our token is hidden in a privacy URL
    assert TOKEN not in obj.url(privacy=True)

    obj2 = Apprise.instantiate(obj.url())
    assert isinstance(obj2, NotifyVK)
    assert obj2.token == TOKEN
    assert obj2.url_identifier == obj.url_identifier
    assert obj2.targets == obj.targets
    assert obj2.invalid_targets == obj.invalid_targets
    assert obj2.preview is False
    assert obj2.url() == obj.url()

    # Our defaults survive a round trip too
    obj = Apprise.instantiate(f"vk://{TOKEN}/{USER}")
    assert obj.preview is True
    assert Apprise.instantiate(obj.url()).url() == obj.url()

    # The identifier ignores the targets
    assert (
        obj.url_identifier
        == Apprise.instantiate(f"vk://{TOKEN}/{CHAT}").url_identifier
    )
