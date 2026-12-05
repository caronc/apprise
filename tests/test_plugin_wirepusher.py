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


import binascii
from json import dumps

# Disable logging for a cleaner testing output
import logging
from unittest import mock

from helpers import AppriseURLTester
import pytest
import requests

from apprise import Apprise
from apprise.exception import AppriseImproperlyConfigured
from apprise.plugins.wirepusher import (
    WIREPUSHER_CRYPTO_SUPPORT,
    NotifyWirePusher,
)

logging.disable(logging.CRITICAL)

# Encryption tests need the optional 'cryptography' package
needs_crypto = pytest.mark.skipif(
    not WIREPUSHER_CRYPTO_SUPPORT, reason="cryptography not installed"
)

OK = dumps({"results": {"abcde": "success"}, "errors": 0})

# Our Testing URLs
apprise_url_tests = (
    (
        "wirepusher://",
        {
            # No ID; loads but has nothing to notify
            "instance": NotifyWirePusher,
            "notify_response": False,
        },
    ),
    (
        "wirepusher://%20/",
        {
            # Invalid ID only
            "instance": NotifyWirePusher,
            "notify_response": False,
        },
    ),
    (
        "wirepusher://abcde/?priority=invalid",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "wirepusher://abcde",
        {
            "instance": NotifyWirePusher,
            "requests_response_text": OK,
            "privacy_url": "wirepusher://a...e/",
        },
    ),
    (
        "wirepusher://abcde/?type=wormly&priority=emergency"
        "&callback=https://example.com/ack&action=https://example.com"
        "&image_url=https://example.com/i.png",
        {
            "instance": NotifyWirePusher,
            "requests_response_text": OK,
        },
    ),
    (
        "wirepusher://abcde/?priority=e",
        {
            # Priority may be abbreviated
            "instance": NotifyWirePusher,
            "requests_response_text": OK,
        },
    ),
    (
        "wirepusher://?to=abcde",
        {
            "instance": NotifyWirePusher,
            "requests_response_text": OK,
        },
    ),
    (
        "wirepusher://abcde",
        {
            # The ID was not accepted
            "instance": NotifyWirePusher,
            "requests_response_text": dumps(
                {"results": {"abcde": "not_registered"}, "errors": 1}
            ),
            "notify_response": False,
        },
    ),
    (
        "wirepusher://abcde",
        {
            # Not JSON
            "instance": NotifyWirePusher,
            "requests_response_text": "<html>",
            "notify_response": False,
        },
    ),
    (
        "wirepusher://abcde",
        {
            # JSON, but the results are not a mapping of IDs
            "instance": NotifyWirePusher,
            "requests_response_text": dumps(
                {"results": "error", "emergency": "error"}
            ),
            "notify_response": False,
        },
    ),
    (
        "wirepusher://abcde",
        {
            "instance": NotifyWirePusher,
            # throw a bizarre code forcing us to fail to look it up
            "response": False,
            "requests_response_code": 999,
        },
    ),
    (
        "wirepusher://abcde",
        {
            "instance": NotifyWirePusher,
            # Throws a series of i/o exceptions with this flag
            # is set and tests that we gracefully handle them
            "test_requests_exceptions": True,
        },
    ),
)


def test_plugin_wirepusher_urls():
    """NotifyWirePusher() Apprise URLs."""

    # Run our general tests
    AppriseURLTester(tests=apprise_url_tests).run_all()


@needs_crypto
def test_plugin_wirepusher_encrypted_urls():
    """NotifyWirePusher() Apprise URLs with a password."""

    AppriseURLTester(
        tests=(
            (
                "wirepusher://abcde/?type=x&password=secret",
                {
                    "instance": NotifyWirePusher,
                    "requests_response_text": OK,
                    "privacy_url": (
                        "wirepusher://a...e/?type=x&password=%2A%2A%2A%2A"
                    ),
                },
            ),
        )
    ).run_all()


