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
from json import loads
import logging
import os
from unittest import mock

from helpers import AppriseURLTester
import pytest
import requests

from apprise import Apprise, AppriseAttachment, NotifyType
from apprise.exception import AppriseImproperlyConfigured
from apprise.plugins.mailkite import NotifyMailKite

logging.disable(logging.CRITICAL)

# Attachment Directory
TEST_VAR_DIR = os.path.join(os.path.dirname(__file__), "var")

# Our Testing URLs
apprise_url_tests = (
    (
        "mailkite://",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "mailkite://:@/",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "mailkite://abcd",
        {
            # Just an broken email (no api key or email)
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "mailkite://abcd@host",
        {
            # Just an Email specified, no API Key
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "mailkite://invalid-api-key+*-d:user@example.com",
        {
            # An invalid API Key
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "mailkite://abcd:user@example.com",
        {
            # No To/Target Address(es) specified; so we sub in the same From
            # address
            "instance": NotifyMailKite,
        },
    ),
    (
        "mailkite://abcd:user@example.com/newuser1@example.com",
        {
            # A good email
            "instance": NotifyMailKite,
        },
    ),
    (
        "mailkite://abcd:user@example.com/newuser2@example.com?name=Jessica",
        {
            # A good email
            "instance": NotifyMailKite,
            "privacy_url": "mailkite://a...d:user@example.com/newuser2@example.com",
            "url_matches": r"name=Jessica",
        },
    ),
    (
        (
            "mailkite://abcd@newuser4%40example.com?name=Ralph"
            "&from=user2@example.ca"
        ),
        {
            # A good email
            "instance": NotifyMailKite,
            "privacy_url": "mailkite://a...d:user2@example.ca/",
            "url_matches": r"name=Ralph",
            "force_debug": True,
        },
    ),
    (
        (
            "mailkite://?apikey=abcd&from=Joe<user@example.com>"
            "&to=newuser5@example.com"
        ),
        {
            # A good email
            "instance": NotifyMailKite,
            "privacy_url": "mailkite://a...d:user@example.com/newuser5@example.com",
            "url_matches": r"name=Joe",
        },
    ),
    (
        (
            "mailkite://?apikey=abcd&from=Joe<user@example.com>"
            "&reply=John<newuser6@example.com>"
        ),
        {
            # A good email
            "instance": NotifyMailKite,
            "privacy_url": "mailkite://a...d:user@example.com",
            "url_matches": r"reply=John",
        },
    ),
    (
        ("mailkite://?apikey=abcd&from=Joe<user@example.com>&reply=garbage%"),
        {
            # A garbage reply-to value is rejected
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        (
            "mailkite://abcd:user@example.com/newuser7@example.com"
            "?bcc=l2g@nuxref.com"
        ),
        {
            # A good email with Blind Carbon Copy
            "instance": NotifyMailKite,
        },
    ),
    (
        "mailkite://abcd:user@example.com/newuser8@example.com?cc=l2g@nuxref.com",
        {
            # A good email with Carbon Copy
            "instance": NotifyMailKite,
        },
    ),
    (
        (
            "mailkite://abcd:user@example.com/newuser8@example.com?"
            "cc=Chris<l2g@nuxref.com>"
        ),
        {
            # A good email with Carbon Copy + Name
            "instance": NotifyMailKite,
        },
    ),
    (
        "mailkite://abcd:user@example.com/newuser9@example.com?to=l2g@nuxref.com",
        {
            # A good email with an additional To
            "instance": NotifyMailKite,
        },
    ),
    (
        "mailkite://abcd:user@example.com?format=text",
        {
            # plain-text format
            "instance": NotifyMailKite,
        },
    ),
    (
        "mailkite://abcd:user@example.ca/newuser0@example.ca",
        {
            "instance": NotifyMailKite,
            # force a failure
            "response": False,
            "requests_response_code": requests.codes.internal_server_error,
        },
    ),
    (
        "mailkite://abcd:user@example.uk/newuser01@example.uk",
        {
            "instance": NotifyMailKite,
            # throw a bizarre code forcing us to fail to look it up
            "response": False,
            "requests_response_code": 999,
        },
    ),
    (
        "mailkite://abcd:user@example.au/newuser02@example.au",
        {
            "instance": NotifyMailKite,
            # Throws a series of i/o exceptions with this flag
            # is set and tests that we gracefully handle them
            "test_requests_exceptions": True,
        },
    ),
)


def test_plugin_mailkite_urls():
    """NotifyMailKite() Apprise URLs."""

    # Run our general tests
    AppriseURLTester(tests=apprise_url_tests).run_all()


@mock.patch("requests.get")
@mock.patch("requests.post")
def test_plugin_mailkite_edge_cases(mock_post, mock_get):
    """NotifyMailKite() Edge Cases."""

    # no apikey
    with pytest.raises(AppriseImproperlyConfigured):
        NotifyMailKite(apikey=None, from_addr="user@example.com")

    # invalid apikey
    with pytest.raises(AppriseImproperlyConfigured):
        NotifyMailKite(apikey="bad+key*!", from_addr="user@example.com")

    # invalid from email
    with pytest.raises(AppriseImproperlyConfigured):
        NotifyMailKite(apikey="abcd", from_addr="!invalid")

    # no email
    with pytest.raises(AppriseImproperlyConfigured):
        NotifyMailKite(apikey="abcd", from_addr=None)

    # invalid reply-to is rejected
    with pytest.raises(AppriseImproperlyConfigured):
        NotifyMailKite(
            apikey="abcd",
            from_addr="user@example.com",
            reply_to="!invalid",
        )

    # Invalid To email address is dropped; plugin still loads
    obj = NotifyMailKite(
        apikey="abcd", from_addr="user@example.com", targets="!invalid"
    )
    assert isinstance(obj, NotifyMailKite)
    assert obj.targets == []

    # Test invalid bcc/cc entries mixed with good ones
    assert isinstance(
        NotifyMailKite(
            apikey="abcd",
            from_addr="l2g@example.com",
            bcc=("abc@def.com", "!invalid"),
            cc=("abc@test.org", "!invalid"),
        ),
        NotifyMailKite,
    )


@mock.patch("requests.post")
def test_plugin_mailkite_send_payload(mock_post):
    """NotifyMailKite() sends the MailKite API payload."""

    response = mock.Mock()
    response.status_code = requests.codes.accepted
    response.content = b""
    mock_post.return_value = response

    obj = Apprise.instantiate(
        "mailkite://mk_live_abc123:user@example.com/to@example.com"
        "?name=Support&cc=Chris<cc@example.com>&bcc=bcc@example.com"
        "&reply=Support%20Team<reply@example.com>"
    )
    assert isinstance(obj, NotifyMailKite)
    assert bool(obj.notify(body="<p>body</p>", title="title")) is True

    assert mock_post.call_count == 1
    assert mock_post.call_args[0][0] == "https://api.mailkite.dev/v1/send"
    headers = mock_post.call_args[1]["headers"]
    assert headers["Authorization"] == "Bearer mk_live_abc123"
    assert headers["Content-Type"] == "application/json"

    payload = loads(mock_post.call_args[1]["data"])
    assert payload["from"] == "Support <user@example.com>"
    assert payload["to"] == "to@example.com"
    assert payload["subject"] == "title"
    assert payload["html"] == "<p>body</p>"
    assert "text" in payload
    assert payload["cc"] == ["Chris <cc@example.com>"]
    assert payload["bcc"] == ["bcc@example.com"]
    assert payload["replyTo"] == "Support Team <reply@example.com>"


@mock.patch("requests.post")
def test_plugin_mailkite_format_text(mock_post):
    """NotifyMailKite() honours ?format=text."""

    response = mock.Mock()
    response.status_code = requests.codes.ok
    response.content = b""
    mock_post.return_value = response

    obj = Apprise.instantiate(
        "mailkite://abcd:user@example.com/to@example.com?format=text"
    )
    assert isinstance(obj, NotifyMailKite)
    assert bool(obj.notify(body="body text", title="title")) is True

    payload = loads(mock_post.call_args[1]["data"])
    assert payload["text"] == "body text"
    assert "html" in payload


@mock.patch("requests.post")
def test_plugin_mailkite_multiple_targets(mock_post):
    """NotifyMailKite() sends one request per recipient."""

    response = mock.Mock()
    response.status_code = requests.codes.accepted
    response.content = b""
    mock_post.return_value = response

    obj = NotifyMailKite(
        apikey="abcd",
        from_addr="user@example.com",
        targets=["t1@example.com", "t2@example.com"],
        cc=("t2@example.com", "cc@example.com"),
    )
    assert bool(obj.notify(body="body")) is True
    assert mock_post.call_count == 2

    first = loads(mock_post.call_args_list[0][1]["data"])
    second = loads(mock_post.call_args_list[1][1]["data"])
    assert first["to"] == "t1@example.com"
    assert set(first["cc"]) == {"t2@example.com", "cc@example.com"}
    assert second["to"] == "t2@example.com"
    assert second["cc"] == ["cc@example.com"]

    # A failed send for any target fails the notification
    mock_post.reset_mock()
    response.status_code = requests.codes.internal_server_error
    assert bool(obj.notify(body="body")) is False

    # No valid recipients means no HTTP request at all
    mock_post.reset_mock()
    obj = NotifyMailKite(
        apikey="abcd",
        from_addr="user@example.com",
        targets=["!invalid"],
    )
    assert bool(obj.notify(body="body")) is False
    assert mock_post.call_count == 0


@mock.patch("requests.post")
def test_plugin_mailkite_default_subject(mock_post):
    """NotifyMailKite() supplies a default subject."""

    response = mock.Mock()
    response.status_code = requests.codes.accepted
    response.content = b""
    mock_post.return_value = response

    obj = Apprise.instantiate("mailkite://abcd:user@example.com")
    assert isinstance(obj, NotifyMailKite)
    assert bool(obj.notify(body="body")) is True

    payload = loads(mock_post.call_args[1]["data"])
    assert payload["subject"] == "<no subject>"
    assert payload["to"] == "user@example.com"


@mock.patch("requests.get")
@mock.patch("requests.post")
def test_plugin_mailkite_attachments(mock_post, mock_get):
    """NotifyMailKite() Attachments."""

    request = mock.Mock()
    request.status_code = requests.codes.accepted
    request.content = b""

    # Prepare Mock
    mock_post.return_value = request
    mock_get.return_value = request

    path = os.path.join(TEST_VAR_DIR, "apprise-test.gif")
    attach = AppriseAttachment(path)
    obj = Apprise.instantiate("mailkite://abcd:user@example.com")
    assert isinstance(obj, NotifyMailKite)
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

    payload = loads(mock_post.call_args[1]["data"])
    attachments = payload["attachments"]
    assert len(attachments) == 1
    assert attachments[0]["filename"] == "apprise-test.gif"
    assert attachments[0]["contentType"] == "image/gif"
    assert attachments[0]["content"]

    mock_post.reset_mock()
    mock_get.reset_mock()

    # Try again in a use case where we can't access the file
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

    # Try again in a use case where we can't access the file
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
def test_plugin_mailkite_round_trip_names(mock_post, caplog):
    """NotifyMailKite() keeps names with spaces and commas through URLs."""
    logging.disable(logging.NOTSET)
    caplog.set_level(logging.WARNING, logger="apprise")

    request = mock.Mock()
    request.status_code = requests.codes.accepted
    request.content = b""
    mock_post.return_value = request

    obj = Apprise.instantiate(
        "mailkite://abcd:user@example.com/to@example.com"
        "?cc=Chris%20Smith%20%3Ccc%40example.com%3E,"
        "%22Smith%2C%20Chris%22%20%3Ccc2%40example.com%3E"
        "&bcc=Jane%20Roe%20%3Cbcc%40example.com%3E"
        "&reply=%22Support%2C%20Team%22%20%3Creply%40example.com%3E"
    )
    assert isinstance(obj, NotifyMailKite)
    assert obj.cc == {"cc@example.com", "cc2@example.com"}
    assert obj.bcc == {"bcc@example.com"}
    assert obj.names["cc@example.com"] == "Chris Smith"
    assert obj.names["cc2@example.com"] == "Smith, Chris"
    assert obj.reply_to == ("Support, Team", "reply@example.com")

    # The CC/reply names and BCC address survive a round trip through url()
    obj2 = Apprise.instantiate(obj.url())
    assert isinstance(obj2, NotifyMailKite)
    assert obj2.cc == obj.cc
    assert obj2.bcc == {"bcc@example.com"}
    assert obj2.names["cc@example.com"] == "Chris Smith"
    assert obj2.names["cc2@example.com"] == "Smith, Chris"
    assert obj2.reply_to == ("Support, Team", "reply@example.com")

    assert obj2.notify(body="body", title="title") is True
    assert mock_post.call_count == 1
    payload = loads(mock_post.call_args[1]["data"])
    assert set(payload["cc"]) == {
        "Chris Smith <cc@example.com>",
        '"Smith, Chris" <cc2@example.com>',
    }
    assert payload["bcc"] == ["bcc@example.com"]
    assert payload["replyTo"] == '"Support, Team" <reply@example.com>'
    assert not any("Dropped invalid" in message for message in caplog.messages)


@pytest.mark.parametrize(
    "url, sender",
    [
        # No name given, so our application name is used
        ("mailkite://abcd:user@example.com", "Apprise <user@example.com>"),
        # A name was given
        (
            "mailkite://abcd:user@example.com?name=Jessica",
            "Jessica <user@example.com>",
        ),
    ],
)
@mock.patch("requests.post")
def test_plugin_mailkite_from_name(mock_post, url, sender):
    """The application name is the sender when no name is given."""

    # Prepare Mock
    mock_post.return_value = requests.Response()
    mock_post.return_value.status_code = requests.codes.accepted

    obj = Apprise.instantiate(url)
    assert isinstance(obj, NotifyMailKite)

    # Only a name that was given is written to our URL
    assert ("name=" in obj.url()) is ("name=" in url)

    # Check our URL as it was typed, then as it is written back
    for entry in (obj, Apprise.instantiate(obj.url())):
        assert bool(entry.notify(body="body")) is True
        payload = loads(mock_post.call_args[1]["data"])
        assert payload["from"] == sender


def test_plugin_mailkite_invalid_recipients_kept():
    """Invalid recipients never fall back to the sender's address."""

    # Read our settings from a URL so only the recipients change below
    kwargs = NotifyMailKite.parse_url("mailkite://abcd:user@example.com")

    # No recipients given, so we notify ourselves
    obj = NotifyMailKite(**dict(kwargs, targets=None))
    assert obj.targets == ["user@example.com"]

    # Text holding only separators is the same as no recipients given
    obj = NotifyMailKite(**dict(kwargs, targets=" ; , "))
    assert obj.targets == ["user@example.com"]

    # Every recipient is invalid, so there is nobody to notify
    obj = NotifyMailKite(**dict(kwargs, targets=["invalid", "bad@"]))
    assert obj.targets == []
    assert sorted(obj.invalid_targets) == ["bad@", "invalid"]

    # It still counts as one notification, so it never reads as empty
    assert len(obj) == 1

    # Reloading our URL keeps it that way instead of using the sender
    obj = Apprise.instantiate(obj.url(privacy=False))
    assert isinstance(obj, NotifyMailKite)
    assert obj.targets == []
    assert sorted(obj.invalid_targets) == ["bad@", "invalid"]
