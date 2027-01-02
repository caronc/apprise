# BSD 2-Clause License
#
# Apprise - Push Notification Library.
# Copyright (c) 2027, Chris Caron <lead2gold@gmail.com>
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

from json import dumps

# Disable logging for a cleaner testing output
import logging
import os
from timeit import default_timer
from unittest import mock

from helpers import AppriseURLTester
import pytest
import requests

import apprise
from apprise.exception import AppriseImproperlyConfigured
from apprise.plugins.pushover import (
    NotifyPushover,
    PushoverHTMLReducer,
    PushoverPriority,
)

logging.disable(logging.CRITICAL)

# Attachment Directory
TEST_VAR_DIR = os.path.join(os.path.dirname(__file__), "var")

# Our Testing URLs
apprise_url_tests = (
    (
        "pover://",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    # bad url
    (
        "pover://:@/",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    # APIkey; no user
    (
        "pover://%s" % ("a" * 30),
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    # API Key + custom sound setting
    (
        "pover://{}@{}?sound=mysound".format("u" * 30, "a" * 30),
        {
            "instance": NotifyPushover,
        },
    ),
    # API Key + valid alternate sound picked
    (
        "pover://{}@{}?sound=spacealarm".format("u" * 30, "a" * 30),
        {
            "instance": NotifyPushover,
        },
    ),
    # API Key + valid url_title with url
    (
        "pover://{}@{}?url=my-url&url_title=title".format("u" * 30, "a" * 30),
        {
            "instance": NotifyPushover,
        },
    ),
    # API Key + Valid User
    (
        "pover://{}@{}".format("u" * 30, "a" * 30),
        {
            "instance": NotifyPushover,
            # don't include an image by default
            "include_image": False,
        },
    ),
    # API Key + Valid User + 1 Device
    (
        "pover://{}@{}/DEVICE".format("u" * 30, "a" * 30),
        {
            "instance": NotifyPushover,
        },
    ),
    # API Key + Valid User + 1 Device (via to=)
    (
        "pover://{}@{}?to=DEVICE".format("u" * 30, "a" * 30),
        {
            "instance": NotifyPushover,
        },
    ),
    # API Key + Valid User + 2 Devices
    (
        "pover://{}@{}/DEVICE1/Device-with-dash/".format("u" * 30, "a" * 30),
        {
            "instance": NotifyPushover,
            # Our expected url(privacy=True) startswith() response:
            "privacy_url": "pover://u...u@a...a",
        },
    ),
    # API Key + Valid User + invalid device
    (
        "pover://{}@{}/{}/".format("u" * 30, "a" * 30, "d" * 30),
        {
            "instance": NotifyPushover,
            # Notify will return False since there is a bad device in our list
            "response": False,
        },
    ),
    # API Key + Valid User + device + invalid device
    (
        "pover://{}@{}/DEVICE1/{}/".format("u" * 30, "a" * 30, "d" * 30),
        {
            "instance": NotifyPushover,
            # Notify will return False since there is a bad device in our list
            "response": False,
        },
    ),
    # API Key + Valid User + 1 Group key (percent-encoded)
    (
        "pover://{}@{}/%23{}".format("u" * 30, "a" * 30, "g" * 30),
        {
            "instance": NotifyPushover,
        },
    ),
    # API Key + Valid User + 1 Group key (literal #)
    (
        "pover://{}@{}/#{}/".format("u" * 30, "a" * 30, "g" * 30),
        {
            "instance": NotifyPushover,
        },
    ),
    # API Key + Valid User + Group key (via to= percent-encoded)
    (
        "pover://{}@{}?to=%23{}".format("u" * 30, "a" * 30, "g" * 30),
        {
            "instance": NotifyPushover,
        },
    ),
    # API Key + Valid User + 2 Group keys (percent-encoded)
    (
        "pover://{}@{}/%23{}/%23{}".format(
            "u" * 30, "a" * 30, "g" * 30, "h" * 30
        ),
        {
            "instance": NotifyPushover,
        },
    ),
    # API Key + Valid User + 2 Group keys (literal #)
    (
        "pover://{}@{}/#{}/#{}/".format(
            "u" * 30, "a" * 30, "g" * 30, "h" * 30
        ),
        {
            "instance": NotifyPushover,
        },
    ),
    # API Key + Valid User + 1 Device + 1 Group key (percent-encoded)
    (
        "pover://{}@{}/DEVICE/%23{}".format("u" * 30, "a" * 30, "g" * 30),
        {
            "instance": NotifyPushover,
        },
    ),
    # API Key + Valid User + 1 Device + 1 Group key (literal #)
    (
        "pover://{}@{}/DEVICE/#{}".format("u" * 30, "a" * 30, "g" * 30),
        {
            "instance": NotifyPushover,
        },
    ),
    # API Key + Valid User + invalid group (contains invalid chars)
    (
        "pover://{}@{}/%23invalid-group/".format("u" * 30, "a" * 30),
        {
            "instance": NotifyPushover,
            # Notify will return False since the group key is invalid
            # (contains a dash which is not alphanumeric)
            "response": False,
        },
    ),
    # API Key + priority setting
    (
        "pover://{}@{}?priority=high".format("u" * 30, "a" * 30),
        {
            "instance": NotifyPushover,
        },
    ),
    # API Key + priority setting + html mode
    (
        "pover://{}@{}?priority=high&format=html".format("u" * 30, "a" * 30),
        {
            "instance": NotifyPushover,
        },
    ),
    # API Key + priority setting + markdown mode
    (
        "pover://{}@{}?priority=high&format=markdown".format(
            "u" * 30, "a" * 30
        ),
        {
            "instance": NotifyPushover,
        },
    ),
    # API Key + invalid priority setting
    (
        "pover://{}@{}?priority=invalid".format("u" * 30, "a" * 30),
        {
            "instance": NotifyPushover,
        },
    ),
    # API Key + emergency(2) priority setting
    (
        "pover://{}@{}?priority=emergency".format("u" * 30, "a" * 30),
        {
            "instance": NotifyPushover,
        },
    ),
    # API Key + emergency(2) priority setting (via numeric value
    (
        "pover://{}@{}?priority=2".format("u" * 30, "a" * 30),
        {
            "instance": NotifyPushover,
        },
    ),
    # API Key + emergency priority setting with interval and expire
    (
        "pover://{}@{}?priority=emergency&{}&{}".format(
            "u" * 30, "a" * 30, "interval=30", "expire=300"
        ),
        {
            "instance": NotifyPushover,
        },
    ),
    # API Key + emergency priority setting with text interval
    (
        "pover://{}@{}?priority=emergency&{}&{}".format(
            "u" * 30, "a" * 30, "interval=invalid", "expire=300"
        ),
        {
            "instance": NotifyPushover,
        },
    ),
    # API Key + emergency priority setting with text expire
    (
        "pover://{}@{}?priority=emergency&{}&{}".format(
            "u" * 30, "a" * 30, "interval=30", "expire=invalid"
        ),
        {
            "instance": NotifyPushover,
        },
    ),
    # API Key + emergency priority setting with invalid expire
    (
        "pover://{}@{}?priority=emergency&{}".format(
            "u" * 30, "a" * 30, "expire=100000"
        ),
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    # API Key + emergency priority setting with invalid interval
    (
        "pover://{}@{}?priority=emergency&{}".format(
            "u" * 30, "a" * 30, "interval=15"
        ),
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    # API Key + priority setting (empty)
    (
        "pover://{}@{}?priority=".format("u" * 30, "a" * 30),
        {
            "instance": NotifyPushover,
        },
    ),
    (
        "pover://{}@{}".format("u" * 30, "a" * 30),
        {
            "instance": NotifyPushover,
            # force a failure
            "response": False,
            "requests_response_code": requests.codes.internal_server_error,
        },
    ),
    (
        "pover://{}@{}".format("u" * 30, "a" * 30),
        {
            "instance": NotifyPushover,
            # throw a bizarre code forcing us to fail to look it up
            "response": False,
            "requests_response_code": 999,
        },
    ),
    (
        "pover://{}@{}".format("u" * 30, "a" * 30),
        {
            "instance": NotifyPushover,
            # Throws a series of i/o exceptions with this flag
            # is set and tests that we gracefully handle them
            "test_requests_exceptions": True,
        },
    ),
    # E2EE: valid 64-char hex encryption key
    (
        "pover://{}@{}?key={}".format("u" * 30, "a" * 30, "b" * 64),
        {
            "instance": NotifyPushover,
            "privacy_url": "pover://u...u@a...a",
        },
    ),
    # E2EE: explicit e2ee=yes with key
    (
        "pover://{}@{}?key={}&e2ee=yes".format("u" * 30, "a" * 30, "c" * 64),
        {
            "instance": NotifyPushover,
        },
    ),
    # E2EE: key present but e2ee=no (plaintext send)
    (
        "pover://{}@{}?key={}&e2ee=no".format("u" * 30, "a" * 30, "d" * 64),
        {
            "instance": NotifyPushover,
        },
    ),
    # E2EE: invalid key (not 64 hex chars)
    (
        "pover://{}@{}?key=tooshort".format("u" * 30, "a" * 30),
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    # E2EE: invalid key (correct length but non-hex)
    (
        "pover://{}@{}?key={}".format(
            "u" * 30,
            "a" * 30,
            # 64 chars but contains 'z' which is not valid hex
            "z" * 64,
        ),
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
)


def test_plugin_pushover_urls():
    """NotifyPushover() Apprise URLs."""

    # Run our general tests
    AppriseURLTester(tests=apprise_url_tests).run_all()


@mock.patch("requests.post")
def test_plugin_pushover_attachments(mock_post, tmpdir):
    """NotifyPushover() Attachment Checks."""

    # Initialize some generic (but valid) tokens
    user_key = "u" * 30
    api_token = "a" * 30

    # Prepare a good response
    response = mock.Mock()
    response.content = dumps(
        {"status": 1, "request": "647d2300-702c-4b38-8b2f-d56326ae460b"}
    )
    response.status_code = requests.codes.ok

    # Prepare a bad response
    bad_response = mock.Mock()
    bad_response.content = dumps(
        {"status": 1, "request": "647d2300-702c-4b38-8b2f-d56326ae460b"}
    )
    bad_response.status_code = requests.codes.internal_server_error

    # Assign our good response
    mock_post.return_value = response

    # prepare our attachment
    attach = apprise.AppriseAttachment(
        os.path.join(TEST_VAR_DIR, "apprise-test.gif")
    )

    # Instantiate our object
    obj = apprise.Apprise.instantiate(f"pover://{user_key}@{api_token}/")
    assert isinstance(obj, NotifyPushover)

    # Test our attachment
    assert bool(obj.notify(body="test", attach=attach)) is True

    # Test our call count
    assert mock_post.call_count == 1
    assert (
        mock_post.call_args_list[0][0][0]
        == "https://api.pushover.net/1/messages.json"
    )

    # Reset our mock object for multiple tests
    mock_post.reset_mock()

    # Test multiple attachments
    assert attach.add(os.path.join(TEST_VAR_DIR, "apprise-test.gif"))
    assert bool(obj.notify(body="test", attach=attach)) is True

    # Test our call count
    assert mock_post.call_count == 2
    assert (
        mock_post.call_args_list[0][0][0]
        == "https://api.pushover.net/1/messages.json"
    )
    assert (
        mock_post.call_args_list[1][0][0]
        == "https://api.pushover.net/1/messages.json"
    )

    # Reset our mock object for multiple tests
    mock_post.reset_mock()

    image = tmpdir.mkdir("pover_image").join("test.jpg")
    image.write("a" * NotifyPushover.attach_max_size_bytes)

    attach = apprise.AppriseAttachment.instantiate(str(image))
    assert bool(obj.notify(body="test", attach=attach)) is True

    # Test our call count
    assert mock_post.call_count == 1
    assert (
        mock_post.call_args_list[0][0][0]
        == "https://api.pushover.net/1/messages.json"
    )

    # Reset our mock object for multiple tests
    mock_post.reset_mock()

    # Add 1 more byte to the file (putting it over the limit)
    image.write("a" * (NotifyPushover.attach_max_size_bytes + 1))

    attach = apprise.AppriseAttachment.instantiate(str(image))
    assert bool(obj.notify(body="test", attach=attach)) is False

    # Test our call count
    assert mock_post.call_count == 0

    # Test case when file is missing
    attach = apprise.AppriseAttachment.instantiate(
        f"file://{image!s}?cache=False"
    )
    os.unlink(str(image))
    assert bool(obj.notify(body="body", title="title", attach=attach)) is False

    # Test our call count
    assert mock_post.call_count == 0

    # Test unsuported files:
    image = tmpdir.mkdir("pover_unsupported").join("test.doc")
    image.write("a" * 256)
    attach = apprise.AppriseAttachment.instantiate(str(image))

    # Content is silently ignored
    assert bool(obj.notify(body="test", attach=attach)) is True

    # prepare our attachment
    attach = apprise.AppriseAttachment(
        os.path.join(TEST_VAR_DIR, "apprise-test.gif")
    )

    # Throw an exception on the first call to requests.post()
    for side_effect in (requests.RequestException(), OSError(), bad_response):
        mock_post.side_effect = [side_effect, side_effect]

        # We'll fail now because of our error handling
        assert obj.send(body="test", attach=attach) is False

        # Same case without an attachment
        assert obj.send(body="test") is False


@mock.patch("requests.post")
def test_plugin_pushover_edge_cases(mock_post):
    """NotifyPushover() Edge Cases."""

    # No token
    with pytest.raises(AppriseImproperlyConfigured):
        NotifyPushover(token=None)

    # Initialize some generic (but valid) tokens
    token = "a" * 30
    user_key = "u" * 30

    invalid_device = "d" * 35

    # Support strings
    devices = f"device1,device2,,,,{invalid_device}"

    # Prepare Mock
    mock_post.return_value = requests.Request()
    mock_post.return_value.status_code = requests.codes.ok

    # No webhook id specified
    with pytest.raises(AppriseImproperlyConfigured):
        NotifyPushover(user_key=user_key, webhook_id=None)

    obj = NotifyPushover(user_key=user_key, token=token, targets=devices)
    assert isinstance(obj, NotifyPushover)
    # Our invalid device is ignored; 2 valid devices remain
    assert len(obj.devices) == 2
    assert len(obj.groups) == 0

    # We notify the 2 devices loaded
    assert (
        bool(
            obj.notify(
                body="body", title="title", notify_type=apprise.NotifyType.INFO
            )
        )
        is True
    )

    obj = NotifyPushover(user_key=user_key, token=token)
    assert isinstance(obj, NotifyPushover)
    # Default is to send to all devices (sentinel placed in devices list)
    assert len(obj.devices) == 1
    assert len(obj.groups) == 0
    assert len(obj) == 1

    # This call succeeds because all of the devices are valid
    assert (
        bool(
            obj.notify(
                body="body", title="title", notify_type=apprise.NotifyType.INFO
            )
        )
        is True
    )

    obj = NotifyPushover(user_key=user_key, token=token, targets=set())
    assert isinstance(obj, NotifyPushover)
    # Default is to send to all devices (sentinel placed in devices list)
    assert len(obj.devices) == 1
    assert len(obj.groups) == 0
    assert len(obj) == 1

    # Group targets
    group_key = "g" * 30
    obj = NotifyPushover(
        user_key=user_key, token=token, targets=f"#{group_key}"
    )
    assert isinstance(obj, NotifyPushover)
    assert len(obj.devices) == 0
    assert len(obj.groups) == 1
    assert obj.groups[0] == group_key
    assert len(obj) == 1

    # Verify notification to a group succeeds (separate API call per group)
    assert (
        bool(
            obj.notify(
                body="body", title="title", notify_type=apprise.NotifyType.INFO
            )
        )
        is True
    )

    # Mix of device and group → 2 HTTP calls (1 device batch + 1 group)
    obj = NotifyPushover(
        user_key=user_key, token=token, targets=["device1", f"#{group_key}"]
    )
    assert isinstance(obj, NotifyPushover)
    assert len(obj.devices) == 1
    assert len(obj.groups) == 1
    assert len(obj) == 2

    # Invalid group key (contains dash — not alphanumeric)
    obj = NotifyPushover(
        user_key=user_key, token=token, targets="#invalid-group"
    )
    assert isinstance(obj, NotifyPushover)
    # Invalid target is rejected; both lists empty → send() returns False
    assert len(obj.devices) == 0
    assert len(obj.groups) == 0

    # Always 1 is returned as minimum
    assert len(obj) == 1

    # No User Key specified
    with pytest.raises(AppriseImproperlyConfigured):
        NotifyPushover(user_key=None, token="abcd")

    # No Access Token specified
    with pytest.raises(AppriseImproperlyConfigured):
        NotifyPushover(user_key="abcd", token=None)

    with pytest.raises(AppriseImproperlyConfigured):
        NotifyPushover(user_key="abcd", token="  ")


@mock.patch("requests.post")
def test_plugin_pushover_multi_format(mock_post):
    """NotifyPushover() multi-format resolution."""

    mock_post.return_value = requests.Request()
    mock_post.return_value.status_code = requests.codes.ok

    token = "a" * 30
    user_key = "u" * 30

    obj = NotifyPushover(user_key=user_key, token=token)

    # HTML: declared source aligns directly, html flag set, body as-is.
    mock_post.reset_mock()
    assert obj.notify(body="<b>hi</b>", body_format=apprise.NotifyFormat.HTML)
    sent = mock_post.call_args[1]["data"]
    assert sent["html"] == 1
    assert sent["message"] == "<b>hi</b>"

    # Markdown is converted to HTML because Pushover has no Markdown mode.
    mock_post.reset_mock()
    assert obj.notify(body="*hi*", body_format=apprise.NotifyFormat.MARKDOWN)
    sent = mock_post.call_args[1]["data"]
    assert sent["html"] == 1
    assert sent["message"] == "<i>hi</i>"

    # Undeclared input stays unconverted, even with a Markdown override.
    mock_post.reset_mock()
    obj_override = NotifyPushover(
        user_key=user_key, token=token, format="markdown"
    )
    assert obj_override.notify(body="*hi*")
    sent = mock_post.call_args[1]["data"]
    assert "html" not in sent
    assert sent["message"] == "*hi*"


@mock.patch("requests.post")
def test_plugin_pushover_markdown_uses_supported_html(mock_post):
    """Markdown becomes HTML built only from Pushover's tags."""

    mock_post.return_value = requests.Request()
    mock_post.return_value.status_code = requests.codes.ok

    aobj = apprise.Apprise()
    assert aobj.add("pover://{}@{}".format("u" * 30, "a" * 30))

    body = (
        "# Head\n\n"
        "para *one*\n\n"
        "- a & b\n"
        "- **bold**\n\n"
        "> quote\n\n"
        "[link](https://example.com/?a=1&b=2)"
    )
    assert aobj.notify(
        body=body, title="T & <t>", body_format=apprise.NotifyFormat.MARKDOWN
    )
    sent = mock_post.call_args[1]["data"]
    assert sent["html"] == 1
    assert sent["message"] == (
        "<b>Head</b><br>"
        "para <i>one</i><br><br>"
        "- a &amp; b<br>"
        "- <b>bold</b><br><br>"
        "quote<br><br>"
        '<a href="https://example.com/?a=1&amp;b=2">link</a>'
    )

    # The title is plain text and sent as-is
    assert sent["title"] == "T & <t>"


@mock.patch("requests.post")
def test_plugin_pushover_markdown_without_text(mock_post):
    """Markup that leaves no text is still sent as a message."""

    mock_post.return_value = requests.Request()
    mock_post.return_value.status_code = requests.codes.ok

    aobj = apprise.Apprise()
    assert aobj.add("pover://{}@{}".format("u" * 30, "a" * 30))

    # A lone divider reduces to nothing; Pushover rejects an empty message
    assert aobj.notify(
        body="---\n", title="Test", body_format=apprise.NotifyFormat.MARKDOWN
    )
    sent = mock_post.call_args[1]["data"]
    assert sent["html"] == 1
    assert sent["message"] == "---"

    obj = NotifyPushover(user_key="u" * 30, token="a" * 30)

    # HTML without text falls back to its escaped source
    assert (
        obj.dialect_convert(
            "<hr>\n<img src='x.png'>", apprise.NotifyFormat.HTML
        )
        == "&lt;hr&gt;<br>&lt;img src='x.png'&gt;"
    )

    # Bodies with text, and blank bodies, are not affected
    assert (
        obj.dialect_convert("a\n\n---\n", apprise.NotifyFormat.MARKDOWN) == "a"
    )
    assert obj.dialect_convert("  \n", apprise.NotifyFormat.MARKDOWN) == ""


@mock.patch("requests.post")
def test_plugin_pushover_markdown_split_limit(mock_post):
    """Split Markdown is sized after it becomes HTML."""

    mock_post.return_value = requests.Request()
    mock_post.return_value.status_code = requests.codes.ok

    aobj = apprise.Apprise()
    assert aobj.add("pover://{}@{}?overflow=split".format("u" * 30, "a" * 30))
    assert aobj.notify(
        body="**bold** word " * 100,
        body_format=apprise.NotifyFormat.MARKDOWN,
    )

    messages = [call[1]["data"] for call in mock_post.call_args_list]
    assert len(messages) > 1
    for sent in messages:
        assert sent["html"] == 1
        assert len(sent["message"]) <= NotifyPushover.body_maxlen

        # Every piece keeps its bold tags balanced
        assert sent["message"].count("<b>") == sent["message"].count("</b>")


def test_plugin_pushover_html_reduced_to_supported_tags():
    """HTML is rewritten to the tags Pushover can show."""

    def reduce(html):
        return PushoverHTMLReducer().reduce(html)

    # Supported tags are kept; their aliases are mapped
    assert (
        reduce("<strong>a</strong><em>b</em><ins>c</ins><u>d</u>")
        == "<b>a</b><i>b</i><u>c</u><u>d</u>"
    )

    # Colour and link tags only survive with their attribute
    assert (
        reduce('<font color="#ff0000">red</font> <font>plain</font>')
        == '<font color="#ff0000">red</font> plain'
    )
    assert (
        reduce('<a href="http://e.com?a=1&amp;b=2">l</a> <a name="x">n</a>')
        == '<a href="http://e.com?a=1&amp;b=2">l</a> n'
    )

    # Unknown tags keep their text; hidden ones lose it
    assert (
        reduce("<script>bad()</script><style>x</style>hi <span>you</span>")
        == "hi you"
    )

    # Images keep their description only
    assert reduce('<img alt="pic" src="x.png" /><img src="y.png">') == "pic"

    # Line breaks and dividers
    assert reduce("a<br/>b<hr/>c") == "a<br>b<br><br>c"

    # Code keeps its own line breaks
    assert (
        reduce("<pre><code>x &lt; 1\r\ny\n</code></pre>after")
        == "x &lt; 1<br>y<br><br>after"
    )

    # Tables become one line per row
    assert (
        reduce(
            "<table><tr><th>a</th><th>b</th></tr>"
            "<tr><td>1</td><td>2</td></tr></table>"
        )
        == "a | b<br>1 | 2"
    )

    # Nested and numbered lists
    assert (
        reduce(
            "<ul><li>a<ul><li>b</li></ul></li><li>c</li></ul>"
            "<ol><li>one</li><li>two</li></ol>end"
        )
        == "- a<br>  - b<br>- c<br><br>1. one<br>2. two<br><br>end"
    )
    assert reduce("<li>orphan</li>") == "- orphan"

    # Stray, crossed and unclosed tags still give balanced output
    assert reduce("</b>stray <b>open <i>both") == (
        "stray <b>open <i>both</i></b>"
    )
    assert reduce("<b>x <i>y</b> z</i>") == "<b>x <i>y</i></b> z"

    # Self-closed tags other than br, hr and img are ignored
    assert reduce("a<b/>c") == "ac"

    # A list closed without being opened still ends its block
    assert reduce("a</ul>b") == "a<br><br>b"

    # A line break written between tags stays a line break
    assert reduce("<b>a</b>\n<i>b</i>") == "<b>a</b><br><i>b</i>"

    # Blank input stays blank
    assert reduce("   \n  ") == ""


def test_plugin_pushover_text_skips_dialect():
    """Plain text is not changed by the Pushover dialect."""

    obj = NotifyPushover(user_key="u" * 30, token="a" * 30)
    assert (
        obj.dialect_convert("a < b & c", apprise.NotifyFormat.TEXT)
        == "a < b & c"
    )


@mock.patch("requests.post")
def test_plugin_pushover_config_files(mock_post):
    """NotifyPushover() Config File Cases."""
    content = """
    urls:
      - pover://USER@TOKEN:
          - priority: -2
            tag: pushover_int low
          - priority: "-2"
            tag: pushover_str_int low
          - priority: low
            tag: pushover_str low

          # This will take on normal (default) priority
          - priority: invalid
            tag: pushover_invalid

      - pover://USER2@TOKEN2:
          - priority: 2
            tag: pushover_int emerg
          - priority: "2"
            tag: pushover_str_int emerg
          - priority: emergency
            tag: pushover_str emerg
    """

    # Prepare Mock
    mock_post.return_value = requests.Request()
    mock_post.return_value.status_code = requests.codes.ok

    # Create ourselves a config object
    ac = apprise.AppriseConfig()
    assert ac.add_config(content=content) is True

    aobj = apprise.Apprise()

    # Add our configuration
    aobj.add(ac)

    # We should be able to read our 7 services from that
    # 3x low
    # 3x emerg
    # 1x invalid (so takes on normal priority)
    assert len(ac.services()) == 7
    assert len(aobj) == 7
    assert len(list(aobj.find(tag="low"))) == 3
    for s in aobj.find(tag="low"):
        assert s.priority == PushoverPriority.LOW

    assert len(list(aobj.find(tag="emerg"))) == 3
    for s in aobj.find(tag="emerg"):
        assert s.priority == PushoverPriority.EMERGENCY

    assert len(list(aobj.find(tag="pushover_str"))) == 2
    assert len(list(aobj.find(tag="pushover_str_int"))) == 2
    assert len(list(aobj.find(tag="pushover_int"))) == 2

    assert len(list(aobj.find(tag="pushover_invalid"))) == 1
    assert (
        next(aobj.find(tag="pushover_invalid")).priority
        == PushoverPriority.NORMAL
    )

    # Notifications work
    # We test 'pushover_str_int' and 'low' which only matches 1 end point
    assert (
        bool(
            aobj.notify(
                title="title", body="body", tag=[("pushover_str_int", "low")]
            )
        )
        is True
    )

    # Notify everything loaded
    assert bool(aobj.notify(title="title", body="body")) is True


@mock.patch("requests.post")
def test_plugin_pushover_group_request_exception(mock_post):
    """NotifyPushover() group RequestException must not raise KeyError."""
    user_key = "u" * 30
    token = "a" * 30
    group_key = "g" * 30

    mock_post.side_effect = requests.RequestException("connection error")

    obj = NotifyPushover(
        user_key=user_key, token=token, targets=f"#{group_key}"
    )
    assert isinstance(obj, NotifyPushover)
    assert len(obj.groups) == 1
    assert len(obj.devices) == 0

    # Must return False cleanly -- no KeyError from payload["device"]
    assert obj.send(body="test") is False


@mock.patch("requests.post")
def test_plugin_pushover_url_roundtrip(mock_post):
    """NotifyPushover() url() must preserve sound, url, and url_title."""
    from apprise.plugins.pushover import NotifyPushover

    user_key = "u" * 30
    token = "a" * 30

    mock_post.return_value = mock.Mock()
    mock_post.return_value.status_code = requests.codes.ok

    # Instantiate with all three round-trip fields set
    obj = NotifyPushover(
        user_key=user_key,
        token=token,
        sound="bike",
        supplemental_url="https://example.com",
        supplemental_url_title="Click Here",
    )
    assert isinstance(obj, NotifyPushover)
    assert obj.sound == "bike"
    assert obj.supplemental_url == "https://example.com"
    assert obj.supplemental_url_title == "Click Here"

    # Round-trip via url() -> parse_url() -> re-instantiate
    generated_url = obj.url()
    assert "sound=bike" in generated_url
    assert "url=" in generated_url
    assert "url_title=" in generated_url

    parsed = NotifyPushover.parse_url(generated_url)
    assert parsed is not None
    assert parsed["sound"] == "bike"
    assert parsed["supplemental_url"] == "https://example.com"
    assert parsed["supplemental_url_title"] == "Click Here"

    obj2 = NotifyPushover(**parsed)
    assert obj2.sound == "bike"
    assert obj2.supplemental_url == "https://example.com"
    assert obj2.supplemental_url_title == "Click Here"


def test_plugin_pushover_parse_url_title_unquote():
    """NotifyPushover() parse_url() unquote url_title like other fields."""
    user_key = "u" * 30
    token = "a" * 30

    # url_title with percent-encoded spaces and special chars
    url = "pover://{}@{}/?url_title=Hello%20World".format(user_key, token)
    parsed = NotifyPushover.parse_url(url)
    assert parsed is not None
    # Must be decoded, not raw percent-encoded
    assert parsed["supplemental_url_title"] == "Hello World"

    # Spacing is fine too
    url = "pover://{}@{}/?url_title=Hello World".format(user_key, token)
    parsed = NotifyPushover.parse_url(url)
    assert parsed is not None
    # Must be decoded, not raw percent-encoded
    assert parsed["supplemental_url_title"] == "Hello World"


@mock.patch("requests.post")
def test_plugin_pushover_attach_memory(mock_post):
    """Regression: AttachMemory must be sendable without OSError."""
    from apprise.attachment.memory import AttachMemory

    user_key = "u" * 30
    api_token = "a" * 30

    response = mock.Mock()
    response.content = dumps(
        {"status": 1, "request": "647d2300-702c-4b38-8b2f-d56326ae460b"}
    )
    response.status_code = requests.codes.ok
    mock_post.return_value = response

    obj = apprise.Apprise.instantiate(f"pover://{user_key}@{api_token}/")
    assert isinstance(obj, NotifyPushover)

    mem = AttachMemory(
        content=b"<html><body><h1>Test</h1></body></html>",
        name="report.html",
        mimetype="text/html",
    )

    assert bool(obj.notify(body="Test", attach=mem)) is True
    assert mock_post.call_count == 1


@mock.patch("requests.post")
def test_plugin_pushover_e2ee(mock_post):
    """NotifyPushover() E2EE encryption support."""
    import apprise.plugins.pushover as _pover_mod

    user_key = "u" * 30
    token = "a" * 30
    # A valid 256-bit AES key expressed as 64 hex characters
    valid_key = "ab" * 32  # 64 chars

    response = mock.Mock()
    response.content = dumps(
        {"status": 1, "request": "647d2300-702c-4b38-8b2f-d56326ae460b"}
    )
    response.status_code = requests.codes.ok
    mock_post.return_value = response

    # --- Invalid key: too short ---
    with pytest.raises(AppriseImproperlyConfigured):
        NotifyPushover(user_key=user_key, token=token, encryption_key="abc")

    # --- Invalid key: 64 chars but non-hex ---
    with pytest.raises(AppriseImproperlyConfigured):
        NotifyPushover(user_key=user_key, token=token, encryption_key="z" * 64)

    # --- Valid key: object instantiates correctly ---
    obj = NotifyPushover(
        user_key=user_key, token=token, encryption_key=valid_key
    )
    assert isinstance(obj, NotifyPushover)
    assert obj.encryption_key == valid_key
    # e2ee defaults to True
    assert obj.e2ee is True

    # --- e2ee=False: encryption disabled even when key present ---
    obj_no_e2ee = NotifyPushover(
        user_key=user_key, token=token, encryption_key=valid_key, e2ee=False
    )
    assert obj_no_e2ee.e2ee is False

    # --- No key: e2ee flag is still stored but encryption is skipped ---
    obj_nokey = NotifyPushover(user_key=user_key, token=token)
    assert obj_nokey.encryption_key is None
    # Send without key succeeds normally (no encryption path taken)
    assert obj_nokey.send(body="test") is True
    assert mock_post.call_count == 1
    mock_post.reset_mock()

    # --- URL round-trip with key: key and e2ee survive parse/reconstruct ---
    generated = obj.url()
    assert "key=" in generated
    # e2ee=no is NOT emitted because the default is True
    assert "e2ee=" not in generated

    parsed = NotifyPushover.parse_url(generated)
    assert parsed is not None
    assert parsed["encryption_key"] == valid_key
    obj2 = NotifyPushover(**parsed)
    assert obj2.encryption_key == valid_key
    assert obj2.e2ee is True
    assert obj.url_identifier == obj2.url_identifier

    # --- URL round-trip with key + e2ee=no ---
    generated_no = obj_no_e2ee.url()
    assert "e2ee=no" in generated_no

    parsed_no = NotifyPushover.parse_url(generated_no)
    assert parsed_no is not None
    obj3 = NotifyPushover(**parsed_no)
    assert obj3.e2ee is False
    assert obj3.encryption_key == valid_key

    # --- Privacy URL hides the key ---
    priv = obj.url(privacy=True)
    assert valid_key not in priv
    assert "key=" in priv

    # --- Successful encrypted send (patch support flag + _encrypt_field so
    #     the test works in both minimal and qa tox environments) ---
    _fake_enc = "FAKE_ENC_BASE64VALUE=="
    mock_post.reset_mock()
    with (
        mock.patch.object(_pover_mod, "PUSHOVER_E2EE_SUPPORT", True),
        mock.patch.object(obj, "_encrypt_field", return_value=_fake_enc),
    ):
        assert obj.send(body="Hello", title="World") is True
        assert mock_post.call_count == 1
        call_data = mock_post.call_args[1]["data"]
        # The API must receive encrypted=1
        assert call_data.get("encrypted") == 1
        # message and title must be the fake-encrypted string
        assert call_data["message"] == _fake_enc
        assert call_data["title"] == _fake_enc

    # --- Encrypted send with url and url_title fields ---
    mock_post.reset_mock()
    obj_url = NotifyPushover(
        user_key=user_key,
        token=token,
        encryption_key=valid_key,
        supplemental_url="https://example.com",
        supplemental_url_title="Click",
    )
    with (
        mock.patch.object(_pover_mod, "PUSHOVER_E2EE_SUPPORT", True),
        mock.patch.object(obj_url, "_encrypt_field", return_value=_fake_enc),
    ):
        assert obj_url.send(body="body", title="title") is True
        call_data = mock_post.call_args[1]["data"]
        assert call_data.get("encrypted") == 1
        assert call_data["url"] == _fake_enc
        assert call_data["url_title"] == _fake_enc

    # --- e2ee=False: plaintext send despite key being set ---
    mock_post.reset_mock()
    assert obj_no_e2ee.send(body="plaintext", title="ptitle") is True
    call_data = mock_post.call_args[1]["data"]
    assert "encrypted" not in call_data
    assert call_data["message"] == "plaintext"
    assert call_data["title"] == "ptitle"

    # --- Fallback: PUSHOVER_E2EE_SUPPORT patched to False ---
    mock_post.reset_mock()
    orig_support = _pover_mod.PUSHOVER_E2EE_SUPPORT
    _pover_mod.PUSHOVER_E2EE_SUPPORT = False
    try:
        # Should warn and fall back to sending unencrypted
        result = obj.send(body="unenc body", title="unenc title")
        assert result is True
        assert mock_post.call_count == 1
        call_data = mock_post.call_args[1]["data"]
        # encrypted flag must NOT be set when we fell back
        assert "encrypted" not in call_data
        assert call_data["message"] == "unenc body"
    finally:
        _pover_mod.PUSHOVER_E2EE_SUPPORT = orig_support

    # --- Crypto failure in _encrypt_field causes send() to return False ---
    mock_post.reset_mock()
    with (
        mock.patch.object(_pover_mod, "PUSHOVER_E2EE_SUPPORT", True),
        mock.patch.object(
            obj, "_encrypt_field", side_effect=ValueError("boom")
        ),
    ):
        result = obj.send(body="fail body", title="fail title")
        assert result is False
        assert mock_post.call_count == 0

    # --- runtime_deps returns tuple containing 'cryptography' ---
    deps = NotifyPushover.runtime_deps()
    assert isinstance(deps, tuple)
    assert "cryptography" in deps


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ("Test", ["<Test>", "<b.gif>"]),
        ("", ["<a.gif>", "<b.gif>"]),
    ],
)
@mock.patch("apprise.plugins.pushover.PUSHOVER_E2EE_SUPPORT", True)
@mock.patch("requests.post")
def test_plugin_pushover_e2ee_attachment_names(
    mock_post, tmp_path, body, expected
):
    """Attachment names are encrypted, and left out of the upload."""
    response = mock.Mock(status_code=requests.codes.ok, content=b"")
    payloads = []
    filenames = []

    def post(*args, **kwargs):
        # The plugin changes the same payload for the next attachment
        payloads.append(dict(kwargs["data"]))
        filenames.append(kwargs["files"]["attachment"][0])
        return response

    mock_post.side_effect = post

    attach = apprise.AppriseAttachment()
    for name in ("a.gif", "b.gif"):
        path = tmp_path / name
        path.write_bytes(b"GIF89a")
        assert attach.add(str(path))

    obj = NotifyPushover(
        user_key="u" * 30, token="a" * 30, encryption_key="ab" * 32
    )
    with mock.patch.object(
        obj, "_encrypt_field", side_effect=lambda text, key: f"<{text}>"
    ):
        assert obj.send(body=body, attach=attach) is True

    assert [p["message"] for p in payloads] == expected
    assert all(p["encrypted"] == 1 for p in payloads)
    assert filenames == ["attachment.gif", "attachment.gif"]

    # Without encryption, the upload keeps the name of each file
    filenames.clear()
    obj = NotifyPushover(user_key="u" * 30, token="a" * 30)
    assert obj.send(body=body, attach=attach) is True
    assert filenames == ["a.gif", "b.gif"]


def test_plugin_pushover_e2ee_field_encrypt():
    """Exercise _encrypt_field directly; skipped when cryptography absent."""
    import apprise.plugins.pushover as _pover_mod

    pytest.importorskip("cryptography")

    user_key = "u" * 30
    token = "a" * 30
    valid_key = "ab" * 32  # 64 hex chars = 32-byte AES-256 key

    obj = NotifyPushover(
        user_key=user_key, token=token, encryption_key=valid_key
    )
    key_bytes = bytes.fromhex(valid_key)

    # Happy path: should return a non-empty ASCII base64 string
    plaintext = "hello world"
    result = obj._encrypt_field(plaintext, key_bytes)
    assert isinstance(result, str)
    assert len(result) > 0

    # Self-decryption round-trip: verify the blob layout and that
    # decrypting it reproduces the original plaintext.
    # This validates our AES + HMAC + gzip implementation matches
    # the Pushover spec (IV || ciphertext || HMAC, all base64 encoded).
    import base64 as _b64
    import gzip as _gzip
    import hmac as _hmac_std

    from cryptography.hazmat.primitives import (
        hashes as _h,
        hmac as _hmac_crypt,
        padding as _pad,
    )
    from cryptography.hazmat.primitives.ciphers import (
        Cipher as _C,
        algorithms as _alg,
        modes as _mode,
    )

    blob = _b64.b64decode(result)
    # Minimum: 16-byte IV + 16-byte AES block + 32-byte HMAC = 64 B
    assert len(blob) >= 64

    iv = blob[:16]
    mac_from_blob = blob[-32:]
    ct = blob[16:-32]

    # Verify HMAC-SHA256 over IV || ciphertext
    h = _hmac_crypt.HMAC(key_bytes, _h.SHA256())
    h.update(iv + ct)
    expected_mac = h.finalize()
    assert _hmac_std.compare_digest(mac_from_blob, expected_mac)

    # AES-256-CBC decrypt
    cipher = _C(_alg.AES(key_bytes), _mode.CBC(iv))
    decryptor = cipher.decryptor()
    padded_plain = decryptor.update(ct) + decryptor.finalize()

    # Remove PKCS7 padding
    unpadder = _pad.PKCS7(128).unpadder()
    compressed = unpadder.update(padded_plain) + unpadder.finalize()

    # Gzip decompress and compare to original plaintext
    recovered = _gzip.decompress(compressed).decode("utf-8")
    assert recovered == plaintext

    # Empty string is also a valid input (compressed + encrypted)
    result_empty = obj._encrypt_field("", key_bytes)
    assert isinstance(result_empty, str)
    assert len(result_empty) > 0
    blob_empty = _b64.b64decode(result_empty)
    assert len(blob_empty) >= 64

    # Exception path: patch urandom to trigger the except/raise branch
    with (
        mock.patch.object(
            _pover_mod._os, "urandom", side_effect=OSError("rng failure")
        ),
        pytest.raises(OSError, match="rng failure"),
    ):
        obj._encrypt_field("boom", key_bytes)


def test_plugin_pushover_html_reducer_stray_closers_are_fast():
    """Many closing tags that were never opened are ignored quickly."""

    start = default_timer()
    result = PushoverHTMLReducer().reduce("<b>" * 28571 + "</i>" * 28571)
    elapsed = default_timer() - start
    assert result == "<b>" * 28571 + "</b>" * 28571
    assert elapsed < 5.0
