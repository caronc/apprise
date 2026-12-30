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
from apprise.plugins.sendgrid import NotifySendGrid

logging.disable(logging.CRITICAL)

# Attachment Directory
TEST_VAR_DIR = os.path.join(os.path.dirname(__file__), "var")

# a test UUID we can use
UUID4 = "8b799edf-6f98-4d3a-9be7-2862fb4e5752"

# Our Testing URLs
apprise_url_tests = (
    (
        "sendgrid://",
        {
            "instance": None,
        },
    ),
    (
        "sendgrid://:@/",
        {
            "instance": None,
        },
    ),
    (
        "sendgrid://abcd",
        {
            # Just an broken email (no api key or email)
            "instance": None,
        },
    ),
    (
        "sendgrid://abcd@host",
        {
            # Just an Email specified, no API Key
            "instance": None,
        },
    ),
    (
        "sendgrid://invalid-api-key+*-d:user@example.com",
        {
            # An invalid API Key
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "sendgrid://abcd:user@example.com",
        {
            # No To/Target Address(es) specified; so we sub in the same From
            # address
            "instance": NotifySendGrid,
        },
    ),
    (
        "sendgrid://abcd:user@example.com/newuser@example.com",
        {
            # A good email
            "instance": NotifySendGrid,
        },
    ),
    (
        "sendgrid://abcd:user@example.com/bademailaddress",
        {
            # won't be able to send email
            "instance": NotifySendGrid,
            "notify_response": False,
        },
    ),
    (
        (
            "sendgrid://abcd:user@example.com/newuser@example.com"
            "?bcc=l2g@nuxref.com"
        ),
        {
            # A good email with Blind Carbon Copy
            "instance": NotifySendGrid,
            "force_debug": True,
        },
    ),
    (
        (
            "sendgrid://abcd:user@example.com/newuser@example.com"
            "?cc=l2g@nuxref.com"
        ),
        {
            # A good email with Carbon Copy
            "instance": NotifySendGrid,
        },
    ),
    (
        (
            "sendgrid://abcd:user@example.com/newuser@example.com"
            "?to=l2g@nuxref.com"
        ),
        {
            # A good email with Carbon Copy
            "instance": NotifySendGrid,
        },
    ),
    (
        (
            "sendgrid://abcd:user@example.com/newuser@example.com"
            f"?template={UUID4}"
        ),
        {
            # A good email with a template + no substitutions
            "instance": NotifySendGrid,
        },
    ),
    (
        (
            "sendgrid://abcd:user@example.com/newuser@example.com"
            f"?template={UUID4}&+sub=value&+sub2=value2"
        ),
        {
            # A good email with a template + substitutions
            "instance": NotifySendGrid,
            # Our expected url(privacy=True) startswith() response:
            "privacy_url": "sendgrid://a...d:user@example.com/",
        },
    ),
    (
        "sendgrid://abcd:user@example.ca/newuser@example.ca",
        {
            "instance": NotifySendGrid,
            # force a failure
            "response": False,
            "requests_response_code": requests.codes.internal_server_error,
        },
    ),
    (
        "sendgrid://abcd:user@example.uk/newuser@example.uk",
        {
            "instance": NotifySendGrid,
            # throw a bizarre code forcing us to fail to look it up
            "response": False,
            "requests_response_code": 999,
        },
    ),
    (
        "sendgrid://abcd:user@example.au/newuser@example.au",
        {
            "instance": NotifySendGrid,
            # Throws a series of i/o exceptions with this flag
            # is set and tests that we gracefully handle them
            "test_requests_exceptions": True,
        },
    ),
)


def test_plugin_sendgrid_urls():
    """NotifySendGrid() Apprise URLs."""

    # Run our general tests
    AppriseURLTester(tests=apprise_url_tests).run_all()


@mock.patch("requests.get")
@mock.patch("requests.post")
def test_plugin_sendgrid_edge_cases(mock_post, mock_get):
    """NotifySendGrid() Edge Cases."""

    # no apikey
    with pytest.raises(AppriseImproperlyConfigured):
        NotifySendGrid(apikey=None, from_email="user@example.com")

    # invalid from email
    with pytest.raises(AppriseImproperlyConfigured):
        NotifySendGrid(apikey="abcd", from_email="!invalid")

    # no email
    with pytest.raises(AppriseImproperlyConfigured):
        NotifySendGrid(apikey="abcd", from_email=None)

    # Invalid To email address
    NotifySendGrid(
        apikey="abcd", from_email="user@example.com", targets="!invalid"
    )

    # Test invalid bcc/cc entries mixed with good ones
    assert isinstance(
        NotifySendGrid(
            apikey="abcd",
            from_email="l2g@example.com",
            bcc=("abc@def.com", "!invalid"),
            cc=("abc@test.org", "!invalid"),
        ),
        NotifySendGrid,
    )


@mock.patch("requests.get")
@mock.patch("requests.post")
def test_plugin_sendgrid_attachments(mock_post, mock_get):
    """NotifySendGrid() Attachments."""

    request = mock.Mock()
    request.status_code = requests.codes.ok

    # Prepare Mock
    mock_post.return_value = request
    mock_get.return_value = request

    path = os.path.join(TEST_VAR_DIR, "apprise-test.gif")
    attach = AppriseAttachment(path)
    obj = Apprise.instantiate("sendgrid://abcd:user@example.com")
    assert isinstance(obj, NotifySendGrid)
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
def test_plugin_sendgrid_attachment_mimetype(mock_post):
    """NotifySendGrid() attachments carry their real MIME type."""

    request = mock.Mock()
    request.status_code = requests.codes.ok
    mock_post.return_value = request

    obj = Apprise.instantiate("sendgrid://abcd:user@example.com")
    assert isinstance(obj, NotifySendGrid)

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
    assert (
        mock_post.call_args_list[0][0][0]
        == "https://api.sendgrid.com/v3/mail/send"
    )

    posted = loads(mock_post.call_args_list[0][1]["data"])
    attachments = posted["attachments"]
    assert len(attachments) == 1

    # The attachment carries the file's real MIME type
    assert attachments[0]["type"] == attach[0].mimetype
    assert attachments[0]["type"] == "image/gif"


@pytest.mark.parametrize("field", ["cc", "bcc"])
@mock.patch("requests.post")
def test_plugin_sendgrid_copy_recipients_per_request(mock_post, field):
    """Each personalization carries its own CC and BCC recipients."""

    mock_post.return_value = mock.Mock(status_code=requests.codes.ok)
    obj = Apprise.instantiate(
        "sendgrid://abcd:user@example.com/a@example.com/b@example.com"
        f"?{field}=b@example.com"
    )

    assert obj.send(body="test") is True

    first, second = [
        loads(call.kwargs["data"])["personalizations"][0]
        for call in mock_post.call_args_list
    ]
    assert first["to"] == [{"email": "a@example.com"}]
    assert first[field] == [{"email": "b@example.com"}]
    assert second["to"] == [{"email": "b@example.com"}]
    assert "cc" not in second
    assert "bcc" not in second


def test_plugin_sendgrid_invalid_recipients_kept():
    """Invalid recipients never fall back to the sender's address."""

    # Read our settings from a URL so only the recipients change below
    kwargs = NotifySendGrid.parse_url("sendgrid://abcd:user@example.com")

    # No recipients given, so we notify ourselves
    obj = NotifySendGrid(**dict(kwargs, targets=None))
    assert obj.targets == ["user@example.com"]

    # Text holding only separators is the same as no recipients given
    obj = NotifySendGrid(**dict(kwargs, targets=" ; , "))
    assert obj.targets == ["user@example.com"]

    # Every recipient is invalid, so there is nobody to notify
    obj = NotifySendGrid(**dict(kwargs, targets=["invalid", "bad@"]))
    assert obj.targets == []
    assert sorted(obj.invalid_targets) == ["bad@", "invalid"]

    # Reloading our URL keeps it that way instead of using the sender
    obj = Apprise.instantiate(obj.url(privacy=False))
    assert isinstance(obj, NotifySendGrid)
    assert obj.targets == []
    assert sorted(obj.invalid_targets) == ["bad@", "invalid"]
