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
from urllib.parse import urlparse

from helpers import AppriseURLTester
import pytest
import requests

from apprise import Apprise, AppriseAttachment, NotifyType
from apprise.exception import AppriseImproperlyConfigured
from apprise.plugins.base import _delivery_memo, _delivery_tracker
from apprise.plugins.sparetext import NotifySparetext

logging.disable(logging.CRITICAL)

# Attachment Directory
TEST_VAR_DIR = os.path.join(os.path.dirname(__file__), "var")

# A key in the format Sparetext hands out
APIKEY = "spt_live_" + "a" * 43

# A Device ID in the format Sparetext hands out
DEVICE = "dev_abcdefghjkmn"

# What Sparetext answers when it accepts a send
ACCEPTED = {
    "batchId": "b_abcdefghjkmn",
    "messages": [{"id": "msg_20261125_abcdefgh", "status": "queued"}],
    "estimatedCompletionAt": "2026-11-25T12:00:00.000Z",
}

# What Sparetext answers when it stores a picture
UPLOADED = {
    "media": {
        "id": "med_abcdefghjkmn",
        "contentType": "image/gif",
        "size": 1024,
        "expiresAt": "2026-12-25T12:00:00.000Z",
    },
}

# One answer that suits both a picture upload and a send
OK = {**ACCEPTED, **UPLOADED}

