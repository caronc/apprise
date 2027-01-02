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

from email.header import decode_header, make_header
from http.server import BaseHTTPRequestHandler, HTTPServer
import json

# Disable logging for a cleaner testing output
import logging
import os
from threading import Thread
from unittest import mock
from urllib.parse import quote, urlparse

from helpers import AppriseURLTester
import pytest
import requests

import apprise
from apprise import Apprise, NotifyFormat
from apprise.attachment.memory import AttachMemory
from apprise.exception import AppriseImproperlyConfigured
from apprise.fields import fields_to_url, parse_fields
from apprise.plugins.ntfy import NTFY_ENCODED_RE, NotifyNtfy, NtfyPriority

logging.disable(logging.CRITICAL)

# Attachment Directory
TEST_VAR_DIR = os.path.join(os.path.dirname(__file__), "var")

# For testing our return response
GOOD_RESPONSE_TEXT = {
    "code": "0",
    "error": "success",
}

# Our Testing URLs
apprise_url_tests = (
    (
        "ntfy://",
        {
            # Initializes okay (as cloud mode) but has no topics to notify
            "instance": NotifyNtfy,
            # invalid topics specified (nothing to notify)
            # as a result the response type will be false
            "requests_response_text": GOOD_RESPONSE_TEXT,
            "response": False,
        },
    ),
    (
        "ntfys://",
        {
            # Initializes okay (as cloud mode) but has no topics to notify
            "instance": NotifyNtfy,
            # invalid topics specified (nothing to notify)
            # as a result the response type will be false
            "requests_response_text": GOOD_RESPONSE_TEXT,
            "response": False,
        },
    ),
    (
        "ntfy://:@/",
        {
            # Initializes okay (as cloud mode) but has no topics to notify
            "instance": NotifyNtfy,
            # invalid topics specified (nothing to notify)
            # as a result the response type will be false
            "requests_response_text": GOOD_RESPONSE_TEXT,
            "response": False,
        },
    ),
    # No topics
    (
        "ntfy://user:pass@localhost?mode=private",
        {
            "instance": NotifyNtfy,
            # invalid topics specified (nothing to notify)
            # as a result the response type will be false
            "requests_response_text": GOOD_RESPONSE_TEXT,
            "response": False,
        },
    ),
    # No valid topics
    (
        "ntfy://user:pass@localhost/#/!/@",
        {
            "instance": NotifyNtfy,
            # invalid topics specified (nothing to notify)
            # as a result the response type will be false
            "requests_response_text": GOOD_RESPONSE_TEXT,
            "response": False,
        },
    ),
    # user/pass combos
    (
        "ntfy://user@localhost/topic/",
        {
            "instance": NotifyNtfy,
            "requests_response_text": GOOD_RESPONSE_TEXT,
            # Our expected url(privacy=True) startswith() response:
            "privacy_url": "ntfy://user@localhost/topic",
        },
    ),
    # Ntfy cloud mode (enforced)
    (
        "ntfy://ntfy.sh/topic1/topic2/",
        {
            "instance": NotifyNtfy,
            "requests_response_text": GOOD_RESPONSE_TEXT,
        },
    ),
    # No user/pass combo
    (
        "ntfy://localhost/topic1/topic2/",
        {
            "instance": NotifyNtfy,
            "requests_response_text": GOOD_RESPONSE_TEXT,
        },
    ),
    # A Email Testing
    (
        "ntfy://localhost/topic1/?email=user@gmail.com",
        {
            "instance": NotifyNtfy,
            "requests_response_text": GOOD_RESPONSE_TEXT,
        },
    ),
    # X-Tags via canonical xtags= parameter
    (
        "ntfy://localhost/topic1/?xtags=tag1,tag2,tag3",
        {
            "instance": NotifyNtfy,
            "requests_response_text": GOOD_RESPONSE_TEXT,
        },
    ),
    # X-Tags via legacy tags= parameter (backward compat)
    (
        "ntfy://localhost/topic1/?tags=tag1,tag2,tag3",
        {
            "instance": NotifyNtfy,
            "requests_response_text": GOOD_RESPONSE_TEXT,
        },
    ),
    # Actions
    (
        "ntfy://localhost/topic1/?actions=view%2CExample%2Chttp://www.example.com/%3Bview%2CTest%2Chttp://www.test.com/",
        {
            "instance": NotifyNtfy,
            "requests_response_text": GOOD_RESPONSE_TEXT,
        },
    ),
    # Delay
    (
        "ntfy://localhost/topic1/?delay=3600",
        {
            "instance": NotifyNtfy,
            "requests_response_text": GOOD_RESPONSE_TEXT,
        },
    ),
    # Title
    (
        "ntfy://localhost/topic1/?title=A%20Great%20Title",
        {
            "instance": NotifyNtfy,
            "requests_response_text": GOOD_RESPONSE_TEXT,
        },
    ),
    # Click
    (
        "ntfy://localhost/topic1/?click=yes",
        {
            "instance": NotifyNtfy,
            "requests_response_text": GOOD_RESPONSE_TEXT,
        },
    ),
    # Email
    (
        "ntfy://localhost/topic1/?email=user@example.com",
        {
            "instance": NotifyNtfy,
            "requests_response_text": GOOD_RESPONSE_TEXT,
        },
    ),
    # No images
    (
        "ntfy://localhost/topic1/?image=False",
        {
            "instance": NotifyNtfy,
            "requests_response_text": GOOD_RESPONSE_TEXT,
        },
    ),
    # Over-ride Image Path
    (
        "ntfy://localhost/topic1/?avatar_url=ttp://localhost/test.jpg",
        {
            "instance": NotifyNtfy,
            "requests_response_text": GOOD_RESPONSE_TEXT,
        },
    ),
    # Attach
    (
        "ntfy://localhost/topic1/?attach=http://example.com/file.jpg",
        {
            "instance": NotifyNtfy,
            "requests_response_text": GOOD_RESPONSE_TEXT,
        },
    ),
    # Attach with filename over-ride
    (
        (
            "ntfy://localhost/topic1/"
            "?attach=http://example.com/file.jpg&filename=smoke.jpg"
        ),
        {"instance": NotifyNtfy, "requests_response_text": GOOD_RESPONSE_TEXT},
    ),
    # Attach with bad url
    (
        "ntfy://localhost/topic1/?attach=http://-%20",
        {
            "instance": NotifyNtfy,
            "requests_response_text": GOOD_RESPONSE_TEXT,
        },
    ),
    # Auth Token Types (tk_ gets detected as a auth=token)
    (
        "ntfy://tk_abcd123456@localhost/topic1",
        {
            "instance": NotifyNtfy,
            "requests_response_text": GOOD_RESPONSE_TEXT,
            # Our expected url(privacy=True) startswith() response:
            "privacy_url": "ntfy://t...6@localhost/topic1",
        },
    ),
    # Force an auth token since lack of tk_ prevents auto-detection
    (
        "ntfy://abcd123456@localhost/topic1?auth=token",
        {
            "instance": NotifyNtfy,
            "requests_response_text": GOOD_RESPONSE_TEXT,
            # Our expected url(privacy=True) startswith() response:
            "privacy_url": "ntfy://a...6@localhost/topic1",
        },
    ),
    # Force an auth token since lack of tk_ prevents auto-detection
    (
        "ntfy://:abcd123456@localhost/topic1?auth=token",
        {
            "instance": NotifyNtfy,
            "requests_response_text": GOOD_RESPONSE_TEXT,
            # Our expected url(privacy=True) startswith() response:
            "privacy_url": "ntfy://a...6@localhost/topic1",
        },
    ),
    # Token detection already implied when token keyword is set
    (
        "ntfy://localhost/topic1?token=abc1234",
        {
            "instance": NotifyNtfy,
            "requests_response_text": GOOD_RESPONSE_TEXT,
            # Our expected url(privacy=True) startswith() response:
            "privacy_url": "ntfy://a...4@localhost/topic1",
        },
    ),
    # Token enforced, but since a user/pass provided, only the pass is kept
    (
        "ntfy://user:token@localhost/topic1?auth=token",
        {
            "instance": NotifyNtfy,
            "requests_response_text": GOOD_RESPONSE_TEXT,
            # Our expected url(privacy=True) startswith() response:
            "privacy_url": "ntfy://t...n@localhost/topic1",
        },
    ),
    # Token mode force, but there was no token provided
    (
        "ntfy://localhost/topic1?auth=token",
        {
            "instance": NotifyNtfy,
            # We'll out-right fail to send the notification
            "response": False,
            # Our expected url(privacy=True) startswith() response:
            "privacy_url": "ntfy://localhost/topic1",
        },
    ),
    # Priority
    (
        "ntfy://localhost/topic1/?priority=default",
        {
            "instance": NotifyNtfy,
            "requests_response_text": GOOD_RESPONSE_TEXT,
            # Our expected url(privacy=True) startswith() response:
            "privacy_url": "ntfy://localhost/topic1",
        },
    ),
    # Priority higher
    (
        "ntfy://localhost/topic1/?priority=high",
        {
            "instance": NotifyNtfy,
            "requests_response_text": GOOD_RESPONSE_TEXT,
        },
    ),
    # A topic and port identifier
    (
        "ntfy://user:pass@localhost:8080/topic/",
        {
            "instance": NotifyNtfy,
            # The response text is expected to be the following on a success
            "requests_response_text": GOOD_RESPONSE_TEXT,
        },
    ),
    # A topic (using the to=)
    (
        "ntfys://user:pass@localhost?to=topic",
        {
            "instance": NotifyNtfy,
            # The response text is expected to be the following on a success
            "requests_response_text": GOOD_RESPONSE_TEXT,
        },
    ),
    (
        "https://just/a/random/host/that/means/nothing",
        {
            # Nothing transpires from this
            "instance": None
        },
    ),
    # reference the ntfy.sh url
    (
        "https://ntfy.sh?to=topic",
        {
            "instance": NotifyNtfy,
            # The response text is expected to be the following on a success
            "requests_response_text": GOOD_RESPONSE_TEXT,
        },
    ),
    # Several topics
    (
        "ntfy://user:pass@topic1/topic2/topic3/?mode=cloud",
        {
            "instance": NotifyNtfy,
            # The response text is expected to be the following on a success
            "requests_response_text": GOOD_RESPONSE_TEXT,
        },
    ),
    # Several topics (but do not add ntfy.sh)
    (
        "ntfy://user:pass@ntfy.sh/topic1/topic2/?mode=cloud",
        {
            "instance": NotifyNtfy,
            # The response text is expected to be the following on a success
            "requests_response_text": GOOD_RESPONSE_TEXT,
        },
    ),
    # An access token on ntfy.sh
    (
        "ntfys://topic1?token=tk_abcd123456",
        {
            "instance": NotifyNtfy,
            # The response text is expected to be the following on a success
            "requests_response_text": GOOD_RESPONSE_TEXT,
            "privacy_url": "ntfys://t...6@topic1",
        },
    ),
    # An access token on a pasted ntfy.sh URL
    (
        "https://ntfy.sh/topic1?token=tk_abcd123456",
        {
            "instance": NotifyNtfy,
            # The response text is expected to be the following on a success
            "requests_response_text": GOOD_RESPONSE_TEXT,
            "privacy_url": "ntfys://t...6@topic1",
        },
    ),
    (
        "ntfys://user:web/token@localhost/topic/?mode=invalid",
        {
            # Invalid mode
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "ntfys://token@localhost/topic/?auth=invalid",
        {
            # Invalid Authentication type
            "instance": AppriseImproperlyConfigured,
        },
    ),
    # Invalid hostname on localhost/private mode
    (
        "ntfys://user:web@-_/topic1/topic2/?mode=private",
        {
            "instance": None,
        },
    ),
    (
        "ntfy://user:pass@localhost:8089/topic/topic2",
        {
            "instance": NotifyNtfy,
            # force a failure using basic mode
            "response": False,
            "requests_response_code": requests.codes.internal_server_error,
        },
    ),
    (
        "ntfy://user:pass@localhost:8082/topic",
        {
            "instance": NotifyNtfy,
            # throw a bizarre code forcing us to fail to look it up
            "response": False,
            "requests_response_code": 999,
            "requests_response_text": GOOD_RESPONSE_TEXT,
        },
    ),
    (
        "ntfy://user:pass@localhost:8083/topic1/topic2/",
        {
            "instance": NotifyNtfy,
            # Throws a series of i/o exceptions with this flag
            # is set and tests that we gracefully handle them
            "test_requests_exceptions": True,
            "requests_response_text": GOOD_RESPONSE_TEXT,
        },
    ),
)


def test_plugin_ntfy_chat_urls():
    """NotifyNtfy() Apprise URLs."""

    # Run our general tests
    AppriseURLTester(tests=apprise_url_tests).run_all()


@mock.patch("requests.post")
def test_plugin_ntfy_attachments(mock_post):
    """NotifyNtfy() Attachment Checks."""

    # Prepare Mock return object
    response = mock.Mock()
    response.content = GOOD_RESPONSE_TEXT
    response.status_code = requests.codes.ok
    mock_post.return_value = response

    # Test how the notifications work without attachments as they use the
    # JSON type posting instead

    # Reset our mock object
    mock_post.reset_mock()

    # Prepare our object
    obj = apprise.Apprise.instantiate("ntfy://user:pass@localhost:8080/topic")

    # Send a good attachment
    assert obj.notify(title="hello", body="world")
    assert mock_post.call_count == 1

    assert mock_post.call_args_list[0][0][0] == "http://localhost:8080"

    response = json.loads(mock_post.call_args_list[0][1]["data"])
    assert response["topic"] == "topic"
    assert response["title"] == "hello"
    assert response["message"] == "world"
    assert "attach" not in response

    # Reset our mock object
    mock_post.reset_mock()

    # prepare our attachment
    attach = apprise.AppriseAttachment(
        os.path.join(TEST_VAR_DIR, "apprise-test.gif")
    )

    # Prepare our object
    obj = apprise.Apprise.instantiate("ntfy://user:pass@localhost:8084/topic")

    # Send a good attachment
    assert bool(obj.notify(body="test", attach=attach)) is True

    # Test our call count; includes both image and message
    assert mock_post.call_count == 1

    assert mock_post.call_args_list[0][0][0] == "http://localhost:8084/topic"

    assert "message" not in mock_post.call_args_list[0][1]["params"]
    assert mock_post.call_args_list[0][1]["headers"]["X-Message"] == "test"
    assert "title" not in mock_post.call_args_list[0][1]["params"]
    assert (
        mock_post.call_args_list[0][1]["params"]["filename"]
        == "apprise-test.gif"
    )

    # Reset our mock object
    mock_post.reset_mock()

    # Add another attachment so we drop into the area of the PushBullet code
    # that sends remaining attachments (if more detected)
    attach.add(os.path.join(TEST_VAR_DIR, "apprise-test.png"))

    # Send our attachments
    assert (
        bool(obj.notify(body="test", title="wonderful", attach=attach)) is True
    )

    # Test our call count
    assert mock_post.call_count == 2
    # Image + Message sent
    assert mock_post.call_args_list[0][0][0] == "http://localhost:8084/topic"
    assert "message" not in mock_post.call_args_list[0][1]["params"]
    assert mock_post.call_args_list[0][1]["headers"]["X-Message"] == "test"
    assert "title" not in mock_post.call_args_list[0][1]["params"]
    assert mock_post.call_args_list[0][1]["headers"]["X-Title"] == "wonderful"
    assert (
        mock_post.call_args_list[0][1]["params"]["filename"]
        == "apprise-test.gif"
    )

    # Image no 2 (no message)
    assert mock_post.call_args_list[1][0][0] == "http://localhost:8084/topic"
    assert "message" not in mock_post.call_args_list[1][1]["params"]
    assert "title" not in mock_post.call_args_list[1][1]["params"]
    assert "X-Message" not in mock_post.call_args_list[1][1]["headers"]
    assert "X-Title" not in mock_post.call_args_list[1][1]["headers"]
    assert (
        mock_post.call_args_list[1][1]["params"]["filename"]
        == "apprise-test.png"
    )

    # Reset our mock object
    mock_post.reset_mock()

    # An invalid attachment will cause a failure
    path = os.path.join(TEST_VAR_DIR, "/invalid/path/to/an/invalid/file.jpg")
    attach = apprise.AppriseAttachment(path)
    assert bool(obj.notify(body="test", attach=attach)) is False

    # Test our call count
    assert mock_post.call_count == 0

    # prepare our attachment
    attach = apprise.AppriseAttachment(
        os.path.join(TEST_VAR_DIR, "apprise-test.gif")
    )

    # Throw an exception on the first call to requests.post()
    mock_post.return_value = None
    for side_effect in (requests.RequestException(), OSError()):
        mock_post.side_effect = side_effect

        # We'll fail now because of our error handling
        assert obj.send(body="test", attach=attach) is False


@mock.patch("requests.post")
def test_plugin_ntfy_unreadable_attachment(mock_post, tmpdir):
    """A file that disappears before it is read is a normal failure."""
    path = tmpdir.join("note.txt")
    path.write("hello")
    attach = apprise.AppriseAttachment(str(path))
    obj = Apprise.instantiate("ntfy://localhost/topic")
    with mock.patch.object(attach[0], "open", side_effect=OSError("gone")):
        assert obj.notify(body="Body", attach=attach) is False

    assert mock_post.call_count == 0


@mock.patch("requests.post")
def test_plugin_ntfy_io_error_is_private(mock_post):
    """An I/O error does not put the message or its link in a warning."""
    mock_post.side_effect = OSError("no certificate bundle")
    obj = Apprise.instantiate(
        "ntfy://localhost/topic?attach=http://user:hunter2@localhost/a.txt"
    )
    with mock.patch.object(obj.logger, "warning") as warning:
        assert obj.notify(body="private text") is False

    assert warning.called
    assert "private text" not in str(warning.call_args_list)
    assert "hunter2" not in str(warning.call_args_list)


@mock.patch("requests.post")
def test_plugin_custom_ntfy_edge_cases(mock_post):
    """NotifyNtfy() Edge Cases."""

    # Prepare our response
    response = requests.Request()
    response.status_code = requests.codes.ok
    response.content = json.dumps(GOOD_RESPONSE_TEXT)

    # Prepare Mock
    mock_post.return_value = response

    results = NotifyNtfy.parse_url(
        "ntfys://abc---,topic2,~~,,?priority=max&tags=smile,de"
    )

    assert isinstance(results, dict)
    assert results["user"] is None
    assert results["password"] is None
    assert results["port"] is None
    # Cloud mode has no host of its own; it became the first topic
    assert results["host"] is None
    assert results["targets"] == ["abc---,topic2,~~,,"]
    assert results["fullpath"] is None
    assert results["path"] is None
    assert results["query"] is None
    assert results["schema"] == "ntfys"
    assert results["url"] == "ntfys://abc---,topic2,~~,,"
    assert isinstance(results["qsd:"], dict) is True
    assert results["qsd"]["priority"] == "max"
    assert results["qsd"]["tags"] == "smile,de"
    # Legacy tags= is translated to xtags internally; must not leak as
    # results["tags"] or the config/base YAML parser would treat it as
    # an Apprise routing tag and silently drop the notification.
    assert "tags" not in results
    assert results["xtags"] == ["de", "smile"]

    instance = NotifyNtfy(**results)
    assert isinstance(instance, NotifyNtfy)
    assert len(instance.topics) == 2
    assert "abc---" in instance.topics
    assert "topic2" in instance.topics
    # X-Tags header must be set correctly
    assert instance._NotifyNtfy__tags == ["de", "smile"]

    results = NotifyNtfy.parse_url(
        "ntfy://localhost/topic1/"
        "?attach=http://example.com/file.jpg&filename=smoke.jpg"
    )

    assert isinstance(results, dict)
    assert results["user"] is None
    assert results["password"] is None
    assert results["port"] is None
    assert results["host"] == "localhost"
    assert results["fullpath"] == "/topic1/"
    assert results["path"] == "/topic1/"
    assert results["query"] is None
    assert results["schema"] == "ntfy"
    assert results["url"] == "ntfy://localhost/topic1/"
    assert results["attach"] == "http://example.com/file.jpg"
    assert results["filename"] == "smoke.jpg"

    instance = NotifyNtfy(**results)
    assert isinstance(instance, NotifyNtfy)
    assert len(instance.topics) == 1
    assert "topic1" in instance.topics

    assert (
        bool(
            instance.notify(
                body="body", title="title", notify_type=apprise.NotifyType.INFO
            )
        )
        is True
    )

    # Test our call count
    assert mock_post.call_count == 1
    assert mock_post.call_args_list[0][0][0] == "http://localhost"

    response = json.loads(mock_post.call_args_list[0][1]["data"])
    assert response["topic"] == "topic1"
    assert response["message"] == "body"
    assert response["title"] == "title"
    assert response["attach"] == "http://example.com/file.jpg"
    assert response["filename"] == "smoke.jpg"

    # Reset our mock object
    mock_post.reset_mock()

    # Markdown Support
    results = NotifyNtfy.parse_url("ntfys://topic/?format=markdown")
    assert isinstance(results, dict)
    instance = NotifyNtfy(**results)

    assert (
        bool(
            instance.notify(
                body="body", title="title", notify_type=apprise.NotifyType.INFO
            )
        )
        is True
    )

    assert mock_post.call_count == 1
    assert mock_post.call_args_list[0][0][0] == "https://ntfy.sh"
    assert "X-Markdown" in mock_post.call_args_list[0][1]["headers"]


@pytest.mark.parametrize(
    "url, topics",
    (
        ("ntfys://abc", ["abc"]),
        ("ntfys://abc/def?mode=cloud", ["abc", "def"]),
        ("ntfy://ntfy.sh/topic?mode=cloud", ["topic"]),
    ),
)
def test_plugin_ntfy_cloud_fields(url, topics):
    """A cloud URL's fields hold its topics once, and no host."""
    obj = Apprise.instantiate(url)
    fields = obj.url_fields()
    assert "host" not in fields
    assert fields["targets"] == topics
    assert fields["mode"] == "cloud"

    # Put back together, the URL is the one ntfy writes itself: the topics
    # once each, with mode=cloud so none is read back as a server
    built = fields_to_url(fields)
    assert parse_fields(built)["targets"] == topics
    assert Apprise.instantiate(built).url() == obj.url()


@pytest.mark.parametrize(
    "url, mode, host, topics",
    (
        # ?to= only adds topics: the first part stays a topic on ntfy.sh
        (
            "ntfys://topic1?to=topic2,topic3",
            "cloud",
            "",
            {"topic1", "topic2", "topic3"},
        ),
        ("ntfy://myserver?to=alerts", "cloud", "", {"myserver", "alerts"}),
        # A topic in the path makes the first part a server of its own
        ("ntfy://myserver/alerts", "private", "myserver", {"alerts"}),
        (
            "ntfy://myserver/alerts?to=more",
            "private",
            "myserver",
            {"alerts", "more"},
        ),
        # A topic on its own is on ntfy.sh, as before
        ("ntfy://topic1", "cloud", "", {"topic1"}),
        # A login always means a server of its own
        (
            "ntfys://user:pass@localhost?to=topic",
            "private",
            "localhost",
            {"topic"},
        ),
        ("ntfy://tk_abc@localhost?to=t", "private", "localhost", {"t"}),
    ),
)
def test_plugin_ntfy_topics_in_the_query_never_make_a_server(
    url, mode, host, topics
):
    """Use path topics or a login, not query topics, to detect a server."""
    obj = Apprise.instantiate(url)
    assert obj.mode == mode
    assert (obj.host or "") == host
    assert set(obj.topics) == topics

    again = Apprise.instantiate(obj.url())
    assert again.mode == mode
    assert set(again.topics) == topics


def test_plugin_ntfy_attach_filename():
    """NotifyNtfy() attach= filename detection and url() round-trip."""

    # The filename is taken from the path of the attach= url
    results = NotifyNtfy.parse_url(
        "ntfy://localhost/topic1/?attach=http://example.com/file.jpg"
    )
    assert isinstance(results, dict)
    assert results["filename"] == "file.jpg"

    # An attach= url that has no usable last path element gives us
    # nothing to name the attachment with
    for url in (
        "ntfy://localhost/topic1/?attach=http://example.com",
        "ntfy://localhost/topic1/?attach=http://example.com/",
        "ntfy://localhost/topic1/?attach=http://example.com/dir/",
    ):
        results = NotifyNtfy.parse_url(url)
        assert isinstance(results, dict)
        assert results["filename"] is None

    # Loading such a url must not fail
    obj = apprise.Apprise.instantiate(
        "ntfy://localhost/topic1/?attach=http://example.com"
    )
    assert isinstance(obj, NotifyNtfy)
    assert obj.filename is None
    assert "filename=" not in obj.url()

    # The detected filename is preserved through a url() round-trip
    obj = apprise.Apprise.instantiate(
        "ntfy://localhost/topic1/?attach=http://example.com/file.jpg"
    )
    assert isinstance(obj, NotifyNtfy)
    assert obj.filename == "file.jpg"
    assert "filename=file.jpg" in obj.url()

    # A filename= over-ride survives a url() round-trip
    obj = apprise.Apprise.instantiate(
        "ntfy://localhost/topic1/"
        "?attach=http://example.com/file.jpg&filename=smoke.jpg"
    )
    assert isinstance(obj, NotifyNtfy)
    assert obj.filename == "smoke.jpg"
    assert "filename=smoke.jpg" in obj.url()

    obj = apprise.Apprise.instantiate(obj.url())
    assert isinstance(obj, NotifyNtfy)
    assert obj.attach == "http://example.com/file.jpg"
    assert obj.filename == "smoke.jpg"


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("my%20report.pdf", "my report.pdf"),
        ("r%C3%A9sum%C3%A9.pdf", "r\u00e9sum\u00e9.pdf"),
        ("100%25.pdf", "100%.pdf"),
        ("folder%2Freport.pdf", "report.pdf"),
    ],
)
@mock.patch("requests.post")
def test_plugin_ntfy_attach_name_decoded(mock_post, path, expected):
    """NotifyNtfy() decodes the filename it takes from the attach= url."""

    mock_post.return_value = mock.Mock(
        status_code=requests.codes.ok, content=b"{}"
    )

    obj = Apprise.instantiate(
        f"ntfy://localhost/topic1/?attach=http://example.com/{path}"
    )
    assert isinstance(obj, NotifyNtfy)
    assert obj.filename == expected

    # The same name survives a url() round-trip
    assert Apprise.instantiate(obj.url()).filename == expected

    # The decoded name is what ntfy receives
    assert obj.notify(body="test") is True
    payload = json.loads(mock_post.call_args[1]["data"])
    assert payload["filename"] == expected


