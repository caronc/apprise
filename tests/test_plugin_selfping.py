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


# Every request in this file is mocked; selfping.com is never contacted

import json
import logging
from unittest import mock

from helpers import AppriseURLTester
import pytest
import requests
from requests.structures import CaseInsensitiveDict

import apprise
from apprise.exception import AppriseImproperlyConfigured
from apprise.plugins.selfping import NotifySelfPing

# Disable logging for a cleaner testing output
logging.disable(logging.CRITICAL)

APIKEY = "a" * 22

SUCCESS = json.dumps(
    {"ok": True, "message": "SMS sent successfully", "remaining": 97}
)


def selfping_error(code, message="Something failed."):
    return json.dumps(
        {
            "error": {
                "code": code,
                "message": message,
                "hint": "Try again.",
                "docs": "https://www.selfping.com/docs",
            }
        }
    )


apprise_url_tests = (
    (
        "selfping://",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "selfping://:@/",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "selfping://{}".format("a" * 21),
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "selfping://{}".format("a" * 25),
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "selfping://{}".format("a" * 21 + "-"),
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "selfping://{}".format(APIKEY),
        {
            "instance": NotifySelfPing,
            "requests_response_text": SUCCESS,
            "privacy_url": "selfping://a...a/",
        },
    ),
    (
        "selfping://{}".format("Ab3" * 8),
        {
            "instance": NotifySelfPing,
            "requests_response_text": SUCCESS,
        },
    ),
    (
        "selfping://?key={}".format(APIKEY),
        {
            "instance": NotifySelfPing,
            "requests_response_text": SUCCESS,
            "privacy_url": "selfping://a...a/",
        },
    ),
    (
        "selfping://?apikey={}".format(APIKEY),
        {
            "instance": NotifySelfPing,
            "requests_response_text": SUCCESS,
            "privacy_url": "selfping://a...a/",
        },
    ),
    (
        "selfping://{}".format(APIKEY),
        {
            "instance": NotifySelfPing,
            "requests_response_text": "",
        },
    ),
    (
        "selfping://{}".format(APIKEY),
        {
            "instance": NotifySelfPing,
            "response": False,
            "requests_response_code": requests.codes.bad_request,
            "requests_response_text": selfping_error("missing_message"),
        },
    ),
    (
        "selfping://{}".format(APIKEY),
        {
            "instance": NotifySelfPing,
            "response": False,
            "requests_response_code": requests.codes.unauthorized,
            "requests_response_text": selfping_error("invalid_key"),
        },
    ),
    (
        "selfping://{}".format(APIKEY),
        {
            "instance": NotifySelfPing,
            "response": False,
            "requests_response_code": requests.codes.too_many_requests,
            "requests_response_text": selfping_error("out_of_credits"),
        },
    ),
    (
        "selfping://{}".format(APIKEY),
        {
            "instance": NotifySelfPing,
            "response": False,
            "requests_response_code": requests.codes.bad_gateway,
            "requests_response_text": selfping_error("delivery_failed"),
        },
    ),
    (
        "selfping://{}".format(APIKEY),
        {
            "instance": NotifySelfPing,
            "response": False,
            "requests_response_code": requests.codes.internal_server_error,
            "requests_response_text": "not json",
        },
    ),
    (
        "selfping://{}".format(APIKEY),
        {
            "instance": NotifySelfPing,
            "response": False,
            "requests_response_code": 999,
            "requests_response_text": json.dumps({"error": "unexpected"}),
        },
    ),
    (
        "selfping://{}".format(APIKEY),
        {
            "instance": NotifySelfPing,
            "response": False,
            "requests_response_code": requests.codes.bad_request,
            "requests_response_text": json.dumps(["not", "an", "object"]),
        },
    ),
    (
        "selfping://{}".format(APIKEY),
        {
            "instance": NotifySelfPing,
            "test_requests_exceptions": True,
        },
    ),
)


def test_plugin_selfping_urls():
    """NotifySelfPing() Apprise URLs."""
    AppriseURLTester(tests=apprise_url_tests).run_all()


def mock_response(status_code, content, headers=None):
    response = mock.Mock()
    response.status_code = status_code
    response.content = content.encode("utf-8")
    response.headers = CaseInsensitiveDict(headers or {})
    return response


@mock.patch("requests.post")
def test_plugin_selfping_payload(mock_post):
    """NotifySelfPing() request headers and payload."""
    mock_post.return_value = mock_response(requests.codes.ok, SUCCESS)

    obj = apprise.Apprise.instantiate("selfping://{}".format(APIKEY))
    assert isinstance(obj, NotifySelfPing)

    assert (
        obj.notify(
            title="Backup",
            body="Nightly backup finished",
            notify_type=apprise.NotifyType.SUCCESS,
        )
        is True
    )

    assert mock_post.call_count == 1
    args, kwargs = mock_post.call_args

    assert args[0] == "https://www.selfping.com/api/sms"
    assert kwargs["headers"]["Authorization"] == "Bearer {}".format(APIKEY)
    assert kwargs["headers"]["Content-Type"] == "application/json"

    payload = json.loads(kwargs["data"])
    assert set(payload) == {"message"}
    assert payload["message"] == "Backup\r\nNightly backup finished"