def _response(results, emergency=None):
    response = mock.Mock()
    response.status_code = requests.codes.ok
    body = {"results": results, "errors": 0}
    if emergency:
        body["emergency"] = emergency
    response.content = dumps(body).encode("utf-8")
    return response


@mock.patch("requests.post")
def test_plugin_wirepusher_payload(mock_post):
    """NotifyWirePusher() sends the fields WirePusher expects."""

    mock_post.return_value = _response(
        {"abcde": "success"}, {"abcde": {"receipt": "R" * 30}}
    )

    obj = Apprise.instantiate(
        "wirepusher://abcde/?type=wormly&priority=emergency"
        "&callback=https://example.com/ack&action=https://example.com/a"
        "&image_url=https://example.com/i.png"
    )
    assert isinstance(obj, NotifyWirePusher)
    assert obj.notify(title="Garage", body="Door left open") is True

    assert mock_post.call_count == 1
    assert mock_post.call_args[0][0] == "https://wirepusher.com/send"
    data = mock_post.call_args[1]["data"]
    assert data == {
        "id": "abcde",
        "title": "Garage",
        "message": "Door left open",
        "type": "wormly",
        "priority": "emergency",
        "callback": "https://example.com/ack",
        "action": "https://example.com/a",
        "image_url": "https://example.com/i.png",
    }

    # Emergency-only settings are never exposed or sent for normal priority
    mock_post.reset_mock()
    mock_post.return_value = _response({"abcde": "success"})
    obj = Apprise.instantiate(
        "wirepusher://abcde/?callback=https://example.com/ack"
    )
    assert obj.notify(body="body") is True
    data = mock_post.call_args[1]["data"]
    assert "priority" not in data
    assert "callback" not in data
    assert "retry" not in data
    assert "expire" not in data
    # Without a title, Apprise's description is used
    assert data["title"] == obj.app_desc


@mock.patch("requests.post")
def test_plugin_wirepusher_emergency_downgraded(mock_post):
    """A normal notification sent instead of an emergency still counts."""

    mock_post.return_value = _response(
        {"abcde": "success"},
        {"abcde": {"status": "subscription_required"}},
    )
    obj = Apprise.instantiate("wirepusher://abcde/?priority=emergency")
    assert obj.notify(body="body") is True


@mock.patch("requests.post")
def test_plugin_wirepusher_batches(mock_post):
    """IDs are sent five per request, and one failed ID fails the send."""

    ids = [f"id{n:03d}" for n in range(7)]

    def reply(url, data, **kwargs):
        sent = data["id"].split(",")
        return _response(
            {
                i: ("quota_exceeded" if i == "id006" else "success")
                for i in sent
            }
        )

    mock_post.side_effect = reply

    obj = Apprise.instantiate("wirepusher://" + "/".join(ids))
    assert len(obj) == 2
    assert obj.notify(body="body") is False

    assert mock_post.call_count == 2
    assert mock_post.call_args_list[0][1]["data"]["id"] == ",".join(ids[:5])
    assert mock_post.call_args_list[1][1]["data"]["id"] == ",".join(ids[5:])

    assert len(Apprise.instantiate("wirepusher://abcde")) == 1


@mock.patch("requests.post")
def test_plugin_wirepusher_retry(mock_post):
    """A retry only resends the IDs that were not delivered."""

    ids = [f"id{n:03d}" for n in range(7)]

    # id006 fails the first time and is accepted on the retry
    attempts = []

    def reply(url, data, **kwargs):
        sent = data["id"].split(",")
        attempts.append(sent)
        first_try = len(attempts) < 3
        return _response(
            {
                i: (
                    "quota_exceeded"
                    if i == "id006" and first_try
                    else "success"
                )
                for i in sent
            }
        )

    mock_post.side_effect = reply

    aobj = Apprise()
    assert aobj.add("wirepusher://{}?retry=1".format("/".join(ids)))
    with mock.patch("apprise.apprise.time.sleep"):
        assert aobj.notify(body="body")

    # Two batches first, then the one ID that failed
    assert attempts == [ids[:5], ids[5:], ["id006"]]