@mock.patch("requests.post")
@mock.patch("requests.get")
def test_plugin_ntfy_config_files(mock_post, mock_get):
    """NotifyNtfy() Config File Cases."""
    content = """
    urls:
      - ntfy://localhost/topic1:
          - priority: 1
            tag: ntfy_int min
          - priority: "1"
            tag: ntfy_str_int min
          - priority: min
            tag: ntfy_str min

          # This will take on normal (default) priority
          - priority: invalid
            tag: ntfy_invalid

      - ntfy://localhost/topic2:
          - priority: 5
            tag: ntfy_int max
          - priority: "5"
            tag: ntfy_str_int max
          - priority: emergency
            tag: ntfy_str max
          - priority: max
            tag: ntfy_str max
    """

    # Prepare Mock
    mock_post.return_value = requests.Request()
    mock_post.return_value.status_code = requests.codes.ok
    mock_get.return_value = requests.Request()
    mock_get.return_value.status_code = requests.codes.ok

    # Create ourselves a config object
    ac = apprise.AppriseConfig()
    assert ac.add_config(content=content) is True

    aobj = apprise.Apprise()

    # Add our configuration
    aobj.add(ac)

    # We should be able to read our 8 services from that
    # 3x min
    # 4x max
    # 1x invalid (so takes on normal priority)
    assert len(ac.services()) == 8
    assert len(aobj) == 8
    assert len(list(aobj.find(tag="min"))) == 3
    for s in aobj.find(tag="min"):
        assert s.priority == NtfyPriority.MIN

    assert len(list(aobj.find(tag="max"))) == 4
    for s in aobj.find(tag="max"):
        assert s.priority == NtfyPriority.MAX

    assert len(list(aobj.find(tag="ntfy_str"))) == 3
    assert len(list(aobj.find(tag="ntfy_str_int"))) == 2
    assert len(list(aobj.find(tag="ntfy_int"))) == 2

    assert len(list(aobj.find(tag="ntfy_invalid"))) == 1
    assert next(aobj.find(tag="ntfy_invalid")).priority == NtfyPriority.NORMAL

    # A cloud reference without any identifiers; the ntfy:// (insecure mode)
    # is not considered during the id generation as ntfys:// is always
    # implied
    results = NotifyNtfy.parse_url("ntfy://")
    obj = NotifyNtfy(**results)
    new_results = NotifyNtfy.parse_url(obj.url())
    obj2 = NotifyNtfy(**new_results)
    assert obj.url_id() == obj2.url_id()


