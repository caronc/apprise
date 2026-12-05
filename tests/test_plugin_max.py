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

from apprise import Apprise, AppriseAttachment, NotifyFormat
from apprise.exception import AppriseImproperlyConfigured
from apprise.plugins.max import NotifyMax

logging.disable(logging.CRITICAL)

# Attachment Directory
TEST_VAR_DIR = os.path.join(os.path.dirname(__file__), "var")

# A MAX bot token
TOKEN = "f9LHoLHoLHo-zUMQzUMzUMQ_1Ev1Ev1EvX-0lA0lA_mB-8tfvC"

# A group chat (negative) and a dialog chat (positive)
GROUP = "-70801090403050"
DIALOG = "182182182"

# A user ID
USER = "123123123"

# A successful message response
OK_RESPONSE = {"message": {"body": {"mid": "mid.1", "text": "test"}}}

# Where MAX tells us to upload our files
UPLOAD_URL = "https://iu.oneme.ru/upload?photoIds=abc"

# One response that satisfies every call: a message, an upload address
# and the upload itself
ANY_RESPONSE = dict(OK_RESPONSE, url=UPLOAD_URL, token="FILE-TOKEN")

# Our Testing URLs
apprise_url_tests = (
    (
        "max://",
        {
            # No bot token specified
            "instance": TypeError,
        },
    ),
    (
        "max://%20/-1",
        {
            # An invalid bot token
            "instance": TypeError,
        },
    ),
    (
        "max://bad!token/-1",
        {
            # A bot token with characters MAX never uses
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        f"max://{TOKEN}/{GROUP}?v=3",
        {
            # An unknown API version
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        f"max://{TOKEN}/{GROUP}",
        {
            # A group chat
            "instance": NotifyMax,
            "requests_response_text": ANY_RESPONSE,
            # Our expected url(privacy=True) startswith() response
            "privacy_url": f"max://f...C/{GROUP}",
        },
    ),
    (
        f"max://{TOKEN}/{GROUP}/{DIALOG}/@{USER}?v=2&silent=yes&preview=no",
        {
            # Chats and a user on the newer API host
            "instance": NotifyMax,
            "requests_response_text": ANY_RESPONSE,
            "privacy_url": f"max://f...C/{GROUP}/{DIALOG}/@{USER}",
        },
    ),
    (
        f"max://{TOKEN}?to={GROUP},@{USER}&version=2",
        {
            # Targets given with ?to=
            "instance": NotifyMax,
            "requests_response_text": ANY_RESPONSE,
            "privacy_url": f"max://f...C/{GROUP}/@{USER}",
        },
    ),
    (
        f"max://{TOKEN}/{GROUP}/abc/@xyz",
        {
            # Invalid targets are dropped; the good one still works
            "instance": NotifyMax,
            "requests_response_text": ANY_RESPONSE,
            "privacy_url": f"max://f...C/{GROUP}/@xyz/abc",
        },
    ),
    (
        f"max://{TOKEN}/abc",
        {
            # Nobody valid to send to
            "instance": NotifyMax,
            "notify_response": False,
        },
    ),
    (
        f"max://{TOKEN}/{GROUP}",
        {
            # MAX refused the message
            "instance": NotifyMax,
            "requests_response_text": {
                "code": "chat.denied",
                "message": "chat.denied",
            },
            "requests_response_code": 403,
            "notify_response": False,
        },
    ),
    (
        f"max://{TOKEN}/{GROUP}",
        {
            # A bad status code
            "instance": NotifyMax,
            "requests_response_text": ANY_RESPONSE,
            "response": False,
            "requests_response_code": 999,
        },
    ),
    (
        f"max://{TOKEN}/{GROUP}",
        {
            # Throws a series of i/o exceptions with this flag
            # is set and tests that we gracefully handle them
            "instance": NotifyMax,
            "requests_response_text": ANY_RESPONSE,
            "test_requests_exceptions": True,
        },
    ),
)


def _resp(content, code=requests.codes.ok):
    """Build a mocked MAX response."""
    r = mock.Mock()
    r.status_code = code
    r.content = (
        content if isinstance(content, bytes) else json.dumps(content).encode()
    )
    return r


def _sent():
    """A successful message response."""
    return _resp(OK_RESPONSE)


def _not_ready():
    """MAX is still processing an uploaded file."""
    return _resp(
        {
            "code": "attachment.not.ready",
            "message": "Key: errors.process.attachment.file.not.processed",
        },
        400,
    )


def _upload_url(token=None):
    """Where MAX tells us to upload a file."""
    content = {"url": UPLOAD_URL}
    if token:
        content["token"] = token
    return _resp(content)


def _photo(token="IMG-TOKEN"):
    """An image upload response."""
    return _resp({"photos": {"abc": {"token": token}}})


def _payload(call):
    """The JSON payload of a mocked call."""
    return json.loads(call[1]["data"])


def test_plugin_max_urls():
    """NotifyMax() Apprise URLs."""

    # Run our general tests
    AppriseURLTester(tests=apprise_url_tests).run_all()


@mock.patch("requests.post")
def test_plugin_max_send(mock_post):
    """Messages go to chats and users on the right host."""
    mock_post.return_value = _sent()

    obj = Apprise.instantiate(f"max://{TOKEN}/{GROUP}/@{USER}")
    assert isinstance(obj, NotifyMax)
    assert len(obj) == 2
    assert obj.notify(title="title", body="body") is True
    assert mock_post.call_count == 2

    # Our group chat
    call = mock_post.call_args_list[0]
    assert call[0][0] == "https://platform-api.max.ru/messages"
    assert call[1]["params"] == {"chat_id": GROUP}
    assert call[1]["headers"]["Authorization"] == TOKEN
    assert _payload(call) == {"text": "title\r\nbody"}

    # Our user
    call = mock_post.call_args_list[1]
    assert call[1]["params"] == {"user_id": USER}

    # The newer API host, without a sound or a link preview
    mock_post.reset_mock()
    obj = Apprise.instantiate(
        f"max://{TOKEN}/{DIALOG}?v=2&silent=yes&preview=no"
    )
    assert obj.notify(body="body") is True
    call = mock_post.call_args_list[0]
    assert call[0][0] == "https://platform-api2.max.ru/messages"
    assert call[1]["params"] == {
        "chat_id": DIALOG,
        "disable_link_preview": "true",
    }
    assert _payload(call) == {"text": "body", "notify": False}

    # The version may also be given directly
    obj = NotifyMax(token=TOKEN, targets=GROUP, version=" 2 ")
    assert obj.version == "2"


@mock.patch("requests.post")
def test_plugin_max_formats(mock_post):
    """Each input format is sent the way MAX reads it."""
    mock_post.return_value = _sent()

    def sent_format(url, body_format=None):
        """Send a message and return the format MAX was told about."""
        mock_post.reset_mock()
        aobj = Apprise()
        assert aobj.add(url)
        assert aobj.notify(body="**hi**", body_format=body_format)
        return _payload(mock_post.call_args_list[0]).get("format")

    url = f"max://{TOKEN}/{GROUP}"

    # Each format we declared is used as it arrives
    assert sent_format(url, NotifyFormat.TEXT) is None
    assert sent_format(url, NotifyFormat.MARKDOWN) == "markdown"
    assert sent_format(url, NotifyFormat.HTML) == "html"

    # A ?format= override beats the input format
    assert sent_format(f"{url}?format=html", NotifyFormat.MARKDOWN) == "html"

    # No declared format is sent as plain text
    mock_post.reset_mock()
    obj = Apprise.instantiate(url)
    assert obj.notify(body="**hi**") is True
    assert _payload(mock_post.call_args_list[0]) == {"text": "**hi**"}


@mock.patch("requests.post")
def test_plugin_max_send_errors(mock_post):
    """Failed sends are reported, whatever MAX answers with."""
    obj = Apprise.instantiate(f"max://{TOKEN}/{GROUP}")

    # MAX explains the problem itself
    mock_post.return_value = _resp(
        {"code": "not.found", "message": "Chat not found"}, 404
    )
    assert obj.notify(body="body") is False

    # A status code we have our own explanation for
    mock_post.return_value = _resp(b"", 401)
    assert obj.notify(body="body") is False

    # A response that is not a JSON object
    mock_post.return_value = _resp([1, 2], 500)
    assert obj.notify(body="body") is False

    # A 200 response that still reports a failure
    mock_post.return_value = _resp({"success": False, "message": "nope"})
    assert obj.notify(body="body") is False

    # A non-JSON 200 response is still a success
    mock_post.return_value = _resp(b"<html/>")
    assert obj.notify(body="body") is True


@mock.patch("requests.post")
def test_plugin_max_attachments(mock_post, tmp_path):
    """Each file is uploaded once and sent to every chat."""
    mock_post.side_effect = [
        # Our text reaches both chats
        _sent(),
        _sent(),
        # Our image is uploaded and sent
        _upload_url(),
        _photo(),
        _sent(),
        _sent(),
        # Our video uses the token given with its upload address
        _upload_url(token="VIDEO-TOKEN"),
        _resp(b"<retval>1</retval>"),
        _sent(),
        _sent(),
    ]
    paths = [
        os.path.join(TEST_VAR_DIR, "apprise-test.png"),
        os.path.join(TEST_VAR_DIR, "apprise-test.mp4"),
    ]

    obj = Apprise.instantiate(f"max://{TOKEN}/{GROUP}/@{USER}?silent=yes")
    assert obj.notify(body="test", attach=AppriseAttachment(paths)) is True
    calls = mock_post.call_args_list

    # The image upload address
    assert calls[2][0][0] == "https://platform-api.max.ru/uploads"
    assert calls[2][1]["params"] == {"type": "image"}
    assert calls[2][1]["data"] is None

    # The file itself goes to the upload server without our bot token
    assert calls[3][0][0] == UPLOAD_URL
    assert "Authorization" not in calls[3][1]["headers"]
    name, _, mimetype = calls[3][1]["files"]["data"]
    assert (name, mimetype) == ("apprise-test.png", "image/png")

    # Both chats receive the same upload
    for call in (calls[4], calls[5]):
        assert _payload(call) == {
            "attachments": [
                {"type": "image", "payload": {"token": "IMG-TOKEN"}}
            ],
            "notify": False,
        }

    assert calls[6][1]["params"] == {"type": "video"}
    assert _payload(calls[8])["attachments"] == [
        {"type": "video", "payload": {"token": "VIDEO-TOKEN"}}
    ]

    # A file and an audio clip, sent without any text
    mock_post.reset_mock()
    mock_post.side_effect = [
        _upload_url(),
        _resp({"fileId": 1, "token": "FILE-TOKEN"}),
        _sent(),
        _upload_url(token="AUDIO-TOKEN"),
        _resp(b"<retval>1</retval>"),
        _sent(),
    ]
    audio = tmp_path / "apprise-test.mp3"
    audio.write_bytes(b"ID3")
    attach = AppriseAttachment(
        [os.path.join(TEST_VAR_DIR, "apprise-archive.zip"), str(audio)]
    )
    obj = Apprise.instantiate(f"max://{TOKEN}/{GROUP}")
    assert obj.notify(body="", attach=attach) is True

    calls = mock_post.call_args_list
    assert calls[0][1]["params"] == {"type": "file"}
    assert _payload(calls[2])["attachments"] == [
        {"type": "file", "payload": {"token": "FILE-TOKEN"}}
    ]
    assert calls[3][1]["params"] == {"type": "audio"}
    assert _payload(calls[5])["attachments"] == [
        {"type": "audio", "payload": {"token": "AUDIO-TOKEN"}}
    ]


@mock.patch("requests.post")
def test_plugin_max_attach_errors(mock_post):
    """A file that cannot be uploaded fails the notification."""
    path = os.path.join(TEST_VAR_DIR, "apprise-test.png")
    obj = Apprise.instantiate(f"max://{TOKEN}/{GROUP}")

    # An inaccessible file is never uploaded, and the text is not sent
    with mock.patch("os.path.isfile", return_value=False):
        assert obj.notify(body="test", attach=AppriseAttachment(path)) is False
    assert mock_post.call_count == 0

    # MAX gives us nowhere to upload to
    for response in (_resp({}), _resp({"code": "x"}, 500)):
        mock_post.reset_mock()
        mock_post.side_effect = [response]
        assert obj.notify(body="", attach=AppriseAttachment(path)) is False
        assert mock_post.call_count == 1

    # The upload server refuses the file, or cannot be reached
    for response in (_resp(b"", 500), requests.RequestException("boom")):
        mock_post.reset_mock()
        mock_post.side_effect = [_upload_url(), response]
        assert obj.notify(body="", attach=AppriseAttachment(path)) is False
        assert mock_post.call_count == 2

    # The file cannot be read
    mock_post.reset_mock()
    mock_post.side_effect = [_upload_url()]
    with mock.patch("builtins.open", side_effect=OSError):
        assert obj.notify(body="", attach=AppriseAttachment(path)) is False
    assert mock_post.call_count == 1

    # The upload did not hand back a token
    for response in (
        _resp({}),
        _resp([1]),
        _resp({"photos": {"abc": "x", "def": {}}}),
    ):
        mock_post.reset_mock()
        mock_post.side_effect = [_upload_url(), response]
        assert obj.notify(body="", attach=AppriseAttachment(path)) is False

    # A refused text message is not followed by its files
    mock_post.reset_mock()
    mock_post.side_effect = [_resp({}, 500)]
    assert obj.notify(body="test", attach=AppriseAttachment(path)) is False
    assert mock_post.call_count == 1


@mock.patch("requests.post")
def test_plugin_max_attach_not_ready(mock_post):
    """A file MAX is still processing is sent again after a pause."""
    path = os.path.join(TEST_VAR_DIR, "apprise-test.png")
    obj = Apprise.instantiate(f"max://{TOKEN}/{GROUP}")

    # Ready on the third try
    mock_post.side_effect = [
        _upload_url(),
        _photo(),
        _not_ready(),
        _not_ready(),
        _sent(),
    ]
    with mock.patch.object(obj, "throttle") as mock_throttle:
        assert obj.notify(body="", attach=AppriseAttachment(path)) is True
    assert mock_throttle.call_args_list == [
        mock.call(),
        mock.call(wait=1),
        mock.call(),
        mock.call(wait=2),
        mock.call(),
    ]

    # Never ready
    mock_post.reset_mock()
    mock_post.side_effect = [_upload_url(), _photo()] + [_not_ready()] * 3
    assert obj.notify(body="", attach=AppriseAttachment(path)) is False
    assert mock_post.call_count == 5

    # Any other error is not tried again
    mock_post.reset_mock()
    mock_post.side_effect = [
        _upload_url(),
        _photo(),
        _not_ready(),
        _resp({"code": "chat.denied"}, 403),
    ]
    assert obj.notify(body="", attach=AppriseAttachment(path)) is False
    assert mock_post.call_count == 4


@mock.patch("requests.post")
def test_plugin_max_attach_blocked_chat(mock_post):
    """A chat whose file failed gets no later files; others still do."""
    mock_post.side_effect = [
        # Our text reaches both chats
        _sent(),
        _sent(),
        # The first file fails for the group, but reaches the user
        _upload_url(),
        _photo(),
        _resp({}, 500),
        _sent(),
        # The second file only goes to the user
        _upload_url(),
        _photo(),
        _sent(),
    ]
    paths = [
        os.path.join(TEST_VAR_DIR, "apprise-test.jpeg"),
        os.path.join(TEST_VAR_DIR, "apprise-test.png"),
    ]

    obj = Apprise.instantiate(f"max://{TOKEN}/{GROUP}/@{USER}")
    assert obj.notify(body="test", attach=AppriseAttachment(paths)) is False

    sent = [
        c[1]["params"]
        for c in mock_post.call_args_list
        if urlparse(c[0][0]).path == "/messages"
    ]
    assert sent == [
        {"chat_id": GROUP},
        {"user_id": USER},
        {"chat_id": GROUP},
        {"user_id": USER},
        {"user_id": USER},
    ]

    # Once every chat is blocked, nothing more is uploaded
    mock_post.reset_mock()
    mock_post.side_effect = [_resp({}, 500)]
    obj = Apprise.instantiate(f"max://{TOKEN}/{GROUP}")
    assert obj.notify(body="test", attach=AppriseAttachment(paths)) is False
    assert mock_post.call_count == 1


@mock.patch("requests.post")
def test_plugin_max_retry_skips_delivered(mock_post):
    """A retry sends only what failed, not the text again."""
    mock_post.side_effect = [
        _sent(),
        _upload_url(),
        _photo(),
        _resp({}, 500),
        _upload_url(),
        _photo(),
        _sent(),
    ]

    aobj = Apprise()
    assert aobj.add(f"max://{TOKEN}/{GROUP}?retry=1&wait=0")
    with mock.patch("apprise.apprise.time.sleep"):
        assert bool(
            aobj.notify(
                body="test",
                attach=os.path.join(TEST_VAR_DIR, "apprise-test.png"),
            )
        )

    paths = [urlparse(c[0][0]).path for c in mock_post.call_args_list]
    assert paths == [
        "/messages",
        "/uploads",
        "/upload",
        "/messages",
        "/uploads",
        "/upload",
        "/messages",
    ]


def test_plugin_max_targets():
    """Chats, users and refused targets are told apart."""
    obj = NotifyMax(
        token=TOKEN, targets=[GROUP, DIALOG, f"@{USER}", "@-1", "abc", "1.5"]
    )
    assert obj.targets == [GROUP, DIALOG, f"@{USER}"]
    assert obj.invalid_targets == ["1.5", "@-1", "abc"]

    # A bad token or version is refused
    with pytest.raises(AppriseImproperlyConfigured) as exc:
        NotifyMax(token="bad token", targets=GROUP)
    assert "bad token" not in str(exc.value)

    with pytest.raises(AppriseImproperlyConfigured):
        NotifyMax(token=TOKEN, targets=GROUP, version="v2")


def test_plugin_max_round_trip():
    """url() and parse_url() agree, refused targets included."""

    obj = Apprise.instantiate(
        f"max://{TOKEN}/{GROUP}/abc/@{USER}?v=2&silent=yes&preview=no"
        f"&to={DIALOG}"
    )
    assert isinstance(obj, NotifyMax)
    assert obj.targets == [GROUP, DIALOG, f"@{USER}"]
    assert obj.invalid_targets == ["abc"]

    # Our token is hidden in a privacy URL
    assert TOKEN not in obj.url(privacy=True)

    obj2 = Apprise.instantiate(obj.url())
    assert isinstance(obj2, NotifyMax)
    assert obj2.url_identifier == obj.url_identifier
    assert obj2.targets == obj.targets
    assert obj2.invalid_targets == obj.invalid_targets
    assert obj2.version == "2"
    assert "v=2" in obj.url()
    assert obj2.silent is True
    assert obj2.preview is False
    assert obj2.url() == obj.url()

    # Our defaults survive a round trip too
    obj = Apprise.instantiate(f"max://{TOKEN}/{GROUP}")
    assert obj.version == "1"
    assert obj.silent is False
    assert obj.preview is True
    assert "v=" not in obj.url()
    assert Apprise.instantiate(obj.url()).url() == obj.url()

    # The identifier ignores the targets and the version
    assert (
        obj.url_identifier
        == Apprise.instantiate(f"max://{TOKEN}/@{USER}?v=2").url_identifier
    )
