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
import json
import logging
from unittest import mock

from helpers import AppriseURLTester
import pytest
import requests

from apprise import Apprise, NotifyFormat, NotifyType
from apprise.exception import AppriseImproperlyConfigured
from apprise.plugins.amonit import NotifyAmonit

logging.disable(logging.CRITICAL)

# A token of the length Amonit hands out
TOKEN = "aB3d" * 16

# Our Testing URLs
apprise_url_tests = (
    (
        "amonit://",
        {
            # No token and no instance specified
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "amonit://acme",
        {
            # No token specified
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "amonit://{}@".format(TOKEN),
        {
            # No instance specified
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "amonit://inv%21alid@acme",
        {
            # An invalid token
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "amonit://{}@acme.example.com".format(TOKEN),
        {
            # The instance is a name and not a host
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "amonit://{}@acme".format(TOKEN),
        {
            # A valid token and instance
            "instance": NotifyAmonit,
            "privacy_url": "amonit://a...d@acme/",
        },
    ),
    (
        "amonit://?token={}&instance=acme".format(TOKEN),
        {
            # Everything supplied as arguments
            "instance": NotifyAmonit,
            "privacy_url": "amonit://a...d@acme/",
        },
    ),
    (
        "amonit://{}@acme?priority=P1&alias=disk-full".format(TOKEN),
        {
            # Every option in use
            "instance": NotifyAmonit,
        },
    ),
    (
        "amonit://{}@acme?priority=P6".format(TOKEN),
        {
            # An invalid priority
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "amonit://{}@acme?alias={}".format(TOKEN, "a" * 256),
        {
            # An alias that is too long
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "https://acme.amonit.dev/api/v1/integrations/{}/events".format(TOKEN),
        {
            # The webhook URL Amonit hands out
            "instance": NotifyAmonit,
            "privacy_url": "amonit://a...d@acme/",
        },
    ),
    (
        "amonit://{}@acme".format(TOKEN),
        {
            "instance": NotifyAmonit,
            # A failure has been returned by the server
            "response": False,
            "requests_response_code": requests.codes.unprocessable_entity,
        },
    ),
    (
        "amonit://{}@acme".format(TOKEN),
        {
            "instance": NotifyAmonit,
            # An unknown response code
            "response": False,
            "requests_response_code": 999,
        },
    ),
    (
        "amonit://{}@acme".format(TOKEN),
        {
            "instance": NotifyAmonit,
            # Socket errors are handled
            "test_requests_exceptions": True,
        },
    ),
)


def test_plugin_amonit_urls():
    """NotifyAmonit() Apprise URLs."""

    # Run our general tests
    AppriseURLTester(tests=apprise_url_tests).run_all()


@mock.patch("requests.post")
def test_plugin_amonit_payload(mock_post):
    """NotifyAmonit() builds the alert it sends."""

    mock_post.return_value = mock.Mock(
        status_code=requests.codes.ok, content=b""
    )

    def sent():
        return json.loads(mock_post.call_args[1]["data"])

    obj = Apprise.instantiate(
        "amonit://{}@ACME?priority=1&alias=disk-full".format(TOKEN)
    )
    assert isinstance(obj, NotifyAmonit)

    assert obj.notify(
        title="Disk full",
        body="db01 is at 95%",
        notify_type=NotifyType.FAILURE,
    )

    assert mock_post.call_count == 1
    assert (
        mock_post.call_args[0][0]
        == "https://acme.amonit.dev/api/v1/integrations/events"
    )
    headers = mock_post.call_args[1]["headers"]
    assert headers["Authorization"] == "Bearer {}".format(TOKEN)
    assert headers["Content-Type"] == "application/json"
    assert sent() == {
        "message": "Disk full\r\ndb01 is at 95%",
        "action": "trigger",
        "details": {"source": "Apprise"},
        "alias": "disk-full",
        "priority": "P1",
    }

    # Options that are not set are left out
    obj = NotifyAmonit(token=TOKEN, instance="acme")
    assert obj.notify(body="db01 is down")
    assert sent() == {
        "message": "db01 is down",
        "action": "trigger",
        "details": {"source": "Apprise"},
    }

    # The message is plain text
    assert obj.notify(
        body="<b>db01</b> is down", body_format=NotifyFormat.HTML
    )
    assert sent()["message"] == "db01 is down"

    # A message that is too long is cut instead of being refused
    mock_post.reset_mock()
    assert obj.notify(title="Disk full", body="x" * 2000)
    assert mock_post.call_count == 1
    assert len(sent()["message"]) == 1000
    assert sent()["message"].startswith("Disk full\r\nxxx")


@mock.patch("requests.post")
def test_plugin_amonit_actions(mock_post):
    """NotifyAmonit() resolves on success and triggers otherwise."""

    mock_post.return_value = mock.Mock(
        status_code=requests.codes.ok, content=b""
    )

    for alias in ("disk-full", None):
        obj = NotifyAmonit(token=TOKEN, instance="acme", alias=alias)
        for notify_type, action in (
            (NotifyType.INFO, "trigger"),
            (NotifyType.WARNING, "trigger"),
            (NotifyType.FAILURE, "trigger"),
            (NotifyType.SUCCESS, "resolve"),
        ):
            with mock.patch.object(obj.logger, "warning") as mock_warning:
                assert obj.notify(body="db01", notify_type=notify_type)

            payload = json.loads(mock_post.call_args[1]["data"])
            assert payload["action"] == action
            assert payload.get("alias") == alias

            # A resolve that has no alias is pointed out
            assert mock_warning.call_count == int(
                action == "resolve" and not alias
            )


def test_plugin_amonit_init():
    """NotifyAmonit() init and url round trip."""

    # Blank options are treated as unset
    obj = NotifyAmonit(token=TOKEN, instance="acme", priority=" ", alias=" ")
    assert obj.priority is None
    assert obj.alias is None
    assert len(obj) == 1

    # Every notation of a priority
    for priority in ("P2", "p2", " 2 ", 2):
        obj = NotifyAmonit(token=TOKEN, instance="acme", priority=priority)
        assert obj.priority == "P2"

    # The URL survives a round trip
    obj = NotifyAmonit(
        token=TOKEN, instance="acme", priority="P5", alias=" a/b & c "
    )
    obj2 = Apprise.instantiate(obj.url())
    assert obj2.url_identifier == obj.url_identifier
    assert obj2.token == TOKEN
    assert obj2.instance == "acme"
    assert obj2.priority == "P5"
    assert obj2.alias == "a/b & c"

    # The longest alias that is accepted
    obj = NotifyAmonit(token=TOKEN, instance="acme", alias="a" * 255)
    assert len(obj.alias) == 255

    # A missing token or instance is refused
    for token, instance in (
        (None, "acme"),
        ("  ", "acme"),
        (TOKEN, None),
        (TOKEN, "  "),
        (TOKEN, "-acme"),
        (TOKEN, "a" * 64),
    ):
        with pytest.raises(AppriseImproperlyConfigured):
            NotifyAmonit(token=token, instance=instance)


def test_plugin_amonit_native_url():
    """NotifyAmonit() native webhook URL."""

    url = "https://acme.amonit.dev/api/v1/integrations/{}/events".format(TOKEN)

    obj = Apprise.instantiate("{}?priority=P1&alias=db01".format(url))
    assert isinstance(obj, NotifyAmonit)
    assert obj.token == TOKEN
    assert obj.instance == "acme"
    assert obj.priority == "P1"
    assert obj.alias == "db01"

    # Not a webhook URL
    assert (
        NotifyAmonit.parse_native_url("https://acme.amonit.dev/integrations")
        is None
    )


def test_plugin_amonit_invalid_token_not_logged(caplog):
    """NotifyAmonit() keeps a refused token out of logs and errors."""

    # A real token with a stray character is still a secret
    secret = "{}!".format(TOKEN)

    logging.disable(logging.NOTSET)
    try:
        with (
            caplog.at_level(logging.DEBUG),
            pytest.raises(AppriseImproperlyConfigured) as exc,
        ):
            NotifyAmonit(token=secret, instance="acme")

    finally:
        logging.disable(logging.CRITICAL)

    # Neither the log nor the exception repeats the token
    assert TOKEN not in str(exc.value)
    assert TOKEN not in caplog.text
    assert "invalid Amonit token" in caplog.text
