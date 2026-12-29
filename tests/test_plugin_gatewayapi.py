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
from urllib.parse import urlparse

from helpers import AppriseURLTester
import pytest
import requests

from apprise import Apprise, AppriseAsset
from apprise.config.base import ConfigBase
from apprise.exception import AppriseImproperlyConfigured
from apprise.plugins.gatewayapi import NotifyGatewayAPI

logging.disable(logging.CRITICAL)

# A token shaped like the ones GatewayAPI hands out
TOKEN = "JxJOf8ddQSdtEjYwL_-FFUweRAdg_A3P7CxUluIMIAY"

# A second token; the digits it ends with look like a phone number
OLD_TOKEN = "QmFzZTY0dG9rZW5zX2xvb2tfbGlrZV90aGlz-49151234567"

# Phone numbers to notify
PHONE1 = "4512345678"
PHONE2 = "4587654321"

# Our Testing URLs
apprise_url_tests = (
    (
        "gatewayapi://",
        {
            # No API Token specified
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "gatewayapi://:@/",
        {
            # No API Token specified
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        f"gatewayapi://{TOKEN}",
        {
            # No phone numbers specified
            "instance": NotifyGatewayAPI,
            "notify_response": False,
        },
    ),
    (
        f"gatewayapi://{TOKEN}/123",
        {
            # An invalid phone number
            "instance": NotifyGatewayAPI,
            "notify_response": False,
        },
    ),
    (
        f"gatewayapi://{TOKEN}/{PHONE1}",
        {
            # The sender is optional
            "instance": NotifyGatewayAPI,
            "privacy_url": f"gatewayapi://J...Y/{PHONE1}/",
        },
    ),
    (
        f"gatewayapi://Alert@{TOKEN}/{PHONE1}/%2B{PHONE2}",
        {
            # A sender and several phone numbers
            "instance": NotifyGatewayAPI,
            "privacy_url": f"gatewayapi://Alert@J...Y/{PHONE1}/{PHONE2}/",
        },
    ),
    (
        f"gatewayapi://{PHONE1}/?key={TOKEN}&from=My%20Alert&to={PHONE2}",
        {
            # Everything can be given as an option
            "instance": NotifyGatewayAPI,
            "privacy_url": f"gatewayapi://My%20Alert@J...Y/{PHONE1}/{PHONE2}/",
        },
    ),
    (
        f"gatewayapi://?key={TOKEN}&to={PHONE1}",
        {
            # No host at all
            "instance": NotifyGatewayAPI,
        },
    ),
    (
        f"gatewayapi://{OLD_TOKEN}/{PHONE1}?key={TOKEN}",
        {
            # key= takes priority over an API Token in the host
            "instance": NotifyGatewayAPI,
            "privacy_url": f"gatewayapi://J...Y/{PHONE1}/",
        },
    ),
    (
        f"gatewayapi://%20A%20@{TOKEN}/{PHONE1}",
        {
            # Spaces do not count towards the length of the sender
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        f"gatewayapi://AB@{TOKEN}/{PHONE1}",
        {
            # The sender is too short
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        f"gatewayapi://{TOKEN}@{PHONE1}",
        {
            # The API Token was placed where the sender goes
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        f"gatewayapi://{TOKEN}/{PHONE1}?region=eu&priority=urgent&batch=yes",
        {
            # All of our options
            "instance": NotifyGatewayAPI,
            "url_matches": r"region=eu&priority=urgent&batch=yes",
        },
    ),
    (
        f"gatewayapi://{TOKEN}/{PHONE1}?region=invalid",
        {
            # An invalid region
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        f"gatewayapi://{TOKEN}/{PHONE1}?priority=invalid",
        {
            # An invalid priority
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        f"gatewayapi://{TOKEN}/{PHONE1}",
        {
            "instance": NotifyGatewayAPI,
            # throw a server error
            "response": False,
            "requests_response_code": requests.codes.internal_server_error,
        },
    ),
    (
        f"gatewayapi://{TOKEN}/{PHONE1}",
        {
            "instance": NotifyGatewayAPI,
            # throw a bizarre code forcing us to fail to look it up
            "response": False,
            "requests_response_code": 999,
        },
    ),
    (
        f"gatewayapi://{TOKEN}/{PHONE1}",
        {
            "instance": NotifyGatewayAPI,
            # Throws a series of i/o exceptions with this flag
            # is set and tests that we gracefully handle them
            "test_requests_exceptions": True,
        },
    ),
)


def response(code=requests.codes.accepted):
    """Return a reply holding the given status code."""
    r = requests.Response()
    r.status_code = code
    r._content = b'{"responses": []}'
    return r


def test_plugin_gatewayapi_urls():
    """NotifyGatewayAPI() Apprise URLs."""

    # Run our general tests
    AppriseURLTester(tests=apprise_url_tests).run_all()


@pytest.mark.parametrize(
    "region, host",
    [
        ("", "messaging.gatewayapi.com"),
        ("?region=com", "messaging.gatewayapi.com"),
        ("?region=EU", "messaging.gatewayapi.eu"),
    ],
)
@mock.patch("requests.post")
def test_plugin_gatewayapi_payload(mock_post, region, host):
    """The request matches what the Messaging API expects."""
    mock_post.return_value = response()

    obj = Apprise.instantiate(f"gatewayapi://Alert@{TOKEN}/+{PHONE1}{region}")
    assert obj.notify(title="Title", body="Caf\u00e9") is True
    assert mock_post.call_count == 1

    # The request reaches the platform the account is on
    url = urlparse(mock_post.call_args[0][0])
    assert url.scheme == "https"
    assert url.hostname == host
    assert url.path == "/mobile/multi"

    # The token is only sent in our header
    kwargs = mock_post.call_args[1]
    assert kwargs["headers"]["Authorization"] == f"Token {TOKEN}"
    assert TOKEN not in kwargs["data"]

    # The phone number is sent as a number
    assert loads(kwargs["data"]) == {
        "messages": [
            {
                "sender": "Alert",
                "recipient": int(PHONE1),
                "message": "Title\r\nCaf\u00e9",
                "priority": "normal",
            }
        ]
    }


@pytest.mark.parametrize(
    "app_id, sender",
    [
        ("Apprise", "Apprise"),
        # Too long to be shown on a phone
        ("My Monitoring Server", "My Monitori"),
    ],
)
@mock.patch("requests.post")
def test_plugin_gatewayapi_default_sender(mock_post, app_id, sender):
    """The application name is the sender when none is given."""
    mock_post.return_value = response()

    obj = Apprise.instantiate(
        f"gatewayapi://{TOKEN}/{PHONE1}", asset=AppriseAsset(app_id=app_id)
    )
    assert obj.notify(body="body") is True

    payload = loads(mock_post.call_args[1]["data"])
    assert payload["messages"][0]["sender"] == sender

    # The name we fell back to is not written to our URL
    assert obj.url().startswith(f"gatewayapi://{TOKEN}/")


@mock.patch("requests.post")
def test_plugin_gatewayapi_batch(mock_post):
    """Phone numbers share a request only in batch mode."""
    mock_post.return_value = response()

    # Each phone number has its own request by default
    url = f"gatewayapi://{TOKEN}/{PHONE1}/{PHONE2}"
    obj = Apprise.instantiate(url)
    assert len(obj) == 2
    assert obj.notify(body="body") is True
    assert mock_post.call_count == 2

    # A single request holds them all in batch mode
    mock_post.reset_mock()
    obj = Apprise.instantiate(f"{url}?batch=yes")
    assert len(obj) == 1
    assert obj.notify(body="body") is True
    assert mock_post.call_count == 1

    payload = loads(mock_post.call_args[1]["data"])
    assert [m["recipient"] for m in payload["messages"]] == [
        int(PHONE1),
        int(PHONE2),
    ]

    # A second request is made once the first is full
    mock_post.reset_mock()
    with mock.patch.object(NotifyGatewayAPI, "default_batch_size", 1):
        assert len(obj) == 2
        assert obj.notify(body="body") is True
    assert mock_post.call_count == 2

    # The last request holds whatever is left over
    mock_post.reset_mock()
    obj = Apprise.instantiate(f"{url}/4511111111?batch=yes")
    with mock.patch.object(NotifyGatewayAPI, "default_batch_size", 2):
        assert len(obj) == 2
        assert obj.notify(body="body") is True

    assert [
        [m["recipient"] for m in loads(c[1]["data"])["messages"]]
        for c in mock_post.call_args_list
    ] == [[int(PHONE1), int(PHONE2)], [4511111111]]


@pytest.mark.parametrize("batch, calls", [("no", 3), ("yes", 2)])
@mock.patch("requests.post")
def test_plugin_gatewayapi_retry(mock_post, batch, calls):
    """A retry leaves out phone numbers that were already notified."""

    # Our first request fails, and all of the others are accepted
    mock_post.side_effect = [
        response(requests.codes.unprocessable_entity),
        *[response() for _ in range(calls - 1)],
    ]

    aobj = Apprise()
    assert aobj.add(
        f"gatewayapi://{TOKEN}/{PHONE1}/{PHONE2}?batch={batch}&retry=1&wait=0"
    )
    assert bool(aobj.notify(body="body")) is True
    assert mock_post.call_count == calls


@mock.patch("requests.post")
def test_plugin_gatewayapi_repeated_phones(mock_post):
    """A phone number written several ways is notified once."""
    mock_post.return_value = response()

    obj = Apprise.instantiate(
        f"gatewayapi://{TOKEN}/{PHONE1}/%2B{PHONE1}/00{PHONE1}/"
        "?to=45%2012-34-56-78"
    )
    assert obj.targets == [PHONE1]
    assert obj.notify(body="body") is True
    assert mock_post.call_count == 1


@pytest.mark.parametrize(
    "phone, target",
    [
        # The shortest and longest accepted
        ("4512345", "4512345"),
        ("4" * 15, "4" * 15),
        ("00" + "4" * 15, "4" * 15),
        # Too short or too long
        ("451234", None),
        ("00451234", None),
        ("4" * 16, None),
        # A local number would lose its 0 and reach someone else
        ("0612345678", None),
        ("0" * 10, None),
    ],
)
def test_plugin_gatewayapi_phone_formats(phone, target):
    """Only complete international phone numbers are accepted."""
    obj = Apprise.instantiate(f"gatewayapi://{TOKEN}/{phone}")
    for entry in (obj, Apprise.instantiate(obj.url())):
        assert entry.targets == ([target] if target else [])
        assert entry.invalid_targets == ([] if target else [phone])


@pytest.mark.parametrize("host", [":", f"{OLD_TOKEN}/"])
def test_plugin_gatewayapi_yaml_key(host):
    """The key set in a YAML file is the API Token used."""
    config, _ = ConfigBase.config_parse_yaml(f"""
urls:
  - gatewayapi://{host}:
      key: {TOKEN}
      to: "{PHONE1}"
""")
    assert len(config) == 1
    assert config[0].apikey == TOKEN
    assert config[0].targets == [PHONE1]


def test_plugin_gatewayapi_invalid_phones_kept():
    """Refused phone numbers stay refused when the URL is reloaded."""
    obj = Apprise.instantiate(f"gatewayapi://{TOKEN}/{PHONE1}/123/")
    for entry in (obj, Apprise.instantiate(obj.url())):
        assert entry.targets == [PHONE1]
        assert entry.invalid_targets == ["123"]
        assert entry.url_identifier == obj.url_identifier


@pytest.mark.parametrize(
    "url",
    [
        # Placed where the sender goes
        f"gatewayapi://{TOKEN}@{PHONE1}",
        # A token that can not be used
        f"gatewayapi://{TOKEN}%20{TOKEN}/{PHONE1}",
        # Refused by GatewayAPI
        f"gatewayapi://{TOKEN}/{PHONE1}",
        # Given twice
        f"gatewayapi://{TOKEN}/{PHONE1}?key={TOKEN}",
        f"gatewayapi://{OLD_TOKEN}/{PHONE1}?key={TOKEN}",
    ],
)
@mock.patch("requests.post")
def test_plugin_gatewayapi_token_hidden(mock_post, url, caplog):
    """The API Token never reaches a warning."""
    mock_post.return_value = response(requests.codes.unauthorized)

    logging.disable(logging.NOTSET)
    try:
        with caplog.at_level(logging.WARNING, logger="apprise"):
            obj = Apprise.instantiate(url)
            if obj:
                assert obj.notify(body="body") is False

    finally:
        logging.disable(logging.CRITICAL)

    assert caplog.text
    assert TOKEN not in caplog.text
    assert OLD_TOKEN not in caplog.text
