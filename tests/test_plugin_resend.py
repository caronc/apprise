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
from apprise.plugins.resend import NotifyResend

logging.disable(logging.CRITICAL)

# Attachment Directory
TEST_VAR_DIR = os.path.join(os.path.dirname(__file__), "var")

# a resend api key
UUID4 = "re_FmABCDEF_987654321zqbabc123abc8fw"

# Our Testing URLs
apprise_url_tests = (
    (
        "resend://",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "resend://:@/",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "resend://abcd",
        {
            # Just an broken email (no api key or email)
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "resend://abcd@host",
        {
            # Just an Email specified, no API Key
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "resend://invalid-api-key+*-d:user@example.com",
        {
            # An invalid API Key
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "resend://abcd:user@example.com",
        {
            # No To/Target Address(es) specified; so we sub in the same From
            # address
            "instance": NotifyResend,
        },
    ),
    (
        "resend://abcd:user@example.com/newuser1@example.com",
        {
            # A good email
            "instance": NotifyResend,
        },
    ),
    (
        "resend://abcd:user@example.com/newuser2@example.com?name=Jessica",
        {
            # A good email
            "instance": NotifyResend,
            "privacy_url": "resend://a...d:user@example.com/newuser2@example.com",
            "url_matches": r"name=Jessica",
        },
    ),
    (
        (
            "resend://abcd@newuser4%40example.com?name=Ralph"
            "&from=user2@example.ca"
        ),
        {
            # A good email
            "instance": NotifyResend,
            "privacy_url": "resend://a...d:user2@example.ca/",
            "url_matches": r"name=Ralph",
            "force_debug": True,
        },
    ),
    (
        (
            "resend://?apikey=abcd&from=Joe<user@example.com>"
            "&to=newuser5@example.com"
        ),
        {
            # A good email
            "instance": NotifyResend,
            "privacy_url": "resend://a...d:user@example.com/newuser5@example.com",
            "url_matches": r"name=Joe",
        },
    ),
    (
        (
            "resend://?apikey=abcd&from=Joe<user@example.com>"
            "&reply=John<newuser6@example.com>"
        ),
        {
            # A good email
            "instance": NotifyResend,
            "privacy_url": "resend://a...d:user@example.com",
            "url_matches": r"reply=John",
        },
    ),
    (
        ("resend://?apikey=abcd&from=Joe<user@example.com>&reply=garbage%"),
        {
            # A good email but has a garbage reply-to value
            "instance": NotifyResend,
        },
    ),
    (
        (
            "resend://abcd:user@example.com/newuser7@example.com"
            "?bcc=l2g@nuxref.com"
        ),
        {
            # A good email with Blind Carbon Copy
            "instance": NotifyResend,
        },
    ),
    (
        "resend://abcd:user@example.com/newuser8@example.com?cc=l2g@nuxref.com",
        {
            # A good email with Carbon Copy
            "instance": NotifyResend,
        },
    ),
    (
        (
            "resend://abcd:user@example.com/newuser8@example.com?"
            "cc=Chris<l2g@nuxref.com>"
        ),
        {
            # A good email with Carbon Copy + Name
            "instance": NotifyResend,
        },
    ),
    (
        "resend://abcd:user@example.com/newuser9@example.com?to=l2g@nuxref.com",
        {
            # A good email with Carbon Copy
            "instance": NotifyResend,
        },
    ),
    (
        "resend://abcd:user@example.ca/newuser0@example.ca",
        {
            "instance": NotifyResend,
            # force a failure
            "response": False,
            "requests_response_code": requests.codes.internal_server_error,
        },
    ),
    (
        "resend://abcd:user@example.uk/newuser01@example.uk",
        {
            "instance": NotifyResend,
            # throw a bizarre code forcing us to fail to look it up
            "response": False,
            "requests_response_code": 999,
        },
    ),
    (
        "resend://abcd:user@example.au/newuser02@example.au",
        {
            "instance": NotifyResend,
            # Throws a series of i/o exceptions with this flag
            # is set and tests that we gracefully handle them
            "test_requests_exceptions": True,
        },
    ),
)


def test_plugin_resend_urls():
    """NotifyResend() Apprise URLs."""

    # Run our general tests
    AppriseURLTester(tests=apprise_url_tests).run_all()


@mock.patch("requests.get")
@mock.patch("requests.post")
def test_plugin_resend_edge_cases(mock_post, mock_get):
    """NotifyResend() Edge Cases."""

    # no apikey
    with pytest.raises(AppriseImproperlyConfigured):
        NotifyResend(apikey=None, from_addr="user@example.com")

    # invalid from email
    with pytest.raises(AppriseImproperlyConfigured):
        NotifyResend(apikey="abcd", from_addr="!invalid")

    # no email
    with pytest.raises(AppriseImproperlyConfigured):
        NotifyResend(apikey="abcd", from_addr=None)

    # Invalid To email address
    NotifyResend(
        apikey="abcd", from_addr="user@example.com", targets="!invalid"
    )

    # Test invalid bcc/cc entries mixed with good ones
    assert isinstance(
        NotifyResend(
            apikey="abcd",
            from_addr="l2g@example.com",
            bcc=("abc@def.com", "!invalid"),
            cc=("abc@test.org", "!invalid"),
        ),
        NotifyResend,
    )


@mock.patch("requests.get")
@mock.patch("requests.post")
def test_plugin_resend_attachments(mock_post, mock_get):
    """NotifyResend() Attachments."""

    request = mock.Mock()
    request.status_code = requests.codes.ok

    # Prepare Mock
    mock_post.return_value = request
    mock_get.return_value = request

    path = os.path.join(TEST_VAR_DIR, "apprise-test.gif")
    attach = AppriseAttachment(path)
    obj = Apprise.instantiate("resend://abcd:user@example.com")
    assert isinstance(obj, NotifyResend)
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
def test_plugin_resend_attachment_mimetype(mock_post):
    """NotifyResend() attachments carry their real MIME type."""

    request = mock.Mock()
    request.status_code = requests.codes.ok
    mock_post.return_value = request

    obj = Apprise.instantiate("resend://abcd:user@example.com")
    assert isinstance(obj, NotifyResend)

    path = os.path.join(TEST_VAR_DIR, "apprise-test.gif")
    attach = AppriseAttachment(path)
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
    assert mock_post.call_args_list[0][0][0] == "https://api.resend.com/emails"

    posted = loads(mock_post.call_args_list[0][1]["data"])
    attachments = posted["attachments"]
    assert len(attachments) == 1

    # Only the fields Resend reads, with the file's real MIME type
    assert set(attachments[0]) == {"content", "filename", "content_type"}
    assert attachments[0]["content_type"] == attach[0].mimetype
    assert attachments[0]["content_type"] == "image/gif"


@mock.patch("requests.post")
def test_plugin_resend_cc_names_with_spaces(mock_post, caplog):
    """NotifyResend() keeps names with spaces and commas through URLs."""
    logging.disable(logging.NOTSET)
    caplog.set_level(logging.WARNING, logger="apprise")

    request = mock.Mock()
    request.status_code = requests.codes.ok
    request.content = b""
    mock_post.return_value = request

    obj = Apprise.instantiate(
        "resend://abcd:user@example.com/to@example.com"
        "?cc=Chris%20Smith%20%3Ccc%40example.com%3E,"
        "%22Smith%2C%20Chris%22%20%3Ccc2%40example.com%3E"
        "&bcc=Jane%20Roe%20%3Cbcc%40example.com%3E"
        "&reply=%22Support%2C%20Team%22%20%3Creply%40example.com%3E"
    )
    assert isinstance(obj, NotifyResend)
    assert obj.cc == {"cc@example.com", "cc2@example.com"}
    assert obj.bcc == {"bcc@example.com"}
    assert obj.names["cc@example.com"] == "Chris Smith"
    assert obj.names["cc2@example.com"] == "Smith, Chris"
    assert obj.names["reply@example.com"] == "Support, Team"

    # The CC/reply names and BCC address survive a round trip through url()
    obj2 = Apprise.instantiate(obj.url())
    assert isinstance(obj2, NotifyResend)
    assert obj2.cc == obj.cc
    assert obj2.bcc == {"bcc@example.com"}
    assert obj2.names["cc@example.com"] == "Chris Smith"
    assert obj2.names["cc2@example.com"] == "Smith, Chris"
    assert obj2.names["reply@example.com"] == "Support, Team"

    assert obj2.notify(body="body", title="title") is True
    assert mock_post.call_count == 1
    payload = loads(mock_post.call_args[1]["data"])
    assert set(payload["cc"]) == {
        "Chris Smith <cc@example.com>",
        '"Smith, Chris" <cc2@example.com>',
    }
    assert payload["bcc"] == ["bcc@example.com"]
    assert payload["reply_to"] == ['"Support, Team" <reply@example.com>']
    assert not any("Dropped invalid" in message for message in caplog.messages)


@pytest.mark.parametrize(
    "url, sender",
    [
        # No name given, so our application name is used
        ("resend://abcd:user@example.com", "Apprise <user@example.com>"),
        # A name was given
        (
            "resend://abcd:user@example.com?name=Jessica",
            "Jessica <user@example.com>",
        ),
    ],
)
@mock.patch("requests.post")
def test_plugin_resend_from_name(mock_post, url, sender):
    """The application name is the sender when no name is given."""

    # Prepare Mock
    mock_post.return_value = requests.Response()
    mock_post.return_value.status_code = requests.codes.ok

    obj = Apprise.instantiate(url)
    assert isinstance(obj, NotifyResend)

    # Only a name that was given is written to our URL
    assert ("name=" in obj.url()) is ("name=" in url)

    # Check our URL as it was typed, then as it is written back
    for entry in (obj, Apprise.instantiate(obj.url())):
        assert bool(entry.notify(body="body")) is True
        payload = loads(mock_post.call_args[1]["data"])
        assert payload["from"] == sender


def test_plugin_resend_invalid_recipients_kept():
    """Invalid recipients never fall back to the sender's address."""

    # Read our settings from a URL so only the recipients change below
    kwargs = NotifyResend.parse_url("resend://abcd:user@example.com")

    # No recipients given, so we notify ourselves
    obj = NotifyResend(**dict(kwargs, targets=None))
    assert obj.targets == ["user@example.com"]

    # Text holding only separators is the same as no recipients given
    obj = NotifyResend(**dict(kwargs, targets=" ; , "))
    assert obj.targets == ["user@example.com"]

    # Every recipient is invalid, so there is nobody to notify
    obj = NotifyResend(**dict(kwargs, targets=["invalid", "bad@"]))
    assert obj.targets == []
    assert sorted(obj.invalid_targets) == ["bad@", "invalid"]

    # It still counts as one notification, so it never reads as empty
    assert len(obj) == 1

    # Reloading our URL keeps it that way instead of using the sender
    obj = Apprise.instantiate(obj.url(privacy=False))
    assert isinstance(obj, NotifyResend)
    assert obj.targets == []
    assert sorted(obj.invalid_targets) == ["bad@", "invalid"]
