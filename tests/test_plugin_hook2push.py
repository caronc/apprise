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


# Every request in this file is mocked; hook2push.com is never contacted

import json
import logging
from unittest import mock

from helpers import AppriseURLTester
import pytest
import requests
from requests.structures import CaseInsensitiveDict

import apprise
from apprise.exception import AppriseImproperlyConfigured
from apprise.plugins.hook2push import NotifyHook2Push

# Disable logging for a cleaner testing output
logging.disable(logging.CRITICAL)

TOKEN = "0123456789abcdef" * 2
SECRET = "whsec_" + "s" * 32

ACCEPTED = json.dumps({"id": "evt", "status": "accepted"})


def hook2push_error(code, message="Something failed."):
    return json.dumps({"error": code, "message": message})


apprise_url_tests = (
    (
        "hook2push://",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "hook2push://:@/",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        # Too short
        "hook2push://{}".format(TOKEN[:-1]),
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        # Not hex
        "hook2push://{}".format("g" * 32),
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "hook2push://{}".format(TOKEN),
        {
            "instance": NotifyHook2Push,
            "requests_response_text": ACCEPTED,
            "privacy_url": "hook2push://0...f/",
        },
    ),
    (
        "hook2push://{}@{}".format(SECRET, TOKEN),
        {
            "instance": NotifyHook2Push,
            "requests_response_text": ACCEPTED,
            "privacy_url": "hook2push://****@0...f/",
        },
    ),
    (
        "hook2push://?token={}&secret={}".format(TOKEN, SECRET),
        {
            "instance": NotifyHook2Push,
            "requests_response_text": ACCEPTED,
            "privacy_url": "hook2push://****@0...f/",
        },
    ),
    (
        "hook2push://{}?urgent=yes&click=https://example.com".format(TOKEN),
        {
            "instance": NotifyHook2Push,
            "requests_response_text": ACCEPTED,
        },
    ),
    (
        # The endpoint URL hook2push shows in its app
        "https://hook2push.com/h/{}".format(TOKEN),
        {
            "instance": NotifyHook2Push,
            "requests_response_text": ACCEPTED,
            "privacy_url": "hook2push://0...f/",
        },
    ),
    (
        "https://hook2push.com/h/{}/?secret={}&urgent=yes".format(
            TOKEN, SECRET
        ),
        {
            "instance": NotifyHook2Push,
            "requests_response_text": ACCEPTED,
            "privacy_url": "hook2push://****@0...f/",
        },
    ),
    (
        "hook2push://{}".format(TOKEN),
        {
            "instance": NotifyHook2Push,
            "requests_response_text": json.dumps(
                {"id": "evt", "status": "held"}
            ),
        },
    ),
    (
        "hook2push://{}".format(TOKEN),
        {
            "instance": NotifyHook2Push,
            "requests_response_text": "",
        },
    ),
    (
        "hook2push://{}".format(TOKEN),
        {
            "instance": NotifyHook2Push,
            "response": False,
            "requests_response_code": requests.codes.unauthorized,
            "requests_response_text": hook2push_error("unauthorized"),
        },
    ),
    (
        "hook2push://{}".format(TOKEN),
        {
            "instance": NotifyHook2Push,
            "response": False,
            "requests_response_code": requests.codes.not_found,
            "requests_response_text": hook2push_error("not_found"),
        },
    ),
    (
        "hook2push://{}".format(TOKEN),
        {
            "instance": NotifyHook2Push,
            "response": False,
            "requests_response_code": requests.codes.internal_server_error,
            "requests_response_text": "not json",
        },
    ),
    (
        "hook2push://{}".format(TOKEN),
        {
            "instance": NotifyHook2Push,
            "response": False,
            "requests_response_code": 999,
            "requests_response_text": json.dumps(["not", "an", "object"]),
        },
    ),
    (
        "hook2push://{}".format(TOKEN),
        {
            "instance": NotifyHook2Push,
            "test_requests_exceptions": True,
        },
    ),
)


def test_plugin_hook2push_urls():
    """NotifyHook2Push() Apprise URLs."""
    AppriseURLTester(tests=apprise_url_tests).run_all()


