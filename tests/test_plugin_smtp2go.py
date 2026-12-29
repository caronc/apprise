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

from helpers import AppriseURLTester
import pytest
import requests

from apprise import Apprise, AppriseAttachment, NotifyType
from apprise.exception import AppriseImproperlyConfigured
from apprise.plugins.smtp2go import NotifySMTP2Go

logging.disable(logging.CRITICAL)

# Attachment Directory
TEST_VAR_DIR = os.path.join(os.path.dirname(__file__), "var")

# Our Testing URLs
apprise_url_tests = (
    (
        "smtp2go://",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "smtp2go://:@/",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    # No Token specified
    (
        "smtp2go://user@localhost.localdomain",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    # Token is valid, but no user name specified
    (
        "smtp2go://localhost.localdomain/{}-{}-{}".format(
            "a" * 32, "b" * 8, "c" * 8
        ),
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    # Invalid from email address
    (
        'smtp2go://"@localhost.localdomain/{}-{}-{}'.format(
            "a" * 32, "b" * 8, "c" * 8
        ),
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    # No To email address, but everything else is valid
    (
        "smtp2go://user@localhost.localdomain/{}-{}-{}".format(
            "a" * 32, "b" * 8, "c" * 8
        ),
        {
            "instance": NotifySMTP2Go,
        },
    ),
    (
        "smtp2go://user@localhost.localdomain/{}-{}-{}?format=markdown".format(
            "a" * 32, "b" * 8, "c" * 8
        ),
        {
            "instance": NotifySMTP2Go,
        },
    ),
    (
        "smtp2go://user@localhost.localdomain/{}-{}-{}?format=html".format(
            "a" * 32, "b" * 8, "c" * 8
        ),
        {
            "instance": NotifySMTP2Go,
        },
    ),
    (
        "smtp2go://user@localhost.localdomain/{}-{}-{}?format=text".format(
            "a" * 32, "b" * 8, "c" * 8
        ),
        {
            "instance": NotifySMTP2Go,
        },
    ),
    # headers
    (
        "smtp2go://user@localhost.localdomain/{}-{}-{}"
        "?+X-Customer-Campaign-ID=Apprise".format("a" * 32, "b" * 8, "c" * 8),
        {
            "instance": NotifySMTP2Go,
            "force_debug": True,
        },
    ),
    # bcc and cc
    (
        "smtp2go://user@localhost.localdomain/{}-{}-{}"
        "?bcc=user@example.com&cc=user2@example.com".format(
            "a" * 32, "b" * 8, "c" * 8
        ),
        {
            "instance": NotifySMTP2Go,
        },
    ),
    # One To Email address
    (
        "smtp2go://user@localhost.localdomain/{}-{}-{}/test@example.com".format(
            "a" * 32, "b" * 8, "c" * 8
        ),
        {
            "instance": NotifySMTP2Go,
        },
    ),
    (
        "smtp2go://user@localhost.localdomain/"
        "{}-{}-{}?to=test@example.com".format("a" * 32, "b" * 8, "c" * 8),
        {"instance": NotifySMTP2Go},
    ),
    # One To Email address, a from name specified too
    (
        "smtp2go://user@localhost.localdomain/{}-{}-{}/"
        'test@example.com?name="Frodo"'.format("a" * 32, "b" * 8, "c" * 8),
        {"instance": NotifySMTP2Go},
    ),
    # Invalid 'To' Email address
    (
        "smtp2go://user@localhost.localdomain/{}-{}-{}/invalid".format(
            "a" * 32, "b" * 8, "c" * 8
        ),
        {
            "instance": NotifySMTP2Go,
            # Expected notify() response
            "notify_response": False,
        },
    ),
    # Multiple 'To', 'Cc', and 'Bcc' addresses (with invalid ones)
    (
        "smtp2go://user@example.com/{}-{}-{}/{}?bcc={}&cc={}".format(
            "a" * 32,
            "b" * 8,
            "c" * 8,
            "/".join(
                ("user1@example.com", "invalid", "User2:user2@example.com")
            ),
            ",".join(("user3@example.com", "i@v", "User1:user1@example.com")),
            ",".join(("user4@example.com", "g@r@b", "Da:user5@example.com")),
        ),
        {
            "instance": NotifySMTP2Go,
        },
    ),
    (
        "smtp2go://user@localhost.localdomain/{}-{}-{}".format(
            "a" * 32, "b" * 8, "c" * 8
        ),
        {
            "instance": NotifySMTP2Go,
            # force a failure
            "response": False,
            "requests_response_code": requests.codes.internal_server_error,
        },
    ),
    (
        "smtp2go://user@localhost.localdomain/{}-{}-{}".format(
            "a" * 32, "b" * 8, "c" * 8
        ),
        {
            "instance": NotifySMTP2Go,
            # throw a bizarre code forcing us to fail to look it up
            "response": False,
            "requests_response_code": 999,
        },
    ),
    (
        "smtp2go://user@localhost.localdomain/{}-{}-{}".format(
            "a" * 32, "b" * 8, "c" * 8
        ),
        {
            "instance": NotifySMTP2Go,
            # Throws a series of i/o exceptions with this flag
            # is set and tests that we gracefully handle them
            "test_requests_exceptions": True,
        },
    ),
)


def test_plugin_smtp2go_urls():
    """NotifySMTP2Go() Apprise URLs."""

    # Run our general tests
    AppriseURLTester(tests=apprise_url_tests).run_all()


@mock.patch("requests.post")
def test_plugin_smtp2go_attachments(mock_post):
    """NotifySMTP2Go() Attachments."""

    okay_response = requests.Request()
    okay_response.status_code = requests.codes.ok
    okay_response.content = ""

    # Assign our mock object our return value
    mock_post.return_value = okay_response

    # API Key
    apikey = "abc123"

    obj = Apprise.instantiate(f"smtp2go://user@localhost.localdomain/{apikey}")
    assert isinstance(obj, NotifySMTP2Go)

    # Test Valid Attachment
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

    # Test invalid attachment
    path = os.path.join(TEST_VAR_DIR, "/invalid/path/to/an/invalid/file.jpg")
    assert (
        bool(
            obj.notify(
                body="body",
                title="title",
                notify_type=NotifyType.INFO,
                attach=path,
            )
        )
        is False
    )

    mock_post.return_value = None
    mock_post.side_effect = OSError()
    # We can't send the message if we can't read the attachment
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

    # Test Valid Attachment (load 3)
    path = (
        os.path.join(TEST_VAR_DIR, "apprise-test.gif"),
        os.path.join(TEST_VAR_DIR, "apprise-test.gif"),
        os.path.join(TEST_VAR_DIR, "apprise-test.gif"),
    )
    attach = AppriseAttachment(path)

    # Return our good configuration
    mock_post.side_effect = None
    mock_post.return_value = okay_response
    with mock.patch("builtins.open", side_effect=OSError()):
        # We can't send the message we can't open the attachment for reading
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

    # test the handling of our batch modes
    obj = Apprise.instantiate(
        f"smtp2go://no-reply@example.com/{apikey}/"
        "user1@example.com/user2@example.com?batch=yes"
    )
    assert isinstance(obj, NotifySMTP2Go)

    # objects will be combined into a single post in batch mode
    assert len(obj) == 1

    # Force our batch to break into separate messages
    obj.default_batch_size = 1

    # We'll send 2 messages now
    assert len(obj) == 2

    mock_post.reset_mock()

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
    assert mock_post.call_count == 2

    # single batch
    mock_post.reset_mock()
    # We'll send 1 message
    obj.default_batch_size = 2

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


def test_plugin_smtp2go_cc_bcc_invalid_branch():
    """NotifySMTP2Go() CC/BCC validation: invalid entries are dropped."""

    # Build a NotifySMTP2Go with:
    #   cc  = one valid address + one that parse_emails passes through but
    #         is_email rejects (hits the FALSE branch in the CC loop).
    #         A list must be used -- parse_emails filters invalid tokens out
    #         of comma-separated strings before is_email is ever called.
    #   bcc = same, for the FALSE branch in the BCC loop
    obj = NotifySMTP2Go(
        apikey="abc123",
        targets=["user@example.com"],
        cc=["good@example.com", "notanemail"],
        bcc=["bcc@example.com", "alsonotanemail"],
        user="user",
        host="example.com",
    )

    # Valid CC entry was added; invalid one was silently dropped
    assert "good@example.com" in obj.cc
    assert len(obj.cc) == 1

    # Valid BCC entry was added; invalid one was silently dropped
    assert "bcc@example.com" in obj.bcc
    assert len(obj.bcc) == 1


def test_plugin_smtp2go_cc_names():
    """NotifySMTP2Go() url() keeps the display names of CC addresses."""
    obj = Apprise.instantiate(
        "smtp2go://user@localhost.localdomain/apikey/new@example.com"
        "?cc=Chris<l2g@nuxref.com>,plain@example.com"
    )
    assert isinstance(obj, NotifySMTP2Go)
    assert obj.names["l2g@nuxref.com"] == "Chris"
    assert obj.names["plain@example.com"] is False

    url = obj.url()
    assert "Chris%3Al2g%40nuxref.com" in url

    # The names survive a round trip through url()
    obj2 = Apprise.instantiate(url)
    assert isinstance(obj2, NotifySMTP2Go)
    assert obj2.cc == obj.cc
    assert obj2.names["l2g@nuxref.com"] == "Chris"
    assert obj2.names["plain@example.com"] is False


def test_plugin_smtp2go_invalid_recipients_kept():
    """NotifySMTP2Go() keeps invalid recipients so url() never targets self."""

    def build(targets):
        return NotifySMTP2Go(
            user="user", host="example.com", apikey="a" * 32, targets=targets
        )

    # No recipients given, so the sender is emailed
    obj = build(None)
    assert obj.targets == [(False, "user@example.com")]
    obj2 = Apprise.instantiate(obj.url(privacy=False))
    assert obj2.targets == [(False, "user@example.com")]

    # Separators alone count the same as no recipients at all
    obj = build(";, ,")
    assert obj.targets == [(False, "user@example.com")]
    obj2 = Apprise.instantiate(obj.url(privacy=False))
    assert obj2.targets == [(False, "user@example.com")]

    # Every recipient is invalid, so nobody is emailed
    obj = build(["invalid", "bad@"])
    assert obj.targets == []
    assert obj.invalid_targets == ["invalid", "bad@"]

    # Reading the URL back still emails nobody, never the sender
    obj2 = Apprise.instantiate(obj.url(privacy=False))
    assert obj2.targets == []
    assert obj2.invalid_targets == ["invalid", "bad@"]


@pytest.mark.parametrize(
    "data,expected",
    [
        # Accepted
        ({"succeeded": 1, "failed": 0, "failures": [], "email_id": "a"}, True),
        # The counters are optional
        ({"email_id": "a"}, True),
        # Failed
        ({"succeeded": 0, "failed": 1, "failures": ["my reason"]}, False),
        ({"succeeded": 0, "failed": 1}, False),
        ({"failures": ["my reason"]}, False),
        # Nothing to go on but the HTTP status
        ({"failed": None, "failures": None}, True),
        ({"failed": "?", "failures": "?"}, True),
        ({}, True),
        ([], True),
        (None, True),
    ],
)
@mock.patch("requests.post")
def test_plugin_smtp2go_failed(mock_post, data, expected):
    """NotifySMTP2Go() reports emails that failed with an HTTP 200."""
    mock_post.return_value = mock.Mock(
        content=dumps({"request_id": "abc", "data": data}).encode(),
        status_code=requests.codes.ok,
    )

    obj = Apprise.instantiate("smtp2go://user@localhost.localdomain/abc123")
    assert isinstance(obj, NotifySMTP2Go)
    assert obj.send(body="test") is expected


@pytest.mark.parametrize("content", [b"[]", b"not json", b"", None])
@mock.patch("requests.post")
def test_plugin_smtp2go_unreadable_reply(mock_post, content):
    """NotifySMTP2Go() trusts the HTTP status if the reply can't be read."""
    mock_post.return_value = mock.Mock(
        content=content, status_code=requests.codes.ok
    )

    obj = Apprise.instantiate("smtp2go://user@localhost.localdomain/abc123")
    assert obj.send(body="test") is True


@mock.patch("requests.post")
def test_plugin_smtp2go_failed_log(mock_post, caplog):
    """NotifySMTP2Go() keeps the reply to a failed email out of warnings."""
    mock_post.return_value = mock.Mock(
        content=b'{"data": {"failed": 1, "failures": ["my reason"]}}',
        status_code=requests.codes.ok,
    )

    obj = Apprise.instantiate("smtp2go://user@localhost.localdomain/abc123")
    logging.disable(logging.NOTSET)
    try:
        with caplog.at_level(logging.DEBUG, logger="apprise"):
            assert obj.send(body="test") is False

    finally:
        logging.disable(logging.CRITICAL)

    warnings = [
        r.getMessage() for r in caplog.records if r.levelno == logging.WARNING
    ]
    assert len(warnings) == 1
    assert "my reason" not in warnings[0]

    # The reply is still there for those who need to debug
    assert "my reason" in caplog.text


@mock.patch("requests.post")
def test_plugin_smtp2go_failed_retry(mock_post):
    """NotifySMTP2Go() retries only the emails that failed."""

    def respond(*args, **kwargs):
        # The second recipient is always refused
        failed = int("user2@example.com" in loads(kwargs["data"])["to"][0])
        return mock.Mock(
            content=dumps({"data": {"failed": failed}}).encode(),
            status_code=requests.codes.ok,
        )

    mock_post.side_effect = respond

    aobj = Apprise()
    assert aobj.add(
        "smtp2go://no-reply@example.com/abc123/"
        "user1@example.com/user2@example.com?retry=1&wait=0"
    )
    assert not aobj.notify(body="test")

    sent = [loads(c[1]["data"])["to"][0] for c in mock_post.call_args_list]
    assert sum("user1@example.com" in to for to in sent) == 1
    assert sum("user2@example.com" in to for to in sent) == 2
