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
import base64
import hashlib
import hmac
from json import dumps, loads
import logging
from unittest import mock
from urllib.parse import parse_qs, urlparse

from helpers import AppriseURLTester
import pytest
import requests

from apprise import Apprise, NotifyFormat
from apprise.exception import AppriseImproperlyConfigured
from apprise.plugins.dingtalk import NotifyDingTalk

logging.disable(logging.CRITICAL)

# What DingTalk answers to a message that it accepted
GOOD_RESPONSE = {"errcode": 0, "errmsg": "ok"}

# Our Testing URLs
apprise_url_tests = (
    (
        "dingtalk://",
        {
            # No Access Token specified
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "dingtalk://a_bd_/",
        {
            # invalid Access Token
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "dingtalk://12345678",
        {
            # access token
            "instance": NotifyDingTalk,
            "requests_response_text": GOOD_RESPONSE,
            # Our expected url(privacy=True) startswith() response:
            "privacy_url": "dingtalk://1...8",
        },
    ),
    (
        "dingtalk://{}/{}".format("a" * 8, "1" * 14),
        {
            # access token + phone number
            "instance": NotifyDingTalk,
            "requests_response_text": GOOD_RESPONSE,
        },
    ),
    (
        "dingtalk://{}/{}/invalid".format("a" * 8, "1" * 3),
        {
            # access token + 2 invalid phone numbers
            "instance": NotifyDingTalk,
            "requests_response_text": GOOD_RESPONSE,
        },
    ),
    (
        "dingtalk://{}/?to={}".format("a" * 8, "1" * 14),
        {
            # access token + phone number using 'to'
            "instance": NotifyDingTalk,
            "requests_response_text": GOOD_RESPONSE,
        },
    ),
    # Test secret via user@
    (
        "dingtalk://secret@{}/?to={}".format("a" * 8, "1" * 14),
        {
            # access token + phone number using 'to'
            "instance": NotifyDingTalk,
            "requests_response_text": GOOD_RESPONSE,
            # Our expected url(privacy=True) startswith() response:
            "privacy_url": "dingtalk://****@a...a",
        },
    ),
    # Test secret via secret= and token=
    (
        "dingtalk://?token={}&to={}&secret={}".format(
            "b" * 8, "1" * 14, "a" * 15
        ),
        {
            # access token + phone number using 'to'
            "instance": NotifyDingTalk,
            "requests_response_text": GOOD_RESPONSE,
            "privacy_url": "dingtalk://****@b...b",
        },
    ),
    # Invalid secret
    (
        "dingtalk://{}/?to={}&secret=_".format("a" * 8, "1" * 14),
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "dingtalk://{}?format=markdown".format("a" * 8),
        {
            # access token
            "instance": NotifyDingTalk,
            "requests_response_text": GOOD_RESPONSE,
        },
    ),
    (
        "dingtalk://{}".format("a" * 8),
        {
            "instance": NotifyDingTalk,
            # throw a bizarre code forcing us to fail to look it up
            "response": False,
            "requests_response_code": 999,
        },
    ),
    (
        "dingtalk://{}".format("a" * 8),
        {
            "instance": NotifyDingTalk,
            # Throws a series of i/o exceptions with this flag
            # is set and tests that we gracefully handle them
            "test_requests_exceptions": True,
        },
    ),
)


def test_plugin_dingtalk_urls():
    """NotifyDingTalk() Apprise URLs."""

    # Run our general tests
    AppriseURLTester(tests=apprise_url_tests).run_all()


@mock.patch("requests.post")
def test_plugin_dingtalk_html_to_markdown_format(mock_post):
    """NotifyDingTalk(): HTML body is converted to Markdown."""

    # Prepare Mock
    mock_post.return_value = mock.Mock(
        content=dumps(GOOD_RESPONSE), status_code=requests.codes.ok
    )

    # Load via Apprise URL with markdown format enabled
    aobj = Apprise()
    assert aobj.add("dingtalk://{}?format=markdown".format("a" * 8))

    # Notify with an HTML body; the framework converts it to Markdown
    # before dispatching to the DingTalk plugin
    assert (
        bool(
            aobj.notify(
                body="<b>hello</b> <i>world</i>",
                body_format=NotifyFormat.HTML,
            )
        )
        is True
    )
    assert mock_post.call_count == 1

    # The body must arrive as Markdown, not stripped plain text
    payload = loads(mock_post.call_args_list[0][1]["data"])
    assert payload["markdown"]["text"] == "**hello** *world*"


@mock.patch("requests.post")
def test_plugin_dingtalk_msgtype(mock_post):
    """NotifyDingTalk(): msgtype tracks the notification format."""

    # Prepare Mock
    mock_post.return_value = mock.Mock(
        content=dumps(GOOD_RESPONSE), status_code=requests.codes.ok
    )

    # Text is our default format
    aobj = Apprise()
    assert aobj.add("dingtalk://{}".format("a" * 8))
    assert bool(aobj.notify(title="title", body="body")) is True
    assert mock_post.call_count == 1

    payload = loads(mock_post.call_args_list[0][1]["data"])
    assert payload["msgtype"] == "text"
    assert payload["text"]["content"] == "title\r\nbody"
    assert "markdown" not in payload

    mock_post.reset_mock()

    # Markdown must flip the msgtype over as well
    aobj = Apprise()
    assert aobj.add("dingtalk://{}?format=markdown".format("a" * 8))
    assert bool(aobj.notify(title="title", body="body")) is True
    assert mock_post.call_count == 1

    payload = loads(mock_post.call_args_list[0][1]["data"])
    assert payload["msgtype"] == "markdown"
    assert payload["markdown"]["title"] == "title"
    assert payload["markdown"]["text"] == "# title\nbody"
    assert "text" not in payload


@mock.patch("requests.post")
def test_plugin_dingtalk_markdown_no_title(mock_post):
    """NotifyDingTalk(): a markdown message always carries a title."""

    # Prepare Mock
    mock_post.return_value = mock.Mock(
        content=dumps(GOOD_RESPONSE), status_code=requests.codes.ok
    )

    # DingTalk rejects a markdown message with an empty title, so we
    # substitute our application description when none was provided
    obj = Apprise.instantiate("dingtalk://{}?format=markdown".format("a" * 8))
    assert obj.notify(body="body") is True
    assert mock_post.call_count == 1

    payload = loads(mock_post.call_args_list[0][1]["data"])
    assert payload["markdown"]["title"] == obj.app_desc

    # No heading is added to the text when there is no title
    assert payload["markdown"]["text"] == "body"


@mock.patch("requests.post")
def test_plugin_dingtalk_multi_format(mock_post):
    """NotifyDingTalk(): markdown input aligns without an override."""

    # Prepare Mock
    mock_post.return_value = mock.Mock(
        content=dumps(GOOD_RESPONSE), status_code=requests.codes.ok
    )

    # DingTalk declares both text and markdown, so a caller supplying a
    # Markdown body is delivered as markdown with no ?format= needed
    aobj = Apprise()
    assert aobj.add("dingtalk://{}".format("a" * 8))
    assert (
        bool(
            aobj.notify(
                body="**hello** *world*",
                body_format=NotifyFormat.MARKDOWN,
            )
        )
        is True
    )
    assert mock_post.call_count == 1

    payload = loads(mock_post.call_args_list[0][1]["data"])
    assert payload["msgtype"] == "markdown"
    assert payload["markdown"]["text"] == "**hello** *world*"

    mock_post.reset_mock()

    # A plain text body still arrives as text
    aobj = Apprise()
    assert aobj.add("dingtalk://{}".format("a" * 8))
    assert (
        bool(aobj.notify(body="hello world", body_format=NotifyFormat.TEXT))
        is True
    )
    assert mock_post.call_count == 1

    payload = loads(mock_post.call_args_list[0][1]["data"])
    assert payload["msgtype"] == "text"
    assert payload["text"]["content"] == "hello world"

    mock_post.reset_mock()

    # An explicit ?format=text override wins over a Markdown body
    aobj = Apprise()
    assert aobj.add("dingtalk://{}?format=text".format("a" * 8))
    assert (
        bool(
            aobj.notify(
                body="**hello** *world*",
                body_format=NotifyFormat.MARKDOWN,
            )
        )
        is True
    )
    assert mock_post.call_count == 1

    payload = loads(mock_post.call_args_list[0][1]["data"])
    assert payload["msgtype"] == "text"


def test_plugin_dingtalk_title_maxlen():
    """NotifyDingTalk(): the title reaches send() in every format."""

    # The framework never folds the title in, send() places it instead
    obj = Apprise.instantiate("dingtalk://{}".format("a" * 8))
    assert obj.title_maxlen > 0

    obj = Apprise.instantiate("dingtalk://{}?format=markdown".format("a" * 8))
    assert obj.title_maxlen > 0


@mock.patch("requests.post")
def test_plugin_dingtalk_markdown_title_placement(mock_post):
    """NotifyDingTalk(): markdown shows the title in the preview and text."""

    # Prepare Mock
    mock_post.return_value = mock.Mock(
        content=dumps(GOOD_RESPONSE), status_code=requests.codes.ok
    )

    # Markdown picked by the body format (no ?format= override)
    aobj = Apprise()
    assert aobj.add("dingtalk://{}".format("a" * 8))
    assert aobj.notify(
        title="My Title",
        body="**hello**",
        body_format=NotifyFormat.MARKDOWN,
    )
    by_body = loads(mock_post.call_args_list[0][1]["data"])

    # Markdown picked by ?format=markdown
    mock_post.reset_mock()
    aobj = Apprise()
    assert aobj.add("dingtalk://{}?format=markdown".format("a" * 8))
    assert aobj.notify(
        title="My Title",
        body="**hello**",
        body_format=NotifyFormat.MARKDOWN,
    )
    by_override = loads(mock_post.call_args_list[0][1]["data"])

    # Both routes produce the exact same message
    assert by_body == by_override
    assert by_body["msgtype"] == "markdown"
    assert by_body["markdown"] == {
        "title": "My Title",
        "text": "# My Title\n**hello**",
    }

    # A multi-line title is kept on a single heading line
    mock_post.reset_mock()
    assert aobj.notify(
        title="## Build\nfailed",
        body="body",
        body_format=NotifyFormat.MARKDOWN,
    )
    payload = loads(mock_post.call_args_list[0][1]["data"])
    assert payload["markdown"] == {
        "title": "Build failed",
        "text": "# Build failed\nbody",
    }


def test_plugin_dingtalk_url_format_round_trip():
    """NotifyDingTalk(): an explicit format= survives a round trip."""

    # Without an override, format= is left off so the URL stays flexible
    obj = Apprise.instantiate("dingtalk://{}".format("a" * 8))
    assert "format=" not in obj.url()

    # An explicit override is always preserved
    obj = Apprise.instantiate("dingtalk://{}?format=markdown".format("a" * 8))
    assert "format=markdown" in obj.url()

    # Re-loading the generated URL gives us the same object back
    obj2 = Apprise.instantiate(obj.url())
    assert obj2.url_identifier == obj.url_identifier
    assert obj2.title_maxlen == obj.title_maxlen


@pytest.mark.parametrize(
    "content,expected",
    [
        (
            dumps(
                {"errcode": 310000, "errmsg": "keywords not in content"}
            ).encode("utf-8"),
            False,
        ),
        (dumps({"errcode": 0, "errmsg": "ok"}).encode("utf-8"), True),
        # DingTalk's documentation shows the code as a string
        (dumps({"errcode": "0", "errmsg": "ok"}).encode("utf-8"), True),
        # Sending too often is answered without a code
        (b'{"status": 1111, "wait": 5, "punish": "deny"}', False),
        (b"<html><body>blocked</body></html>", False),
        # Nothing that confirms the delivery
        (b"", False),
        (b"[]", False),
        (b'{"errcode": null}', False),
        (b'{"errcode": false}', False),
        # Nested too deeply to be read
        pytest.param(b"[" * 200000, False, id="deep"),
    ],
)
@mock.patch("requests.post")
def test_plugin_dingtalk_response_code(mock_post, content, expected):
    """NotifyDingTalk(): a non-zero errcode in an HTTP 200 is a failure."""

    response = requests.Response()
    response.status_code = requests.codes.ok
    response._content = content
    mock_post.return_value = response

    obj = Apprise.instantiate("dingtalk://{}".format("a" * 8))
    assert obj.notify(body="body") is expected


@pytest.mark.parametrize(
    "content,error",
    [
        # The message repeats our token and tries to start a new log line
        (b'{"errcode": 310000, "errmsg": "abcd1234\\nfake"}', 310000),
        # A code that is not a number is not shown either
        (b'{"errcode": "abcd1234\\nfake"}', None),
        (b'{"errcode": ["abcd1234"]}', None),
        (b'{"errcode": Infinity}', None),
    ],
)
@mock.patch("requests.post")
def test_plugin_dingtalk_refused_log(mock_post, caplog, content, error):
    """NotifyDingTalk() keeps a refused reply out of warnings."""

    mock_post.return_value = mock.Mock(
        content=content, status_code=requests.codes.ok
    )

    obj = Apprise.instantiate("dingtalk://abcd1234")
    logging.disable(logging.NOTSET)
    try:
        with caplog.at_level(logging.DEBUG, logger="apprise"):
            assert obj.send(body="test") is False

    finally:
        logging.disable(logging.CRITICAL)

    # One warning, holding only the error number
    warnings = [
        r.getMessage() for r in caplog.records if r.levelno == logging.WARNING
    ]
    assert warnings == [f"DingTalk refused the notification: error={error}."]

    # The reply is still there for those who need to debug
    assert "Response Details" in caplog.text


@mock.patch("requests.Session.send")
def test_plugin_dingtalk_signature(mock_send):
    """NotifyDingTalk(): the signature is URL encoded only once."""

    response = requests.Response()
    response.status_code = requests.codes.ok
    response._content = b'{"errcode": 0, "errmsg": "ok"}'
    mock_send.return_value = response

    secret = "SECabcd1234"
    obj = Apprise.instantiate("dingtalk://{}@{}".format(secret, "a" * 8))
    assert obj.notify(body="body") is True

    # Read the address the way DingTalk does
    params = parse_qs(urlparse(mock_send.call_args[0][0].url).query)

    # Work out the signature DingTalk expects for the same timestamp
    expected = hmac.new(
        secret.encode("utf-8"),
        "{}\n{}".format(params["timestamp"][0], secret).encode("utf-8"),
        digestmod=hashlib.sha256,
    ).digest()
    assert params["sign"] == [base64.b64encode(expected).decode("ascii")]