def test_plugin_wirepusher_invalid_id_not_logged():
    """A rejected ID is kept out of the logs."""

    with mock.patch.object(NotifyWirePusher, "logger") as mock_logger:
        obj = NotifyWirePusher(targets=["abcde", "secretid!"])

    assert obj.invalid_targets == ["secretid!"]
    assert "secretid" not in str(mock_logger.mock_calls)


@needs_crypto
def test_plugin_wirepusher_encrypt():
    """Encryption matches the WirePusher bash library (openssl)."""

    # printf "Door left open" | openssl aes-128-cbc -base64 \
    #   -K "$(printf secret | shasum | cut -c1-32)" \
    #   -iv 000102030405060708090a0b0c0d0e0f | tr '+/=' '-._'
    iv = binascii.unhexlify("000102030405060708090a0b0c0d0e0f")
    assert (
        NotifyWirePusher.encrypt("Door left open", "secret", iv)
        == "rZ9F6rZ4-V-4qOYi2hSWXA__"
    )


@needs_crypto
@mock.patch("requests.post")
@mock.patch("os.urandom")
def test_plugin_wirepusher_encrypted_payload(mock_urandom, mock_post):
    """Title and message are encrypted and the IV is sent."""

    mock_urandom.return_value = binascii.unhexlify(
        "000102030405060708090a0b0c0d0e0f"
    )
    mock_post.return_value = _response({"abcde": "success"})

    obj = Apprise.instantiate("wirepusher://abcde/?type=x&password=secret")
    assert obj.notify(title="Door left open", body="Door left open") is True

    data = mock_post.call_args[1]["data"]
    assert data["iv"] == "000102030405060708090a0b0c0d0e0f"
    assert data["title"] == "rZ9F6rZ4-V-4qOYi2hSWXA__"
    assert data["message"] == "rZ9F6rZ4-V-4qOYi2hSWXA__"
    assert data["type"] == "x"


def test_plugin_wirepusher_no_crypto():
    """Fail closed when encryption is asked for without 'cryptography'."""

    with (
        mock.patch(
            "apprise.plugins.wirepusher.WIREPUSHER_CRYPTO_SUPPORT", False
        ),
        pytest.raises(AppriseImproperlyConfigured),
    ):
        NotifyWirePusher(targets="abcde", password="secret")

    # Without a password, nothing is needed
    with mock.patch(
        "apprise.plugins.wirepusher.WIREPUSHER_CRYPTO_SUPPORT", False
    ):
        assert NotifyWirePusher(targets="abcde")


@needs_crypto
def test_plugin_wirepusher_password_no_type():
    """A password without a type still loads and round trips."""

    obj = NotifyWirePusher(targets="abcde", password="secret")
    assert obj.password == "secret"
    assert "password=secret" in obj.url()


def test_plugin_wirepusher_options():
    """Blank options are ignored and invalid IDs are kept in the URL."""

    obj = NotifyWirePusher(targets="abcde", wp_type="  ")
    assert obj.wp_type is None

    # Invalid IDs are dropped but kept in the URL
    obj = NotifyWirePusher(targets=["abcde", "no!"])
    assert obj.targets == ["abcde"]
    assert "/no%21/" in obj.url()


def test_plugin_wirepusher_click_alias():
    """click= sets the tap link, and action= wins when both are given."""

    obj = Apprise.instantiate("wirepusher://abcde/?click=https://a.example")
    assert obj.action == "https://a.example"

    # The URL is written back with WirePusher's own name
    assert "action=https%3A%2F%2Fa.example" in obj.url()

    obj = Apprise.instantiate(
        "wirepusher://abcde/?click=https://a.example&action=https://b.example"
    )
    assert obj.action == "https://b.example"
