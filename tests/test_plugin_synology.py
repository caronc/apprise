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
from unittest import mock
from urllib.parse import parse_qs

from helpers import AppriseURLTester
import requests

import apprise
from apprise.exception import AppriseImproperlyConfigured
from apprise.plugins.synology import NotifySynology

logging.disable(logging.CRITICAL)

# Our Testing URLs
apprise_url_tests = (
    (
        "synology://:@/",
        {
            "instance": None,
        },
    ),
    (
        "synology://",
        {
            "instance": None,
        },
    ),
    (
        "synologys://",
        {
            "instance": None,
        },
    ),
    (
        "synology://localhost/token",
        {
            "instance": NotifySynology,
        },
    ),
    (
        "synology://localhost/token?file_url=http://reddit.com/test.jpg",
        {
            "instance": NotifySynology,
        },
    ),
    (
        "synology://localhost/token?chatplus=yes",
        {
            "instance": NotifySynology,
        },
    ),
    (
        "synologys://localhost/token?chatplus=no",
        {
            "instance": NotifySynology,
        },
    ),
    (
        "synology://user:pass@localhost/token",
        {
            "instance": NotifySynology,
            # Our expected url(privacy=True) startswith() response:
            "privacy_url": "synology://user:****@localhost/t...n",
        },
    ),
    # No token was specified
    (
        "synology://user@localhost",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "synology://user@localhost/token",
        {
            "instance": NotifySynology,
        },
    ),
    # Continue testing other cases
    (
        "synology://localhost:8080/token",
        {
            "instance": NotifySynology,
        },
    ),
    (
        "synology://user:pass@localhost:8080/token",
        {
            "instance": NotifySynology,
        },
    ),
    (
        "synologys://localhost/token",
        {
            "instance": NotifySynology,
        },
    ),
    (
        "synologys://localhost/?token=mytoken",
        {
            "instance": NotifySynology,
            # Our expected url(privacy=True) startswith() response:
            "privacy_url": "synologys://localhost/m...n",
        },
    ),
    (
        # A token with no path at all
        "synology://localhost?token=mytoken",
        {
            "instance": NotifySynology,
            # Our expected url(privacy=True) startswith() response:
            "privacy_url": "synology://localhost/m...n/",
        },
    ),
    (
        "synologys://user:pass@localhost/token",
        {
            "instance": NotifySynology,
        },
    ),
    (
        "synologys://localhost:8080/token/path/",
        {
            "instance": NotifySynology,
            # Our expected url(privacy=True) startswith() response:
            "privacy_url": "synologys://localhost:8080/t...n/path/",
        },
    ),
    (
        # An escaped token keeps the path that follows it intact
        "synologys://localhost:8080/a%20b/path/",
        {
            "instance": NotifySynology,
            # Our expected url(privacy=True) startswith() response:
            "privacy_url": "synologys://localhost:8080/a...b/path/",
        },
    ),
    (
        "synologys://user:password@localhost:8080/token",
        {
            "instance": NotifySynology,
            # Our expected url(privacy=True) startswith() response:
            "privacy_url": "synologys://user:****@localhost:8080/t...n",
        },
    ),
    # Test our Headers
    (
        "synology://localhost:8080/path?+HeaderKey=HeaderValue",
        {
            "instance": NotifySynology,
        },
    ),
    (
        "synology://user:pass@localhost:8081/token",
        {
            "instance": NotifySynology,
            # force a failure
            "response": False,
            "requests_response_code": requests.codes.internal_server_error,
        },
    ),
    (
        "synology://user:pass@localhost:8082/token",
        {
            "instance": NotifySynology,
            # throw a bizarre code forcing us to fail to look it up
            "response": False,
            "requests_response_code": 999,
        },
    ),
    (
        "synology://user:pass@localhost:8083/token",
        {
            "instance": NotifySynology,
            # Throws a series of i/o exceptions with this flag
            # is set and tests that we gracefully handle them
            "test_requests_exceptions": True,
        },
    ),
)


def test_plugin_custom_synology_urls():
    """NotifySynology() Apprise URLs."""

    # Run our general tests
    AppriseURLTester(tests=apprise_url_tests).run_all()