@mock.patch("requests.post")
def test_plugin_selfping_body_limit(mock_post):
    """NotifySelfPing() truncates or splits a body over the limit."""
    mock_post.return_value = mock_response(requests.codes.ok, SUCCESS)

    obj = apprise.Apprise.instantiate(
        "selfping://{}?overflow=truncate".format(APIKEY)
    )
    assert obj.notify(body="x" * 2000) is True
    assert mock_post.call_count == 1

    payload = json.loads(mock_post.call_args.kwargs["data"])
    assert len(payload["message"]) == NotifySelfPing.body_maxlen == 1600

    mock_post.reset_mock()

    obj = apprise.Apprise.instantiate(
        "selfping://{}?overflow=split".format(APIKEY)
    )
    assert obj.notify(body="x" * 2000) is True
    assert mock_post.call_count == 2

    for call in mock_post.call_args_list:
        assert len(json.loads(call.kwargs["data"])["message"]) <= 1600


@pytest.mark.parametrize(
    "status_code,code",
    (
        (requests.codes.bad_request, "invalid_body"),
        (requests.codes.bad_request, "missing_message"),
        (requests.codes.bad_request, "no_phone"),
        (requests.codes.unauthorized, "missing_key"),
        (requests.codes.unauthorized, "invalid_key"),
        (requests.codes.too_many_requests, "out_of_credits"),
        (requests.codes.too_many_requests, "rate_limited"),
        (requests.codes.bad_gateway, "delivery_failed"),
        (requests.codes.internal_server_error, "internal_error"),
    ),
)
@mock.patch("requests.post")
def test_plugin_selfping_errors(mock_post, status_code, code):
    """NotifySelfPing() error responses."""
    headers = (
        {"Retry-After": "60"}
        if status_code == requests.codes.too_many_requests
        else None
    )
    mock_post.return_value = mock_response(
        status_code,
        selfping_error(code, "Failure for {}.".format(code)),
        headers,
    )

    obj = NotifySelfPing(apikey=APIKEY)

    with mock.patch.object(obj, "logger") as mock_logger:
        assert obj.notify(body="test") is False

    call = mock_logger.warning.call_args
    warning = call.args[0] % call.args[1:]
    assert "error={}".format(status_code) in warning
    assert "code={}".format(code) in warning
    assert "Failure for {}.".format(code) in warning

    infos = " ".join(str(c.args) for c in mock_logger.info.call_args_list)
    assert "Try again." in infos
    if headers:
        assert "60" in infos


@mock.patch("requests.post")
def test_plugin_selfping_connection_error(mock_post):
    """NotifySelfPing() connection failures."""
    mock_post.side_effect = requests.ConnectionError("boom")

    obj = NotifySelfPing(apikey=APIKEY)

    with mock.patch.object(obj, "logger") as mock_logger:
        assert obj.notify(body="test") is False

    assert "Connection error" in mock_logger.warning.call_args.args[0]


def test_plugin_selfping_invalid_key():
    """NotifySelfPing() rejects malformed API keys."""
    for apikey in (None, "", "short", "a" * 25, "a" * 21 + "!"):
        with pytest.raises(AppriseImproperlyConfigured):
            NotifySelfPing(apikey=apikey)


def test_plugin_selfping_invalid_key_not_logged(caplog):
    """A refused API key never appears in the log or the exception."""
    apikey = "secretkey" * 2 + "abc!"

    logging.disable(logging.NOTSET)
    try:
        with (
            caplog.at_level(logging.DEBUG),
            pytest.raises(AppriseImproperlyConfigured) as exc,
        ):
            NotifySelfPing(apikey=apikey)

    finally:
        logging.disable(logging.CRITICAL)

    assert apikey not in caplog.text
    assert apikey not in str(exc.value)


def test_plugin_selfping_throttle(mocker):
    """SelfPing waits between requests."""
    # The test suite turns throttling off for every plugin; undo that here
    # so the real setting is read
    mocker.stopall()

    obj = NotifySelfPing(apikey=APIKEY)
    assert obj.request_rate_per_sec == 0.5


def test_plugin_selfping_url_roundtrip():
    """NotifySelfPing() url() and parse_url() agree."""
    obj = NotifySelfPing(apikey=APIKEY)
    assert len(obj) == 1

    url = obj.url()
    assert url.startswith("selfping://{}/".format(APIKEY))

    parsed = NotifySelfPing.parse_url(url)
    assert parsed["apikey"] == APIKEY

    obj2 = NotifySelfPing(**parsed)
    assert obj2.url_identifier == obj.url_identifier
    assert obj2.url_identifier == ("selfping", APIKEY)

    assert APIKEY not in obj.url(privacy=True)


def test_plugin_selfping_key_override():
    """NotifySelfPing() ?key= and ?apikey= arguments."""
    parsed = NotifySelfPing.parse_url(
        "selfping://{}?key={}".format("b" * 22, APIKEY)
    )
    assert parsed["apikey"] == APIKEY

    parsed = NotifySelfPing.parse_url(
        "selfping://{}?apikey={}".format("b" * 22, APIKEY)
    )
    assert parsed["apikey"] == APIKEY
