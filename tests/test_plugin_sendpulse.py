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

from apprise import Apprise, AppriseAttachment, NotifyType
from apprise.exception import AppriseImproperlyConfigured
from apprise.plugins.sendpulse import NotifySendPulse

logging.disable(logging.CRITICAL)

SENDPULSE_GOOD_RESPONSE = dumps(
    {
        "access_token": "abc123",
        "expires_in": 3600,
    }
)

SENDPULSE_BAD_RESPONSE = "{"

# Attachment Directory
TEST_VAR_DIR = os.path.join(os.path.dirname(__file__), "var")

# Our Testing URLs
apprise_url_tests = (
    (
        "sendpulse://",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "sendpulse://:@/",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "sendpulse://abcd",
        {
            # invalid from email
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "sendpulse://abcd@host.com",
        {
            # Just an Email specified, no client_id or client_secret
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "sendpulse://user@example.com/client_id/cs/?template=invalid",
        {
            # Invalid template
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "sendpulse://user@example.com/client_id/cs1/?template=123",
        {
            "instance": NotifySendPulse,
            "requests_response_text": SENDPULSE_GOOD_RESPONSE,
        },
    ),
    (
        "sendpulse://user@example.com/client_id/cs1/",
        {
            "instance": NotifySendPulse,
            "requests_response_text": SENDPULSE_GOOD_RESPONSE,
        },
    ),
    (
        "sendpulse://user@example.com/client_id/cs1/?format=text",
        {
            "instance": NotifySendPulse,
            "requests_response_text": SENDPULSE_GOOD_RESPONSE,
        },
    ),
    (
        "sendpulse://user@example.com/client_id/cs1/?format=html",
        {
            "instance": NotifySendPulse,
            "requests_response_text": SENDPULSE_GOOD_RESPONSE,
        },
    ),
    (
        "sendpulse://chris@example.com/client_id/cs1/?from=Chris",
        {
            # Set name only
            "instance": NotifySendPulse,
            "requests_response_text": SENDPULSE_GOOD_RESPONSE,
            "force_debug": True,
        },
    ),
    (
        "sendpulse://?id=ci&secret=cs&user=chris@example.com",
        {
            # Set login through user= only
            "instance": NotifySendPulse,
            "requests_response_text": SENDPULSE_GOOD_RESPONSE,
        },
    ),
    (
        "sendpulse://?id=ci&secret=cs&user=Chris<chris@example.com>",
        {
            # Set login through user= only
            "instance": NotifySendPulse,
            "requests_response_text": SENDPULSE_GOOD_RESPONSE,
        },
    ),
    (
        "sendpulse://?id=ci&secret=cs&user=chris",
        {
            # Set login through user= only - invaild email
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "sendpulse://example.com/client_id/cs1/?user=chris",
        {
            # Set user as a name only
            "instance": NotifySendPulse,
            "requests_response_text": SENDPULSE_GOOD_RESPONSE,
        },
    ),
    (
        "sendpulse://client_id/cs1/?user=chris@example.ca",
        {
            # Set user as email
            "instance": NotifySendPulse,
            "requests_response_text": SENDPULSE_GOOD_RESPONSE,
        },
    ),
    (
        "sendpulse://client_id/cs1/?from=Chris<chris@example.com>",
        {
            # set full email with name
            "instance": NotifySendPulse,
            "requests_response_text": SENDPULSE_GOOD_RESPONSE,
        },
    ),
    (
        "sendpulse://?from=Chris<chris@example.com>&id=ci&secret=cs",
        {
            # leverage all get params from URL
            "instance": NotifySendPulse,
            "requests_response_text": SENDPULSE_GOOD_RESPONSE,
        },
    ),
    (
        "sendpulse://user@example.com/client_id/cs1a/",
        {
            "instance": NotifySendPulse,
            "requests_response_text": SENDPULSE_BAD_RESPONSE,
            # Notify will fail because auth failed
            "response": False,
        },
    ),
    (
        "sendpulse://user@example.com/client_id/cs2/?bcc=l2g@nuxref.com",
        {
            # A good email with Blind Carbon Copy
            "instance": NotifySendPulse,
            "requests_response_text": SENDPULSE_GOOD_RESPONSE,
        },
    ),
    (
        "sendpulse://user@example.com/client_id/cs2/?bcc=invalid",
        {
            # A good email with Blind Carbon Copy
            "instance": NotifySendPulse,
            "requests_response_text": SENDPULSE_GOOD_RESPONSE,
        },
    ),
    (
        "sendpulse://user@example.com/client_id/cs3/?cc=l2g@nuxref.com",
        {
            # A good email with Carbon Copy
            "instance": NotifySendPulse,
            "requests_response_text": SENDPULSE_GOOD_RESPONSE,
        },
    ),
    (
        "sendpulse://user@example.com/client_id/cs4/?cc=Chris<l2g@nuxref.com>",
        {
            # A good email with Carbon Copy
            "instance": NotifySendPulse,
            "requests_response_text": SENDPULSE_GOOD_RESPONSE,
        },
    ),
    (
        "sendpulse://user@example.com/client_id/cs5/?cc=invalid",
        {
            # A good email with Carbon Copy
            "instance": NotifySendPulse,
            "requests_response_text": SENDPULSE_GOOD_RESPONSE,
        },
    ),
    (
        "sendpulse://user@example.com/client_id/cs6/?to=invalid",
        {
            # an invalid to email
            "instance": NotifySendPulse,
            "requests_response_text": SENDPULSE_GOOD_RESPONSE,
            # The only recipient is invalid, so there is no one to email
            "notify_response": False,
        },
    ),
    (
        "sendpulse://user@example.com/client_id/cs7/chris@example.com",
        {
            # An email with a designated to email
            "instance": NotifySendPulse,
            "requests_response_text": SENDPULSE_GOOD_RESPONSE,
        },
    ),
    (
        "sendpulse://user@example.com/client_id/cs8/"
        "?to=Chris<chris@example.com>",
        {
            # An email with a full name in in To field
            "instance": NotifySendPulse,
            "requests_response_text": SENDPULSE_GOOD_RESPONSE,
        },
    ),
    (
        "sendpulse://user@example.com/client_id/cs9/"
        "chris@example.com/chris2@example.com/Test<test@test.com>",
        {
            # Several emails to notify
            "instance": NotifySendPulse,
            "requests_response_text": SENDPULSE_GOOD_RESPONSE,
        },
    ),
    (
        "sendpulse://user@example.com/client_id/cs10/"
        "?cc=Chris<chris@example.com>",
        {
            # An email with a full name in cc
            "instance": NotifySendPulse,
            "requests_response_text": SENDPULSE_GOOD_RESPONSE,
        },
    ),
    (
        "sendpulse://user@example.com/client_id/cs11/?cc=chris@example.com",
        {
            # An email with a full name in cc
            "instance": NotifySendPulse,
            "requests_response_text": SENDPULSE_GOOD_RESPONSE,
        },
    ),
    (
        "sendpulse://user@example.com/client_id/cs12/"
        "?bcc=Chris<chris@example.com>",
        {
            # An email with a full name in bcc
            "instance": NotifySendPulse,
            "requests_response_text": SENDPULSE_GOOD_RESPONSE,
        },
    ),
    (
        "sendpulse://user@example.com/client_id/cs13/?bcc=chris@example.com",
        {
            # An email with a full name in bcc
            "instance": NotifySendPulse,
            "requests_response_text": SENDPULSE_GOOD_RESPONSE,
        },
    ),
    (
        "sendpulse://user@example.com/client_id/cs14/"
        "?to=Chris<chris@example.com>",
        {
            # An email with a full name in bcc
            "instance": NotifySendPulse,
            "requests_response_text": SENDPULSE_GOOD_RESPONSE,
        },
    ),
    (
        "sendpulse://user@example.com/client_id/cs15/?to=chris@example.com",
        {
            # An email with a full name in bcc
            "instance": NotifySendPulse,
            "requests_response_text": SENDPULSE_GOOD_RESPONSE,
        },
    ),
    (
        "sendpulse://user@example.com/client_id/cs16/"
        "?template=1234&+sub=value&+sub2=value2",
        {
            # A good email with a template + substitutions
            "instance": NotifySendPulse,
            "requests_response_text": SENDPULSE_GOOD_RESPONSE,
            # Our expected url(privacy=True) startswith() response:
            "privacy_url": "sendpulse://user@example.com/c...d/c...6/",
        },
    ),
    (
        "sendpulse://user@example.com/client_id/cs17/",
        {
            "instance": NotifySendPulse,
            # force a failure
            "response": False,
            "requests_response_code": requests.codes.internal_server_error,
            "requests_response_text": SENDPULSE_GOOD_RESPONSE,
        },
    ),
    (
        "sendpulse://user@example.com/client_id/cs18/",
        {
            "instance": NotifySendPulse,
            # throw a bizarre code forcing us to fail to look it up
            "response": False,
            "requests_response_code": 999,
            "requests_response_text": SENDPULSE_GOOD_RESPONSE,
        },
    ),
    (
        "sendpulse://user@example.com/client_id/cs19/",
        {
            "instance": NotifySendPulse,
            # Throws connection and transfer exceptions when this
            # flag is set and tests that we gracefully handle them
            "test_requests_exceptions": True,
            "requests_response_text": SENDPULSE_GOOD_RESPONSE,
        },
    ),
)


def test_plugin_sendpulse_urls():
    """
    NotifySendPulse() Apprise URLs

    """

    # Run our general tests
    AppriseURLTester(tests=apprise_url_tests).run_all()


@mock.patch("requests.post")
def test_plugin_sendpulse_edge_cases(mock_post):
    """
    NotifySendPulse() Edge Cases
    """
    request = mock.Mock()
    request.status_code = requests.codes.ok
    request.content = SENDPULSE_GOOD_RESPONSE

    # Prepare Mock
    mock_post.return_value = request

    obj = Apprise.instantiate(
        "sendpulse://user@example.com/ci/cs/Test<test@example.com>"
    )

    assert (
        bool(
            obj.notify(body="body", title="title", notify_type=NotifyType.INFO)
        )
        is True
    )

    # Test our call count
    assert mock_post.call_count == 2

    # Authentication
    assert (
        mock_post.call_args_list[0][0][0]
        == "https://api.sendpulse.com/oauth/access_token"
    )

    payload = loads(mock_post.call_args_list[0][1]["data"])
    assert payload == {
        "grant_type": "client_credentials",
        "client_id": "ci",
        "client_secret": "cs",
    }

    assert (
        mock_post.call_args_list[1][0][0]
        == "https://api.sendpulse.com/smtp/emails"
    )
    payload = loads(mock_post.call_args_list[1][1]["data"])

    assert payload == {
        "email": {
            "from": {"email": "user@example.com", "name": "Apprise"},
            "to": [{"email": "test@example.com", "name": "Test"}],
            "subject": "title",
            "text": "body",
            "html": "Ym9keQ==",
        }
    }

    mock_post.reset_mock()

    obj = Apprise.instantiate("sendpulse://user@example.com/ci/cs/?from=John")

    assert (
        bool(
            obj.notify(body="body", title="title", notify_type=NotifyType.INFO)
        )
        is True
    )

    # Test our call count
    assert mock_post.call_count == 2

    # Authentication
    assert (
        mock_post.call_args_list[0][0][0]
        == "https://api.sendpulse.com/oauth/access_token"
    )

    payload = loads(mock_post.call_args_list[0][1]["data"])
    assert payload == {
        "grant_type": "client_credentials",
        "client_id": "ci",
        "client_secret": "cs",
    }

    assert (
        mock_post.call_args_list[1][0][0]
        == "https://api.sendpulse.com/smtp/emails"
    )
    payload = loads(mock_post.call_args_list[1][1]["data"])

    assert payload == {
        "email": {
            "from": {"email": "user@example.com", "name": "John"},
            "to": [{"email": "user@example.com", "name": "John"}],
            "subject": "title",
            "text": "body",
            "html": "Ym9keQ==",
        }
    }

    mock_post.reset_mock()

    # Second call no longer needs to authenticate
    assert (
        bool(
            obj.notify(body="body", title="title", notify_type=NotifyType.INFO)
        )
        is True
    )

    assert mock_post.call_count == 1

    assert (
        mock_post.call_args_list[0][0][0]
        == "https://api.sendpulse.com/smtp/emails"
    )

    # force an exception
    mock_post.side_effect = requests.RequestException
    assert (
        bool(
            obj.notify(body="body", title="title", notify_type=NotifyType.INFO)
        )
        is False
    )

    # Set an invalid return code
    mock_post.side_effect = None
    request.status_code = 403
    assert (
        bool(
            obj.notify(body="body", title="title", notify_type=NotifyType.INFO)
        )
        is False
    )

    # Test re-authentication
    mock_post.reset_mock()
    request = mock.Mock()
    obj = Apprise.instantiate("sendpulse://usr2@example.com/ci/cs/?from=Retry")

    class sendpulse:
        def __init__(self):
            # 200 login okay
            # 401 on retrival
            # recursive re-attempt to login returns 200
            # fetch after works
            self._side_effect = iter(
                [
                    requests.codes.ok,
                    requests.codes.unauthorized,
                    requests.codes.ok,
                    requests.codes.ok,
                ]
            )

        @property
        def status_code(self):
            return next(self._side_effect)

        @property
        def content(self):
            return SENDPULSE_GOOD_RESPONSE

    mock_post.return_value = sendpulse()

    assert (
        bool(
            obj.notify(body="body", title="title", notify_type=NotifyType.INFO)
        )
        is True
    )

    assert mock_post.call_count == 4
    # Authentication
    assert (
        mock_post.call_args_list[0][0][0]
        == "https://api.sendpulse.com/oauth/access_token"
    )
    # 401 received
    assert (
        mock_post.call_args_list[1][0][0]
        == "https://api.sendpulse.com/smtp/emails"
    )
    # Re-authenticate
    assert (
        mock_post.call_args_list[2][0][0]
        == "https://api.sendpulse.com/oauth/access_token"
    )
    # Try again
    assert (
        mock_post.call_args_list[3][0][0]
        == "https://api.sendpulse.com/smtp/emails"
    )

    # Test re-authentication  (no recursive loops)
    mock_post.reset_mock()
    request = mock.Mock()
    obj = Apprise.instantiate("sendpulse://usr2@example.com/ci/cs/?from=Retry")

    class sendpulse:
        def __init__(self):
            # oauth always returns okay but notify returns 401
            # recursive re-attempt only once
            self._side_effect = iter(
                [
                    requests.codes.ok,
                    requests.codes.unauthorized,
                    requests.codes.ok,
                    requests.codes.unauthorized,
                    requests.codes.ok,
                    requests.codes.unauthorized,
                    requests.codes.ok,
                    requests.codes.unauthorized,
                    requests.codes.ok,
                    requests.codes.unauthorized,
                    requests.codes.ok,
                    requests.codes.unauthorized,
                    requests.codes.ok,
                    requests.codes.unauthorized,
                    requests.codes.ok,
                    requests.codes.unauthorized,
                ]
            )

        @property
        def status_code(self):
            return next(self._side_effect)

        @property
        def content(self):
            return SENDPULSE_GOOD_RESPONSE

    mock_post.return_value = sendpulse()

    assert (
        bool(
            obj.notify(body="body", title="title", notify_type=NotifyType.INFO)
        )
        is False
    )

    assert mock_post.call_count == 4
    # Authentication
    assert (
        mock_post.call_args_list[0][0][0]
        == "https://api.sendpulse.com/oauth/access_token"
    )
    # 401 received
    assert (
        mock_post.call_args_list[1][0][0]
        == "https://api.sendpulse.com/smtp/emails"
    )
    # Re-authenticate
    assert (
        mock_post.call_args_list[2][0][0]
        == "https://api.sendpulse.com/oauth/access_token"
    )
    # Last failed attempt
    assert (
        mock_post.call_args_list[3][0][0]
        == "https://api.sendpulse.com/smtp/emails"
    )

    mock_post.side_effect = None
    request = mock.Mock()
    request.status_code = requests.codes.ok
    request.content = SENDPULSE_GOOD_RESPONSE
    mock_post.return_value = request
    for expires_in in (None, -1, "garbage", 3600, 300000):
        request.content = dumps(
            {
                "access_token": "abc123",
                "expires_in": expires_in,
            }
        )

        # Instantiate our object
        obj = Apprise.instantiate("sendpulse://user@example.com/ci/cs/")

        # Test variations of responses
        obj.notify(body="body", title="title", notify_type=NotifyType.INFO)

        # expires_in is missing
        request.content = dumps(
            {
                "access_token": "abc123",
            }
        )

        # Instantiate our object
        obj = Apprise.instantiate("sendpulse://user@example.com/ci/cs/")
        assert (
            bool(
                obj.notify(
                    body="body", title="title", notify_type=NotifyType.INFO
                )
            )
            is True
        )


@mock.patch("requests.post")
def test_plugin_sendpulse_multiple_cc_bcc(mock_post):
    """
    NotifySendPulse() Multiple CC and BCC entries
    """
    request = mock.Mock()
    request.status_code = requests.codes.ok
    request.content = SENDPULSE_GOOD_RESPONSE

    # Prepare Mock
    mock_post.return_value = request

    obj = Apprise.instantiate(
        "sendpulse://user@example.com/ci/cs/to@example.com"
        "?cc=Alice<a@example.com>,b@example.com"
        "&bcc=Carol<c@example.com>,d@example.com"
    )
    assert isinstance(obj, NotifySendPulse)

    assert (
        bool(
            obj.notify(body="body", title="title", notify_type=NotifyType.INFO)
        )
        is True
    )

    # Authentication + 1 email
    assert mock_post.call_count == 2

    payload = loads(mock_post.call_args_list[1][1]["data"])
    cc = sorted(payload["email"]["cc"], key=lambda x: x["email"])
    bcc = sorted(payload["email"]["bcc"], key=lambda x: x["email"])

    assert cc == [
        {"email": "a@example.com", "name": "Alice"},
        {"email": "b@example.com"},
    ]
    assert bcc == [
        {"email": "c@example.com", "name": "Carol"},
        {"email": "d@example.com"},
    ]


@mock.patch("requests.post")
def test_plugin_sendpulse_cc_per_target(mock_post):
    """NotifySendPulse() does not carry one target's cc into the next."""
    request = mock.Mock()
    request.status_code = requests.codes.ok
    request.content = SENDPULSE_GOOD_RESPONSE

    # Prepare Mock
    mock_post.return_value = request

    # b@example.com is both a target and a cc
    obj = Apprise.instantiate(
        "sendpulse://user@example.com/ci/cs/a@example.com/b@example.com"
        "?cc=b@example.com"
    )
    assert isinstance(obj, NotifySendPulse)
    assert obj.notify(body="body") is True

    # Authentication + 1 email per target
    assert mock_post.call_count == 3

    emails = {}
    for call in mock_post.call_args_list[1:]:
        payload = loads(call[1]["data"])["email"]
        emails[payload["to"][0]["email"]] = payload

    # a@example.com is sent a copy to b@example.com
    assert emails["a@example.com"]["cc"] == [{"email": "b@example.com"}]

    # b@example.com is not also sent a copy to itself
    assert "cc" not in emails["b@example.com"]


def test_plugin_sendpulse_fail_cases():
    """
    NotifySendPulse() Fail Cases

    """

    # no client_id
    with pytest.raises(AppriseImproperlyConfigured):
        NotifySendPulse(
            client_id="abcd", client_secret=None, from_addr="user@example.com"
        )

    with pytest.raises(AppriseImproperlyConfigured):
        NotifySendPulse(
            client_id=None,
            client_secret="abcd123",
            from_addr="user@example.com",
        )

    # invalid from email
    with pytest.raises(AppriseImproperlyConfigured):
        NotifySendPulse(
            client_id="abcd", client_secret="abcd456", from_addr="!invalid"
        )

    # no email
    with pytest.raises(AppriseImproperlyConfigured):
        NotifySendPulse(
            client_id="abcd", client_secret="abcd789", from_addr=None
        )

    # Invalid To email address
    NotifySendPulse(
        client_id="abcd",
        client_secret="abcd321",
        from_addr="user@example.com",
        targets="!invalid",
    )

    # Test invalid bcc/cc entries mixed with good ones
    assert isinstance(
        NotifySendPulse(
            client_id="abcd",
            client_secret="abcd654",
            from_addr="l2g@example.com",
            bcc=("abc@def.com", "!invalid"),
            cc=("abc@test.org", "!invalid"),
        ),
        NotifySendPulse,
    )


@mock.patch("requests.post")
def test_plugin_sendpulse_attachments(mock_post):
    """
    NotifySendPulse() Attachments

    """

    request = mock.Mock()
    request.status_code = requests.codes.ok
    request.content = SENDPULSE_GOOD_RESPONSE

    # Prepare Mock
    mock_post.return_value = request

    path = os.path.join(TEST_VAR_DIR, "apprise-test.gif")
    attach = AppriseAttachment(path)
    obj = Apprise.instantiate("sendpulse://user@example.com/aaaa/bbbb")
    assert isinstance(obj, NotifySendPulse)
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


@mock.patch("requests.post")
def test_plugin_sendpulse_invalid_recipients_kept(mock_post):
    """NotifySendPulse() keeps invalid recipients so url() never targets
    self."""

    def build(targets):
        return NotifySendPulse(
            user="user",
            host="example.com",
            client_id="abcd",
            client_secret="abcd123",
            targets=targets,
        )

    # No recipients given, so the sender is emailed
    obj = build(None)
    assert obj.targets == ["user@example.com"]
    obj2 = Apprise.instantiate(obj.url(privacy=False))
    assert obj2.targets == ["user@example.com"]

    # Separators alone count the same as no recipients at all
    obj = build(";, ,")
    assert obj.targets == ["user@example.com"]
    obj2 = Apprise.instantiate(obj.url(privacy=False))
    assert obj2.targets == ["user@example.com"]

    # Every recipient is invalid, so nobody is emailed
    obj = build(["invalid", "bad@"])
    assert obj.targets == []
    assert obj.invalid_targets == ["invalid", "bad@"]
    assert len(obj) == 1

    # Reading the URL back still emails nobody, never the sender
    obj2 = Apprise.instantiate(obj.url(privacy=False))
    assert obj2.targets == []
    assert obj2.invalid_targets == ["invalid", "bad@"]

    # Sending fails without contacting the server at all
    assert obj2.notify(body="body") is False
    assert mock_post.call_count == 0


@mock.patch("requests.post")
def test_plugin_sendpulse_to_display_names(mock_post):
    """NotifySendPulse() keeps To display names through url()."""
    request = mock.Mock()
    request.status_code = requests.codes.ok
    request.content = SENDPULSE_GOOD_RESPONSE
    mock_post.return_value = request

    obj = Apprise.instantiate(
        "sendpulse://user@example.com/ci/cs/"
        "?to=Chris Smith <chris@example.com>,"
        "%22Doe%2C Jane%22 <jane@example.com>"
    )
    assert isinstance(obj, NotifySendPulse)

    expected = [
        [{"email": "chris@example.com", "name": "Chris Smith"}],
        [{"email": "jane@example.com", "name": "Doe, Jane"}],
    ]

    # The names are sent, and are still sent after a url() round trip
    for o in (obj, Apprise.instantiate(obj.url(privacy=False))):
        assert isinstance(o, NotifySendPulse)
        assert o.targets == ["chris@example.com", "jane@example.com"]

        mock_post.reset_mock()
        assert o.notify(body="body", title="title") is True
        assert [
            loads(call[1]["data"])["email"]["to"]
            for call in mock_post.call_args_list
            if call[0][0] != NotifySendPulse.notify_oauth_url
        ] == expected


@mock.patch("requests.post")
def test_plugin_sendpulse_unicode_copy_names(mock_post):
    """NotifySendPulse() keeps non-ASCII cc and bcc names through url()."""
    request = mock.Mock()
    request.status_code = requests.codes.ok
    request.content = SENDPULSE_GOOD_RESPONSE
    mock_post.return_value = request

    obj = Apprise.instantiate(
        "sendpulse://user@example.com/ci/cs/a@example.com"
        "?cc=Zo%C3%AB M%C3%BCller <zoe@example.com>"
        "&bcc=%C3%9Cnal <unal@example.com>"
    )
    assert isinstance(obj, NotifySendPulse)

    # The names are sent as given, and are still sent after a url()
    # round trip rather than as RFC 2047 encoded text
    for o in (obj, Apprise.instantiate(obj.url(privacy=False))):
        assert isinstance(o, NotifySendPulse)

        mock_post.reset_mock()
        assert o.notify(body="body", title="title") is True
        payload = next(
            loads(call[1]["data"])["email"]
            for call in mock_post.call_args_list
            if call[0][0] != NotifySendPulse.notify_oauth_url
        )
        assert payload["cc"] == [
            {"email": "zoe@example.com", "name": "Zoë Müller"}
        ]
        assert payload["bcc"] == [
            {"email": "unal@example.com", "name": "Ünal"}
        ]
