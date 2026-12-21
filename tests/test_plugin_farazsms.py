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
from unittest import mock

from helpers import AppriseURLTester
import pytest
import requests

import apprise
from apprise.exception import AppriseImproperlyConfigured
from apprise.plugins.farazsms import NotifyFarazSMS

logging.disable(logging.CRITICAL)

# Our Testing URLs
apprise_url_tests = (
    (
        "farazsms://",
        {
            # Missing API key and source line number
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "farazsms://:@/",
        {
            # Missing API key and source line number
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "farazsms://{}".format("a" * 24),
        {
            # Missing source line number
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "farazsms://{}/abc/09120000000".format("a" * 24),
        {
            # Invalid source line number
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "farazsms://{}/12/09120000000".format("a" * 24),
        {
            # Source line number too short
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "farazsms://{}/90008361/invalid".format("a" * 24),
        {
            # Valid API key and source line, but no valid targets
            "instance": NotifyFarazSMS,
            "notify_response": False,
        },
    ),
    (
        "farazsms://{}/90008361/09120000000".format("a" * 24),
        {
            # Valid API key, 8-digit service line, and mobile target
            "instance": NotifyFarazSMS,
            "privacy_url": "farazsms://a...a/90008361/",
        },
    ),
    (
        "farazsms://{}/3000505/09120000000/09130000000".format("b" * 24),
        {
            # Valid API key, 7-digit line, and multiple targets
            "instance": NotifyFarazSMS,
            "privacy_url": "farazsms://b...b/3000505/",
        },
    ),
    (
        "farazsms://{}/50002178584000/+989120000000?batch=yes".format(
            "c" * 24
        ),
        {
            # Valid API key, 14-digit dedicated line, batch mode enabled
            "instance": NotifyFarazSMS,
            "privacy_url": "farazsms://c...c/50002178584000/",
        },
    ),
    (
        "farazsms://{}/90008361/09120000000?number_format=persian".format(
            "d" * 24
        ),
        {
            # Valid number_format=persian
            "instance": NotifyFarazSMS,
            "privacy_url": "farazsms://d...d/90008361/",
        },
    ),
    (
        "farazsms://{}/90008361/09120000000?number_format=invalid".format(
            "d" * 24
        ),
        {
            # Invalid number_format
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "farazsms://{}?from=90008361&to=09120000000,09130000000".format(
            "e" * 24
        ),
        {
            # Query-parameter based from and to
            "instance": NotifyFarazSMS,
            "privacy_url": "farazsms://e...e/90008361/",
        },
    ),
    (
        "farazsms://?key={}&from=90008361&to=09120000000".format("f" * 24),
        {
            # All parameters passed via query string (empty host)
            "instance": NotifyFarazSMS,
            "privacy_url": "farazsms://f...f/90008361/",
        },
    ),
    (
        "farazsms://90008361/09120000000?key={}".format("f" * 24),
        {
            # API key passed via ?key= query argument
            "instance": NotifyFarazSMS,
            "privacy_url": "farazsms://f...f/90008361/",
        },
    ),
    (
        "farazsms://{}/90008361/09120000000".format("g" * 24),
        {
            "instance": NotifyFarazSMS,
            # Force an unknown HTTP error code
            "response": False,
            "requests_response_code": 999,
        },
    ),
    (
        "farazsms://{}/90008361/09120000000".format("h" * 24),
        {
            "instance": NotifyFarazSMS,
            # Test HTTP 401 unauthorized
            "response": False,
            "requests_response_code": requests.codes.unauthorized,
        },
    ),
    (
        "farazsms://{}/90008361/09120000000".format("i" * 24),
        {
            "instance": NotifyFarazSMS,
            # Throws a series of i/o exceptions to test graceful handling
            "test_requests_exceptions": True,
        },
    ),
)


def test_plugin_farazsms_urls():
    """NotifyFarazSMS() Apprise URLs."""

    # Run our general tests
    AppriseURLTester(tests=apprise_url_tests).run_all()


@mock.patch("requests.post")
def test_plugin_farazsms_payload_and_headers(mock_post):
    """NotifyFarazSMS() verifies exact endpoint, Api-Key header, and JSON."""

    response = mock.Mock()
    response.content = dumps({"status": "success", "data": 123456}).encode()
    response.status_code = requests.codes.ok
    mock_post.return_value = response

    obj = apprise.Apprise.instantiate(
        "farazsms://MySecretKey_123/90008361/09120000000"
    )
    assert isinstance(obj, NotifyFarazSMS)
    assert len(obj) == 1
    assert obj.notify(body="Server CPU at 95%", title="Alert") is True

    assert mock_post.call_count == 1
    args, kwargs = mock_post.call_args
    assert args[0] == "https://api.iranpayamak.com/ws/v1/sms/simple"

    headers = kwargs["headers"]
    assert headers["Api-Key"] == "MySecretKey_123"
    assert headers["Content-Type"] == "application/json"
    assert headers["Accept"] == "application/json"

    payload = loads(kwargs["data"])
    assert payload == {
        "text": "Alert\r\nServer CPU at 95%",
        "recipients": ["09120000000"],
        "line_number": "90008361",
        "number_format": "english",
    }


@mock.patch("requests.post")
def test_plugin_farazsms_batching(mock_post):
    """NotifyFarazSMS() batching sends recipients together and chunks."""

    response = mock.Mock()
    response.content = dumps({"status": "success", "data": 1}).encode()
    response.status_code = requests.codes.ok
    mock_post.return_value = response

    # Batch mode disabled -> 1 request per recipient
    obj_single = apprise.Apprise.instantiate(
        "farazsms://TestKey123/90008361/09120000001/09120000002/09120000003"
        "?batch=no"
    )
    assert len(obj_single) == 3
    assert obj_single.notify(body="hello") is True
    assert mock_post.call_count == 3

    mock_post.reset_mock()

    # Batch mode enabled -> all 3 recipients in 1 request
    obj_batch = apprise.Apprise.instantiate(
        "farazsms://TestKey123/90008361/09120000001/09120000002/09120000003"
        "?batch=yes&number_format=persian"
    )
    assert len(obj_batch) == 1
    assert obj_batch.notify(body="hello") is True
    assert mock_post.call_count == 1
    payload = loads(mock_post.call_args[1]["data"])
    assert payload["recipients"] == [
        "09120000001",
        "09120000002",
        "09120000003",
    ]
    assert payload["number_format"] == "persian"

    # Batch chunking when recipients exceed default_batch_size
    mock_post.reset_mock()
    obj_batch.default_batch_size = 2
    assert len(obj_batch) == 2
    assert obj_batch.notify(body="chunked") is True
    assert mock_post.call_count == 2
    first_payload = loads(mock_post.call_args_list[0][1]["data"])
    second_payload = loads(mock_post.call_args_list[1][1]["data"])
    assert first_payload["recipients"] == ["09120000001", "09120000002"]
    assert second_payload["recipients"] == ["09120000003"]


@mock.patch("requests.post")
def test_plugin_farazsms_error_responses(mock_post):
    """NotifyFarazSMS() handles API JSON errors, invalid JSON, and retries."""

    # Case 1: HTTP 200 with JSON status=error
    response = mock.Mock()
    response.content = dumps(
        {"status": "error", "message": "Invalid line number"}
    ).encode()
    response.status_code = requests.codes.ok
    mock_post.return_value = response

    obj = apprise.Apprise.instantiate(
        "farazsms://TestKey123/90008361/09120000000"
    )
    assert obj.notify(body="test") is False

    # Case 2: HTTP 422 with non-JSON body
    response.content = b"not-json"
    response.status_code = requests.codes.unprocessable_entity
    assert obj.notify(body="test") is False

    # Case 3: HTTP 402 with JSON message
    response.content = dumps({"message": "Insufficient balance"}).encode()
    response.status_code = requests.codes.payment_required
    assert obj.notify(body="test") is False

    # Case 4: Non-string number_format raises AppriseImproperlyConfigured
    with pytest.raises(AppriseImproperlyConfigured):
        NotifyFarazSMS(
            apikey="TestKey123",
            source="90008361",
            targets=["09120000000"],
            number_format=123,
        )

    # Case 5: Already delivered targets are skipped on retry
    mock_post.reset_mock()
    response.content = dumps({"status": "success"}).encode()
    response.status_code = requests.codes.ok
    with mock.patch.object(obj, "is_delivered", return_value=True):
        assert obj.send(body="already sent") is True
    assert mock_post.call_count == 0