@mock.patch("requests.post")
def test_plugin_synology_edge_cases(mock_post):
    """NotifySynology() Edge Cases."""

    # Prepare our response
    response = requests.Request()
    response.status_code = requests.codes.ok

    # Prepare Mock
    mock_post.return_value = response

    # This string also tests that type is set to nothing
    results = NotifySynology.parse_url(
        "synology://user:pass@localhost:8080/token"
    )

    assert isinstance(results, dict)
    assert results["user"] == "user"
    assert results["password"] == "pass"
    assert results["port"] == 8080
    assert results["host"] == "localhost"
    assert results["fullpath"] == ""
    assert results["path"] == "/"
    assert results["query"] == "token"
    assert results["schema"] == "synology"
    assert results["url"] == "synology://user:pass@localhost:8080/token"

    instance = NotifySynology(**results)
    assert isinstance(instance, NotifySynology)

    response = instance.send(title="title", body="body")
    assert response is True
    assert mock_post.call_count == 1

    details = mock_post.call_args_list[0]
    assert details[0][0] == "http://localhost:8080/webapi/entry.cgi"

    assert set(details[1]["data"].keys()) == {"payload"}


@mock.patch("requests.post")
def test_plugin_synology_payload_is_url_encoded(mock_post):
    """NotifySynology() keeps &, + and % intact in the message."""

    response = mock.Mock()
    response.content = b'{"success": true}'
    response.status_code = requests.codes.ok
    mock_post.return_value = response

    instance = NotifySynology(
        **NotifySynology.parse_url("synology://localhost/token")
    )
    assert instance.send(body="AT&T 50% off + more", title="Deal") is True

    # Encode the form exactly the way requests would send it
    details = mock_post.call_args_list[0]
    body = (
        requests.Request("POST", details[0][0], data=details[1]["data"])
        .prepare()
        .body
    )

    # The decoded form holds the complete, unaltered message
    form = parse_qs(body)
    assert list(form.keys()) == ["payload"]
    assert "AT&T 50% off + more" in loads(form["payload"][0])["text"]


@mock.patch("requests.post")
def test_plugin_synology_chatplus(mock_post):
    """NotifySynology() posts ChatPlus webhooks with the right parameters."""

    response = mock.Mock()
    response.content = b'{"success": true}'
    response.status_code = requests.codes.ok
    mock_post.return_value = response

    # ChatPlus is enabled and round-trips through its generated URL
    instance = apprise.Apprise.instantiate(
        "synology://localhost/%22abc%22?chatplus=yes"
    )
    assert isinstance(instance, NotifySynology)
    assert instance.chatplus is True
    assert "chatplus=yes" in instance.url()
    rebuilt = apprise.Apprise.instantiate(instance.url())
    assert isinstance(rebuilt, NotifySynology)
    assert rebuilt.chatplus is True
    assert rebuilt.url() == instance.url()

    # Chat and ChatPlus URLs to the same host and token do not collide
    legacy = apprise.Apprise.instantiate("synology://localhost/%22abc%22")
    assert isinstance(legacy, NotifySynology)
    assert legacy.chatplus is False
    assert "chatplus" not in legacy.url()
    assert legacy.url_id() != instance.url_id()

    # ChatPlus posts its API parameters and form-encoded payload
    assert instance.send(title="title", body="ChatPlus body") is True
    assert mock_post.call_count == 1
    details = mock_post.call_args_list[0]
    assert details[0][0] == "http://localhost/webapi/entry.cgi"
    assert details[1]["params"] == {
        "api": "SYNO.ChatPlus.External",
        "method": "incoming",
        "version": 1,
        "token": '"abc"',
    }
    prepared = requests.Request(
        "POST",
        details[0][0],
        data=details[1]["data"],
        params=details[1]["params"],
    ).prepare()
    assert "token=%22abc%22" in prepared.url
    form = parse_qs(prepared.body)
    assert list(form.keys()) == ["payload"]
    assert loads(form["payload"][0]) == {"text": "ChatPlus body"}

    # The default keeps the legacy Synology Chat API parameters
    assert legacy.send(title="title", body="Chat body") is True
    assert mock_post.call_count == 2
    legacy_details = mock_post.call_args_list[1]
    assert legacy_details[1]["params"] == {
        "api": "SYNO.Chat.External",
        "method": "incoming",
        "version": 2,
        "token": '"abc"',
    }