def test_plugin_ntfy_click_url():
    """The server receives the link with its escapes and delimiters intact."""
    clicks = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            clicks.append(self.headers["X-Click"])
            self.send_response_only(200)
            self.end_headers()

    click = "https://example.com/週報/a%2Fb?q=50%+off#total"
    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        url = f"ntfy://127.0.0.1:{server.server_port}/alerts"
        obj = Apprise.instantiate(f"{url}?click={quote(click, safe='')}")
        server.timeout = 5
        thread = Thread(target=server.handle_request)
        thread.start()
        try:
            assert obj.notify(body="Report ready")
        finally:
            thread.join()

    assert clicks == [
        "https://example.com/%E9%80%B1%E5%A0%B1/a%2Fb?q=50%25+off#total"
    ]


@mock.patch("requests.post")
def test_plugin_ntfy_internationalized_urls(mock_post):
    """NotifyNtfy() Internationalized URL Support."""

    # Prepare Mock return object
    response = mock.Mock()
    response.content = GOOD_RESPONSE_TEXT
    response.status_code = requests.codes.ok
    mock_post.return_value = response

    # Our input
    title = "My Title"
    body = "My Body"

    # Google Translate promised me this just says 'Apprise Example' (I hope
    # this is the case 🙏).  Below is a URL requiring encoding so that it
    # can be correctly passed into an http header:
    click = "https://通知の例"

    # Prepare our object
    obj = apprise.Apprise.instantiate(f"ntfy://ntfy.sh/topic1?click={click}")

    # Send our notification
    assert obj.notify(title=title, body=body)
    assert mock_post.call_count == 1

    assert mock_post.call_args_list[0][0][0] == "http://ntfy.sh"

    # Verify that our International URL was correctly escaped
    assert (
        mock_post.call_args_list[0][1]["headers"]["X-Click"]
        == "https://%E9%80%9A%E7%9F%A5%E3%81%AE%E4%BE%8B"
    )

    # Validate that we did not obstruct our URL in anyway
    assert apprise.Apprise.instantiate(obj.url()).url() == obj.url()


