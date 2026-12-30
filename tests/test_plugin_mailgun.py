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
import logging
import os
from unittest import mock

from helpers import AppriseURLTester
import pytest
import requests

from apprise import Apprise, AppriseAttachment, NotifyType
from apprise.exception import AppriseImproperlyConfigured
from apprise.plugins.mailgun import NotifyMailgun

logging.disable(logging.CRITICAL)

# Attachment Directory
TEST_VAR_DIR = os.path.join(os.path.dirname(__file__), "var")

# Our Testing URLs
apprise_url_tests = (
    (
        "mailgun://",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "mailgun://:@/",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    # No Token specified
    (
        "mailgun://user@localhost.localdomain",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    # Token is valid, but no user name specified
    (
        "mailgun://localhost.localdomain/{}-{}-{}".format(
            "a" * 32, "b" * 8, "c" * 8
        ),
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    # Invalid from email address
    (
        'mailgun://"@localhost.localdomain/{}-{}-{}'.format(
            "a" * 32, "b" * 8, "c" * 8
        ),
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    # No To email address, but everything else is valid
    (
        "mailgun://user@localhost.localdomain/{}-{}-{}".format(
            "a" * 32, "b" * 8, "c" * 8
        ),
        {
            "instance": NotifyMailgun,
        },
    ),
    (
        "mailgun://user@localhost.localdomain/{}-{}-{}?format=markdown".format(
            "a" * 32, "b" * 8, "c" * 8
        ),
        {
            "instance": NotifyMailgun,
        },
    ),
    (
        "mailgun://user@localhost.localdomain/{}-{}-{}?format=html".format(
            "a" * 32, "b" * 8, "c" * 8
        ),
        {
            "instance": NotifyMailgun,
        },
    ),
    (
        "mailgun://user@localhost.localdomain/{}-{}-{}?format=text".format(
            "a" * 32, "b" * 8, "c" * 8
        ),
        {
            "instance": NotifyMailgun,
        },
    ),
    # valid url with region specified (case insensitve)
    (
        "mailgun://user@localhost.localdomain/{}-{}-{}?region=uS".format(
            "a" * 32, "b" * 8, "c" * 8
        ),
        {
            "instance": NotifyMailgun,
        },
    ),
    # valid url with region specified (case insensitve)
    (
        "mailgun://user@localhost.localdomain/{}-{}-{}?region=EU".format(
            "a" * 32, "b" * 8, "c" * 8
        ),
        {
            "instance": NotifyMailgun,
        },
    ),
    # invalid url with region specified (case insensitve)
    (
        "mailgun://user@localhost.localdomain/{}-{}-{}?region=invalid".format(
            "a" * 32, "b" * 8, "c" * 8
        ),
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    # Use of both 'name' and 'from' together; these are synonymous
    (
        "mailgun://user@localhost.localdomain/{}-{}-{}?"
        "from=jack@gmail.com&name=Jason<jason@gmail.com>".format(
            "a" * 32, "b" * 8, "c" * 8
        ),
        {"instance": NotifyMailgun},
    ),
    # headers
    (
        "mailgun://user@localhost.localdomain/{}-{}-{}"
        "?+X-Customer-Campaign-ID=Apprise".format("a" * 32, "b" * 8, "c" * 8),
        {
            "instance": NotifyMailgun,
        },
    ),
    # template tokens
    (
        "mailgun://user@localhost.localdomain/{}-{}-{}"
        "?:name=Chris&:status=admin".format("a" * 32, "b" * 8, "c" * 8),
        {
            "instance": NotifyMailgun,
        },
    ),
    # We can use the `from=` directive as well:
    (
        "mailgun://user@localhost.localdomain/{}-{}-{}"
        "?:from=Chris&:status=admin".format("a" * 32, "b" * 8, "c" * 8),
        {
            "instance": NotifyMailgun,
        },
    ),
    # bcc and cc
    (
        "mailgun://user@localhost.localdomain/{}-{}-{}"
        "?bcc=user@example.com&cc=user2@example.com".format(
            "a" * 32, "b" * 8, "c" * 8
        ),
        {
            "instance": NotifyMailgun,
        },
    ),
    # One To Email address
    (
        "mailgun://user@localhost.localdomain/{}-{}-{}/test@example.com".format(
            "a" * 32, "b" * 8, "c" * 8
        ),
        {
            "instance": NotifyMailgun,
        },
    ),
    (
        "mailgun://user@localhost.localdomain/"
        "{}-{}-{}?to=test@example.com".format("a" * 32, "b" * 8, "c" * 8),
        {"instance": NotifyMailgun},
    ),
    # One To Email address, a from name specified too
    (
        "mailgun://user@localhost.localdomain/{}-{}-{}/"
        'test@example.com?name="Frodo"'.format("a" * 32, "b" * 8, "c" * 8),
        {"instance": NotifyMailgun},
    ),
    # Invalid 'To' Email address
    (
        "mailgun://user@localhost.localdomain/{}-{}-{}/invalid".format(
            "a" * 32, "b" * 8, "c" * 8
        ),
        {
            "instance": NotifyMailgun,
            # Expected notify() response
            "notify_response": False,
        },
    ),
    # Multiple 'To', 'Cc', and 'Bcc' addresses (with invalid ones)
    (
        "mailgun://user@example.com/{}-{}-{}/{}?bcc={}&cc={}".format(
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
            "instance": NotifyMailgun,
        },
    ),
    (
        "mailgun://user@localhost.localdomain/{}-{}-{}".format(
            "a" * 32, "b" * 8, "c" * 8
        ),
        {
            "instance": NotifyMailgun,
            # force a failure
            "response": False,
            "requests_response_code": requests.codes.internal_server_error,
        },
    ),
    (
        "mailgun://user@localhost.localdomain/{}-{}-{}".format(
            "a" * 32, "b" * 8, "c" * 8
        ),
        {
            "instance": NotifyMailgun,
            # throw a bizarre code forcing us to fail to look it up
            "response": False,
            "requests_response_code": 999,
        },
    ),
    (
        "mailgun://user@localhost.localdomain/{}-{}-{}".format(
            "a" * 32, "b" * 8, "c" * 8
        ),
        {
            "instance": NotifyMailgun,
            # Throws a series of i/o exceptions with this flag
            # is set and tests that we gracefully handle them
            "test_requests_exceptions": True,
        },
    ),
)


def test_plugin_mailgun_urls():
    """NotifyMailgun() Apprise URLs."""

    # Run our general tests
    AppriseURLTester(tests=apprise_url_tests).run_all()


@mock.patch("requests.post")
def test_plugin_mailgun_attachments(mock_post):
    """NotifyMailgun() Attachments."""

    okay_response = requests.Request()
    okay_response.status_code = requests.codes.ok
    okay_response.content = ""

    # Assign our mock object our return value
    mock_post.return_value = okay_response

    # API Key
    apikey = "abc123"

    obj = Apprise.instantiate(f"mailgun://user@localhost.localdomain/{apikey}")
    assert isinstance(obj, NotifyMailgun)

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

    # Do it again, but fail on the third file
    with mock.patch(
        "builtins.open", side_effect=(mock.Mock(), mock.Mock(), OSError())
    ):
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

    with mock.patch("builtins.open") as mock_open:
        mock_fp = mock.Mock()
        mock_fp.seek.side_effect = OSError()
        mock_open.return_value = mock_fp

        # We can't send the message we can't seek through it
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

        mock_post.reset_mock()
        # Fail on the third file; this tests the for-loop inside the seek()
        # section of the code that calls close() on previously opened files
        mock_fp.seek.side_effect = (None, None, OSError())
        mock_open.return_value = mock_fp
        # We can't send the message we can't seek through it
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
        f"mailgun://no-reply@example.com/{apikey}/"
        "user1@example.com/user2@example.com?batch=yes"
    )
    assert isinstance(obj, NotifyMailgun)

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


@mock.patch("requests.post")
def test_plugin_mailgun_closes_files_on_failure(mock_post):
    """Files already opened are closed when a later attachment fails."""

    obj = Apprise.instantiate("mailgun://user@localhost.localdomain/abc123")
    path = os.path.join(TEST_VAR_DIR, "apprise-test.gif")

    # The second attachment is missing
    attach = AppriseAttachment([path, "/invalid/missing.gif"])
    handle = attach[0].open()
    with mock.patch.object(attach[0], "open", return_value=handle):
        assert not obj.notify(body="body", attach=attach)
    assert handle.closed

    # The second attachment can not be opened
    attach = AppriseAttachment([path, path])
    handle = attach[0].open()
    with (
        mock.patch.object(attach[0], "open", return_value=handle),
        mock.patch.object(attach[1], "open", side_effect=OSError()),
    ):
        assert not obj.notify(body="body", attach=attach)
    assert handle.closed

    # Nothing was sent
    assert mock_post.call_count == 0


@mock.patch("requests.post")
def test_plugin_mailgun_header_check(mock_post):
    """NotifyMailgun() Test Header Prep."""

    okay_response = requests.Request()
    okay_response.status_code = requests.codes.ok
    okay_response.content = ""

    # Assign our mock object our return value
    mock_post.return_value = okay_response

    # API Key
    apikey = "abc123"

    obj = Apprise.instantiate(f"mailgun://user@localhost.localdomain/{apikey}")
    assert isinstance(obj, NotifyMailgun)
    assert isinstance(obj.url(), str)

    # No calls made yet
    assert mock_post.call_count == 0

    # Send our notification
    assert (
        bool(
            obj.notify(body="body", title="title", notify_type=NotifyType.INFO)
        )
        is True
    )

    # 2 calls were made, one to perform an email lookup, the second
    # was the notification itself
    assert mock_post.call_count == 1
    assert (
        mock_post.call_args_list[0][0][0]
        == "https://api.mailgun.net/v3/localhost.localdomain/messages"
    )

    payload = mock_post.call_args_list[0][1]["data"]
    assert "from" in payload
    assert payload["from"] == "Apprise <user@localhost.localdomain>"
    assert payload["to"] == "user@localhost.localdomain"

    # Reset our mock object
    mock_post.reset_mock()

    obj = Apprise.instantiate(
        f"mailgun://user@localhost.localdomain/{apikey}?from=Luke%20Skywalker"
    )
    assert isinstance(obj, NotifyMailgun)
    assert isinstance(obj.url(), str)

    # No calls made yet
    assert mock_post.call_count == 0

    # Send our notification
    assert (
        bool(
            obj.notify(body="body", title="title", notify_type=NotifyType.INFO)
        )
        is True
    )

    assert mock_post.call_count == 1
    payload = mock_post.call_args_list[0][1]["data"]
    assert "from" in payload
    assert "to" in payload
    assert payload["from"] == "Luke Skywalker <user@localhost.localdomain>"
    assert payload["to"] == "user@localhost.localdomain"

    # Reset our mock object
    mock_post.reset_mock()

    obj = Apprise.instantiate(
        f"mailgun://user@localhost.localdomain/{apikey}"
        "?from=Luke%20Skywalker<luke@rebels.com>"
    )
    assert isinstance(obj, NotifyMailgun)
    assert isinstance(obj.url(), str)

    # No calls made yet
    assert mock_post.call_count == 0

    # Send our notification
    assert (
        bool(
            obj.notify(body="body", title="title", notify_type=NotifyType.INFO)
        )
        is True
    )

    assert mock_post.call_count == 1
    payload = mock_post.call_args_list[0][1]["data"]
    assert "from" in payload
    assert "to" in payload
    assert payload["from"] == "Luke Skywalker <luke@rebels.com>"
    assert payload["to"] == "luke@rebels.com"

    # Reset our mock object
    mock_post.reset_mock()

    obj = Apprise.instantiate(
        f"mailgun://user@localhost.localdomain/{apikey}?from=luke@rebels.com"
    )
    assert isinstance(obj, NotifyMailgun)
    assert isinstance(obj.url(), str)

    # No calls made yet
    assert mock_post.call_count == 0

    # Send our notification
    assert (
        bool(
            obj.notify(body="body", title="title", notify_type=NotifyType.INFO)
        )
        is True
    )

    assert mock_post.call_count == 1
    payload = mock_post.call_args_list[0][1]["data"]
    assert "from" in payload
    assert "to" in payload
    assert payload["from"] == "luke@rebels.com"
    assert payload["to"] == "luke@rebels.com"


@mock.patch("requests.post")
def test_plugin_mailgun_url_from_round_trip(mock_post):
    """NotifyMailgun() url() keeps the from= address on reload."""

    okay_response = requests.Request()
    okay_response.status_code = requests.codes.ok
    okay_response.content = ""
    mock_post.return_value = okay_response

    apikey = "abc123"

    # Address only
    obj = Apprise.instantiate(
        f"mailgun://user@localhost.localdomain/{apikey}?from=luke@rebels.com"
    )
    assert isinstance(obj, NotifyMailgun)
    assert "from=luke%40rebels.com" in obj.url()

    reloaded = Apprise.instantiate(obj.url())
    assert isinstance(reloaded, NotifyMailgun)
    assert reloaded.from_addr == obj.from_addr

    assert (
        bool(
            reloaded.notify(
                body="body", title="title", notify_type=NotifyType.INFO
            )
        )
        is True
    )
    assert mock_post.call_count == 1
    assert mock_post.call_args_list[0][1]["data"]["from"] == "luke@rebels.com"

    mock_post.reset_mock()

    # Name and address
    obj = Apprise.instantiate(
        f"mailgun://user@localhost.localdomain/{apikey}"
        "?from=Chris<luke@rebels.com>"
    )
    assert isinstance(obj, NotifyMailgun)

    reloaded = Apprise.instantiate(obj.url())
    assert isinstance(reloaded, NotifyMailgun)
    assert reloaded.from_addr[0] == "Chris"
    assert reloaded.from_addr[1] == "luke@rebels.com"
    assert reloaded.from_addr == obj.from_addr

    # Default sender is not written as from=
    obj = Apprise.instantiate(f"mailgun://user@localhost.localdomain/{apikey}")
    assert isinstance(obj, NotifyMailgun)
    assert "from=" not in obj.url()
    assert Apprise.instantiate(obj.url()).from_addr == obj.from_addr

    # The default sender address given on its own adds nothing to the url
    obj = Apprise.instantiate(
        f"mailgun://user@localhost.localdomain/{apikey}"
        "?from=user@localhost.localdomain"
    )
    assert isinstance(obj, NotifyMailgun)
    assert "from=" not in obj.url()
    assert "name=" not in obj.url()

    # A name matching the default app name is still kept with the address
    obj = Apprise.instantiate(
        f"mailgun://user@localhost.localdomain/{apikey}"
        "?from=Apprise<luke@rebels.com>"
    )
    assert isinstance(obj, NotifyMailgun)
    reloaded = Apprise.instantiate(obj.url())
    assert isinstance(reloaded, NotifyMailgun)
    assert tuple(reloaded.from_addr) == ("Apprise", "luke@rebels.com")

    # A named target matching the sender address stays in the url
    obj = Apprise.instantiate(
        f"mailgun://user@localhost.localdomain/{apikey}"
        "/Luke:luke@rebels.com?from=luke@rebels.com"
    )
    assert isinstance(obj, NotifyMailgun)
    reloaded = Apprise.instantiate(obj.url())
    assert isinstance(reloaded, NotifyMailgun)
    assert reloaded.targets == [("Luke", "luke@rebels.com")]


@pytest.mark.parametrize("field", ["cc", "bcc"])
@mock.patch("requests.post")
def test_plugin_mailgun_copy_recipients_per_request(mock_post, field):
    """Copy fields only include recipients for the current request."""

    sent = []

    def post(*args, **kwargs):
        sent.append(kwargs["data"].copy())
        return mock.Mock(status_code=requests.codes.ok, content=b"")

    mock_post.side_effect = post
    obj = Apprise.instantiate(
        "mailgun://user@localhost.localdomain/abc123"
        f"/a@example.com/b@example.com?batch=no&{field}=b@example.com"
        "&+X-Campaign=Apprise"
    )

    assert obj.send(body="test") is True

    first, second = sent
    assert first["to"] == "a@example.com"
    assert first[field] == "b@example.com"
    assert second["to"] == "b@example.com"
    assert "cc" not in second
    assert "bcc" not in second
    assert first["h:X-Campaign"] == second["h:X-Campaign"] == "Apprise"


def test_plugin_mailgun_cc_bcc_invalid_branch():
    """NotifyMailgun() CC/BCC validation: invalid entries are dropped."""

    # API key and a valid 'from' address (required by __init__)
    apikey = "abc123"

    # Build a NotifyMailgun with:
    #   cc  = one valid address + one that parse_emails passes but is_email
    #         rejects, exercising the invalid-address branch.
    #         A list must be used -- parse_emails filters invalid tokens out
    #         of comma-separated strings before is_email is ever called.
    #   bcc = the same arrangement for the BCC validation branch
    obj = NotifyMailgun(
        apikey=apikey,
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


def test_plugin_mailgun_cc_names():
    """NotifyMailgun() url() keeps the display names of CC addresses."""
    obj = Apprise.instantiate(
        "mailgun://user@localhost.localdomain/apikey/new@example.com"
        "?cc=Chris<l2g@nuxref.com>,plain@example.com"
    )
    assert isinstance(obj, NotifyMailgun)
    assert obj.names["l2g@nuxref.com"] == "Chris"
    assert obj.names["plain@example.com"] is False

    url = obj.url()
    assert "Chris%3Al2g%40nuxref.com" in url

    # The names survive a round trip through url()
    obj2 = Apprise.instantiate(url)
    assert isinstance(obj2, NotifyMailgun)
    assert obj2.cc == obj.cc
    assert obj2.names["l2g@nuxref.com"] == "Chris"
    assert obj2.names["plain@example.com"] is False


def test_plugin_mailgun_non_string_region():
    """Verify a region that isn't a string is rejected cleanly."""

    # Reject non-string regions with the plugin's configuration error.
    for region in (42, 4.2, True, b"us", ["us"], {"region": "us"}, object()):
        with pytest.raises(AppriseImproperlyConfigured):
            NotifyMailgun(
                host="localhost.localdomain",
                user="user",
                apikey="a" * 32,
                targets=["user@example.com"],
                region_name=region,
            )


def test_plugin_mailgun_invalid_recipients_kept():
    """Invalid recipients never fall back to the sender's address."""

    # Read our settings from a URL so only the recipients change below
    kwargs = NotifyMailgun.parse_url(
        "mailgun://user@localhost.localdomain/{}-{}-{}".format(
            "a" * 32, "b" * 8, "c" * 8
        )
    )

    # No recipients given, so we notify ourselves
    obj = NotifyMailgun(**dict(kwargs, targets=None))
    assert obj.targets == [(False, "user@localhost.localdomain")]

    # Text holding only separators is the same as no recipients given
    obj = NotifyMailgun(**dict(kwargs, targets=" ; , "))
    assert obj.targets == [(False, "user@localhost.localdomain")]

    # Every recipient is invalid, so there is nobody to notify
    obj = NotifyMailgun(**dict(kwargs, targets=["invalid", "bad@"]))
    assert obj.targets == []
    assert sorted(obj.invalid_targets) == ["bad@", "invalid"]

    # Reloading our URL keeps it that way instead of using the sender
    obj = Apprise.instantiate(obj.url(privacy=False))
    assert isinstance(obj, NotifyMailgun)
    assert obj.targets == []
    assert sorted(obj.invalid_targets) == ["bad@", "invalid"]
