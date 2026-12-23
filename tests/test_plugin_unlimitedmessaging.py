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

from json import dumps, loads

# Disable logging for a cleaner testing output
import logging
import os
from unittest import mock

from helpers import AppriseURLTester
import pytest
import requests

from apprise import Apprise, AppriseAttachment, NotifyFormat, NotifyType
from apprise.exception import AppriseImproperlyConfigured
from apprise.plugins.unlimitedmessaging import NotifyUnlimitedMessaging

logging.disable(logging.CRITICAL)

# Attachment Directory
TEST_VAR_DIR = os.path.join(os.path.dirname(__file__), "var")

# What a successful upload of a file answers with
UPLOAD_OK = {
    "url": "https://api.unlimitedmessaging.app/media/abc",
    "mimeType": "image/gif",
    "filename": "apprise-test.gif",
}


# Our Testing URLs
apprise_url_tests = (
    (
        "umsg://",
        {
            # No token
            "instance": TypeError,
        },
    ),
    (
        "umsg://{}".format("a" * 10),
        {
            # A token but no target
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "umsg://{}/{}".format("b" * 10, "5" * 2),
        {
            # Only an invalid target, so nobody to notify
            "instance": NotifyUnlimitedMessaging,
            "notify_response": False,
        },
    ),
    (
        "umsg://{}/{}".format("c" * 10, "3" * 11),
        {
            "instance": NotifyUnlimitedMessaging,
            # Our expected url(privacy=True) startswith() response:
            "privacy_url": "umsg://c...c/33333333333",
            # Uploads answer with the link a message lists
            "requests_response_text": UPLOAD_OK,
        },
    ),
    (
        "unlimitedmessaging://{}/user@example.com/{}/abcd".format(
            "d" * 10, "4" * 11
        ),
        {
            # an email, a phone and a garbage entry (dropped)
            "instance": NotifyUnlimitedMessaging,
            "privacy_url": "umsg://d...d/user@example.com/44444444444/abcd",
            # Uploads answer with the link a message lists
            "requests_response_text": UPLOAD_OK,
        },
    ),
    (
        "umsg://acc_123@{}/{}".format("e" * 10, "4" * 11),
        {
            # The sending account given as the user
            "instance": NotifyUnlimitedMessaging,
            "privacy_url": "umsg://acc_123@e...e/44444444444",
            # Uploads answer with the link a message lists
            "requests_response_text": UPLOAD_OK,
        },
    ),
    (
        "umsg://?token={}&to={}&account=acc_9".format("f" * 10, "6" * 11),
        {
            # use get args to acomplish the same thing
            "instance": NotifyUnlimitedMessaging,
            # Uploads answer with the link a message lists
            "requests_response_text": UPLOAD_OK,
        },
    ),
    (
        "umsg://{}/{}".format("j" * 10, "5" * 11),
        {
            # The text goes out, but an upload with no link fails
            "instance": NotifyUnlimitedMessaging,
            "requests_response_text": {},
            "attach_response": False,
        },
    ),
    (
        "umsg://{}/{}".format("g" * 10, "5" * 11),
        {
            "instance": NotifyUnlimitedMessaging,
            # throw a bizarre code forcing us to fail to look it up
            "response": False,
            "requests_response_code": 999,
        },
    ),
    (
        "umsg://{}/{}".format("h" * 10, "5" * 11),
        {
            "instance": NotifyUnlimitedMessaging,
            # Throws a series of i/o exceptions with this flag
            # is set and tests that we gracefully handle them
            "test_requests_exceptions": True,
        },
    ),
)


def test_plugin_unlimitedmessaging_urls():
    """NotifyUnlimitedMessaging() Apprise URLs."""

    # Run our general tests
    AppriseURLTester(tests=apprise_url_tests).run_all()


@mock.patch("requests.post")
def test_plugin_unlimitedmessaging_payloads(mock_post):
    """NotifyUnlimitedMessaging() phone and email payloads."""

    response = requests.Request()
    response.status_code = requests.codes.created
    mock_post.return_value = response

    obj = Apprise.instantiate(
        "umsg://acc_1@ak_token/+15551231234/user@example.com/12"
    )
    assert isinstance(obj, NotifyUnlimitedMessaging)

    # One phone and one email, the short number is dropped
    assert len(obj) == 2

    assert (
        obj.notify(body="body", title="title", notify_type=NotifyType.INFO)
        is True
    )
    assert mock_post.call_count == 2

    details = mock_post.call_args_list[0]
    assert details[0][0] == "https://api.unlimitedmessaging.app/message"
    assert details[1]["headers"]["Authorization"] == "Bearer ak_token"
    assert details[1]["headers"]["X-UM-Client"] == "apprise"
    payload = loads(details[1]["data"])
    assert payload == {
        "recipient": "+15551231234",
        "text": "title\r\nbody",
        "accountId": "acc_1",
    }

    details = mock_post.call_args_list[1]
    payload = loads(details[1]["data"])
    assert payload == {
        "recipient": "user@example.com",
        "text": "body",
        "subject": "title",
        "accountId": "acc_1",
    }

    # Without a title an email still gets a subject, and without an
    # account none is sent
    mock_post.reset_mock()
    obj = Apprise.instantiate("umsg://ak_token/user@example.com/15551231234")
    assert obj.notify(body="only body") is True
    assert loads(mock_post.call_args_list[0][1]["data"]) == {
        "recipient": "user@example.com",
        "subject": "Apprise",
        "text": "only body",
    }
    assert loads(mock_post.call_args_list[1][1]["data"]) == {
        "recipient": "+15551231234",
        "text": "only body",
    }

    # The URL round-trips
    assert obj.url().startswith("umsg://ak_token/user@example.com/15551231234")
    again = Apprise.instantiate(obj.url())
    assert again.targets == obj.targets


@mock.patch("requests.post")
def test_plugin_unlimitedmessaging_invalid_targets_kept(mock_post):
    """Refused targets are kept in the URL and never notified."""

    obj = NotifyUnlimitedMessaging(token="ak_token", targets=["abcd", "123"])
    assert obj.targets == []
    assert obj.notify("body") is False

    again = Apprise.instantiate(obj.url())
    assert again.targets == []
    assert again.notify("body") is False
    assert mock_post.call_count == 0

    # A bad token is refused
    with pytest.raises(AppriseImproperlyConfigured):
        NotifyUnlimitedMessaging(token="  ", targets=["15551231234"])


def test_plugin_unlimitedmessaging_token_hidden(caplog):
    """A refused token appears in neither the log nor the exception."""

    # Our secret, with a stray space that makes it invalid
    secret = "ak_secret1234 x"

    logging.disable(logging.NOTSET)
    try:
        with (
            caplog.at_level(logging.WARNING),
            pytest.raises(AppriseImproperlyConfigured) as exc,
        ):
            NotifyUnlimitedMessaging(token=secret, targets=["15551231234"])

    finally:
        logging.disable(logging.CRITICAL)

    assert "ak_secret1234" not in str(exc.value)
    assert "ak_secret1234" not in caplog.text


@mock.patch("requests.post")
def test_plugin_unlimitedmessaging_phone_length(mock_post):
    """A phone text, title included, stays within the WhatsApp limit."""

    response = mock.Mock()
    response.status_code = requests.codes.created
    mock_post.return_value = response

    obj = Apprise.instantiate("umsg://ak_token/15551231234?overflow=truncate")
    assert obj.notify(body="b" * 3000, title="t" * 100) is True
    assert mock_post.call_count == 1

    # The title sits at the top and the whole text fits in 1600 characters
    text = loads(mock_post.call_args[1]["data"])["text"]
    assert text.startswith("t" * 100 + "\r\n")
    assert len(text) <= 1600


# What the API answers when the plan does not include files
PLAN_REFUSED = b'{"message": "Upgrade", "context": {"code": "PLAN_REQUIRED"}}'

# The two addresses the plugin posts to
UM_MEDIA = "https://api.unlimitedmessaging.app/media"
UM_MESSAGE = "https://api.unlimitedmessaging.app/message"


@mock.patch("requests.post")
def test_plugin_unlimitedmessaging_formats(mock_post):
    """HTML goes to email as is, and phone numbers get plain text."""

    response = mock.Mock()
    response.status_code = requests.codes.created
    response.content = b"{}"
    mock_post.return_value = response

    obj = Apprise.instantiate("umsg://ak_token/user@example.com/15551231234")

    # HTML input: the email gets both versions, the phone only text
    assert obj.notify(
        body="<b>Hello</b> &amp; <i>bye</i>",
        title="A & <B>",
        body_format=NotifyFormat.HTML,
    )
    email = loads(mock_post.call_args_list[0][1]["data"])
    phone = loads(mock_post.call_args_list[1][1]["data"])
    assert email["subject"] == "A & <B>"
    assert email["html"] == "<b>Hello</b> &amp; <i>bye</i>"
    assert email["text"] == "Hello & bye"
    assert "html" not in phone
    assert phone["text"] == "A & <B>\r\nHello & bye"

    # Text input is sent as typed, with no HTML version
    mock_post.reset_mock()
    assert obj.notify(body="a_b * <c>", body_format=NotifyFormat.TEXT)
    email = loads(mock_post.call_args_list[0][1]["data"])
    assert email["text"] == "a_b * <c>"
    assert "html" not in email

    # Markdown input falls back to plain text, with no HTML version
    mock_post.reset_mock()
    assert obj.notify(body="**bold**", body_format=NotifyFormat.MARKDOWN)
    email = loads(mock_post.call_args_list[0][1]["data"])
    assert "html" not in email

    # With no declared format the body is relayed untouched
    mock_post.reset_mock()
    assert obj.notify(body="<b>raw</b>")
    email = loads(mock_post.call_args_list[0][1]["data"])
    assert email["text"] == "<b>raw</b>"
    assert "html" not in email

    # ?format=html sends undeclared content down the HTML path
    mock_post.reset_mock()
    obj = Apprise.instantiate("umsg://ak_token/user@example.com?format=html")
    assert obj.notify(body="<p>raw</p>")
    email = loads(mock_post.call_args_list[0][1]["data"])
    assert email["html"] == "<p>raw</p>"
    assert email["text"] == "raw"


@mock.patch("requests.post")
def test_plugin_unlimitedmessaging_attachments(mock_post):
    """Files are uploaded once, then shared by every message."""

    def _mk_resp(content, code=requests.codes.created):
        r = mock.Mock()
        r.status_code = code
        r.content = dumps(content).encode("utf-8")
        return r

    # Each upload answers with its own numbered link
    count = {"uploads": 0}

    def route(url, **kwargs):
        if url == UM_MEDIA:
            count["uploads"] += 1
            return _mk_resp(
                {
                    "url": "{}/{}".format(UM_MEDIA, count["uploads"]),
                    "mimeType": "image/gif",
                }
            )
        return _mk_resp({"id": "msg"})

    mock_post.side_effect = route

    attach = AppriseAttachment(
        (
            os.path.join(TEST_VAR_DIR, "apprise-test.gif"),
            os.path.join(TEST_VAR_DIR, "apprise-test.png"),
        )
    )

    obj = Apprise.instantiate("umsg://ak_token/15551231234/user@example.com")
    assert obj.notify(body="body", title="title", attach=attach) is True

    # Two uploads, the phone's text with its first file, its second file
    # on its own, then the email with both
    calls = mock_post.call_args_list
    assert [c[0][0] for c in calls] == [
        UM_MEDIA,
        UM_MEDIA,
        UM_MESSAGE,
        UM_MESSAGE,
        UM_MESSAGE,
    ]

    # An upload is multipart, and names our client
    upload = calls[0][1]
    assert upload["data"] is None
    assert upload["files"]["file"][0] == "apprise-test.gif"
    assert "Content-Type" not in upload["headers"]
    assert upload["headers"]["X-UM-Client"] == "apprise"
    assert upload["headers"]["X-UM-Language"] == "python"

    # The file is closed once uploaded
    assert upload["files"]["file"][1].closed

    phone = loads(calls[2][1]["data"])
    assert phone["text"] == "title\r\nbody"
    assert phone["attachments"] == [
        {
            "url": UM_MEDIA + "/1",
            "filename": "apprise-test.gif",
            "mimeType": "image/gif",
        }
    ]

    follow = loads(calls[3][1]["data"])
    assert "text" not in follow
    assert follow["recipient"] == "+15551231234"
    assert [a["url"] for a in follow["attachments"]] == [UM_MEDIA + "/2"]

    email = loads(calls[4][1]["data"])
    assert email["text"] == "body"
    assert [a["url"] for a in email["attachments"]] == [
        UM_MEDIA + "/1",
        UM_MEDIA + "/2",
    ]

    # Files alone (no body or title) send no empty text
    mock_post.reset_mock()
    obj = Apprise.instantiate("umsg://ak_token/15551231234/user@example.com")
    assert obj.send(body="", attach=attach) is True
    phone = loads(mock_post.call_args_list[2][1]["data"])
    email = loads(mock_post.call_args_list[4][1]["data"])
    assert "text" not in phone
    assert "text" not in email
    assert email["subject"] == "Apprise"

    # A retry that only owes the phone its second file uploads and sends
    # just that one, even when the delivered first file is gone by now
    mock_post.reset_mock()
    with (
        mock.patch.object(
            NotifyUnlimitedMessaging,
            "is_delivered",
            side_effect=lambda key, per_message=False: (
                not isinstance(key, tuple)
            ),
        ),
        mock.patch.object(type(attach[0]), "__bool__", side_effect=[True]),
    ):
        assert obj.send(body="body", attach=attach) is True

    calls = mock_post.call_args_list
    assert [c[0][0] for c in calls] == [UM_MEDIA, UM_MESSAGE]
    assert calls[0][1]["files"]["file"][0] == "apprise-test.png"

    # Nothing is uploaded when every message already went out
    mock_post.reset_mock()
    with mock.patch.object(
        NotifyUnlimitedMessaging, "is_delivered", return_value=True
    ):
        assert obj.send(body="body", attach=attach) is True

    assert mock_post.call_count == 0


@mock.patch("requests.post")
def test_plugin_unlimitedmessaging_plan_upload(mock_post):
    """A plan that refuses uploads still sends the text, then stops asking."""

    def _mk_resp(content, code=requests.codes.created):
        r = mock.Mock()
        r.status_code = code
        r.content = content
        return r

    def route(url, **kwargs):
        if url == UM_MEDIA:
            return _mk_resp(PLAN_REFUSED, requests.codes.forbidden)
        return _mk_resp(b'{"id": "msg"}')

    mock_post.side_effect = route

    attach = AppriseAttachment(
        (
            os.path.join(TEST_VAR_DIR, "apprise-test.gif"),
            os.path.join(TEST_VAR_DIR, "apprise-test.png"),
        )
    )

    obj = Apprise.instantiate("umsg://ak_token/15551231234/user@example.com")
    assert obj.notify(body="body", attach=attach) is True

    # One upload is tried, then both texts go out with no files and the
    # phone's second file is dropped
    calls = mock_post.call_args_list
    assert [c[0][0] for c in calls] == [UM_MEDIA, UM_MESSAGE, UM_MESSAGE]
    assert "attachments" not in loads(calls[1][1]["data"])
    assert "attachments" not in loads(calls[2][1]["data"])

    # A refusal on the second upload drops the first one too, so every
    # message goes out as text only
    count = {"uploads": 0}

    def route_second(url, **kwargs):
        if url == UM_MEDIA:
            count["uploads"] += 1
            if count["uploads"] == 1:
                return _mk_resp(b'{"url": "https://example.com/m"}')
            return _mk_resp(PLAN_REFUSED, requests.codes.forbidden)
        return _mk_resp(b'{"id": "msg"}')

    mock_post.reset_mock()
    mock_post.side_effect = route_second
    fresh = Apprise.instantiate("umsg://ak_token/15551231234/user@example.com")
    assert fresh.notify(body="body", attach=attach) is True
    calls = mock_post.call_args_list
    assert [c[0][0] for c in calls] == [
        UM_MEDIA,
        UM_MEDIA,
        UM_MESSAGE,
        UM_MESSAGE,
    ]
    assert "attachments" not in loads(calls[2][1]["data"])
    assert "attachments" not in loads(calls[3][1]["data"])
    mock_post.side_effect = route

    # The refusal is remembered, so the next send does not upload at all
    mock_post.reset_mock()
    assert obj.notify(body="body", attach=attach) is True
    assert [c[0][0] for c in mock_post.call_args_list] == [
        UM_MESSAGE,
        UM_MESSAGE,
    ]


@mock.patch("requests.post")
def test_plugin_unlimitedmessaging_plan_message(mock_post):
    """A plan that refuses files in a message gets the text on its own."""

    def _mk_resp(content, code=requests.codes.created):
        r = mock.Mock()
        r.status_code = code
        r.content = content
        return r

    def route(url, data=None, **kwargs):
        if url == UM_MEDIA:
            return _mk_resp(b'{"url": "https://example.com/m"}')

        if "attachments" in loads(data):
            return _mk_resp(PLAN_REFUSED, requests.codes.forbidden)
        return _mk_resp(b'{"id": "msg"}')

    mock_post.side_effect = route

    attach = AppriseAttachment(
        (
            os.path.join(TEST_VAR_DIR, "apprise-test.gif"),
            os.path.join(TEST_VAR_DIR, "apprise-test.png"),
        )
    )

    obj = Apprise.instantiate("umsg://ak_token/15551231234/user@example.com")
    assert obj.notify(body="body", attach=attach) is True

    # The phone's message is refused with its file and sent again as text,
    # its second file is dropped, and the email goes out as text
    calls = mock_post.call_args_list
    assert [c[0][0] for c in calls] == [
        UM_MEDIA,
        UM_MEDIA,
        UM_MESSAGE,
        UM_MESSAGE,
        UM_MESSAGE,
    ]
    assert "attachments" in loads(calls[2][1]["data"])
    assert loads(calls[3][1]["data"])["text"] == "body"
    assert "attachments" not in loads(calls[4][1]["data"])

    # A retry that only owes a file has nothing left to send once refused
    mock_post.reset_mock()
    obj = Apprise.instantiate("umsg://ak_token/15551231234")
    with mock.patch.object(
        NotifyUnlimitedMessaging,
        "is_delivered",
        side_effect=lambda key, per_message=False: not isinstance(key, tuple),
    ):
        assert obj.send(body="body", attach=attach) is True

    assert [c[0][0] for c in mock_post.call_args_list] == [
        UM_MEDIA,
        UM_MESSAGE,
    ]


@mock.patch("requests.post")
def test_plugin_unlimitedmessaging_upload_errors(mock_post):
    """A file that cannot be uploaded fails the send before any message."""

    def _mk_resp(content, code=requests.codes.created):
        r = mock.Mock()
        r.status_code = code
        r.content = content
        return r

    attach = AppriseAttachment(os.path.join(TEST_VAR_DIR, "apprise-test.gif"))
    obj = Apprise.instantiate("umsg://ak_token/15551231234")

    # A 403 that is not about the plan is a real failure, even when its
    # wording or a top level code mentions the plan
    for content in (
        b'{"context": {"code": "FORBIDDEN"}}',
        b'{"message": "PLAN_REQUIRED for scope", "code": "PLAN_REQUIRED"}',
        b'{"context": "PLAN_REQUIRED"}',
    ):
        mock_post.reset_mock()
        mock_post.return_value = _mk_resp(content, requests.codes.forbidden)
        assert obj.send(body="body", attach=attach) is False
        assert [c[0][0] for c in mock_post.call_args_list] == [UM_MEDIA]

    # So is a server error, a reply with no link and a connection error
    for response in (
        _mk_resp(b"", requests.codes.internal_server_error),
        _mk_resp(b"[]"),
        requests.RequestException("boom"),
    ):
        mock_post.reset_mock()
        mock_post.return_value = None
        mock_post.side_effect = (
            response if isinstance(response, Exception) else None
        )
        if not isinstance(response, Exception):
            mock_post.return_value = response

        assert obj.send(body="body", attach=attach) is False
        assert mock_post.call_count == 1

    # A file that cannot be found or read is never posted
    mock_post.reset_mock()
    mock_post.side_effect = None
    with mock.patch("os.path.isfile", return_value=False):
        assert obj.send(body="body", attach=attach) is False

    with mock.patch("builtins.open", side_effect=OSError):
        assert obj.send(body="body", attach=attach) is False

    assert mock_post.call_count == 0


@mock.patch("requests.post")
def test_plugin_unlimitedmessaging_plan_files_only(mock_post):
    """Files alone that the plan refuses deliver nothing, so the send fails."""

    def _mk_resp(content, code=requests.codes.created):
        r = mock.Mock()
        r.status_code = code
        r.content = content
        return r

    attach = AppriseAttachment(os.path.join(TEST_VAR_DIR, "apprise-test.gif"))

    # Refused at upload: no message is sent at all
    mock_post.return_value = _mk_resp(PLAN_REFUSED, requests.codes.forbidden)
    obj = Apprise.instantiate("umsg://ak_token/15551231234/user@example.com")
    assert obj.send(body="", attach=attach) is False
    assert [c[0][0] for c in mock_post.call_args_list] == [UM_MEDIA]

    # Remembered from then on: nothing is posted, and it still fails
    mock_post.reset_mock()
    assert obj.send(body="", attach=attach) is False
    assert mock_post.call_count == 0

    # Refused with the message itself: nothing is sent again as text
    def route(url, data=None, **kwargs):
        if url == UM_MEDIA:
            return _mk_resp(b'{"url": "https://example.com/m"}')
        return _mk_resp(PLAN_REFUSED, requests.codes.forbidden)

    mock_post.reset_mock()
    mock_post.side_effect = route
    obj = Apprise.instantiate("umsg://ak_token/15551231234")
    assert obj.send(body="", attach=attach) is False
    assert [c[0][0] for c in mock_post.call_args_list] == [
        UM_MEDIA,
        UM_MESSAGE,
    ]


@mock.patch("requests.post")
def test_plugin_unlimitedmessaging_failed_order(mock_post):
    """A failed message holds back that target's later files only."""

    def _mk_resp(content, code=requests.codes.created):
        r = mock.Mock()
        r.status_code = code
        r.content = content
        return r

    # The upload links end in the file's number, and messages listing the
    # file numbered in fail_on are refused
    state = {"uploads": 0, "fail_on": None}

    def route(url, data=None, **kwargs):
        if url == UM_MEDIA:
            state["uploads"] += 1
            return _mk_resp(
                dumps(
                    {"url": "https://example.com/m{}".format(state["uploads"])}
                ).encode("utf-8")
            )

        payload = loads(data)
        urls = [a["url"] for a in payload.get("attachments", [])]
        if payload["recipient"].startswith("+") and (
            "https://example.com/m{}".format(state["fail_on"]) in urls
        ):
            return _mk_resp(b"", requests.codes.internal_server_error)
        return _mk_resp(b'{"id": "msg"}')

    mock_post.side_effect = route

    attach = AppriseAttachment(
        (
            os.path.join(TEST_VAR_DIR, "apprise-test.gif"),
            os.path.join(TEST_VAR_DIR, "apprise-test.png"),
            os.path.join(TEST_VAR_DIR, "apprise-test.jpeg"),
        )
    )

    def sent_to():
        # The recipient and file links of every message posted
        return [
            (
                loads(c[1]["data"])["recipient"],
                [a["url"][-1] for a in loads(c[1]["data"])["attachments"]],
            )
            for c in mock_post.call_args_list
            if c[0][0] == UM_MESSAGE
        ]

    # The phone's first message fails: its other files are held back,
    # while the email still goes out
    state.update(uploads=0, fail_on=1)
    obj = Apprise.instantiate("umsg://ak_token/15551231234/user@example.com")
    assert obj.send(body="body", attach=attach) is False
    assert sent_to() == [
        ("+15551231234", ["1"]),
        ("user@example.com", ["1", "2", "3"]),
    ]

    # A middle file fails: the file after it is held back too
    mock_post.reset_mock()
    state.update(uploads=0, fail_on=2)
    assert obj.send(body="body", attach=attach) is False
    assert sent_to() == [
        ("+15551231234", ["1"]),
        ("+15551231234", ["2"]),
        ("user@example.com", ["1", "2", "3"]),
    ]

    # One phone failing leaves another phone untouched
    mock_post.reset_mock()
    state.update(uploads=0, fail_on=None)
    obj = Apprise.instantiate("umsg://ak_token/15551231234/15557654321")
    with mock.patch.object(
        NotifyUnlimitedMessaging,
        "_post",
        side_effect=lambda url, payload=None, attachment=None, name="": (
            (True, False, {"url": "https://example.com/m"})
            if url == UM_MEDIA
            else (payload["recipient"] != "+15551231234", False, {})
        ),
    ) as mock_send:
        assert obj.send(body="body", attach=attach) is False

    recipients = [
        c[1]["payload"]["recipient"]
        for c in mock_send.call_args_list
        if c[0][0] == UM_MESSAGE
    ]
    assert recipients == ["+15551231234"] + ["+15557654321"] * 3


def test_plugin_unlimitedmessaging_retry_order():
    """A retry skips the delivered file, then sends the rest in order."""

    # Every call made, in order, across both attempts
    calls = []

    # The middle file is refused the first time it is sent
    state = {"refused": False}

    def _mk_resp(content, code=requests.codes.created):
        r = mock.Mock()
        r.status_code = code
        r.content = content
        return r

    def handler(url, data=None, files=None, **kwargs):
        if url == UM_MEDIA:
            # Each upload's link ends in the file's name
            name = files["file"][0]
            calls.append(("upload", name))
            return _mk_resp(
                dumps({"url": "https://example.com/" + name}).encode("utf-8")
            )

        payload = loads(data)
        names = [
            a["url"].rsplit("/", 1)[-1] for a in payload.get("attachments", [])
        ]
        if names == ["apprise-test.png"] and not state["refused"]:
            state["refused"] = True
            calls.append(("failed", payload.get("text"), names))
            return _mk_resp(b"", requests.codes.internal_server_error)

        calls.append(("sent", payload.get("text"), names))
        return _mk_resp(b'{"id": "msg"}')

    attach = AppriseAttachment(
        (
            os.path.join(TEST_VAR_DIR, "apprise-test.gif"),
            os.path.join(TEST_VAR_DIR, "apprise-test.png"),
            os.path.join(TEST_VAR_DIR, "apprise-test.jpeg"),
        )
    )

    with (
        mock.patch("requests.post", side_effect=handler),
        # Keep the run quick; the delays are not what is being tested.
        mock.patch("apprise.plugins.base.time.sleep"),
        mock.patch("apprise.apprise.time.sleep"),
    ):
        aobj = Apprise()
        assert aobj.add("umsg://ak_token/15551231234?retry=1&wait=0")
        assert aobj.notify(body="body", attach=attach)

    assert calls == [
        # First attempt: the text with the first file arrives, the middle
        # file is refused, and the last file is held back
        ("upload", "apprise-test.gif"),
        ("upload", "apprise-test.png"),
        ("upload", "apprise-test.jpeg"),
        ("sent", "body", ["apprise-test.gif"]),
        ("failed", None, ["apprise-test.png"]),
        # Retry: the delivered first file is neither uploaded nor sent
        # again, and the other two follow in their original order
        ("upload", "apprise-test.png"),
        ("upload", "apprise-test.jpeg"),
        ("sent", None, ["apprise-test.png"]),
        ("sent", None, ["apprise-test.jpeg"]),
    ]
