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
import logging
import os
from unittest import mock

from helpers import AppriseURLTester
import pytest
import requests

from apprise import Apprise, AppriseAttachment, NotifyFormat, NotifyType
from apprise.exception import AppriseImproperlyConfigured
from apprise.plugins.sequenzy import NotifySequenzy

logging.disable(logging.CRITICAL)

# Attachment Directory
TEST_VAR_DIR = os.path.join(os.path.dirname(__file__), "var")

# Our Testing URLs
apprise_url_tests = (
    (
        "sequenzy://",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "sequenzy://:@/",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "sequenzy://abcd",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "sequenzy://abcd@host",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "sequenzy://invalid-api-key+*-d:user@example.com",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "sequenzy://sq_live_123:user@example.com",
        {
            "instance": NotifySequenzy,
        },
    ),
    (
        "sequenzy://sq_live_123:user@example.com/newuser1@example.com",
        {
            "instance": NotifySequenzy,
        },
    ),
    (
        (
            "sequenzy://sq_live_123:user@example.com/newuser2@example.com"
            "?name=Jessica"
        ),
        {
            "instance": NotifySequenzy,
            "privacy_url": (
                "sequenzy://s...3:user@example.com/newuser2@example.com"
            ),
            "url_matches": r"name=Jessica",
        },
    ),
    (
        (
            "sequenzy://sq_live_123@newuser4%40example.com?name=Ralph"
            "&from=user2@example.ca"
        ),
        {
            "instance": NotifySequenzy,
            "privacy_url": "sequenzy://s...3:user2@example.ca/",
            "url_matches": r"name=Ralph",
            "force_debug": True,
        },
    ),
    (
        (
            "sequenzy://?apikey=sq_live_123&from=Joe<user@example.com>"
            "&to=newuser5@example.com"
        ),
        {
            "instance": NotifySequenzy,
            "privacy_url": (
                "sequenzy://s...3:user@example.com/newuser5@example.com"
            ),
            "url_matches": r"name=Joe",
        },
    ),
    (
        (
            "sequenzy://?apikey=sq_live_123&from=Joe<user@example.com>"
            "&reply=John<newuser6@example.com>"
        ),
        {
            "instance": NotifySequenzy,
            "privacy_url": "sequenzy://s...3:user@example.com",
            "url_matches": r"reply=John",
        },
    ),
    (
        (
            "sequenzy://?apikey=sq_live_123&from=Joe<user@example.com>"
            "&reply=garbage%"
        ),
        {
            "instance": NotifySequenzy,
        },
    ),
    (
        (
            "sequenzy://sq_live_123:user@example.com/newuser7@example.com"
            "?bcc=l2g@nuxref.com"
        ),
        {
            "instance": NotifySequenzy,
        },
    ),
    (
        (
            "sequenzy://sq_live_123:user@example.com/newuser8@example.com"
            "?cc=l2g@nuxref.com"
        ),
        {
            "instance": NotifySequenzy,
        },
    ),
    (
        (
            "sequenzy://sq_live_123:user@example.com/newuser8@example.com?"
            "cc=Chris<l2g@nuxref.com>"
        ),
        {
            "instance": NotifySequenzy,
        },
    ),
    (
        (
            "sequenzy://sq_live_123:user@example.com/newuser9@example.com"
            "?to=l2g@nuxref.com"
        ),
        {
            "instance": NotifySequenzy,
        },
    ),
    (
        "sequenzy://sq_live_123:user@example.ca/newuser0@example.ca",
        {
            "instance": NotifySequenzy,
            "response": False,
            "requests_response_code": requests.codes.internal_server_error,
        },
    ),
    (
        "sequenzy://sq_live_123:user@example.uk/newuser01@example.uk",
        {
            "instance": NotifySequenzy,
            "response": False,
            "requests_response_code": 999,
        },
    ),
    (
        "sequenzy://sq_live_123:user@example.au/newuser02@example.au",
        {
            "instance": NotifySequenzy,
            "test_requests_exceptions": True,
        },
    ),
)


def test_plugin_sequenzy_urls():
    """NotifySequenzy() Apprise URLs."""
    AppriseURLTester(tests=apprise_url_tests).run_all()