def mock_response(status_code, content, headers=None):
    response = mock.Mock()
    response.status_code = status_code
    response.content = content.encode("utf-8")
    response.headers = CaseInsensitiveDict(headers or {})
    return response


@mock.patch("requests.post")
def test_plugin_hook2push_payload(mock_post):
    """NotifyHook2Push() request headers and payload."""
    mock_post.return_value = mock_response(requests.codes.ok, ACCEPTED)

    obj = apprise.Apprise.instantiate(
        "hook2push://{}@{}?click=https://example.com/a&urgent=yes".format(
            SECRET, TOKEN
        )
    )
    assert isinstance(obj, NotifyHook2Push)

    assert obj.notify(title="Backup", body="Nightly backup failed") is True

    assert mock_post.call_count == 1
    args, kwargs = mock_post.call_args

    assert args[0] == "https://hook2push.com/h/{}".format(TOKEN)
    assert kwargs["headers"]["Authorization"] == "Bearer {}".format(SECRET)
    assert kwargs["headers"]["Content-Type"] == "application/json"

    assert json.loads(kwargs["data"]) == {
        "title": "Backup",
        "body": "Nightly backup failed",
        "url": "https://example.com/a",
        "time_sensitive": True,
    }


@mock.patch("requests.post")
def test_plugin_hook2push_open_endpoint(mock_post):
    """NotifyHook2Push() sends no secret and only the fields given."""
    mock_post.return_value = mock_response(requests.codes.ok, ACCEPTED)

    obj = NotifyHook2Push(token=TOKEN.upper())
    assert obj.notify(body="Hello") is True

    args, kwargs = mock_post.call_args
    # The token is used in lower case, as hook2push expects
    assert args[0] == "https://hook2push.com/h/{}".format(TOKEN)
    assert "Authorization" not in kwargs["headers"]
    assert json.loads(kwargs["data"]) == {"body": "Hello"}


@mock.patch("requests.post")
def test_plugin_hook2push_body_limit(mock_post):
    """NotifyHook2Push() truncates the title and body to hook2push's limits."""
    mock_post.return_value = mock_response(requests.codes.ok, ACCEPTED)

    obj = apprise.Apprise.instantiate(
        "hook2push://{}?overflow=truncate".format(TOKEN)
    )
    assert obj.notify(title="t" * 200, body="x" * 2000) is True

    payload = json.loads(mock_post.call_args.kwargs["data"])
    assert len(payload["title"]) == NotifyHook2Push.title_maxlen == 120
    assert len(payload["body"]) == NotifyHook2Push.body_maxlen == 1000


@pytest.mark.parametrize(
    "status_code,code,retry_after",
    (
        (requests.codes.unauthorized, "unauthorized", None),
        (requests.codes.not_found, "not_found", None),
        (requests.codes.request_entity_too_large, "too_large", None),
        (requests.codes.too_many_requests, "rate_limited", "60"),
        (requests.codes.service_unavailable, "unavailable", "5"),
    ),
)
@mock.patch("requests.post")
def test_plugin_hook2push_errors(mock_post, status_code, code, retry_after):
    """NotifyHook2Push() error responses."""
    mock_post.return_value = mock_response(
        status_code,
        hook2push_error(code, "Failure for {}.".format(code)),
        {"Retry-After": retry_after} if retry_after else None,
    )

    obj = NotifyHook2Push(token=TOKEN)

    with mock.patch.object(obj, "logger") as mock_logger:
        assert obj.notify(body="test") is False

    call = mock_logger.warning.call_args
    warning = call.args[0] % call.args[1:]
    assert "error={}".format(status_code) in warning
    assert "code={}".format(code) in warning
    assert "Failure for {}.".format(code) in warning

    infos = " ".join(str(c.args) for c in mock_logger.info.call_args_list)
    if retry_after:
        assert retry_after in infos


@pytest.mark.parametrize("status", ("held", "muted"))
@mock.patch("requests.post")
def test_plugin_hook2push_not_pushed(mock_post, status):
    """NotifyHook2Push() warns when hook2push stores without pushing."""
    mock_post.return_value = mock_response(
        requests.codes.ok, json.dumps({"id": "evt", "status": status})
    )

    obj = NotifyHook2Push(token=TOKEN)

    with mock.patch.object(obj, "logger") as mock_logger:
        assert obj.notify(body="test") is True

    call = mock_logger.warning.call_args
    assert status in call.args[0] % call.args[1:]