# Our Testing URLs
apprise_url_tests = (
    (
        "sparetext://",
        {
            # No API Key
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "sparetext://:@/",
        {
            # invalid API Key
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "sparetext://12025550123?key=bad%20key",
        {
            # The API Key may not contain spaces
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        f"sparetext://{APIKEY}",
        {
            # No phone number to notify
            "instance": NotifySparetext,
            # Expected notify() response because we have no one to notify
            "notify_response": False,
        },
    ),
    (
        f"sparetext://{APIKEY}/abcd/123",
        {
            # Nothing that is a phone number; both are kept for url()
            "instance": NotifySparetext,
            "notify_response": False,
            "privacy_url": "sparetext://s...a/abcd/123",
        },
    ),
    (
        f"sparetext://{APIKEY}/+12025550123",
        {
            "instance": NotifySparetext,
            # Our expected url(privacy=True) startswith() response:
            "privacy_url": "sparetext://s...a/+12025550123",
            "requests_response_code": requests.codes.accepted,
            "requests_response_text": OK,
        },
    ),
    (
        f"sparetext://{APIKEY}/+12025550123/12025550124/abcd/",
        {
            # A garbage string (abcd) is dropped
            "instance": NotifySparetext,
            "privacy_url": "sparetext://s...a/+12025550123/12025550124/abcd",
            "requests_response_code": requests.codes.accepted,
            "requests_response_text": OK,
        },
    ),
    (
        f"sparetext://12025550123?key={APIKEY}&to=+12025550124,12025550125",
        {
            # Use ?key= and ?to=; the host is a phone number then
            "instance": NotifySparetext,
            "privacy_url": (
                "sparetext://s...a/12025550123/+12025550124/12025550125"
            ),
            "requests_response_code": requests.codes.accepted,
            "requests_response_text": OK,
        },
    ),
    (
        f"sparetext://?key={APIKEY}&to=+12025550123",
        {
            # No host at all
            "instance": NotifySparetext,
            "requests_response_code": requests.codes.accepted,
            "requests_response_text": OK,
        },
    ),
    (
        f"sparetext://{APIKEY}/+12025550123?device={DEVICE}",
        {
            # Choose the phone that sends
            "instance": NotifySparetext,
            "privacy_url": (
                f"sparetext://s...a/+12025550123/?batch=yes&device={DEVICE}"
            ),
            "requests_response_code": requests.codes.accepted,
            "requests_response_text": OK,
        },
    ),
    (
        f"sparetext://{APIKEY}/+12025550123?device=bad%20id",
        {
            # A Device ID may not contain spaces
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        f"sparetext://{APIKEY}/+12025550123/+12025550124?batch=no",
        {
            # One request per phone number
            "instance": NotifySparetext,
            "privacy_url": (
                "sparetext://s...a/+12025550123/+12025550124/?batch=no"
            ),
            "requests_response_code": requests.codes.accepted,
            "requests_response_text": OK,
        },
    ),
    (
        f"sparetext://{APIKEY}/+12025550123",
        {
            "instance": NotifySparetext,
            # What Sparetext answers when it accepts a send
            "requests_response_code": requests.codes.accepted,
            "requests_response_text": OK,
        },
    ),
    (
        f"sparetext://{APIKEY}/+12025550123",
        {
            "instance": NotifySparetext,
            # A JSON answer that is not an object is ignored; a text still
            # goes out, but a picture upload has no id to go on
            "requests_response_code": requests.codes.accepted,
            "requests_response_text": ["unexpected"],
            "attach_response": False,
        },
    ),
    (
        f"sparetext://{APIKEY}/+12025550123",
        {
            "instance": NotifySparetext,
            # A send that is accepted, but tells us nothing at all
            "requests_response_code": requests.codes.accepted,
            "attach_response": False,
        },
    ),
    (
        f"sparetext://{APIKEY}/+12025550123",
        {
            "instance": NotifySparetext,
            # Sparetext refuses the key
            "response": False,
            "requests_response_code": requests.codes.unauthorized,
            "requests_response_text": {
                "error": {
                    "code": "unauthorized",
                    "message": "Sign in or send an API key.",
                },
            },
        },
    ),
    (
        f"sparetext://{APIKEY}/+12025550123",
        {
            "instance": NotifySparetext,
            # throw a bizarre code forcing us to fail to look it up
            "response": False,
            "requests_response_code": 999,
        },
    ),
    (
        f"sparetext://{APIKEY}/+12025550123",
        {
            "instance": NotifySparetext,
            # Throws a series of i/o exceptions with this flag
            # is set and tests that we gracefully handle them
            "test_requests_exceptions": True,
        },
    ),
    (
        f"sparetexts://{APIKEY}/+12025550123",
        {
            # The secure schema reaches sparetext.dev the same way
            "instance": NotifySparetext,
            "privacy_url": "sparetext://s...a/+12025550123",
            "requests_response_code": requests.codes.accepted,
            "requests_response_text": OK,
        },
    ),
    (
        f"sparetext://{APIKEY}/+12025550123?mode=invalid",
        {
            # An unknown mode
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        f"sparetext://?key={APIKEY}&to=+12025550123&mode=private",
        {
            # A private server needs a host
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        f"sparetext://bad_host!/{APIKEY}/+12025550123?mode=private",
        {
            # A private server needs a valid host
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "sparetext://localhost?mode=private",
        {
            # A private server still needs an API Key
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        f"sparetext://localhost/{APIKEY}/+12025550123?mode=private",
        {
            # A private server; the API Key leads the path
            "instance": NotifySparetext,
            "privacy_url": (
                "sparetext://localhost/s...a/+12025550123/?batch=yes"
                "&mode=private"
            ),
            "requests_response_code": requests.codes.accepted,
            "requests_response_text": OK,
        },
    ),
    (
        f"sparetext://localhost:8080/{APIKEY}/+12025550123?mode=private",
        {
            # A private server on its own port
            "instance": NotifySparetext,
            "privacy_url": "sparetext://localhost:8080/s...a/+12025550123",
            "requests_response_code": requests.codes.accepted,
            "requests_response_text": OK,
        },
    ),
    (
        f"sparetexts://user@sms.example.com/{APIKEY}/+12025550123"
        "?mode=private",
        {
            # A private server with a user only
            "instance": NotifySparetext,
            "privacy_url": (
                "sparetexts://user@sms.example.com/s...a/+12025550123"
            ),
            "requests_response_code": requests.codes.accepted,
            "requests_response_text": OK,
        },
    ),
    (
        f"sparetexts://user:pass@sms.example.com:8443/{APIKEY}/+12025550123"
        f"?mode=private&device={DEVICE}",
        {
            # A private server with a user and password
            "instance": NotifySparetext,
            "privacy_url": (
                "sparetexts://user:****@sms.example.com:8443/s...a/"
                "+12025550123"
            ),
            "requests_response_code": requests.codes.accepted,
            "requests_response_text": OK,
        },
    ),
    (
        f"sparetext://sms.example.com/+12025550123?mode=private&key={APIKEY}",
        {
            # ?key= leaves every path entry as a phone number
            "instance": NotifySparetext,
            "privacy_url": "sparetext://sms.example.com/s...a/+12025550123",
            "requests_response_code": requests.codes.accepted,
            "requests_response_text": OK,
        },
    ),
    (
        f"sparetext://localhost/{APIKEY}/+12025550123?mode=private",
        {
            "instance": NotifySparetext,
            # A private server that is not reachable
            "test_requests_exceptions": True,
        },
    ),
    (
        f"sparetexts://user:pass@sms.example.com/{APIKEY}/+12025550123"
        "?mode=private",
        {
            "instance": NotifySparetext,
            # A proxy's sign-in page (200) is not Sparetext accepting it
            "response": False,
            "requests_response_code": requests.codes.ok,
            "requests_response_text": "<html>Sign in</html>",
        },
    ),
)


def test_plugin_sparetext_urls():
    """NotifySparetext() Apprise URLs."""

    # Run our general tests
    AppriseURLTester(tests=apprise_url_tests).run_all()


@mock.patch("requests.post")
def test_plugin_sparetext_edge_cases(mock_post):
    """NotifySparetext() Edge Cases."""

    # Prepare our response
    response = requests.Request()
    response.status_code = requests.codes.accepted
    response.content = dumps(ACCEPTED)

    # Prepare Mock
    mock_post.return_value = response

    targets = [
        "+1(202) 555-0123",
        "1202 5550124",
        # A garbage entry
        "12",
    ]

    # Instantiate our object
    obj = Apprise.instantiate(
        "sparetext://{}/{}?device={}".format(APIKEY, "/".join(targets), DEVICE)
    )
    assert isinstance(obj, NotifySparetext)

    # Both phone numbers go in one request
    assert len(obj) == 1

    assert (
        bool(
            obj.notify(body="body", title="title", notify_type=NotifyType.INFO)
        )
        is True
    )

    # One request carried both phone numbers
    assert mock_post.call_count == 1

    details = mock_post.call_args_list[0]
    assert details[0][0] == "https://sparetext.dev/api/v1/messages"
    assert details[1]["headers"]["x-api-key"] == APIKEY
    assert details[1]["headers"]["Content-Type"] == "application/json"
    payload = loads(details[1]["data"])
    assert payload == {
        # The number written with its + keeps it; the other is left for
        # Sparetext to read in the account's country
        "to": ["+12025550123", "12025550124"],
        "text": "title\r\nbody",
        "deviceId": DEVICE,
    }

    # Verify our URL looks good
    assert obj.url().startswith(
        f"sparetext://{APIKEY}/+12025550123/12025550124/12/"
        f"?batch=yes&device={DEVICE}"
    )

    # The phone is only named when one was asked for
    mock_post.reset_mock()
    obj = Apprise.instantiate(f"sparetext://{APIKEY}/+12025550123")
    assert obj.notify(body="body") is True
    assert mock_post.call_count == 1
    payload = loads(mock_post.call_args_list[0][1]["data"])
    assert payload == {"to": ["+12025550123"], "text": "body"}


@mock.patch("requests.post")
def test_plugin_sparetext_private_server(mock_post):
    """NotifySparetext() Sends through the server the URL names."""

    # Prepare our response
    response = requests.Request()
    response.status_code = requests.codes.accepted
    response.content = dumps(OK)
    mock_post.return_value = response

    # Cloud mode always reaches sparetext.dev over https, and never sends
    # a user or password there
    for schema in ("sparetext", "sparetexts"):
        mock_post.reset_mock()
        obj = Apprise.instantiate(
            f"{schema}://user:pass@{APIKEY}/+12025550123"
        )
        assert obj.notify(body="body") is True
        details = mock_post.call_args_list[0]
        assert details[0][0] == "https://sparetext.dev/api/v1/messages"
        assert details[1]["auth"] is None

    # sparetext:// talks http to a private server
    mock_post.reset_mock()
    obj = Apprise.instantiate(
        f"sparetext://localhost:8080/{APIKEY}/+12025550123?mode=private"
    )
    assert obj.notify(body="body") is True
    details = mock_post.call_args_list[0]
    assert details[0][0] == "http://localhost:8080/api/v1/messages"
    assert details[1]["auth"] is None
    assert details[1]["headers"]["x-api-key"] == APIKEY

    # sparetexts:// talks https to it, with the user and password as
    # Basic auth, and pictures are uploaded to the same server
    mock_post.reset_mock()
    obj = Apprise.instantiate(
        f"sparetexts://user:pass@sms.example.com/{APIKEY}/+12025550123"
        "?mode=private"
    )
    path = os.path.join(TEST_VAR_DIR, "apprise-test.gif")
    assert obj.notify(body="body", attach=AppriseAttachment(path)) is True
    assert mock_post.call_count == 2
    upload, send = mock_post.call_args_list
    assert upload[0][0] == "https://sms.example.com/api/v1/media"
    assert send[0][0] == "https://sms.example.com/api/v1/messages"
    assert upload[1]["auth"] == ("user", "pass")
    assert send[1]["auth"] == ("user", "pass")

    # The same API Key on another server is another connection
    cloud = Apprise.instantiate(f"sparetext://{APIKEY}/+12025550123")
    assert cloud.url_identifier != obj.url_identifier

    # Both schemas name the same cloud connection
    assert (
        Apprise.instantiate(f"sparetexts://{APIKEY}").url_identifier
        == cloud.url_identifier
    )

    # A private server survives a url() round trip
    result = NotifySparetext.parse_url(obj.url())
    assert NotifySparetext(**result).url_identifier == obj.url_identifier


def test_plugin_sparetext_mode_detection():
    """NotifySparetext() Works out the server from the URL."""

    for url, mode, host, apikey, targets in (
        # Our API Key in the host
        (f"sparetext://{APIKEY}/+12025550123", "cloud", None, APIKEY, 1),
        # A login never goes to sparetext.dev, but an API Key host wins
        (
            f"sparetext://user:pass@{APIKEY}/+12025550123",
            "cloud",
            None,
            APIKEY,
            1,
        ),
        # A key that does not start with spt_, followed by a phone number
        ("sparetext://abc123/+12025550123", "cloud", None, "abc123", 1),
        # sparetext.dev written out; the API Key leads the path
        (
            f"sparetexts://sparetext.dev/{APIKEY}/+12025550123",
            "cloud",
            None,
            APIKEY,
            1,
        ),
        # sparetext.dev with ?key=; it is not a phone number to notify
        (
            f"sparetexts://sparetext.dev/+12025550123?key={APIKEY}",
            "cloud",
            None,
            APIKEY,
            1,
        ),
        # A phone number in the host with ?key=
        (f"sparetext://12025550123?key={APIKEY}", "cloud", None, APIKEY, 1),
        # A host name followed by our API Key
        (
            f"sparetext://localhost/{APIKEY}/+12025550123",
            "private",
            "localhost",
            APIKEY,
            1,
        ),
        # A host that can not be an API Key (it holds a dot)
        (
            "sparetext://sms.example.com/abc123/+12025550123",
            "private",
            "sms.example.com",
            "abc123",
            1,
        ),
        (
            "sparetext://10.0.0.5/abc123/+12025550123",
            "private",
            "10.0.0.5",
            "abc123",
            1,
        ),
        # A port or a login
        (
            "sparetext://localhost:8080/abc123/+12025550123",
            "private",
            "localhost",
            "abc123",
            1,
        ),
        (
            "sparetexts://user@localhost/abc123/+12025550123",
            "private",
            "localhost",
            "abc123",
            1,
        ),
        # A host name with ?key=
        (
            "sparetext://localhost/+12025550123?key=abc123",
            "private",
            "localhost",
            "abc123",
            1,
        ),
        # Too close to call, so sparetext.dev is assumed ...
        (
            "sparetext://localhost/abc123/+12025550123",
            "cloud",
            None,
            "localhost",
            2,
        ),
        # ... until ?mode= says otherwise
        (
            "sparetext://localhost/abc123/+12025550123?mode=private",
            "private",
            "localhost",
            "abc123",
            1,
        ),
        # ?mode= also beats a host that looks like sparetext.dev
        (
            f"sparetext://sparetext.dev/{APIKEY}/+12025550123?mode=private",
            "private",
            "sparetext.dev",
            APIKEY,
            1,
        ),
    ):
        obj = Apprise.instantiate(url)
        assert isinstance(obj, NotifySparetext), url
        assert obj.mode == mode, url
        assert (obj.host or None) == host, url
        assert obj.apikey == apikey, url
        assert len(obj.targets + obj.invalid_targets) == targets, url

        # The guess holds after a url() round trip
        result = NotifySparetext.parse_url(obj.url())
        assert NotifySparetext(**result).url_identifier == obj.url_identifier

    # sparetext.dev with nothing after it has no API Key
    assert Apprise.instantiate("sparetexts://sparetext.dev") is None

    # A configuration that gives a host is a server of our own
    obj = Apprise.instantiate(
        {
            "schema": "sparetext",
            "host": "sms.example.com",
            "apikey": APIKEY,
            "targets": "+12025550123",
        }
    )
    assert obj.mode == "private"
    assert obj.api_url == "http://sms.example.com/api/v1"


@mock.patch("requests.post")
def test_plugin_sparetext_batches(mock_post):
    """NotifySparetext() Batches of phone numbers."""

    # Prepare our response
    response = requests.Request()
    response.status_code = requests.codes.accepted
    response.content = dumps(ACCEPTED)
    mock_post.return_value = response

    # 150 phone numbers
    targets = [f"+1202555{n:04d}" for n in range(150)]

    # Up to 100 phone numbers go in one request
    obj = NotifySparetext(apikey=APIKEY, targets=targets)
    obj.request_rate_per_sec = 0
    assert len(obj) == 2
    assert obj.notify(body="body") is True
    assert mock_post.call_count == 2
    first = loads(mock_post.call_args_list[0][1]["data"])
    second = loads(mock_post.call_args_list[1][1]["data"])
    assert first["to"] == targets[:100]
    assert second["to"] == targets[100:]

    # One request per phone number
    mock_post.reset_mock()
    obj = NotifySparetext(apikey=APIKEY, targets=targets[:3], batch=False)
    obj.request_rate_per_sec = 0
    assert len(obj) == 3
    assert obj.notify(body="body") is True
    assert mock_post.call_count == 3
    for index, call in enumerate(mock_post.call_args_list):
        assert loads(call[1]["data"])["to"] == [targets[index]]

    # A retry skips the batch that already went out
    mock_post.reset_mock()
    obj = NotifySparetext(apikey=APIKEY, targets=targets)
    obj.request_rate_per_sec = 0
    refused = requests.Request()
    refused.status_code = requests.codes.service_unavailable
    refused.content = b""
    refused.headers = {}
    mock_post.side_effect = [response, refused]

    token = _delivery_tracker.set(set())
    try:
        assert obj.notify(body="body") is False
        assert mock_post.call_count == 2

        mock_post.reset_mock()
        mock_post.side_effect = None
        assert obj.notify(body="body") is True

        # Only the second batch was sent again
        assert mock_post.call_count == 1
        payload = loads(mock_post.call_args_list[0][1]["data"])
        assert payload["to"] == targets[100:]

    finally:
        _delivery_tracker.reset(token)


def test_plugin_sparetext_phone_numbers():
    """NotifySparetext() Phone number handling."""

    # A number written with its + keeps it, and so does one written with
    # 00; Sparetext reads the rest in the account's country
    obj = NotifySparetext(
        apikey=APIKEY,
        targets=["+44 7700 900124", "0044 7700 900125", "(202) 555-0123"],
    )
    assert obj.targets == ["+447700900124", "00447700900125", "2025550123"]
    assert obj.invalid_targets == []

    # Anything that is not a phone number is dropped, but kept for url()
    obj = NotifySparetext(apikey=APIKEY, targets=["12", "abcd"])
    assert obj.targets == []
    assert obj.invalid_targets == ["12", "abcd"]
    assert len(obj) == 1

    # A blank Device ID is treated as unset
    obj = NotifySparetext(apikey=APIKEY, targets="+12025550123", device="  ")
    assert obj.device is None
    assert obj.batch is True
    assert "device=" not in obj.url()

    # A missing API Key
    with pytest.raises(AppriseImproperlyConfigured):
        NotifySparetext(apikey=None, targets="+12025550123")

    # The URL we build loads back into the same targets
    obj = NotifySparetext(
        apikey=APIKEY,
        targets=["+12025550123", "2025550124", "abcd"],
        device=DEVICE,
        batch=False,
    )
    clone = Apprise.instantiate(obj.url())
    assert clone.targets == obj.targets == ["+12025550123", "2025550124"]
    assert clone.invalid_targets == obj.invalid_targets == ["abcd"]
    assert clone.device == DEVICE
    assert clone.batch is False
    assert clone.url_identifier == obj.url_identifier

    # The phone that sends is part of what identifies us
    one = NotifySparetext(apikey=APIKEY, targets="+12025550123")
    two = NotifySparetext(apikey=APIKEY, targets="+12025550123", device=DEVICE)
    assert one.url_identifier != two.url_identifier
    assert one.url_id() != two.url_id()


@mock.patch("requests.post")
def test_plugin_sparetext_skipped(mock_post):
    """NotifySparetext() Phone numbers Sparetext did not text."""

    response = requests.Request()
    response.status_code = requests.codes.accepted
    response.content = dumps(
        {
            **ACCEPTED,
            "skipped": [
                {
                    "to": "+12025550124",
                    "reason": "opted_out",
                    "optedOutAt": "2026-11-01T10:00:00.000Z",
                },
                {"to": "+12025550125", "reason": "something_new"},
                {"to": "+12025550126"},
                # Entries we can not read are ignored
                {"reason": "opted_out"},
                "+12025550127",
            ],
        }
    )
    mock_post.return_value = response

    obj = NotifySparetext(
        apikey=APIKEY,
        targets=["2025550123", "+12025550124", "+12025550125"],
    )

    # The others got the text, so the notification went out
    with (
        mock.patch.object(obj.logger, "warning") as mock_warning,
        mock.patch.object(obj.logger, "info") as mock_info,
    ):
        assert obj.notify(body="body") is True

    lines = [call[0][0] % call[0][1:] for call in mock_warning.call_args_list]
    assert lines == [
        "Sparetext did not text +12025550124: it is on your opt-out list.",
        "Sparetext did not text +12025550125: something_new.",
        "Sparetext did not text +12025550126: skipped.",
    ]

    lines = [call[0][0] % call[0][1:] for call in mock_info.call_args_list]
    assert (
        "Sent Sparetext notification to 2025550123, +12025550124,"
        " +12025550125." in lines
    )

    # A list we can not read is ignored too
    response.content = dumps({**ACCEPTED, "skipped": "everyone"})
    with mock.patch.object(obj.logger, "warning") as mock_warning:
        assert obj.notify(body="body") is True

    assert mock_warning.call_count == 0


@mock.patch("requests.post")
def test_plugin_sparetext_errors(mock_post):
    """NotifySparetext() Error reporting."""

    obj = NotifySparetext(
        apikey=APIKEY, targets=["+12025550123", "12025550124"], batch=False
    )

    # No delays between our requests
    obj.request_rate_per_sec = 0

    def answer(status_code, content):
        """Prepare the response Sparetext gives."""
        response = requests.Request()
        response.status_code = status_code
        response.content = content
        mock_post.return_value = response

    def warning():
        """Send and return the warning logged about the failure."""
        mock_post.reset_mock()
        with mock.patch.object(obj.logger, "warning") as mock_warning:
            assert obj.notify(body="body") is False

        # Each phone number was tried and reported on its own
        assert mock_post.call_count == 2
        assert mock_warning.call_count == 2
        return mock_warning.call_args_list[0][0]

    # Sparetext explains what went wrong; we keep its words
    answer(
        requests.codes.conflict,
        dumps(
            {
                "error": {
                    "code": "opted_out",
                    "message": "+12025550123 opted out (replied STOP or a "
                    "word like it) on 2026-11-01 UTC, so Sparetext won't "
                    "text them. If they reply START, you can text them "
                    "again.",
                }
            }
        ),
    )
    args = warning()
    assert args[1] == "notification to +12025550123"
    assert args[2].startswith("+12025550123 opted out")
    assert args[4] == 409

    # A bad API Key
    answer(
        requests.codes.unauthorized,
        dumps(
            {
                "error": {
                    "code": "unauthorized",
                    "message": "This API key was revoked.",
                }
            }
        ),
    )
    args = warning()

    # Its closing full stop is left out, as ", error=401" follows it
    assert args[2] == "This API key was revoked"

    # An error without an explanation falls back to the status code
    answer(requests.codes.forbidden, dumps({"error": {"code": "suspended"}}))
    args = warning()
    assert args[2] == "Forbidden - Your Sparetext number is suspended."

    answer(requests.codes.bad_request, dumps({"error": "unexpected"}))
    args = warning()
    assert args[2] == (
        "Bad Request - Check the phone numbers, the message and pictures."
    )

    # The plan's texts are used up, and the answer is not JSON
    answer(requests.codes.payment_required, b"Payment Required")
    args = warning()
    assert args[2] == (
        "Payment Required - Your plan's texts for the month are used up."
    )
    assert args[4] == 402

    # Sparetext is busy and gave no body at all
    answer(requests.codes.service_unavailable, None)
    args = warning()
    assert args[4] == 503


@mock.patch("requests.post")
def test_plugin_sparetext_attachments(mock_post):
    """NotifySparetext() Pictures sent as MMS."""

    # Our pictures
    gif = os.path.join(TEST_VAR_DIR, "apprise-test.gif")
    png = os.path.join(TEST_VAR_DIR, "apprise-test.png")
    jpeg = os.path.join(TEST_VAR_DIR, "apprise-test.jpeg")

    # Something Sparetext can not send
    mp4 = os.path.join(TEST_VAR_DIR, "apprise-test.mp4")

    def _mk_resp(d, code=requests.codes.accepted):
        """Prepare a response Sparetext gives."""
        response = requests.Request()
        response.status_code = code
        response.content = dumps(d) if d is not None else None
        return response

    def answer(url, *args, **kwargs):
        """Give each picture its own id, and accept every send."""
        if urlparse(url).path == "/api/v1/media":
            no = len(
                [
                    c
                    for c in mock_post.call_args_list
                    if urlparse(c[0][0]).path == "/api/v1/media"
                ]
            )
            return _mk_resp(
                {"media": {"id": f"med_{no:04d}"}}, requests.codes.created
            )

        return _mk_resp(ACCEPTED)

    def calls(path):
        """Return the requests made to one endpoint."""
        return [
            c
            for c in mock_post.call_args_list
            if urlparse(c[0][0]).path == path
        ]

    obj = NotifySparetext(apikey=APIKEY, targets="+12025550123")
    obj.request_rate_per_sec = 0
    assert obj.attachment_support is True

    # One picture is uploaded, then sent with the message
    mock_post.side_effect = answer
    assert obj.notify(body="body", attach=AppriseAttachment(gif)) is True
    assert mock_post.call_count == 2

    upload = calls("/api/v1/media")[0]
    assert urlparse(upload[0][0]).hostname == "sparetext.dev"
    assert upload[1]["headers"]["Content-Type"] == "image/gif"
    assert upload[1]["headers"]["x-api-key"] == APIKEY

    # The file handle was closed once the upload was done
    assert upload[1]["data"].closed

    send = calls("/api/v1/messages")[0]
    assert send[1]["headers"]["Content-Type"] == "application/json"
    assert loads(send[1]["data"]) == {
        "to": ["+12025550123"],
        "text": "body",
        "media": ["med_0001"],
    }

    # A picture on its own goes out with an empty text
    mock_post.reset_mock()
    assert obj.notify(body="", attach=AppriseAttachment(png)) is True
    assert mock_post.call_count == 2
    assert calls("/api/v1/media")[0][1]["headers"]["Content-Type"] == (
        "image/png"
    )
    assert loads(calls("/api/v1/messages")[0][1]["data"]) == {
        "to": ["+12025550123"],
        "text": "",
        "media": ["med_0001"],
    }

    # A text holds 3 pictures; the 4th follows in a text of its own, and
    # each picture is uploaded once for every phone number
    mock_post.reset_mock()
    obj = NotifySparetext(
        apikey=APIKEY,
        targets=["+12025550123", "+12025550124"],
        batch=False,
        device=DEVICE,
    )
    obj.request_rate_per_sec = 0
    attach = AppriseAttachment([gif, png, jpeg, gif])
    assert obj.notify(body="body", attach=attach) is True
    assert len(calls("/api/v1/media")) == 4
    sends = [loads(c[1]["data"]) for c in calls("/api/v1/messages")]
    assert sends == [
        {
            "to": ["+12025550123"],
            "text": "body",
            "media": ["med_0001", "med_0002", "med_0003"],
            "deviceId": DEVICE,
        },
        {
            "to": ["+12025550123"],
            "text": "",
            "media": ["med_0004"],
            "deviceId": DEVICE,
        },
        {
            "to": ["+12025550124"],
            "text": "body",
            "media": ["med_0001", "med_0002", "med_0003"],
            "deviceId": DEVICE,
        },
        {
            "to": ["+12025550124"],
            "text": "",
            "media": ["med_0004"],
            "deviceId": DEVICE,
        },
    ]

    # Every picture is sent, however many there are; 7 go out in groups
    # of 3, 3 and 1
    mock_post.reset_mock()
    obj = NotifySparetext(apikey=APIKEY, targets="+12025550123")
    obj.request_rate_per_sec = 0
    assert (
        obj.notify(
            body="body",
            attach=AppriseAttachment([gif, png, jpeg, gif, png, jpeg, gif]),
        )
        is True
    )
    assert len(calls("/api/v1/media")) == 7
    sends = [loads(c[1]["data"]) for c in calls("/api/v1/messages")]
    assert [(s["text"], s["media"]) for s in sends] == [
        ("body", ["med_0001", "med_0002", "med_0003"]),
        ("", ["med_0004", "med_0005", "med_0006"]),
        ("", ["med_0007"]),
    ]

    # When the message is refused, its pictures are not sent on their own
    obj = NotifySparetext(
        apikey=APIKEY,
        targets=["+12025550123", "+12025550124"],
        batch=False,
        device=DEVICE,
    )
    obj.request_rate_per_sec = 0
    attach = AppriseAttachment([gif, png, jpeg, gif])
    mock_post.reset_mock()
    mock_post.side_effect = [
        _mk_resp(UPLOADED, requests.codes.created),
        _mk_resp(UPLOADED, requests.codes.created),
        _mk_resp(UPLOADED, requests.codes.created),
        _mk_resp(UPLOADED, requests.codes.created),
        _mk_resp(None, requests.codes.internal_server_error),
        _mk_resp(None, requests.codes.internal_server_error),
    ]
    assert obj.notify(body="body", attach=attach) is False
    assert len(calls("/api/v1/media")) == 4
    assert len(calls("/api/v1/messages")) == 2

    # A file Sparetext can not send is left out, and the message still goes
    obj = NotifySparetext(apikey=APIKEY, targets="+12025550123")
    obj.request_rate_per_sec = 0
    mock_post.reset_mock()
    mock_post.side_effect = answer
    with mock.patch.object(obj.logger, "warning") as mock_warning:
        assert obj.notify(body="body", attach=AppriseAttachment(mp4)) is True

    assert mock_warning.call_count == 1
    assert mock_warning.call_args[0][0].startswith("Ignoring unsupported")
    assert mock_post.call_count == 1
    assert loads(mock_post.call_args[1]["data"]) == {
        "to": ["+12025550123"],
        "text": "body",
    }

    # With no message and nothing Sparetext can send, nothing goes out
    mock_post.reset_mock()
    assert obj.notify(body="", attach=AppriseAttachment(mp4)) is False
    assert mock_post.call_count == 0

    # A picture we can not access
    mock_post.reset_mock()
    attach = AppriseAttachment(gif)
    with mock.patch("os.path.isfile", return_value=False):
        assert obj.notify(body="body", attach=attach) is False

    assert mock_post.call_count == 0

    # A picture we can not read
    mock_post.reset_mock()
    attach = AppriseAttachment(gif)
    with mock.patch("builtins.open", side_effect=OSError()):
        assert obj.notify(body="body", attach=attach) is False

    assert mock_post.call_count == 0

    # A picture over 5 MB, or an empty one, is never uploaded
    for size in (5 * 1024 * 1024 + 1, 0):
        mock_post.reset_mock()
        attach = AppriseAttachment(gif)
        with mock.patch("os.path.getsize", return_value=size):
            assert obj.notify(body="body", attach=attach) is False

        assert mock_post.call_count == 0

    # A picture of exactly 5 MB is uploaded
    mock_post.reset_mock()
    attach = AppriseAttachment(gif)
    with mock.patch("os.path.getsize", return_value=5 * 1024 * 1024):
        assert obj.notify(body="body", attach=attach) is True

    assert mock_post.call_count == 2

    # Sparetext refuses the picture
    mock_post.reset_mock()
    mock_post.side_effect = None
    mock_post.return_value = _mk_resp(
        {
            "error": {
                "code": "too_large",
                "message": "Pictures are limited to 5 MB.",
            }
        },
        requests.codes.request_entity_too_large,
    )
    with mock.patch.object(obj.logger, "warning") as mock_warning:
        assert obj.notify(body="body", attach=AppriseAttachment(gif)) is False

    # The message is not sent without its picture
    assert mock_post.call_count == 1
    args = mock_warning.call_args[0]
    assert args[1] == "attachment apprise-test.gif"
    assert args[2] == "Pictures are limited to 5 MB"
    assert args[4] == 413

    # Sparetext stored the picture, but did not say under which id
    mock_post.reset_mock()
    mock_post.return_value = _mk_resp({"media": "unexpected"}, 201)
    assert obj.notify(body="body", attach=AppriseAttachment(gif)) is False
    assert mock_post.call_count == 1

    # The upload could not reach Sparetext
    mock_post.reset_mock()
    mock_post.side_effect = requests.RequestException("refused")
    assert obj.notify(body="body", attach=AppriseAttachment(gif)) is False
    assert mock_post.call_count == 1


@mock.patch("requests.post")
def test_plugin_sparetext_attach_retry(mock_post):
    """NotifySparetext() A retry reuses the picture it already uploaded."""

    def _mk_resp(d, code=requests.codes.accepted):
        """Prepare a response Sparetext gives."""
        response = requests.Request()
        response.status_code = code
        response.content = dumps(d)
        return response

    obj = NotifySparetext(apikey=APIKEY, targets="+12025550123")
    obj.request_rate_per_sec = 0
    attach = AppriseAttachment(os.path.join(TEST_VAR_DIR, "apprise-test.gif"))

    # The picture is stored, but the text is refused
    mock_post.side_effect = [
        _mk_resp(UPLOADED, requests.codes.created),
        _mk_resp({}, requests.codes.internal_server_error),
    ]

    tracker = _delivery_tracker.set(set())
    memo = _delivery_memo.set({})
    try:
        assert obj.notify(body="body", attach=attach) is False
        assert mock_post.call_count == 2

        # The retry sends the text with the picture already stored, even
        # when the file now sits at another path (as an uncached download
        # fetched again would)
        mock_post.reset_mock()
        mock_post.side_effect = [_mk_resp(ACCEPTED)]
        moved = os.path.join(TEST_VAR_DIR, "apprise-test.png")
        with mock.patch(
            "apprise.attachment.base.AttachBase.path",
            new_callable=mock.PropertyMock,
            return_value=moved,
        ):
            assert obj.notify(body="body", attach=attach) is True

        assert mock_post.call_count == 1
        assert urlparse(mock_post.call_args[0][0]).path == "/api/v1/messages"
        assert loads(mock_post.call_args[1]["data"])["media"] == [
            "med_abcdefghjkmn"
        ]

    finally:
        _delivery_memo.reset(memo)
        _delivery_tracker.reset(tracker)


@mock.patch("requests.post")
def test_plugin_sparetext_idempotency(mock_post):
    """NotifySparetext() A retry reuses the Idempotency-Key it sent."""

    def _mk_resp(d, code=requests.codes.accepted):
        """Prepare a response Sparetext gives."""
        response = requests.Request()
        response.status_code = code
        response.content = dumps(d)
        return response

    def keys():
        """Return the Idempotency-Key of every request made."""
        return [
            c[1]["headers"].get("Idempotency-Key")
            for c in mock_post.call_args_list
        ]

    # Two phone numbers, one request each
    obj = NotifySparetext(
        apikey=APIKEY, targets=["+12025550123", "+12025550124"], batch=False
    )
    obj.request_rate_per_sec = 0

    # Without retries, each request still carries a key of its own
    mock_post.return_value = _mk_resp(ACCEPTED)
    assert obj.notify(body="body") is True
    first, second = keys()
    assert first and second and first != second

    # The first text is accepted, but its answer never arrives
    mock_post.reset_mock()
    mock_post.side_effect = [
        requests.exceptions.ReadTimeout("lost"),
        _mk_resp(ACCEPTED),
    ]

    tracker = _delivery_tracker.set(set())
    memo = _delivery_memo.set({})
    try:
        assert obj.notify(body="body") is False
        lost, delivered = keys()

        # The retry sends the first text again with the same key, so
        # Sparetext does not text that number twice
        mock_post.reset_mock()
        mock_post.side_effect = [_mk_resp(ACCEPTED)]
        assert obj.notify(body="body") is True
        assert keys() == [lost]
        assert loads(mock_post.call_args[1]["data"])["to"] == ["+12025550123"]
        assert lost != delivered

    finally:
        _delivery_memo.reset(memo)
        _delivery_tracker.reset(tracker)

    # A picture upload carries no key
    mock_post.reset_mock()
    mock_post.side_effect = [
        _mk_resp(UPLOADED, requests.codes.created),
        _mk_resp(ACCEPTED),
    ]
    obj = NotifySparetext(apikey=APIKEY, targets="+12025550123")
    attach = AppriseAttachment(os.path.join(TEST_VAR_DIR, "apprise-test.gif"))
    assert obj.notify(body="body", attach=attach) is True
    upload, send = keys()
    assert upload is None
    assert send


@mock.patch("requests.post")
def test_plugin_sparetext_attach_uncached(mock_post):
    """NotifySparetext() Uploads a picture whose caching is turned off.

    Each lookup of an uncached attachment fetches it again, which closes any
    handle already open, so the upload must read an open file.
    """

    def answer(url, data=None, **kwargs):
        """Read the upload the way requests does, then accept it."""
        response = requests.Request()
        if urlparse(url).path == "/api/v1/media":
            uploaded.append(data.read())
            response.status_code = requests.codes.created
            response.content = dumps(UPLOADED)

        else:
            response.status_code = requests.codes.accepted
            response.content = dumps(ACCEPTED)

        return response

    uploaded = []
    mock_post.side_effect = answer

    gif = os.path.join(TEST_VAR_DIR, "apprise-test.gif")
    obj = NotifySparetext(apikey=APIKEY, targets="+12025550123")
    attach = AppriseAttachment(gif, cache=False)
    assert obj.notify(body="body", attach=attach) is True

    # The whole picture was read from an open file
    with open(gif, "rb") as f:
        assert uploaded == [f.read()]


def test_plugin_sparetext_batch_setting():
    """NotifySparetext() Reads batch the same way from every source."""

    url = f"sparetext://{APIKEY}/+12025550123"

    # Text from a configuration file is read as yes or no
    for value, expected in (("no", False), ("yes", True), (False, False)):
        obj = Apprise.instantiate(
            {
                "schema": "sparetext",
                "apikey": APIKEY,
                "targets": "+12025550123",
                "batch": value,
            }
        )
        assert obj.batch is expected

    # The URL gives the same answers
    assert Apprise.instantiate(f"{url}?batch=no").batch is False
    assert Apprise.instantiate(f"{url}?batch=yes").batch is True

    # A value we can not read keeps the default (batching on)
    assert Apprise.instantiate(f"{url}?batch=garbage").batch is True
    assert NotifySparetext(apikey=APIKEY, batch="garbage").batch is True