@pytest.mark.parametrize(
    "click,expected",
    [
        # Escapes and a plus sign are kept
        ("https://localhost/a%20b?q=a+b", "https://localhost/a%20b?q=a+b"),
        # A percent sign on its own is encoded
        ("https://localhost/?d=50% off", "https://localhost/?d=50%25%20off"),
        # IPv6 addresses keep their brackets
        ("http://[::1]:8080/a", "http://[::1]:8080/a"),
        # Android app links keep their separators
        ("intent://a/#Intent;scheme=b;end", "intent://a/#Intent;scheme=b;end"),
        # Line breaks can not start another header
        ("https://localhost/\r\nX-A: b", "https://localhost/%0D%0AX-A:%20b"),
    ],
)
@mock.patch("requests.post")
def test_plugin_ntfy_click_encoding(mock_post, click, expected):
    """A link is encoded once, before and after a URL round trip."""
    mock_post.return_value = mock.Mock(content=b"", status_code=200)
    obj = NotifyNtfy(host="localhost", targets=["topic"], click=click)

    for entry in (obj, apprise.Apprise.instantiate(obj.url())):
        # The link is stored as it was given
        assert entry.click == click

        assert entry.notify(body="body") is True
        assert mock_post.call_args.kwargs["headers"]["X-Click"] == expected


