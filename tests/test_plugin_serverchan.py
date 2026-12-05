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
from json import dumps
import logging
from urllib.parse import urlparse

from helpers import AppriseURLTester
import pytest
import requests

from apprise import Apprise, NotifyFormat, OverflowMode
from apprise.exception import AppriseImproperlyConfigured
from apprise.plugins.serverchan import NotifyServerChan

logging.disable(logging.CRITICAL)

# Our Testing URLs
apprise_url_tests = (
    (
        "schan://",
        {
            # No Access Token specified
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "schan://a_bd_/",
        {
            # invalid Access Token
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "schan://scx-0-abc",
        {
            # Invalid ServerChan Max UID (0 is not allowed)
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "schan://scx-0123-abc",
        {
            # Invalid ServerChan Max UID (leading zero)
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "schan://scx-abc-def",
        {
            # Invalid ServerChan Max UID (non-numeric)
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "schan://scx-1-",
        {
            # Invalid ServerChan Max key (empty secret)
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "schan://scx-1",
        {
            # Invalid ServerChan Max key (missing secret separator)
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "schan://scx-123456789012345678901-abc",
        {
            # Invalid ServerChan Max UID (exceeds 20 digits)
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "schan://sctpabc",
        {
            # Invalid ServerChan3 key (missing numeric UID and 't')
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "schan://sctp12345",
        {
            # Invalid ServerChan3 key (missing 't' separator)
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "schan://sctptAbCdEf",
        {
            # Invalid ServerChan3 key (missing UID)
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "schan://12345678",
        {
            # access token
            "instance": NotifyServerChan,
            # ServerChan confirms a delivery with a code of 0
            "requests_response_text": {"code": 0},
            # Our expected url(privacy=True) startswith() response:
            "privacy_url": "schan://1...8",
        },
    ),
    (
        "schan://SCT12345TAbCdEf",
        {
            # ServerChan Turbo key
            "instance": NotifyServerChan,
            "requests_response_text": {"code": 0},
            "privacy_url": "schan://S...f",
        },
    ),
    (
        "schan://sctp12345tAbCdEf",
        {
            # ServerChan3 key
            "instance": NotifyServerChan,
            "requests_response_text": {"code": 0},
            "privacy_url": "schan://s...f",
        },
    ),
    (
        "schan://scx-12345-AbCdEfGhIjKlMnOpQrStUvWx",
        {
            # ServerChan Max key (case-sensitive)
            "instance": NotifyServerChan,
            "requests_response_text": {"code": 0},
            "privacy_url": "schan://s...x",
        },
    ),
    (
        "schan://scx-12345-AbCdEfGhIjKlMnOpQrStUvWx/",
        {
            # ServerChan Max key with trailing slash
            "instance": NotifyServerChan,
            "requests_response_text": {"code": 0},
            "privacy_url": "schan://s...x",
        },
    ),
    (
        "schan://?token=scx-12345-AbCdEfGhIjKlMnOpQrStUvWx",
        {
            # ServerChan Max key provided via query string
            "instance": NotifyServerChan,
            "requests_response_text": {"code": 0},
            "privacy_url": "schan://s...x",
        },
    ),
    (
        "schan://{}".format("a" * 8),
        {
            "instance": NotifyServerChan,
            # throw a bizarre code forcing us to fail to look it up
            "response": False,
            "requests_response_code": 999,
        },
    ),
    (
        "schan://{}".format("a" * 8),
        {
            "instance": NotifyServerChan,
            # Throws a series of i/o exceptions with this flag
            # is set and tests that we gracefully handle them
            "test_requests_exceptions": True,
        },
    ),
)


def test_plugin_serverchan_urls():
    """NotifyServerChan() Apprise URLs."""

    # Run our general tests
    AppriseURLTester(tests=apprise_url_tests).run_all()


@pytest.mark.parametrize(
    ("url", "expected_token", "expected_endpoint"),
    [
        (
            "schan://scx-12345-AbCdEfGhIjKlMnOpQrStUvWx",
            "scx-12345-AbCdEfGhIjKlMnOpQrStUvWx",
            "https://12345.max.ft07.com/"
            "scx-12345-AbCdEfGhIjKlMnOpQrStUvWx.send",
        ),
        (
            "SCHAN://scx-12345-AbCdEfGhIjKlMnOpQrStUvWx/?verify=no",
            "scx-12345-AbCdEfGhIjKlMnOpQrStUvWx",
            "https://12345.max.ft07.com/"
            "scx-12345-AbCdEfGhIjKlMnOpQrStUvWx.send",
        ),
        (
            "schan://scx-12345678901234567890-AbCdEf",
            "scx-12345678901234567890-AbCdEf",
            "https://12345678901234567890.max.ft07.com/"
            "scx-12345678901234567890-AbCdEf.send",
        ),
        (
            "schan://sctp12345tAbCdEf",
            "sctp12345tAbCdEf",
            "https://12345.push.ft07.com/send/sctp12345tAbCdEf.send",
        ),
        (
            "schan://SCT12345TAbCdEf",
            "SCT12345TAbCdEf",
            "https://sctapi.ftqq.com/SCT12345TAbCdEf.send",
        ),
    ],
)
def test_plugin_serverchan_endpoint_routing(
    mocker, url, expected_token, expected_endpoint
):
    """Verify Max, SC3, and Turbo routing and exact case preservation."""
    response = mocker.Mock()
    response.status_code = requests.codes.ok
    response.content = b'{"code": 0, "message": "", "data": {}}'
    mock_post = mocker.patch("requests.post", return_value=response)

    obj = Apprise.instantiate(url, suppress_exceptions=False)
    assert isinstance(obj, NotifyServerChan)
    assert obj.token == expected_token

    assert obj.notify(title="Test Title", body="Test Body") is True
    assert mock_post.call_count == 1
    assert mock_post.call_args.args[0] == expected_endpoint
    assert mock_post.call_args.kwargs["data"] == {
        "title": "Test Title",
        "desp": "Test Body",
    }


def test_plugin_serverchan_sc3_uid_limit(mocker):
    """A ServerChan3 uid of up to 63 digits builds a valid hostname."""
    response = mocker.Mock()
    response.status_code = requests.codes.ok
    response.content = b'{"code": 0}'
    mock_post = mocker.patch("requests.post", return_value=response)

    # The longest uid that still fits in one DNS label
    uid = "1" * 63
    obj = NotifyServerChan(token=f"sctp{uid}tAbCdEf")
    assert obj.notify(title="Title", body="Body") is True
    assert (
        urlparse(mock_post.call_args.args[0]).hostname
        == f"{uid}.push.ft07.com"
    )


def test_plugin_serverchan_whitespace_trimming(mocker):
    """Verify surrounding whitespace around SendKey is trimmed."""
    response = mocker.Mock()
    response.status_code = requests.codes.ok
    response.content = b'{"code": 0}'
    mock_post = mocker.patch("requests.post", return_value=response)

    token = "scx-12345-AbCdEfGhIjKlMnOpQrStUvWx"
    obj = NotifyServerChan(token=f"  {token}  ")
    assert obj.token == token
    assert obj.notify(title="Hello", body="World") is True
    assert (
        mock_post.call_args.args[0]
        == f"https://12345.max.ft07.com/{token}.send"
    )


@pytest.mark.parametrize(
    "invalid_key",
    [
        "scx-0-abc",
        "scx-0123-abc",
        "scx-abc-def",
        "scx-1-",
        "scx-1",
        "scx-123456789012345678901-abc",
        "sctpabc",
        "sctp12345",
        "sctptAbCdEf",
        "sctp12345t",
        "sctp" + "1" * 64 + "tAbCdEf",
        "a_bd_",
    ],
)
def test_plugin_serverchan_invalid_keys(mocker, caplog, invalid_key):
    """Invalid keys raise explicit errors without fallback or key leakage."""
    mock_post = mocker.patch("requests.post")

    logging.disable(logging.NOTSET)
    try:
        with (
            caplog.at_level(logging.DEBUG, logger="apprise"),
            pytest.raises(AppriseImproperlyConfigured) as exc_info,
        ):
            Apprise.instantiate(
                f"schan://{invalid_key}", suppress_exceptions=False
            )
    finally:
        logging.disable(logging.CRITICAL)

    assert invalid_key not in str(exc_info.value)
    assert invalid_key not in caplog.text
    mock_post.assert_not_called()


def test_plugin_serverchan_log_redaction(mocker, caplog):
    """SendKey is never logged in plain text on success, HTTP error, or I/O."""
    token = "scx-12345-AbCdEfGhIjKlMnOpQrStUvWx"
    endpoint = f"https://12345.max.ft07.com/{token}.send"
    obj = NotifyServerChan(token=token)

    logging.disable(logging.NOTSET)
    try:
        with caplog.at_level(logging.DEBUG, logger="apprise"):
            # 1. Successful delivery
            ok_resp = mocker.Mock()
            ok_resp.status_code = requests.codes.ok
            ok_resp.content = b'{"code": 0}'
            mocker.patch("requests.post", return_value=ok_resp)
            assert obj.notify(title="Title", body="Body") is True

            # 2. HTTP error response echoing token in bytes
            err_resp = mocker.Mock()
            err_resp.status_code = requests.codes.internal_server_error
            err_resp.content = f"error for {endpoint}".encode()
            mocker.patch("requests.post", return_value=err_resp)
            assert obj.notify(title="Title", body="Body") is False

            # 3. Connection error echoing full URL with token
            mocker.patch(
                "requests.post",
                side_effect=requests.ConnectionError(
                    f"Failed to reach {endpoint}"
                ),
            )
            assert obj.notify(title="Title", body="Body") is False
    finally:
        logging.disable(logging.CRITICAL)

    assert token not in caplog.text
    assert endpoint not in caplog.text


def test_plugin_serverchan_url_options_kept():
    """URL options survive a url() round trip."""
    obj = Apprise.instantiate(
        "schan://scx-12345-AbCdEf/?verify=no&format=markdown&overflow=split",
        suppress_exceptions=False,
    )
    assert isinstance(obj, NotifyServerChan)

    # Load the URL the plugin writes back
    obj2 = Apprise.instantiate(obj.url(), suppress_exceptions=False)
    assert isinstance(obj2, NotifyServerChan)

    # The key and every option come back the same
    assert obj2.token == "scx-12345-AbCdEf"
    assert obj2.url_identifier == obj.url_identifier
    assert obj2.verify_certificate is False
    assert obj2.notify_format == NotifyFormat.MARKDOWN
    assert obj2.overflow_mode == OverflowMode.SPLIT


@pytest.mark.parametrize(
    ("token", "content", "expected"),
    [
        # Turbo success
        (
            "SCT12345TAbCdEf",
            b'{"code": 0, "message": "", "data": {"pushid": "1"}}',
            True,
        ),
        # ServerChan3 success
        (
            "sctp12345tAbCdEf",
            b'{"code": 0, "errno": 0, "message": "SUCCESS", "data": {}}',
            True,
        ),
        # ServerChan3 reports an unknown key with HTTP 200
        (
            "sctp12345tAbCdEf",
            b'{"error": "sendkey not found", "code": 10003}',
            False,
        ),
        # ServerChan Max reports a key and host mismatch the same way
        (
            "scx-12345-AbCdEf",
            b'{"code": 10009, "error": "sendkey not match host"}',
            False,
        ),
        # An error without any text still fails
        ("SCT12345TAbCdEf", b'{"code": 40001}', False),
        # A reply that does not confirm the delivery fails
        ("SCT12345TAbCdEf", b"OK", False),
        ("SCT12345TAbCdEf", b"", False),
        ("SCT12345TAbCdEf", b"[1, 2]", False),
        ("SCT12345TAbCdEf", b'{"message": "", "data": {}}', False),
        ("SCT12345TAbCdEf", b'{"code": null}', False),
        # A reply nested too deeply to parse fails instead of raising
        ("SCT12345TAbCdEf", b"[" * 100000 + b"]" * 100000, False),
    ],
)
def test_plugin_serverchan_reply_code(mocker, token, content, expected):
    """Only an HTTP 200 reply holding a code of 0 is a delivery."""
    response = mocker.Mock()
    response.status_code = requests.codes.ok
    response.content = content
    mocker.patch("requests.post", return_value=response)

    obj = NotifyServerChan(token=token)
    assert obj.notify(title="Title", body="Body") is expected


TOKEN_IN_REPLY = "sctp12345tAbCdEf"


@pytest.mark.parametrize(
    ("reply", "expected_code"),
    [
        # The key quoted in the error text
        (
            {"code": 10003, "error": f"sendkey {TOKEN_IN_REPLY} not found"},
            "code=10003",
        ),
        # The key quoted in the message text
        (
            {"code": 40001, "message": f"bad {TOKEN_IN_REPLY}"},
            "code=40001",
        ),
        # The key sent back in place of the code
        ({"code": f"x{TOKEN_IN_REPLY}x"}, "code=x"),
        # The key inside a code that is not a number at all
        ({"code": [TOKEN_IN_REPLY]}, "code=['"),
    ],
)
def test_plugin_serverchan_reply_error_redacted(
    mocker, caplog, reply, expected_code
):
    """A reply that quotes the SendKey never logs it."""
    response = mocker.Mock()
    response.status_code = requests.codes.ok
    response.content = dumps(reply).encode()
    mocker.patch("requests.post", return_value=response)

    obj = NotifyServerChan(token=TOKEN_IN_REPLY)
    logging.disable(logging.NOTSET)
    try:
        with caplog.at_level(logging.DEBUG, logger="apprise"):
            assert obj.notify(title="Title", body="Body") is False

    finally:
        logging.disable(logging.CRITICAL)

    # The failure is explained without exposing the key
    assert expected_code in caplog.text
    assert TOKEN_IN_REPLY not in caplog.text