@mock.patch("requests.post")
def test_plugin_synology_token_escapes_in_path(mock_post):
    """An escaped token in the path must not corrupt the fullpath."""

    response = mock.Mock()
    response.content = b'{"success": true}'
    response.status_code = requests.codes.ok
    mock_post.return_value = response

    # The token holds an escaped space, which must not eat into the
    # path that follows it
    results = NotifySynology.parse_url("synology://host/a%20b/custom/path/")
    assert results["token"] == "a b"
    assert results["fullpath"] == "/custom/path/"

    instance = NotifySynology(**results)
    assert isinstance(instance, NotifySynology)

    assert instance.send(title="title", body="body") is True
    assert mock_post.call_count == 1

    details = mock_post.call_args_list[0]
    assert details[0][0] == "http://host/custom/path//webapi/entry.cgi"

    # The URL the plugin re-assembles parses back into the same content
    rebuilt = apprise.Apprise.instantiate(instance.url())
    assert rebuilt.url() == instance.url()


@mock.patch("requests.post")
def test_plugin_synology_token_without_path(mock_post):
    """A token set through ?token= needs no path to be present."""

    response = mock.Mock()
    response.content = b'{"success": true}'
    response.status_code = requests.codes.ok
    mock_post.return_value = response

    # A pathless URL must behave just like its trailing-slash variant
    instance = NotifySynology(
        **NotifySynology.parse_url("synology://localhost?token=abc")
    )
    assert isinstance(instance, NotifySynology)
    assert instance.fullpath == "/"

    # A fullpath is required to build the request and the URL identifier
    assert instance.url_id()
    assert instance.send(title="title", body="body") is True
    assert mock_post.call_count == 1

    details = mock_post.call_args_list[0]
    assert details[0][0] == "http://localhost//webapi/entry.cgi"

    # ... and the trailing slash variant posts to the same place
    reference = NotifySynology(
        **NotifySynology.parse_url("synology://localhost/?token=abc")
    )
    assert reference.send(title="title", body="body") is True
    assert mock_post.call_args_list[1][0][0] == (
        "http://localhost//webapi/entry.cgi"
    )


@mock.patch("requests.post")
def test_plugin_synology_refused_message(mock_post):
    """NotifySynology() reports a message the server refused."""

    response = mock.Mock()
    response.status_code = requests.codes.ok
    mock_post.return_value = response

    instance = NotifySynology(
        **NotifySynology.parse_url("synology://localhost/token")
    )

    # Synology Chat answers HTTP 200 even when it refuses a message
    for content in (
        b'{"error":{"code":404,"errors":"invalid token"},"success":false}',
        b'{"error":{"code":411,"errors":"create post too fast"},'
        b'"success":false}',
        # The reason is missing, or is not in the form we expect
        b'{"success":false}',
        b'{"error":"invalid token","success":false}',
        b'{"error":[404],"success":false}',
    ):
        response.content = content
        assert instance.send(body="body") is False

    # An accepted message, or a reply we can't read, still counts as sent
    # (the last one is nested too deeply to parse)
    for content in (
        b'{"success":true}',
        b"",
        b"ok",
        b"[]",
        None,
        b"[" * 200000,
    ):
        response.content = content
        assert instance.send(body="body") is True


@mock.patch("requests.post")
def test_plugin_synology_failure_warnings(mock_post, caplog):
    """NotifySynology() warnings show the error code, not the reply text."""

    response = mock.Mock()
    mock_post.return_value = response

    instance = NotifySynology(
        **NotifySynology.parse_url("synology://localhost/mytoken")
    )

    def warnings(status_code, content):
        """Return the warnings logged by one failed message."""
        response.status_code = status_code
        response.content = content
        caplog.clear()
        assert instance.send(body="body") is False
        return [
            r.getMessage() for r in caplog.records if r.levelname == "WARNING"
        ]

    # Logging is turned off for this file, so turn it on for this test
    logging.disable(logging.NOTSET)
    try:
        with caplog.at_level(logging.DEBUG, logger="apprise"):
            # The code is shown, and the full reply is left for debugging
            assert warnings(
                requests.codes.ok,
                b'{"error":{"code":404,"errors":"bad mytoken"},'
                b'"success":false}',
            ) == ["Synology Chat refused the notification: error=404."]
            assert "bad mytoken" in caplog.text

            # A code that is not a number is never shown
            assert warnings(
                requests.codes.ok,
                b'{"error":{"code":"mytoken"},"success":false}',
            ) == ["Synology Chat refused the notification: error=None."]

            # A status we have no description for leaves no gap
            assert warnings(999, b"") == [
                "Failed to send Synology Chat notification: error=999."
            ]

            # A known status is described after the service name
            (warning,) = warnings(requests.codes.internal_server_error, b"")
            assert warning.startswith(
                "Failed to send Synology Chat notification: "
            )
            assert warning.endswith(", error=500.")

    finally:
        logging.disable(logging.CRITICAL)
