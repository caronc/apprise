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


from json import loads
import logging
from unittest import mock

from helpers import AppriseURLTester
import pytest
import requests

from apprise import Apprise, NotifyType
from apprise.exception import AppriseImproperlyConfigured
from apprise.plugins.pushmark import NotifyPushmark

logging.disable(logging.CRITICAL)

# Mixed case, since hashes are case sensitive
CHANNEL = "aB3-dE_7z"

GOOD_RESPONSE = {
    "message": "Notification queued",
    "total_count": 1,
    "master_id": 123,
    "status": "PENDING",
}

apprise_url_tests = (
    (
        "pushmark://",
        {
            # No channel
            "instance": TypeError,
        },
    ),
    (
        "pushmark://%20/",
        {
            # Invalid channel
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "pushmark://abc",
        {
            # Too short to be a hash
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        f"pushmark://{CHANNEL}",
        {
            "instance": NotifyPushmark,
            # Pushmark answers with 202 Accepted
            "requests_response_code": requests.codes.accepted,
            "requests_response_text": GOOD_RESPONSE,
            # Our expected url(privacy=True) startswith() response:
            "privacy_url": "pushmark://****/",
        },
    ),
    (
        f"pushmark://?channel={CHANNEL}",
        {
            "instance": NotifyPushmark,
        },
    ),
    (
        f"https://api.pushmark.app/{CHANNEL}",
        {
            # The address as the app copies it
            "instance": NotifyPushmark,
        },
    ),
    (
        f"https://api.pushmark.app/{CHANNEL}/?overflow=split",
        {
            "instance": NotifyPushmark,
        },
    ),
    (
        "https://api.pushmark.app/",
        {
            # No channel, so this is not an address of Pushmark
            "instance": None,
        },
    ),
    (
        f"pushmark://{CHANNEL}",
        {
            "instance": NotifyPushmark,
            # No channel has this hash
            "response": False,
            "requests_response_code": requests.codes.not_found,
        },
    ),
    (
        f"pushmark://{CHANNEL}",
        {
            "instance": NotifyPushmark,
            "response": False,
            "requests_response_code": requests.codes.internal_server_error,
        },
    ),
    (
        f"pushmark://{CHANNEL}",
        {
            "instance": NotifyPushmark,
            # throw a bizarre code forcing us to fail to look it up
            "response": False,
            "requests_response_code": 999,
        },
    ),
    (
        f"pushmark://{CHANNEL}",
        {
            "instance": NotifyPushmark,
            # Throws a series of i/o exceptions with this flag
            # is set and tests that we gracefully handle them
            "test_requests_exceptions": True,
        },
    ),
)


def test_plugin_pushmark_urls():
    """NotifyPushmark() Apprise URLs."""

    # Run our general tests
    AppriseURLTester(tests=apprise_url_tests).run_all()


@pytest.mark.parametrize(
    "notify_type,expected",
    [
        (NotifyType.INFO, "info"),
        (NotifyType.SUCCESS, "success"),
        (NotifyType.WARNING, "warning"),
        (NotifyType.FAILURE, "error"),
    ],
)
@mock.patch("requests.post")
def test_plugin_pushmark_payload(mock_post, notify_type, expected):
    """The request is the one Pushmark's API documents."""
    mock_post.return_value = mock.Mock(
        status_code=requests.codes.accepted, content=b""
    )

    apobj = Apprise()
    assert apobj.add(f"pushmark://{CHANNEL}")
    assert (
        bool(
            apobj.notify(
                title="Backup", body="Disk full", notify_type=notify_type
            )
        )
        is True
    )

    assert mock_post.call_count == 1
    assert mock_post.call_args[0][0] == f"https://api.pushmark.app/{CHANNEL}"
    headers = mock_post.call_args[1]["headers"]
    assert headers["Content-Type"] == "application/json"
    assert loads(mock_post.call_args[1]["data"]) == {
        "title": "Backup",
        "message": "Disk full",
        "type": expected,
    }


@mock.patch("requests.post")
def test_plugin_pushmark_no_title(mock_post):
    """Without a title, the app shows its own."""
    mock_post.return_value = mock.Mock(
        status_code=requests.codes.accepted, content=b""
    )

    assert NotifyPushmark(channel=CHANNEL).send(body="Done") is True
    assert loads(mock_post.call_args[1]["data"]) == {
        "message": "Done",
        "type": "info",
    }


def test_plugin_pushmark_native_url():
    """The address from the app and our own URL are the same channel."""
    native = Apprise.instantiate(f"https://api.pushmark.app/{CHANNEL}")
    assert isinstance(native, NotifyPushmark)
    assert native.channel == CHANNEL

    # The URL round trips and keeps upper and lower case
    obj = Apprise.instantiate(native.url())
    assert obj.channel == CHANNEL
    assert obj.url_identifier == native.url_identifier


def test_plugin_pushmark_hash_hidden():
    """A rejected hash never appears in the error message."""
    with pytest.raises(AppriseImproperlyConfigured) as exc:
        NotifyPushmark(channel="aB3-dE_7z typo")

    assert "aB3-dE_7z" not in str(exc.value)