@mock.patch("requests.post")
def test_plugin_sequenzy_edge_cases(mock_post):
    """NotifySequenzy() Edge Cases."""

    with pytest.raises(AppriseImproperlyConfigured):
        NotifySequenzy(apikey=None, from_addr="user@example.com")

    with pytest.raises(AppriseImproperlyConfigured):
        NotifySequenzy(apikey="sq_live_123", from_addr="!invalid")

    with pytest.raises(AppriseImproperlyConfigured):
        NotifySequenzy(apikey="sq_live_123", from_addr=None)

    NotifySequenzy(
        apikey="sq_live_123", from_addr="user@example.com", targets="!invalid"
    )

    obj = NotifySequenzy(
        apikey="sq_live_123",
        from_addr="l2g@example.com",
        bcc=("abc@def.com", "!invalid"),
        cc=("abc@test.org", "!invalid"),
        reply_to=("first@example.com", "second@example.com"),
    )
    assert isinstance(obj, NotifySequenzy)
    assert obj.reply_to == {"first@example.com", "second@example.com"}

    # Every Reply-To address reaches the API, minus the recipient itself
    mock_post.return_value = mock.Mock(
        status_code=requests.codes.ok, content=b"{}"
    )
    assert obj.notify(body="body", title="title") is True
    payload = loads(mock_post.call_args[1]["data"])
    assert sorted(payload["replyTo"]) == [
        "first@example.com",
        "second@example.com",
    ]

    obj2 = Apprise.instantiate(obj.url())
    assert obj2.reply_to == obj.reply_to

    # Keys must be one unbroken token
    for key in ("sq_live_abc def", "x" * 256):
        with pytest.raises(AppriseImproperlyConfigured):
            NotifySequenzy(apikey=key, from_addr="user@example.com")


def test_plugin_sequenzy_key_not_logged(caplog):
    """NotifySequenzy() never logs a refused API key."""

    logging.disable(logging.NOTSET)
    try:
        with (
            caplog.at_level(logging.DEBUG),
            pytest.raises(AppriseImproperlyConfigured) as exc,
        ):
            NotifySequenzy(
                apikey="sq_live_secret+value", from_addr="user@example.com"
            )

    finally:
        logging.disable(logging.CRITICAL)

    assert "secret" not in caplog.text
    assert "secret" not in str(exc.value)


@mock.patch("requests.post")
def test_plugin_sequenzy_text_format_and_api_rejection(mock_post):
    """NotifySequenzy() escapes text format and handles 200 success=false."""

    request = mock.Mock()
    request.status_code = requests.codes.ok
    request.content = dumps(
        {"success": True, "emailSendId": "send_123"}
    ).encode("utf-8")
    mock_post.return_value = request

    obj = Apprise.instantiate(
        "sequenzy://sq_live_123:sender@example.com/to@example.com?format=text"
    )
    assert isinstance(obj, NotifySequenzy)
    assert obj.notify_format == NotifyFormat.TEXT
    assert obj.notify(body="Hello <world> & team", title="Alert") is True

    posted = loads(mock_post.call_args[1]["data"])
    assert posted["body"] == "<pre>Hello &lt;world&gt; &amp; team</pre>"
    assert posted["subject"] == "Alert"
    assert posted["to"] == "to@example.com"
    assert posted["from"] == "Apprise <sender@example.com>"

    # 200 response with {"success": false} should fail delivery
    request.content = dumps(
        {"success": False, "error": "Suppressed recipient"}
    ).encode("utf-8")
    obj2 = Apprise.instantiate(
        "sequenzy://sq_live_123:sender@example.com/to@example.com"
    )
    assert obj2.notify(body="<p>Hi</p>", title="Alert") is False

    # 200 response with non-JSON body still succeeds gracefully
    request.content = b"ok"
    obj3 = Apprise.instantiate(
        "sequenzy://sq_live_123:sender@example.com/to@example.com"
    )
    assert obj3.notify(body="<p>Hi</p>", title="Alert") is True


@mock.patch("requests.post")
def test_plugin_sequenzy_attachments(mock_post):
    """NotifySequenzy() Attachments."""

    request = mock.Mock()
    request.status_code = requests.codes.ok
    request.content = dumps({"success": True, "emailSendId": "send_1"}).encode(
        "utf-8"
    )
    mock_post.return_value = request

    path = os.path.join(TEST_VAR_DIR, "apprise-test.gif")
    attach = AppriseAttachment(path)
    obj = Apprise.instantiate("sequenzy://sq_live_123:user@example.com")
    assert isinstance(obj, NotifySequenzy)
    assert (
        bool(
            obj.notify(
                body="body",
                title="title",
                notify_type=NotifyType.INFO,
                attach=attach,
            )
        )
        is True
    )

    assert mock_post.call_count == 1
    assert (
        mock_post.call_args_list[0][0][0]
        == "https://api.sequenzy.com/api/v1/transactional/send"
    )
    posted = loads(mock_post.call_args_list[0][1]["data"])
    attachments = posted["attachments"]
    assert len(attachments) == 1
    assert set(attachments[0]) == {"content", "filename", "contentType"}
    assert attachments[0]["contentType"] == "image/gif"

    mock_post.reset_mock()

    with mock.patch("os.path.isfile", return_value=False):
        assert (
            bool(
                obj.notify(
                    body="body",
                    title="title",
                    notify_type=NotifyType.INFO,
                    attach=attach,
                )
            )
            is False
        )

    with mock.patch("builtins.open", side_effect=OSError):
        assert (
            bool(
                obj.notify(
                    body="body",
                    title="title",
                    notify_type=NotifyType.INFO,
                    attach=attach,
                )
            )
            is False
        )


