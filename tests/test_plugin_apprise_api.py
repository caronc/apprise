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
from urllib.parse import quote

from helpers import AppriseURLTester
import pytest
import requests

from apprise import Apprise, AppriseAttachment, NotifyFormat, NotifyType
from apprise.exception import AppriseImproperlyConfigured
from apprise.plugins.apprise_api import NotifyAppriseAPI

logging.disable(logging.CRITICAL)

# Attachment Directory
TEST_VAR_DIR = os.path.join(os.path.dirname(__file__), "var")

# Our Testing URLs
apprise_url_tests = (
    (
        "apprise://",
        {
            # invalid url (not complete)
            "instance": None,
        },
    ),
    # A a bad url
    (
        "apprise://:@/",
        {
            "instance": None,
        },
    ),
    # No token specified
    (
        "apprise://localhost",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    # invalid token
    (
        "apprise://localhost/!",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    # No token specified (whitespace is trimmed)
    (
        "apprise://localhost/%%20",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    # A valid URL with Token
    (
        "apprise://localhost/%s" % ("a" * 32),
        {
            "instance": NotifyAppriseAPI,
            # Our expected url(privacy=True) startswith() response:
            "privacy_url": "apprise://localhost/a...a/",
            "force_debug": True,
        },
    ),
    # A valid URL with long Token
    (
        "apprise://localhost/%s" % ("a" * 128),
        {
            "instance": NotifyAppriseAPI,
            # Our expected url(privacy=True) startswith() response:
            "privacy_url": "apprise://localhost/a...a/",
        },
    ),
    # A Token with letters from another language
    (
        "apprise://localhost/caf%C3%A9_1",
        {
            "instance": NotifyAppriseAPI,
            # Our expected url(privacy=True) startswith() response:
            "privacy_url": "apprise://localhost/c...1/",
        },
    ),
    # A Token can not hold a space
    (
        "apprise://localhost/my%20token",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    # A Token can not be longer than 128 characters
    (
        "apprise://localhost/%s" % ("a" * 129),
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    # A valid URL with Token (using port)
    (
        "apprise://localhost:8080/%s" % ("b" * 32),
        {
            "instance": NotifyAppriseAPI,
            # Our expected url(privacy=True) startswith() response:
            "privacy_url": "apprise://localhost:8080/b...b/",
        },
    ),
    # A secure (https://) reference
    (
        "apprises://localhost/%s" % ("c" * 32),
        {
            "instance": NotifyAppriseAPI,
            # Our expected url(privacy=True) startswith() response:
            "privacy_url": "apprises://localhost/c...c/",
        },
    ),
    # support to= keyword
    (
        "apprises://localhost/?to=%s" % ("e" * 32),
        {
            "instance": NotifyAppriseAPI,
            "privacy_url": "apprises://localhost/e...e/",
        },
    ),
    # support token= keyword (even when passed with to=, token over-rides)
    (
        "apprise://localhost/?token={}&to={}".format("f" * 32, "abcd"),
        {
            "instance": NotifyAppriseAPI,
            "privacy_url": "apprise://localhost/f...f/",
        },
    ),
    # Test tags
    (
        "apprise://localhost/?token={}&tags=admin,team".format("abcd"),
        {
            "instance": NotifyAppriseAPI,
            "privacy_url": "apprise://localhost/a...d/",
        },
    ),
    # Test Format string
    (
        "apprise://user@localhost/mytoken0/?format=markdown",
        {
            "instance": NotifyAppriseAPI,
            "privacy_url": "apprise://user@localhost/m...0/",
        },
    ),
    (
        "apprise://user@localhost/mytoken1/",
        {
            "instance": NotifyAppriseAPI,
            "privacy_url": "apprise://user@localhost/m...1/",
        },
    ),
    # Version 1 keeps the configuration ID in the request path.
    (
        "apprise://localhost/mytoken1/?v=1",
        {
            "instance": NotifyAppriseAPI,
        },
    ),
    # Invalid versions are rejected.
    (
        "apprise://localhost/mytoken1/?version=3",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "apprise://localhost:8080/mytoken/",
        {
            "instance": NotifyAppriseAPI,
        },
    ),
    (
        "apprise://user:pass@localhost:8080/mytoken2/",
        {
            "instance": NotifyAppriseAPI,
            "privacy_url": "apprise://user:****@localhost:8080/m...2/",
        },
    ),
    (
        "apprises://localhost/mytoken/",
        {
            "instance": NotifyAppriseAPI,
        },
    ),
    (
        "apprises://user:pass@localhost/mytoken3/",
        {
            "instance": NotifyAppriseAPI,
            # Our expected url(privacy=True) startswith() response:
            "privacy_url": "apprises://user:****@localhost/m...3/",
        },
    ),
    (
        "apprises://localhost:8080/mytoken4/",
        {
            "instance": NotifyAppriseAPI,
            # Our expected url(privacy=True) startswith() response:
            "privacy_url": "apprises://localhost:8080/m...4/",
        },
    ),
    (
        "apprises://localhost:8080/abc123/?method=json",
        {
            "instance": NotifyAppriseAPI,
            # Our expected url(privacy=True) startswith() response:
            "privacy_url": "apprises://localhost:8080/a...3/",
        },
    ),
    (
        "apprises://localhost:8080/abc123/?method=form",
        {
            "instance": NotifyAppriseAPI,
            # Our expected url(privacy=True) startswith() response:
            "privacy_url": "apprises://localhost:8080/a...3/",
        },
    ),
    # Invalid method specified
    (
        "apprises://localhost:8080/abc123/?method=invalid",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "apprises://user:password@localhost:8080/mytoken5/",
        {
            "instance": NotifyAppriseAPI,
            # Our expected url(privacy=True) startswith() response:
            "privacy_url": "apprises://user:****@localhost:8080/m...5/",
        },
    ),
    (
        "apprises://localhost:8080/path?+HeaderKey=HeaderValue",
        {
            "instance": NotifyAppriseAPI,
        },
    ),
    (
        "apprise://localhost/%s" % ("a" * 32),
        {
            "instance": NotifyAppriseAPI,
            # force a failure
            "response": False,
            "requests_response_code": requests.codes.internal_server_error,
        },
    ),
    (
        "apprise://localhost/%s" % ("a" * 32),
        {
            "instance": NotifyAppriseAPI,
            # throw a bizarre code forcing us to fail to look it up
            "response": False,
            "requests_response_code": 999,
        },
    ),
    (
        "apprise://localhost/%s" % ("a" * 32),
        {
            "instance": NotifyAppriseAPI,
            # Throws a series of i/o exceptions with this flag
            # is set and tests that we gracefully handle them
            "test_requests_exceptions": True,
        },
    ),
)


def test_plugin_apprise_api_urls():
    """NotifyAppriseAPI() General Checks."""

    # Run our general tests
    AppriseURLTester(tests=apprise_url_tests).run_all()


@mock.patch("requests.post")
def test_notify_apprise_api_payload_check(mock_post):
    """NotifyAppriseAPI() payload checks"""

    okay_response = requests.Request()

    okay_response.status_code = requests.codes.ok
    okay_response.content = ""

    # Assign our mock object our return value
    mock_post.return_value = okay_response

    obj = Apprise.instantiate(
        "apprise://user@localhost/mytoken1/"
        "?method=form&+X-Apprise-Config-ID=wrong"
    )
    assert isinstance(obj, NotifyAppriseAPI)

    # Test URL with Attachment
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

    details = mock_post.call_args_list[0]
    assert details[0][0] == "http://localhost/notify"
    # Undeclared input relays no format; the downstream server chooses.
    assert details[1]["data"] == {
        "title": "title",
        "body": "body",
        "type": "info",
    }
    assert "X-Apprise-ID" in details[1]["headers"]
    assert details[1]["headers"].get("User-Agent") == "Apprise"
    assert details[1]["headers"].get("Accept") == "application/json"
    assert details[1]["headers"].get("X-Apprise-Recursion-Count") == "1"
    # The plugin token remains authoritative over a custom header.
    assert details[1]["headers"].get("X-Apprise-Config-ID") == "mytoken1"

    mock_post.reset_mock()

    obj = Apprise.instantiate("apprise://user@localhost/mytoken1/?method=json")
    assert isinstance(obj, NotifyAppriseAPI)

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

    details = mock_post.call_args_list[0]
    assert details[0][0] == "http://localhost/notify"
    data = loads(details[1]["data"])
    assert "attachments" in data
    assert isinstance(data["attachments"], list)
    assert len(data["attachments"]) == 1

    # Remove our attachment to make the next assert easier
    del data["attachments"]
    # Undeclared input relays no format.
    assert data == {
        "title": "title",
        "body": "body",
        "type": "info",
    }
    assert "X-Apprise-ID" in details[1]["headers"]
    assert details[1]["headers"].get("User-Agent") == "Apprise"
    assert details[1]["headers"].get("Accept") == "application/json"
    assert details[1]["headers"].get("X-Apprise-Recursion-Count") == "1"
    assert details[1]["headers"].get("X-Apprise-Config-ID") == "mytoken1"

    mock_post.reset_mock()

    # Version 1 retains the original keyed endpoint for older servers.
    obj = Apprise.instantiate(
        "apprise://user@localhost/mytoken1/?method=form&v=1"
    )
    assert isinstance(obj, NotifyAppriseAPI)
    assert bool(obj.notify(body="body", title="title")) is True

    details = mock_post.call_args_list[0]
    assert details[0][0] == "http://localhost/notify/mytoken1"
    assert "X-Apprise-Config-ID" not in details[1]["headers"]
    assert "version=1" in obj.url(privacy=False)


@pytest.mark.parametrize(
    "token",
    ["caf\u00e9", "\u65e5\u672c\u8a9e-1", "\u0434\u043e\u043c_2"],
)
@mock.patch("requests.post")
def test_notify_apprise_api_any_language_token(mock_post, token):
    """Tokens from any language are read and sent percent-encoded."""
    mock_post.return_value = mock.Mock(
        status_code=requests.codes.ok, content=b""
    )
    encoded = quote(token, safe="")

    # The token may be typed as is, percent-encoded or as an argument
    for url in (
        f"apprise://localhost/path/{token}",
        f"apprise://localhost/path/{encoded}",
        f"apprise://localhost/path/?token={encoded}",
    ):
        obj = Apprise.instantiate(url)
        assert isinstance(obj, NotifyAppriseAPI)
        assert obj.token == token

        # Our generated URL holds the same token
        assert f"/path/{encoded}/" in obj.url()
        assert Apprise.instantiate(obj.url()).token == token

    # Version 2 sends it in a header
    assert obj.notify(body="body") is True
    details = mock_post.call_args_list[0]
    assert details[0][0] == "http://localhost/path/notify"
    assert details[1]["headers"]["X-Apprise-Config-ID"] == encoded

    # Version 1 sends it in the path
    mock_post.reset_mock()
    obj = Apprise.instantiate(f"apprise://localhost/{encoded}?v=1")
    assert obj.notify(body="body") is True
    details = mock_post.call_args_list[0]
    assert details[0][0] == f"http://localhost/notify/{encoded}"


@pytest.mark.parametrize(
    "char",
    list(
        " \t\n!#%&*+,./:;=?@[]^`{|}~\x00\x7f"
        # Blank and hidden characters
        "\u00a0\u200b\u202e\u2060\u3000\u3164\ufeff\uffa0\ufe0f"
    ),
)
def test_notify_apprise_api_invalid_token(char):
    """A space or symbol inside of a token is refused."""
    with pytest.raises(AppriseImproperlyConfigured):
        NotifyAppriseAPI(host="localhost", token=f"a{char}b")


@pytest.mark.parametrize("letter", ["a", "\u00e9", "\u65e5", "\U00020bb7"])
def test_notify_apprise_api_token_length(letter):
    """The token limit is counted in bytes, as the server counts it."""
    token = letter * (128 // len(letter.encode("utf-8")))
    obj = NotifyAppriseAPI(host="localhost", token=token)
    assert obj.token == token
    assert Apprise.instantiate(obj.url()).token == token

    # Too long
    with pytest.raises(AppriseImproperlyConfigured):
        NotifyAppriseAPI(host="localhost", token=token + letter)


@mock.patch("requests.post")
def test_notify_apprise_api_password_only_auth(mock_post):
    """Password-only Apprise API URLs send valid Basic Auth."""
    okay_response = requests.Request()
    okay_response.status_code = requests.codes.ok
    okay_response.content = ""
    mock_post.return_value = okay_response

    obj = Apprise.instantiate("apprise://:secret@localhost/mytoken1/")
    assert isinstance(obj, NotifyAppriseAPI)
    assert bool(obj.notify(body="body", title="title")) is True

    details = mock_post.call_args_list[0]
    assert details[1]["auth"] == ("", "secret")
    assert details[0][0] == "http://localhost/notify"
    assert details[1]["headers"]["X-Apprise-Config-ID"] == "mytoken1"
    assert obj.url(privacy=False).startswith(
        "apprise://:secret@localhost/mytoken1/"
    )


@mock.patch("requests.post")
def test_notify_apprise_api_relays_declared_format(mock_post):
    """NotifyAppriseAPI() relays only caller-declared formats."""

    okay_response = requests.Request()
    okay_response.status_code = requests.codes.ok
    okay_response.content = ""
    mock_post.return_value = okay_response

    obj = Apprise.instantiate("apprise://user@localhost/mytoken1/")
    assert isinstance(obj, NotifyAppriseAPI)

    # A declared source is relayed onward as-is
    assert (
        bool(
            obj.notify(
                body="# hi",
                title="title",
                notify_type=NotifyType.INFO,
                body_format=NotifyFormat.MARKDOWN,
            )
        )
        is True
    )

    details = mock_post.call_args_list[0]
    assert details[1]["data"] == {
        "title": "title",
        "body": "# hi",
        "type": "info",
        "format": "markdown",
    }

    mock_post.reset_mock()

    # Undeclared input relays no format, despite the internal default.
    assert (
        bool(
            obj.notify(
                body="body",
                title="title",
                notify_type=NotifyType.INFO,
            )
        )
        is True
    )

    details = mock_post.call_args_list[0]
    assert details[1]["data"] == {
        "title": "title",
        "body": "body",
        "type": "info",
    }


@mock.patch("requests.post")
def test_notify_apprise_api_direct_send_defaults(mock_post):
    """Direct send() calls safely accept their default format arguments."""
    okay_response = requests.Request()
    okay_response.status_code = requests.codes.ok
    okay_response.content = ""
    mock_post.return_value = okay_response

    obj = Apprise.instantiate("apprise://user@localhost/mytoken1/")
    assert isinstance(obj, NotifyAppriseAPI)

    # Omit both format arguments to exercise their defaults.
    assert bool(obj.send(body="body", title="title")) is True

    details = mock_post.call_args_list[0]
    # No format was declared, so none is relayed onward.
    assert "format" not in details[1]["data"]


@mock.patch("requests.post")
def test_notify_apprise_api_forwards_unchanged(mock_post):
    """Declared sources are relayed byte for byte with their own format."""
    okay_response = requests.Request()
    okay_response.status_code = requests.codes.ok
    okay_response.content = ""
    mock_post.return_value = okay_response

    # Content that any format conversion would visibly alter
    samples = {
        NotifyFormat.TEXT: "a < b & c_d *e* # f",
        NotifyFormat.HTML: "<b>bold</b> & <i>x_y</i>",
        NotifyFormat.MARKDOWN: "# Head\n\n**bold** & <tag> _x_",
    }

    for url in (
        "apprise://localhost/mytoken1/",
        "apprise://localhost/mytoken1/?format=html",
        "apprise://localhost/mytoken1/?format=markdown",
        "apprise://localhost/mytoken1/?format=text",
    ):
        obj = Apprise.instantiate(url)
        assert isinstance(obj, NotifyAppriseAPI)

        for fmt, body in samples.items():
            mock_post.reset_mock()
            assert obj.notify(body=body, title="<t> & *t*", body_format=fmt)

            # The caller's own format wins over ?format=, and neither
            # the body nor the title was converted.
            assert mock_post.call_args[1]["data"] == {
                "title": "<t> & *t*",
                "body": body,
                "type": "info",
                "format": fmt.value,
            }


@mock.patch("requests.post")
def test_notify_apprise_api_uses_url_format(mock_post):
    """Undeclared content is relayed as-is, labelled by ?format=."""
    okay_response = requests.Request()
    okay_response.status_code = requests.codes.ok
    okay_response.content = ""
    mock_post.return_value = okay_response

    body = "<b>x</b> & *y* _z_"

    # No ?format= means no format is relayed at all
    obj = Apprise.instantiate("apprise://localhost/mytoken1/")
    assert obj.notify(body=body, title="t")
    assert mock_post.call_args[1]["data"] == {
        "title": "t",
        "body": body,
        "type": "info",
    }

    for fmt in ("text", "html", "markdown"):
        mock_post.reset_mock()
        obj = Apprise.instantiate(
            "apprise://localhost/mytoken1/?format={}".format(fmt)
        )
        assert obj.notify(body=body, title="t")

        # The URL format describes the untouched content
        assert mock_post.call_args[1]["data"] == {
            "title": "t",
            "body": body,
            "type": "info",
            "format": fmt,
        }

        # ?format= survives a round trip through url()
        assert "format={}".format(fmt) in obj.url()
        again = Apprise.instantiate(obj.url())
        assert again.url() == obj.url()


@mock.patch("requests.post")
def test_notify_apprise_api_json_with_tags(mock_post):
    """JSON requests carry the tags alongside the message."""
    okay_response = requests.Request()
    okay_response.status_code = requests.codes.ok
    okay_response.content = ""
    mock_post.return_value = okay_response

    obj = Apprise.instantiate(
        "apprise://localhost/mytoken1/?method=json&tags=admin,team"
    )
    assert isinstance(obj, NotifyAppriseAPI)
    assert obj.notify(body="body", title="title")

    data = loads(mock_post.call_args[1]["data"])
    assert sorted(data.pop("tag")) == ["admin", "team"]
    assert data == {"title": "title", "body": "body", "type": "info"}


@mock.patch("requests.post")
def test_notify_apprise_api_closes_files_on_failure(mock_post):
    """Files already opened are closed when a later attachment fails."""

    obj = Apprise.instantiate("apprise://localhost/mytoken1/?method=form")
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
def test_notify_apprise_api_attachments(mock_post):
    """NotifyAppriseAPI() Attachments."""

    okay_response = requests.Request()

    for method in ("json", "form"):
        okay_response.status_code = requests.codes.ok
        okay_response.content = ""

        # Assign our mock object our return value
        mock_post.return_value = okay_response

        obj = Apprise.instantiate(
            f"apprise://user@localhost/mytoken1/?method={method}"
        )
        assert isinstance(obj, NotifyAppriseAPI)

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
        path = os.path.join(
            TEST_VAR_DIR, "/invalid/path/to/an/invalid/file.jpg"
        )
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
            # We can't send the message we can't open the attachment for
            # reading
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

        with mock.patch("requests.post", side_effect=OSError()):
            # Attachment issue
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
        obj = Apprise.instantiate("apprise://user@localhost/mytoken1/")
        assert isinstance(obj, NotifyAppriseAPI)

        # Now send an attachment normally without issues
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
        assert mock_post.call_count == 1

        details = mock_post.call_args_list[0]
        assert details[0][0] == "http://localhost/notify"
        assert details[1]["headers"]["X-Apprise-Config-ID"] == "mytoken1"
        assert obj.url(privacy=False).startswith(
            "apprise://user@localhost/mytoken1/"
        )

        mock_post.reset_mock()