@pytest.mark.parametrize("letter,size", [("\U0001f600", 4), ("\u4e2d", 3)])
@mock.patch("requests.post")
def test_plugin_ntfy_limit_in_bytes(mock_post, letter, size):
    """ntfy counts bytes, so fewer emoji fit than letters."""
    mock_post.return_value = mock.Mock(content=b"", status_code=200)
    obj = apprise.Apprise.instantiate("ntfy://localhost/topic")

    # The most that fits is sent as text
    fits = letter * (NotifyNtfy.body_maxlen // size)
    assert obj.notify(body=fits) is True
    kwargs = mock_post.call_args.kwargs
    assert kwargs["params"] is None
    assert json.loads(kwargs["data"])["message"] == fits

    # One more goes out as a file
    assert obj.notify(body=fits + letter) is True
    kwargs = mock_post.call_args.kwargs
    assert kwargs["params"]["filename"].endswith("-message.txt")
    assert kwargs["data"].decode("utf-8") == fits + letter


@mock.patch("requests.post")
def test_plugin_ntfy_attach_url_is_kept(mock_post):
    """The attach= URL still arrives when the text becomes a file."""
    good = mock.Mock(content=b"", status_code=200)
    bad = mock.Mock(content=b"", status_code=500)
    link = "http://example.com/file.jpg"
    aobj = apprise.Apprise()
    assert aobj.add(f"ntfy://localhost/topic?attach={link}&retry=1&wait=0")

    # Short text travels with the URL
    mock_post.side_effect = [good]
    assert bool(aobj.notify(body="short")) is True
    payload = json.loads(mock_post.call_args.kwargs["data"])
    assert (payload["message"], payload["attach"]) == ("short", link)

    # Long text is a file, so the URL follows in its own message. A retry
    # does not send the file again.
    mock_post.reset_mock()
    mock_post.side_effect = [good, bad, good]
    assert bool(aobj.notify(body="b" * 5000)) is True
    calls = [c.kwargs for c in mock_post.call_args_list]
    assert calls[0]["data"] == b"b" * 5000
    for call in calls[1:]:
        assert json.loads(call["data"]) == {
            "topic": "topic",
            "attach": link,
            "filename": "file.jpg",
        }


@pytest.mark.parametrize("with_file", [True, False])
@mock.patch("requests.post")
def test_plugin_ntfy_attach_url_is_sent_once(mock_post, with_file):
    """A split message carries the attach= URL a single time."""
    mock_post.return_value = mock.Mock(content=b"", status_code=200)
    link = "http://example.com/file.jpg"
    obj = apprise.Apprise.instantiate(
        f"ntfy://localhost/topic?attach={link}&overflow=split"
    )
    mine = AttachMemory(content="mine", name="mine.txt")
    attach = apprise.AppriseAttachment(mine) if with_file else None
    assert obj.notify(body="b" * 5000, attach=attach) is True

    # Uploaded files have no JSON
    sent = [
        json.loads(c.kwargs["data"])
        for c in mock_post.call_args_list
        if not c.kwargs["params"]
    ]
    assert [entry.get("attach") for entry in sent] == [link, None]


@mock.patch("requests.post")
def test_plugin_ntfy_message_to_attach(mock_post):
    """Long text becomes a file unless another overflow mode is set."""

    # Prepare Mock return object
    response = mock.Mock()
    response.content = GOOD_RESPONSE_TEXT
    response.status_code = requests.codes.ok
    mock_post.return_value = response

    # Create a very, very big message
    title = "My Title"
    body = "b" * 9000

    for fmt, suffix in (
        ("text", "-message.txt"),
        ("html", "-message.html"),
        ("markdown", "-message.md"),
    ):
        url = f"ntfy://user:pass@localhost:8080/topic?format={fmt}"

        # The user can still ask for the text to be sent as it is
        obj = apprise.Apprise.instantiate(f"{url}&overflow=upstream")
        assert obj.notify(title=title, body=body, body_format=fmt)
        assert mock_post.call_count == 1
        kwargs = mock_post.call_args.kwargs
        assert kwargs["params"] is None
        assert json.loads(kwargs["data"])["message"].strip() == body
        mock_post.reset_mock()

        # By default the text is uploaded, and the title stays a title
        obj = apprise.Apprise.instantiate(url)
        assert obj.notify(title=title, body=body, body_format=fmt)
        assert mock_post.call_count == 1
        assert mock_post.call_args.args[0] == "http://localhost:8080/topic"
        kwargs = mock_post.call_args.kwargs
        assert kwargs["data"].decode("utf-8").strip() == body
        assert kwargs["params"]["filename"].endswith(suffix)
        assert "title" not in kwargs["params"]
        assert kwargs["headers"]["X-Title"] == title

        # Reset our mock object
        mock_post.reset_mock()


@pytest.mark.parametrize(
    "title",
    ["Backup done", "Café 😀", "two\nlines", "=?UTF-8?B?aGk=?="],
)
@mock.patch("requests.post")
def test_plugin_ntfy_file_title_stays_out_of_url(mock_post, title):
    """The title of a file is sent as a header, never in the URL."""
    mock_post.return_value = mock.Mock(content=b"", status_code=200)
    obj = apprise.Apprise.instantiate("ntfy://localhost/topic")
    assert obj.notify(title=title, body="b" * 5000) is True

    # Build the real request, which also refuses a header that is not valid
    kwargs = mock_post.call_args.kwargs
    request = requests.Request(
        "POST",
        mock_post.call_args.args[0],
        params=kwargs["params"],
        headers=kwargs["headers"],
        data=kwargs["data"],
    ).prepare()
    assert "title" not in request.url
    assert "X-Message" not in request.headers

    # ntfy reads back the same title
    header = request.headers["X-Title"]
    assert str(make_header(decode_header(header))) == title


@pytest.mark.parametrize("body", ["Backup done", "Café 😀", "two\nlines"])
@mock.patch("requests.post")
def test_plugin_ntfy_file_message_stays_out_of_url(mock_post, body):
    """A message accompanying an uploaded file is sent as a header."""
    mock_post.return_value = mock.Mock(content=b"", status_code=200)
    obj = Apprise.instantiate("ntfy://localhost/topic")
    attach = AttachMemory(content=b"file contents", name="report.txt")
    assert obj.notify(body=body, attach=attach) is True

    kwargs = mock_post.call_args.kwargs
    request = requests.Request(
        "POST",
        mock_post.call_args.args[0],
        params=kwargs["params"],
        headers=kwargs["headers"],
        data=kwargs["data"],
    ).prepare()
    assert urlparse(request.url).query == "filename=report.txt"
    assert request.body == b"file contents"
    header = request.headers["X-Message"]
    assert str(make_header(decode_header(header))) == body


@pytest.mark.parametrize(
    "option,header,value",
    [
        ("actions", "X-Actions", "view, Open, https://localhost"),
        ("actions", "X-Actions", "view, 打开, https://localhost/通知"),
        ("xtags", "X-Tags", "warning"),
        ("xtags", "X-Tags", "警告"),
        ("email", "X-Email", "user@localhost"),
        ("email", "X-Email", "通知@localhost"),
        ("avatar_url", "X-Icon", "https://localhost/icon.png"),
        ("avatar_url", "X-Icon", "https://localhost/图标.png"),
        ("delay", "X-Delay", "tomorrow, 10am"),
        ("delay", "X-Delay", "明天"),
    ],
)
@mock.patch("requests.post")
def test_plugin_ntfy_header_languages(mock_post, option, header, value):
    """Options sent as headers may be written in any language."""
    mock_post.return_value = mock.Mock(content=b"", status_code=200)
    obj = NotifyNtfy(host="localhost", targets=["topic"], **{option: value})

    for entry in (obj, Apprise.instantiate(obj.url())):
        assert entry.notify(body="body") is True

        # Headers can only carry plain English letters
        sent = mock_post.call_args.kwargs["headers"][header]
        assert sent.isascii()

        # Plain values are left as they are
        assert sent == value or not value.isascii()

        # ntfy reads back the same value
        assert str(make_header(decode_header(sent))) == value


@pytest.mark.parametrize(
    "option,header,value,decoded",
    [
        (
            "actions",
            "X-Actions",
            "=?UTF-8?B?dmlldywg5omT5byALCBodHRwczovL2xvY2FsaG9zdA==?=",
            "view, 打开, https://localhost",
        ),
        ("xtags", "X-Tags", "=?UTF-8?B?6K2m5ZGK?=", "警告"),
        ("email", "X-Email", "=?UTF-8?B?w6lAbG9jYWxob3N0?=", "é@localhost"),
        (
            "avatar_url",
            "X-Icon",
            "=?UTF-8?B?aHR0cHM6Ly9sb2NhbGhvc3Qvw6k=?=",
            "https://localhost/é",
        ),
        ("delay", "X-Delay", "=?UTF-8?B?MTBt?=", "10m"),
    ],
)
@mock.patch("requests.post")
def test_plugin_ntfy_header_pre_encoded(
    mock_post, option, header, value, decoded
):
    """An option that is already encoded is not encoded again."""
    mock_post.return_value = mock.Mock(content=b"", status_code=200)
    obj = NotifyNtfy(host="localhost", targets=["topic"], **{option: value})

    for entry in (obj, Apprise.instantiate(obj.url())):
        assert entry.notify(body="body") is True
        sent = mock_post.call_args.kwargs["headers"][header]
        assert sent == value

        # ntfy decodes the header once
        assert str(make_header(decode_header(sent))) == decoded


@pytest.mark.parametrize(
    "option,header,value,decoded",
    [
        # Only the second label is encoded already
        (
            "actions",
            "X-Actions",
            "view, 打开 =?UTF-8?B?6K2m5ZGK?= é, https://localhost",
            "view, 打开 警告 é, https://localhost",
        ),
        # Only the first tag is encoded already
        ("xtags", "X-Tags", "=?UTF-8?B?6K2m5ZGK?=,é", "警告,é"),
        # Text that only looks encoded is sent as it was typed
        ("avatar_url", "X-Icon", "https://localhost/é?a=?b", None),
        # A link holding =? does not affect the encoded text after it
        (
            "actions",
            "X-Actions",
            "view, A, https://localhost/?a=?b; view, =?UTF-8?B?6K2m5ZGK?=",
            "view, A, https://localhost/?a=?b; view, 警告",
        ),
        # ntfy can not read windows-1252, so it is sent as it was typed
        (
            "actions",
            "X-Actions",
            "view, =?windows-1252?Q?caf=E9?= =?UTF-8?B?6K2m5ZGK?=",
            "view, =?windows-1252?Q?caf=E9?= 警告",
        ),
        ("actions", "X-Actions", "view, =?windows-1252?Q?caf=E9?= é", None),
    ],
)
@mock.patch("requests.post")
def test_plugin_ntfy_header_mixed(mock_post, option, header, value, decoded):
    """Plain text beside text that is already encoded is encoded once."""
    mock_post.return_value = mock.Mock(content=b"", status_code=200)
    obj = NotifyNtfy(host="localhost", targets=["topic"], **{option: value})

    for entry in (obj, Apprise.instantiate(obj.url())):
        assert entry.notify(body="body") is True
        sent = mock_post.call_args.kwargs["headers"][header]
        assert sent.isascii()
        assert str(make_header(decode_header(sent))) == (decoded or value)

        # ntfy stops decoding at a =? that does not start encoded text, while
        # Python carries on, so make sure none is left
        assert "=?" not in NTFY_ENCODED_RE.sub("", sent)


@mock.patch("requests.post")
def test_plugin_ntfy_header_yaml_types(mock_post):
    """A yes/no value from a YAML file is sent as text."""
    mock_post.return_value = mock.Mock(content=b"", status_code=200)
    obj = NotifyNtfy(host="localhost", targets=["topic"], email=True)
    assert obj.notify(body="body") is True
    assert mock_post.call_args.kwargs["headers"]["X-Email"] == "True"


def test_plugin_ntfy_xtags_no_apprise_tag_collision():
    """Regression: ntfy xtags= / tags= must never become an Apprise routing
    tag.

    Prior to the xtags= rename (commit that introduced this test), ntfy stored
    its X-Tags value in results["tags"].  The config/base YAML parser
    intercepts results["tags"] and converts it to an Apprise routing tag,
    which caused the plugin to be silently skipped when a notify request
    arrived without a matching tag filter.
    """

    # --- parse_url: canonical xtags= form ---
    r = NotifyNtfy.parse_url("ntfy://myhost/mytopic?xtags=warning,critical")
    assert r is not None
    assert "tags" not in r, "xtags= must not appear as results['tags']"
    assert r["xtags"] == ["critical", "warning"]

    n = NotifyNtfy(**r)
    assert n._NotifyNtfy__tags == ["critical", "warning"]
    # apprise routing tag must remain empty
    assert not n.tags
    # canonical URL must use xtags= and must not contain a bare tags= param
    assert "xtags=" in n.url()
    assert "&tags=" not in n.url() and "?tags=" not in n.url()

    # --- parse_url: legacy tags= form (backward compat) ---
    r2 = NotifyNtfy.parse_url("ntfy://myhost/mytopic?tags=info,storage")
    assert r2 is not None
    assert "tags" not in r2, "legacy tags= must be re-keyed as xtags, not tags"
    assert r2["xtags"] == ["info", "storage"]

    n2 = NotifyNtfy(**r2)
    assert n2._NotifyNtfy__tags == ["info", "storage"]
    assert not n2.tags

    # --- YAML config: tags= in URL must not become an Apprise routing tag ---
    cfg = apprise.AppriseConfig()
    cfg.add_config(
        "urls:\n  - ntfy://myhost/mytopic?tags=warning\n",
        format="yaml",
    )
    a = apprise.Apprise()
    a.add(cfg)
    services = list(cfg.services())
    assert len(services) == 1
    s = services[0]
    # X-Tags must be preserved
    assert s._NotifyNtfy__tags == ["warning"]
    # No Apprise routing tag should have been created
    assert not s.tags, (
        "tags= in a YAML ntfy URL must not create an Apprise routing tag"
    )


def test_plugin_ntfy_tags_is_deprecated():
    """The old tags= name still works but logs a deprecation notice."""
    with mock.patch.object(NotifyNtfy.logger, "deprecate") as deprecate:
        r = NotifyNtfy.parse_url("ntfy://myhost/mytopic?tags=info")
    assert r["xtags"] == ["info"]
    assert deprecate.call_count == 1
    assert "xtags=" in deprecate.call_args[0][0]

    # The current name logs nothing
    with mock.patch.object(NotifyNtfy.logger, "deprecate") as deprecate:
        NotifyNtfy.parse_url("ntfy://myhost/mytopic?xtags=info")
    assert deprecate.call_count == 0


@mock.patch("requests.post")
def test_plugin_ntfy_html_to_markdown_format(mock_post):
    """NotifyNtfy(): HTML body is converted to Markdown."""

    # Prepare Mock
    mock_post.return_value = requests.Request()
    mock_post.return_value.status_code = requests.codes.ok
    mock_post.return_value.content = b"{}"

    # Instantiate an ntfy plugin in Markdown mode using a private server
    aobj = apprise.Apprise()
    assert aobj.add("ntfy://localhost/topic?format=markdown")

    # Notify with an HTML body; the framework should convert it
    # to Markdown before dispatching to ntfy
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

    # The body must arrive as Markdown, not as stripped plain text
    payload = json.loads(mock_post.call_args_list[0][1]["data"])
    assert payload["message"] == "**hello** *world*"


def test_plugin_ntfy_private_mode_needs_a_host():
    """A self-hosted (private) URL is read only with a host or IP address."""
    # No host at all is refused rather than raising
    assert NotifyNtfy.parse_url("ntfy://?mode=private") is None
    assert NotifyNtfy.parse_url("ntfy://#x?mode=private") is None

    # Built directly, a private server with only a topic is refused, since
    # its URL would read the topic back as the server
    with pytest.raises(AppriseImproperlyConfigured):
        NotifyNtfy(mode="private", targets=["alerts"])

    # A hostname or an IP address is accepted
    for host in ("localhost", "10.0.0.1"):
        results = NotifyNtfy.parse_url(f"ntfy://{host}/t?mode=private")
        assert results["host"] == host


def test_plugin_ntfy_throttle_by_mode(mocker):
    """ntfy.sh is paced while a private server is not."""
    # The test suite turns throttling off for every plugin; undo that here
    # so the real setting is read
    mocker.stopall()

    # The public ntfy.sh service waits between requests
    obj = Apprise.instantiate("ntfy://alerts")
    assert obj.request_rate_per_sec == 1.0

    # A private server does not
    obj = Apprise.instantiate("ntfy://localhost/alerts")
    assert obj.request_rate_per_sec == 0.0


def test_plugin_ntfy_multi_topic_attachment_retry():
    """NotifyNtfy() isolates topic failures and skips delivered attachments."""
    apobj = apprise.Apprise()
    assert apobj.add("ntfy://localhost/topic1/topic2?retry=1&retry_wait=0")

    attach = apprise.AppriseAttachment(
        [
            os.path.join(TEST_VAR_DIR, "apprise-test.gif"),
            os.path.join(TEST_VAR_DIR, "apprise-test.png"),
        ]
    )

    calls = []

    def fake_send(topic, body=None, title=None, image_url=None, attach=None):
        name = attach.name if attach else None
        calls.append((topic, body, title, name))
        # Fail only on topic2's second attachment during the first attempt
        if (
            topic == "topic2"
            and name == "apprise-test.png"
            and len(calls) <= 2
        ):
            return False, None
        return True, None

    with mock.patch.object(apobj[0], "_send", side_effect=fake_send):
        result = apobj.notify(body="hello", title="alert", attach=attach)

    assert bool(result) is True
    # Attempt 1: topic2 gif (ok), topic2 png (fail), topic1 gif (ok),
    #            topic1 png (ok)
    # Attempt 2: topic2 png (ok); topic1 and topic2 gif are skipped
    assert calls == [
        ("topic2", "hello", "alert", "apprise-test.gif"),
        ("topic2", None, None, "apprise-test.png"),
        ("topic1", "hello", "alert", "apprise-test.gif"),
        ("topic1", None, None, "apprise-test.png"),
        ("topic2", None, None, "apprise-test.png"),
    ]


def test_plugin_ntfy_attach_retry_keeps_body():
    """NotifyNtfy() keeps body and title when the first attachment retries."""
    apobj = apprise.Apprise()
    assert apobj.add("ntfy://localhost/topic1/topic2?retry=1&retry_wait=0")

    attach = apprise.AppriseAttachment(
        [
            os.path.join(TEST_VAR_DIR, "apprise-test.gif"),
            os.path.join(TEST_VAR_DIR, "apprise-test.png"),
        ]
    )

    calls = []
    failed_once = False

    def fake_send(topic, body=None, title=None, image_url=None, attach=None):
        nonlocal failed_once
        name = attach.name if attach else None
        calls.append((topic, body, title, name))
        if (
            topic == "topic2"
            and name == "apprise-test.gif"
            and not failed_once
        ):
            failed_once = True
            return False, None
        return True, None

    with mock.patch.object(apobj[0], "_send", side_effect=fake_send):
        result = apobj.notify(body="hello", title="alert", attach=attach)

    assert bool(result) is True
    # Attempt 1: topic2 gif fails (skips png), topic1 gets both
    # Attempt 2: topic2 retries gif WITH body & title, then sends png
    assert calls == [
        ("topic2", "hello", "alert", "apprise-test.gif"),
        ("topic1", "hello", "alert", "apprise-test.gif"),
        ("topic1", None, None, "apprise-test.png"),
        ("topic2", "hello", "alert", "apprise-test.gif"),
        ("topic2", None, None, "apprise-test.png"),
    ]


@pytest.mark.parametrize(
    "url",
    [
        "ntfys://mytopic?token=tk_secret123",
        "https://ntfy.sh/mytopic?token=tk_secret123",
        "ntfys://tk_secret123@ntfy.sh/mytopic?mode=cloud",
    ],
)
def test_plugin_ntfy_cloud_auth_token(mocker, url):
    """Cloud mode sends Bearer token Authorization header and preserves it."""
    response = mock.Mock()
    response.content = b""
    response.status_code = requests.codes.ok
    mock_post = mocker.patch("requests.post", return_value=response)

    obj = Apprise.instantiate(url)
    assert isinstance(obj, NotifyNtfy)
    assert obj.notify(body="test") is True

    assert mock_post.call_count == 1
    assert mock_post.call_args.args[0] == "https://ntfy.sh"
    assert mock_post.call_args.kwargs["auth"] is None
    assert (
        mock_post.call_args.kwargs["headers"]["Authorization"]
        == "Bearer tk_secret123"
    )

    # Round-trip URL keeps the token and privacy mode redacts it
    assert "tk_secret123@" in obj.url(privacy=False)
    assert "tk_secret123" not in obj.url(privacy=True)


def test_plugin_ntfy_token_templates():
    """A URL built from a token template loads as a token."""
    templates = [t for t in NotifyNtfy.templates if "{token}" in t]
    assert templates

    for template in templates:
        url = template.format(
            schema="ntfy",
            token="abc1234",
            host="localhost",
            port=8080,
            targets="topic1",
        )
        obj = Apprise.instantiate(url)
        assert isinstance(obj, NotifyNtfy)
        assert obj.auth == "token"
        assert obj.token == "abc1234"
        assert obj.user is None


def test_plugin_ntfy_cloud_auth_token_missing(mocker):
    """Cloud mode with auth=token and no token fails without posting."""
    mock_post = mocker.patch("requests.post")

    obj = Apprise.instantiate("ntfys://mytopic?auth=token")
    assert isinstance(obj, NotifyNtfy)
    assert obj.notify(body="test") is False
    assert mock_post.call_count == 0


def test_plugin_ntfy_cloud_auth_basic(mocker):
    """Cloud mode sends Basic auth credentials and preserves them in url()."""
    response = mock.Mock()
    response.content = b""
    response.status_code = requests.codes.ok
    mock_post = mocker.patch("requests.post", return_value=response)

    obj = Apprise.instantiate(
        "ntfys://user:secretpass@ntfy.sh/mytopic?mode=cloud"
    )
    assert isinstance(obj, NotifyNtfy)
    assert obj.notify(body="test") is True

    assert mock_post.call_count == 1
    assert mock_post.call_args.args[0] == "https://ntfy.sh"
    assert mock_post.call_args.kwargs["auth"] == ("user", "secretpass")
    assert "Authorization" not in mock_post.call_args.kwargs["headers"]

    # Round-trip URL keeps credentials and privacy mode redacts password
    assert "user:secretpass@" in obj.url(privacy=False)
    assert "secretpass" not in obj.url(privacy=True)


def test_plugin_ntfy_cloud_url_identifier():
    """Cloud mode url_identifier distinguishes different credentials."""
    t1 = Apprise.instantiate("ntfys://mytopic?token=tk_one")
    t2 = Apprise.instantiate("ntfys://mytopic?token=tk_two")
    assert t1.url_identifier != t2.url_identifier

    b1 = Apprise.instantiate("ntfys://user1:pass1@mytopic?mode=cloud")
    b2 = Apprise.instantiate("ntfys://user2:pass2@mytopic?mode=cloud")
    assert b1.url_identifier != b2.url_identifier


@pytest.mark.parametrize(
    "url",
    [
        # A server address that is not valid
        "ntfy://user:pass@-bad-/topic",
        "ntfy://user@-bad-/topic",
        "ntfy://:pass@-bad-/topic",
        "ntfys://tk_abc123@-bad-.host/topic",
        # IPv4 addresses that are out of range
        "ntfys://user:pass@256.1.1.1/topic",
        "ntfys://tk_abc123@999.999.999.999/topic",
        # A login with no server address at all
        "ntfys://user:pass@?to=topic",
        "ntfys://tk_abc123@?to=topic",
    ],
)
def test_plugin_ntfy_login_bad_host(mocker, url):
    """A login with a bad server address is refused, never sent to ntfy.sh."""
    mock_post = mocker.patch("requests.post")

    # The URL is not loaded, so nothing can be sent anywhere
    assert NotifyNtfy.parse_url(url) is None
    assert Apprise.instantiate(url) is None
    assert Apprise().add(url) is False
    assert mock_post.call_count == 0


@pytest.mark.parametrize(
    "url, hostname, auth, bearer",
    [
        # A login with a valid server (IPv4, IPv6 or hostname) stays there
        (
            "ntfys://user:pass@10.0.0.1/topic",
            "10.0.0.1",
            ("user", "pass"),
            None,
        ),
        ("ntfys://tk_abc123@[::1]/topic", "::1", None, "Bearer tk_abc123"),
        (
            "ntfys://user:pass@[2001:db8::1]:8443/topic",
            "2001:db8::1",
            ("user", "pass"),
            None,
        ),
        (
            "ntfys://user:pass@localhost?to=topic",
            "localhost",
            ("user", "pass"),
            None,
        ),
        (
            "ntfys://tk_abc123@my-server.example.ca?to=topic",
            "my-server.example.ca",
            None,
            "Bearer tk_abc123",
        ),
        # Asking for ntfy.sh with mode=cloud still sends the login there,
        # and the first part (not a valid server) is read as the topic
        (
            "ntfys://user:pass@-bad-?mode=cloud",
            "ntfy.sh",
            ("user", "pass"),
            None,
        ),
        # The token in ?token= is not a login before a host, so a single
        # name is still a topic on ntfy.sh
        ("ntfys://topic?token=tk_abc123", "ntfy.sh", None, "Bearer tk_abc123"),
        # A bad server address with no login still falls back to ntfy.sh
        ("ntfy://-bad-.host/topic", "ntfy.sh", None, None),
    ],
)
def test_plugin_ntfy_login_destination(mocker, url, hostname, auth, bearer):
    """A login is only sent to the server it was written for."""
    response = mock.Mock()
    response.content = b""
    response.status_code = requests.codes.ok
    mock_post = mocker.patch("requests.post", return_value=response)

    obj = Apprise.instantiate(url)
    assert isinstance(obj, NotifyNtfy)
    assert obj.notify(body="test") is True

    # Check where the login went
    assert mock_post.call_count == 1
    assert urlparse(mock_post.call_args.args[0]).hostname == hostname
    assert mock_post.call_args.kwargs["auth"] == auth
    assert mock_post.call_args.kwargs["headers"].get("Authorization") == bearer

    # The same holds after a url() round trip
    mock_post.reset_mock()
    obj = Apprise.instantiate(obj.url())
    assert isinstance(obj, NotifyNtfy)
    assert obj.notify(body="test") is True
    assert urlparse(mock_post.call_args.args[0]).hostname == hostname
    assert mock_post.call_args.kwargs["auth"] == auth


@pytest.mark.parametrize(
    "overflow,size,sizes",
    [
        # The longest message every ntfy server accepts
        ("split", 4095, [4095]),
        ("truncate", 4095, [4095]),
        # One more would be turned into an attachment, or refused
        ("split", 4096, [4095, 1]),
        ("truncate", 4096, [4095]),
        ("split", 7800, [4095, 3705]),
        ("truncate", 7800, [4095]),
    ],
)
def test_plugin_ntfy_message_limit(mocker, overflow, size, sizes):
    """No message is longer than what ntfy accepts by default."""
    response = mock.Mock()
    response.content = b""
    response.status_code = requests.codes.ok
    mock_post = mocker.patch("requests.post", return_value=response)

    obj = Apprise.instantiate(f"ntfy://localhost/topic?overflow={overflow}")
    assert isinstance(obj, NotifyNtfy)
    assert obj.notify(body="a" * size) is True

    messages = [
        json.loads(call.kwargs["data"])["message"]
        for call in mock_post.call_args_list
    ]
    assert [len(message) for message in messages] == sizes


@pytest.mark.parametrize("overflow,count", [("split", 3), ("truncate", 1)])
def test_plugin_ntfy_message_limit_in_bytes(mocker, overflow, count):
    """ntfy counts bytes; a Cyrillic letter takes two of them."""
    response = mock.Mock()
    response.content = b""
    response.status_code = requests.codes.ok
    mock_post = mocker.patch("requests.post", return_value=response)

    obj = Apprise.instantiate(f"ntfy://localhost/topic?overflow={overflow}")
    assert isinstance(obj, NotifyNtfy)
    body = "Резервное копирование завершено. " * 150
    assert obj.notify(body=body) is True

    # A message that is too long for ntfy's JSON would become an attachment
    messages = [
        json.loads(call.kwargs["data"])["message"]
        for call in mock_post.call_args_list
    ]
    assert len(messages) == count
    assert all(len(message.encode("utf-8")) <= 4095 for message in messages)
    # The room is used, and the text is complete up to where it ends
    assert len(messages[0].encode("utf-8")) > 4000
    assert body.startswith(" ".join(messages))
    if overflow == "split":
        assert " ".join(messages) == body.rstrip()


@pytest.mark.parametrize("letters,attached", [(2047, False), (2500, True)])
def test_plugin_ntfy_upstream_in_bytes(mocker, letters, attached):
    """Text that fits stays a message; longer text is uploaded as a file."""
    response = mock.Mock()
    response.content = b""
    response.status_code = requests.codes.ok
    mock_post = mocker.patch("requests.post", return_value=response)

    obj = Apprise.instantiate("ntfy://localhost/topic")
    assert isinstance(obj, NotifyNtfy)

    # Every letter takes two bytes
    body = "я" * letters
    assert obj.notify(body=body) is True
    assert mock_post.call_count == 1

    kwargs = mock_post.call_args.kwargs
    if attached:
        # An upload has a file name and carries only the text
        assert kwargs["params"]["filename"]
        assert kwargs["data"].decode("utf-8") == body

    else:
        assert kwargs["params"] is None
        assert json.loads(kwargs["data"])["message"] == body


@pytest.mark.parametrize("overflow", ["split", "truncate"])
def test_plugin_ntfy_title_in_bytes(mocker, overflow):
    """The title and message are each cut to their own limit in bytes."""
    response = mock.Mock()
    response.content = b""
    response.status_code = requests.codes.ok
    mock_post = mocker.patch("requests.post", return_value=response)

    obj = Apprise.instantiate(f"ntfy://localhost/topic?overflow={overflow}")
    assert obj.notify(title="т" * 1500, body="я" * 9000) is True

    for call in mock_post.call_args_list:
        payload = json.loads(call.kwargs["data"])
        title = payload["title"].encode("utf-8")
        assert 1000 < len(title) <= 1024
        assert len(payload["message"].encode("utf-8")) <= 4095


@mock.patch("requests.post")
def test_plugin_ntfy_title_leaves_room_for_text(mock_post):
    """A long title does not turn text that fits into a file."""
    mock_post.return_value = mock.Mock(content=b"", status_code=200)
    obj = apprise.Apprise.instantiate("ntfy://localhost/topic")
    assert obj.notify(title="t" * 1024, body="b" * 4095) is True
    payload = json.loads(mock_post.call_args.kwargs["data"])
    assert payload["title"] == "t" * 1024
    assert payload["message"] == "b" * 4095


@pytest.mark.parametrize("overflow,count", [("split", 2), ("truncate", 1)])
def test_plugin_ntfy_markdown_limit(mocker, overflow, count):
    """Long bold text stays a message instead of becoming an upload."""
    response = mock.Mock()
    response.content = b""
    response.status_code = requests.codes.ok
    mock_post = mocker.patch("requests.post", return_value=response)

    aobj = Apprise()
    aobj.add(f"ntfy://localhost/topic?format=markdown&overflow={overflow}")
    assert aobj.notify(
        body="**" + "я" * 3000 + "**", body_format=NotifyFormat.MARKDOWN
    )
    assert mock_post.call_count == count

    # An upload would have a file name in its parameters
    assert all(
        call.kwargs["params"] is None for call in mock_post.call_args_list
    )
    messages = [
        json.loads(call.kwargs["data"])["message"]
        for call in mock_post.call_args_list
    ]
    assert all(len(message.encode("utf-8")) <= 4095 for message in messages)

    # Bold is closed where the first piece ends
    assert messages[0].startswith("**я") and messages[0].endswith("я**")
    if overflow == "split":
        assert "".join(messages).replace("*", "") == "я" * 3000