@mock.patch("requests.post")
def test_plugin_sequenzy_cc_names_with_spaces(mock_post, caplog):
    """NotifySequenzy() keeps names with spaces and commas through URLs."""
    logging.disable(logging.NOTSET)
    caplog.set_level(logging.WARNING, logger="apprise")

    request = mock.Mock()
    request.status_code = requests.codes.ok
    request.content = b""
    mock_post.return_value = request

    obj = Apprise.instantiate(
        "sequenzy://sq_live_123:user@example.com/to@example.com"
        "?cc=Chris%20Smith%20%3Ccc%40example.com%3E,"
        "%22Smith%2C%20Chris%22%20%3Ccc2%40example.com%3E"
        "&bcc=Jane%20Roe%20%3Cbcc%40example.com%3E"
        "&reply=%22Support%2C%20Team%22%20%3Creply%40example.com%3E"
    )
    assert isinstance(obj, NotifySequenzy)
    assert obj.cc == {"cc@example.com", "cc2@example.com"}
    assert obj.bcc == {"bcc@example.com"}
    assert obj.reply_to == {"reply@example.com"}
    assert obj.names["cc@example.com"] == "Chris Smith"
    assert obj.names["cc2@example.com"] == "Smith, Chris"
    assert obj.names["reply@example.com"] == "Support, Team"

    obj2 = Apprise.instantiate(obj.url())
    assert isinstance(obj2, NotifySequenzy)
    assert obj2.cc == obj.cc
    assert obj2.bcc == {"bcc@example.com"}
    assert obj2.reply_to == {"reply@example.com"}

    assert obj2.notify(body="body", title="title") is True
    assert mock_post.call_count == 1
    payload = loads(mock_post.call_args[1]["data"])
    assert set(payload["cc"]) == {
        "Chris Smith <cc@example.com>",
        '"Smith, Chris" <cc2@example.com>',
    }
    assert payload["bcc"] == ["bcc@example.com"]
    assert payload["replyTo"] == ['"Support, Team" <reply@example.com>']
    assert not any("Dropped invalid" in message for message in caplog.messages)


@pytest.mark.parametrize(
    "url, sender",
    [
        # No name given, so our application name is used
        (
            "sequenzy://sq_live_123:user@example.com",
            "Apprise <user@example.com>",
        ),
        # A name was given
        (
            "sequenzy://sq_live_123:user@example.com?name=Jessica",
            "Jessica <user@example.com>",
        ),
    ],
)
@mock.patch("requests.post")
def test_plugin_sequenzy_from_name(mock_post, url, sender):
    """The application name is the sender when no name is given."""

    # Prepare Mock
    mock_post.return_value = requests.Response()
    mock_post.return_value.status_code = requests.codes.ok
    mock_post.return_value._content = dumps({"success": True}).encode()

    obj = Apprise.instantiate(url)
    assert isinstance(obj, NotifySequenzy)

    # Only a name that was given is written to our URL
    assert ("name=" in obj.url()) is ("name=" in url)

    # Check our URL as it was typed, then as it is written back
    for entry in (obj, Apprise.instantiate(obj.url())):
        assert bool(entry.notify(body="body")) is True
        payload = loads(mock_post.call_args[1]["data"])
        assert payload["from"] == sender


def test_plugin_sequenzy_invalid_recipients_kept():
    """Invalid recipients never fall back to the sender's address."""
    kwargs = NotifySequenzy.parse_url(
        "sequenzy://sq_live_123:user@example.com"
    )

    obj = NotifySequenzy(**dict(kwargs, targets=None))
    assert obj.targets == ["user@example.com"]

    obj = NotifySequenzy(**dict(kwargs, targets=" ; , "))
    assert obj.targets == ["user@example.com"]

    obj = NotifySequenzy(**dict(kwargs, targets=["invalid", "bad@"]))
    assert obj.targets == []
    assert sorted(obj.invalid_targets) == ["bad@", "invalid"]
    assert len(obj) == 1

    obj = Apprise.instantiate(obj.url(privacy=False))
    assert isinstance(obj, NotifySequenzy)
    assert obj.targets == []
    assert sorted(obj.invalid_targets) == ["bad@", "invalid"]

    # Nothing is sent, and the send is not reported as a success
    with mock.patch("requests.post") as mock_post:
        assert obj.notify(body="body", title="title") is False
        assert mock_post.call_count == 0