def test_plugin_hook2push_invalid_token():
    """NotifyHook2Push() rejects malformed tokens."""
    for token in (None, "", "short", TOKEN + "0", "z" * 32):
        with pytest.raises(AppriseImproperlyConfigured):
            NotifyHook2Push(token=token)


def test_plugin_hook2push_invalid_secret():
    """NotifyHook2Push() rejects a secret that is not one unbroken value."""
    for secret in ("whsec_a b", "   ", "s" * 129):
        with pytest.raises(AppriseImproperlyConfigured):
            NotifyHook2Push(token=TOKEN, secret=secret)

    # An empty secret means an open endpoint
    assert NotifyHook2Push(token=TOKEN, secret="").secret is None


def test_plugin_hook2push_urgent_text():
    """NotifyHook2Push() reads a text urgent value as yes or no."""
    assert NotifyHook2Push(token=TOKEN, urgent="no").urgent is False
    assert NotifyHook2Push(token=TOKEN, urgent="yes").urgent is True
    assert NotifyHook2Push(token=TOKEN, urgent=True).urgent is True
    assert NotifyHook2Push(token=TOKEN).urgent is False


def test_plugin_hook2push_token_not_in_exception(caplog):
    """The token is masked when a connection error repeats the address."""
    obj = NotifyHook2Push(token=TOKEN)

    logging.disable(logging.NOTSET)
    try:
        with (
            caplog.at_level(logging.DEBUG),
            mock.patch(
                "requests.post",
                side_effect=requests.ConnectionError(
                    "Max retries exceeded with url: /h/{}".format(TOKEN)
                ),
            ),
        ):
            assert obj.notify(body="test") is False

    finally:
        logging.disable(logging.CRITICAL)

    assert "Max retries exceeded" in caplog.text
    assert TOKEN not in caplog.text


def test_plugin_hook2push_secret_not_logged(caplog):
    """The secret never appears in the log or a private URL."""
    obj = NotifyHook2Push(token=TOKEN, secret=SECRET)

    logging.disable(logging.NOTSET)
    try:
        with (
            caplog.at_level(logging.DEBUG),
            mock.patch(
                "requests.post",
                return_value=mock_response(requests.codes.ok, ACCEPTED),
            ),
        ):
            assert obj.notify(body="test") is True

    finally:
        logging.disable(logging.CRITICAL)

    assert SECRET not in caplog.text
    assert TOKEN not in caplog.text
    assert SECRET not in obj.url(privacy=True)


def test_plugin_hook2push_url_roundtrip():
    """NotifyHook2Push() url() and parse_url() agree."""
    obj = NotifyHook2Push(
        token=TOKEN, secret=SECRET, click="https://example.com", urgent=True
    )
    assert len(obj) == 1

    url = obj.url()
    assert url.startswith("hook2push://{}@{}/".format(SECRET, TOKEN))

    parsed = NotifyHook2Push.parse_url(url)
    assert parsed["token"] == TOKEN
    assert parsed["secret"] == SECRET
    assert parsed["click"] == "https://example.com"
    assert parsed["urgent"] is True

    obj2 = NotifyHook2Push(**parsed)
    assert obj2.url_identifier == obj.url_identifier
    assert obj.url_identifier == ("hook2push", TOKEN, SECRET)

    # Without a secret there is no user part
    assert (
        NotifyHook2Push(token=TOKEN)
        .url()
        .startswith("hook2push://{}/".format(TOKEN))
    )


def test_plugin_hook2push_native_url():
    """NotifyHook2Push() only claims hook2push.com endpoint URLs."""
    assert (
        NotifyHook2Push.parse_native_url(
            "https://example.com/h/{}".format(TOKEN)
        )
        is None
    )
    assert (
        NotifyHook2Push.parse_native_url("https://hook2push.com/h/short")
        is None
    )

    parsed = NotifyHook2Push.parse_native_url(
        "https://hook2push.com/h/{}".format(TOKEN)
    )
    assert parsed["token"] == TOKEN
    assert "secret" not in parsed
