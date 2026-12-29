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
from apprise.plugins.brevo import NotifyBrevo

logging.disable(logging.CRITICAL)

# Attachment Directory
TEST_VAR_DIR = os.path.join(os.path.dirname(__file__), "var")

# a test UUID we can use
UUID4 = "8b799edf-6f98-4d3a-9be7-2862fb4e5752"

# Our Testing URLs
apprise_url_tests = (
    (
        "brevo://",
        {
            "instance": None,
        },
    ),
    (
        "brevo://:@/",
        {
            "instance": None,
        },
    ),
    (
        "brevo://abcd",
        {
            # Just an broken email (no api key or email)
            "instance": None,
        },
    ),
    (
        "brevo://abcd@host",
        {
            # Just an Email specified, no API Key
            "instance": None,
        },
    ),
    (
        "brevo://invalid-api-key+*-d:user@example.com",
        {
            # An invalid API Key
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        ("brevo://abcd:user@example.com/newuser@example.com?reply=%20!"),
        {
            # An invalid Reply-To address
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "brevo://abcd:user@example.com?format=text",
        {
            # No To/Target Address(es) specified; so we sub in the same From
            # address
            "instance": NotifyBrevo,
        },
    ),
    (
        "brevo://abcd:Sender%20%3Csender@mail.org/recipient@example.com",
        {
            # A good email with a sender display name
            "instance": NotifyBrevo,
            "self": {
                "from_email": "sender@mail.org",
                "from_name": "Sender",
            },
        },
    ),
    (
        "brevo://abcd:sender@mail.org/recipient@example.com?name=Sender",
        {
            # The sender display name given as an option
            "instance": NotifyBrevo,
            "self": {
                "from_email": "sender@mail.org",
                "from_name": "Sender",
            },
        },
    ),
    (
        (
            "brevo://abcd:user@example.com/newuser@example.com"
            "?reply=user@example.ca"
        ),
        {
            # A good email
            "instance": NotifyBrevo,
            "force_debug": True,
        },
    ),
    (
        "brevo://abcd:user@example.com/bademailaddress",
        {
            # won't be able to send email
            "instance": NotifyBrevo,
            "notify_response": False,
        },
    ),
    (
        (
            "brevo://abcd:user@example.com/newuser@example.com"
            "?bcc=l2g@nuxref.com"
        ),
        {
            # A good email with Blind Carbon Copy
            "instance": NotifyBrevo,
        },
    ),
    (
        (
            "brevo://abcd:user@example.com/newuser@example.com"
            "?cc=l2g@nuxref.com"
        ),
        {
            # A good email with Carbon Copy
            "instance": NotifyBrevo,
        },
    ),
    (
        (
            "brevo://abcd:user@example.com/newuser@example.com"
            "?to=l2g@nuxref.com"
        ),
        {
            # A good email with Carbon Copy
            "instance": NotifyBrevo,
        },
    ),
    (
        "brevo://abcd:user@example.ca/newuser@example.ca",
        {
            "instance": NotifyBrevo,
            # force a failure
            "response": False,
            "requests_response_code": requests.codes.internal_server_error,
        },
    ),
    (
        "brevo://abcd:user@example.uk/newuser@example.uk",
        {
            "instance": NotifyBrevo,
            # throw a bizzare code forcing us to fail to look it up
            "response": False,
            "requests_response_code": 999,
        },
    ),
    (
        "brevo://abcd:user@example.au/newuser@example.au",
        {
            "instance": NotifyBrevo,
            # Throws a series of i/o exceptions with this flag
            # is set and tests that we gracfully handle them
            "test_requests_exceptions": True,
        },
    ),
)


def test_plugin_brevo_urls():
    """NotifyBrevo() Apprise URLs."""

    # Run our general tests
    AppriseURLTester(tests=apprise_url_tests).run_all()


@mock.patch("requests.get")
@mock.patch("requests.post")
def test_plugin_brevo_edge_cases(mock_post, mock_get):
    """NotifyBrevo() Edge Cases."""

    # no apikey
    with pytest.raises(AppriseImproperlyConfigured):
        NotifyBrevo(apikey=None, from_email="user@example.com")

    # invalid from email
    with pytest.raises(AppriseImproperlyConfigured):
        NotifyBrevo(apikey="abcd", from_email="!invalid")

    # no email
    with pytest.raises(AppriseImproperlyConfigured):
        NotifyBrevo(apikey="abcd", from_email=None)

    # Invalid To email address
    NotifyBrevo(
        apikey="abcd", from_email="user@example.com", targets="!invalid"
    )

    # Test invalid bcc/cc entries mixed with good ones
    assert isinstance(
        NotifyBrevo(
            apikey="abcd",
            from_email="l2g@example.com",
            bcc=("abc@def.com", "!invalid"),
            cc=("abc@test.org", "!invalid"),
        ),
        NotifyBrevo,
    )


@pytest.mark.parametrize(
    "url, name, reply",
    [
        # No display names
        ("brevo://abcd:s@mail.org/?reply=r@mail.org", None, None),
        # A name in front of the sender's address
        ("brevo://abcd:My%20App%3Cs@mail.org/t@mail.org", "My App", None),
        # The name= option
        ("brevo://abcd:s@mail.org/?name=My%20App", "My App", None),
        # The name= option is used over the one in the address
        ("brevo://abcd:Old%3Cs@mail.org/?name=New", "New", None),
        # Characters that have a meaning in a URL
        (
            "brevo://abcd:s@mail.org/?name=%22A%26B%22%3A%20%3C5%2525%2F%2B",
            '"A&B": <5%25/+',
            None,
        ),
        # Languages other than English
        ("brevo://abcd:%C3%89ric%3Cs@mail.org", "\u00c9ric", None),
        # A reply-to name
        (
            "brevo://abcd:s@mail.org/?reply=Help%20Desk%3Cr@mail.org%3E",
            None,
            "Help Desk",
        ),
    ],
)
@mock.patch("requests.post")
def test_plugin_brevo_display_names(mock_post, url, name, reply):
    """Display names are sent, and kept when the URL is reloaded."""

    # Prepare Mock
    mock_post.return_value = requests.Response()
    mock_post.return_value.status_code = requests.codes.created

    obj = Apprise.instantiate(url)
    assert isinstance(obj, NotifyBrevo)

    # Check our URL as it was typed, then as it is written back
    for entry in (obj, Apprise.instantiate(obj.url())):
        assert bool(entry.notify(body="body")) is True

        payload = loads(mock_post.call_args[1]["data"])
        assert payload["sender"]["email"] == "s@mail.org"
        assert payload["sender"].get("name") == name
        assert payload.get("replyTo", {}).get("name") == reply


@mock.patch("requests.post")
def test_plugin_brevo_long_names(mock_post):
    """Long display names are shortened so the email is still sent."""

    # Prepare Mock
    mock_post.return_value = requests.Response()
    mock_post.return_value.status_code = requests.codes.created

    limit = NotifyBrevo.display_name_max_length
    for size in (limit, limit + 1):
        name = "a" * size
        obj = NotifyBrevo(
            apikey="abcd",
            from_email=f"{name} <s@mail.org>",
            reply_to=f"{name} <r@mail.org>",
        )
        assert bool(obj.notify(body="body")) is True

        payload = loads(mock_post.call_args[1]["data"])
        assert payload["sender"]["name"] == "a" * limit
        assert payload["replyTo"]["name"] == "a" * limit

        # Our URL still holds the name as it was typed
        assert Apprise.instantiate(obj.url()).from_name == name


@mock.patch("requests.post")
def test_plugin_brevo_attachments(mock_post):
    """NotifyBrevo() Attachments."""

    request = mock.Mock()
    request.status_code = requests.codes.ok

    # Prepare Mock
    mock_post.return_value = request

    path = os.path.join(TEST_VAR_DIR, "apprise-test.gif")
    attach = AppriseAttachment(path)
    obj = Apprise.instantiate("brevo://abcd:user@example.com")
    assert isinstance(obj, NotifyBrevo)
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


def test_plugin_brevo_invalid_recipients_kept():
    """Invalid recipients never fall back to the sender's address."""

    # Read our settings from a URL so only the recipients change below
    kwargs = NotifyBrevo.parse_url("brevo://abcd:user@example.com")

    # No recipients given, so we notify ourselves
    obj = NotifyBrevo(**dict(kwargs, targets=None))
    assert obj.targets == ["user@example.com"]

    # Text holding only separators is the same as no recipients given
    obj = NotifyBrevo(**dict(kwargs, targets=" ; , "))
    assert obj.targets == ["user@example.com"]

    # Every recipient is invalid, so there is nobody to notify
    obj = NotifyBrevo(**dict(kwargs, targets=["invalid", "bad@"]))
    assert obj.targets == []
    assert sorted(obj.invalid_targets) == ["bad@", "invalid"]

    # Reloading our URL keeps it that way instead of using the sender
    obj = Apprise.instantiate(obj.url(privacy=False))
    assert isinstance(obj, NotifyBrevo)
    assert obj.targets == []
    assert sorted(obj.invalid_targets) == ["bad@", "invalid"]
