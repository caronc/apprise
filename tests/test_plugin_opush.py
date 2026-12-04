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
import requests

import apprise
from apprise import NotifyFormat, NotifyType
from apprise.exception import AppriseImproperlyConfigured
from apprise.plugins.opush import NotifyOpush

logging.disable(logging.CRITICAL)

# Push Keys and Channel Keys as Opush hands them out
KEY = "A" * 11 + "b" * 10 + "1"
KEY2 = "Z" * 21 + "9"
CHANNEL = "c" * 20 + "42"

OK = dumps({"code": 200, "message": "success"}).encode("utf-8")

# Our Testing URLs
apprise_url_tests = (
    (
        "opush://",
        {
            # No Push Key specified
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "opush://:@/",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        # A Push Key that is too short is dropped; nothing is left to send to
        "opush://abc",
        {
            "instance": NotifyOpush,
            "notify_response": False,
        },
    ),
    (
        "opush://{}".format(KEY),
        {
            "instance": NotifyOpush,
            "requests_response_text": OK,
            # Our expected url(privacy=True) startswith() response:
            "privacy_url": "opush://A...1/",
        },
    ),
    (
        # Several devices and a team channel
        "opush://{}/{}/%23{}".format(KEY, KEY2, CHANNEL),
        {
            "instance": NotifyOpush,
            "requests_response_text": OK,
            "privacy_url": "opush://A...1/Z...9/%23c...2/",
        },
    ),
    (
        # A team channel alone
        "opush://%23{}".format(CHANNEL),
        {
            "instance": NotifyOpush,
            "requests_response_text": OK,
        },
    ),
    (
        # Targets provided through the to= argument
        "opush://{}?to={}".format(KEY, KEY2),
        {
            "instance": NotifyOpush,
            "requests_response_text": OK,
        },
    ),
    (
        # Our options
        "opush://{}?level=timeSensitive&group=ci&sound=alarm"
        "&click=https://example.com&image=no".format(KEY),
        {
            "instance": NotifyOpush,
            "requests_response_text": OK,
        },
    ),
    (
        # Levels are not case sensitive
        "opush://{}?level=CRITICAL".format(KEY),
        {
            "instance": NotifyOpush,
            "requests_response_text": OK,
        },
    ),
    (
        "opush://{}?level=loud".format(KEY),
        {
            # An unsupported level
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        # Native URL
        "https://opu.sh/{}".format(KEY),
        {
            "instance": NotifyOpush,
            "requests_response_text": OK,
        },
    ),
    (
        # Native team channel URL with arguments
        "https://opu.sh/c/{}/?level=passive".format(CHANNEL),
        {
            "instance": NotifyOpush,
            "requests_response_text": OK,
        },
    ),
    (
        "opush://{}".format(KEY),
        {
            "instance": NotifyOpush,
            # Throw a bizarre code forcing us to fail to look it up
            "response": False,
            "requests_response_code": 999,
        },
    ),
    (
        "opush://{}".format(KEY),
        {
            "instance": NotifyOpush,
            "response": False,
            "requests_response_code": requests.codes.bad_request,
        },
    ),
    (
        "opush://{}".format(KEY),
        {
            "instance": NotifyOpush,
            # Throws a series of i/o exceptions with this flag set and tests
            # that we gracefully handle them
            "test_requests_exceptions": True,
        },
    ),
)


def test_plugin_opush_urls():
    """NotifyOpush() Apprise URLs."""

    # Run our general tests
    AppriseURLTester(tests=apprise_url_tests).run_all()


@mock.patch("requests.post")
def test_plugin_opush_payload(mock_post):
    """NotifyOpush() builds the expected requests."""

    # Prepare our response
    response = mock.Mock()
    response.status_code = requests.codes.ok
    response.content = OK
    mock_post.return_value = response

    obj = apprise.Apprise.instantiate(
        f"opush://{KEY}/%23{CHANNEL}?level=timeSensitive&group=ci"
        "&sound=alarm&click=https://example.com/run/1"
    )
    assert isinstance(obj, NotifyOpush)
    assert len(obj) == 2

    assert obj.notify(
        title="Build failed",
        body="Job **deploy** failed",
        notify_type=NotifyType.FAILURE,
    )

    # A device and a channel each get their own request
    assert mock_post.call_count == 2
    assert mock_post.call_args_list[0][0][0] == f"https://opu.sh/{KEY}"
    assert mock_post.call_args_list[1][0][0] == f"https://opu.sh/c/{CHANNEL}"

    payload = loads(mock_post.call_args_list[0][1]["data"])
    assert payload["title"] == "Build failed"
    assert payload["body"] == "Job **deploy** failed"
    assert "markdown" not in payload
    assert payload["level"] == "timeSensitive"
    assert payload["group"] == "ci"
    assert payload["sound"] == "alarm"
    assert payload["url"] == "https://example.com/run/1"
    assert payload["icon"].startswith("http")
    assert payload == loads(mock_post.call_args_list[1][1]["data"])

    # Our settings survive a round trip
    obj2 = apprise.Apprise.instantiate(obj.url())
    assert obj2.devices == [KEY]
    assert obj2.channels == [CHANNEL]
    assert obj2.level == "timeSensitive"
    assert obj2.group == "ci"
    assert obj2.sound == "alarm"
    assert obj2.click == "https://example.com/run/1"

    mock_post.reset_mock()

    # Now with our defaults, no title and no image
    obj = apprise.Apprise.instantiate(f"opush://{KEY}?image=no")
    assert obj.notify(body="body")
    assert loads(mock_post.call_args[1]["data"]) == {"body": "body"}

    obj2 = apprise.Apprise.instantiate(obj.url())
    assert obj2.include_image is False
    assert obj2.level is None
    assert obj2.group is None

    mock_post.reset_mock()

    # Markdown is passed along as Markdown
    obj = apprise.Apprise.instantiate(
        f"opush://{KEY}?image=no&format=markdown"
    )
    assert obj.notify(body="# hello", body_format=NotifyFormat.MARKDOWN)
    assert loads(mock_post.call_args[1]["data"]) == {"markdown": "# hello"}


@mock.patch("requests.post")
def test_plugin_opush_response(mock_post):
    """NotifyOpush() reads the status Opush returns."""

    # Prepare our response
    response = mock.Mock()
    response.status_code = requests.codes.ok
    mock_post.return_value = response

    obj = apprise.Apprise.instantiate(f"opush://{KEY}")

    # A body that is not JSON is still accepted
    response.content = b"not json"
    assert obj.notify(body="body")

    # JSON that is not an object is still accepted
    response.content = b"[]"
    assert obj.notify(body="body")

    # A rejection reported in the JSON response fails
    response.content = dumps(
        {"code": 400, "message": "device key not found"}
    ).encode("utf-8")
    assert not obj.notify(body="body")


@mock.patch("requests.post")
def test_plugin_opush_partial_failure(mock_post):
    """NotifyOpush() keeps notifying after one target fails."""

    good = mock.Mock()
    good.status_code = requests.codes.ok
    good.content = OK

    bad = mock.Mock()
    bad.status_code = requests.codes.bad_request
    bad.content = dumps({"code": 400, "message": "nope"}).encode("utf-8")

    mock_post.side_effect = [bad, good]

    obj = apprise.Apprise.instantiate(f"opush://{KEY}/{KEY2}")
    assert not obj.notify(body="body")
    assert mock_post.call_count == 2


def test_plugin_opush_invalid_targets():
    """NotifyOpush() keeps invalid targets so its URL round-trips."""

    obj = apprise.Apprise.instantiate(f"opush://{KEY}/short/%23bad")
    assert isinstance(obj, NotifyOpush)
    assert obj.devices == [KEY]
    assert sorted(obj.invalid_targets) == ["#bad", "short"]

    obj2 = apprise.Apprise.instantiate(obj.url())
    assert sorted(obj2.invalid_targets) == ["#bad", "short"]

    # Nothing valid at all; we have nothing to send to
    obj = apprise.Apprise.instantiate("opush://short")
    assert obj.notify(body="body") is False


def test_plugin_opush_native_fragment():
    """NotifyOpush() leaves a native URL fragment out of the key."""

    result = NotifyOpush.parse_native_url(f"https://opu.sh/{KEY}#fragment")
    assert result["targets"] == [KEY]

    # Other opu.sh pages are not push URLs
    assert NotifyOpush.parse_native_url("https://opu.sh/docs") is None


@mock.patch("requests.post")
def test_plugin_opush_retry_skips_delivered(mock_post):
    """NotifyOpush() does not notify a target twice when retrying."""

    good = mock.Mock()
    good.status_code = requests.codes.ok
    good.content = OK

    busy = mock.Mock()
    busy.status_code = requests.codes.service_unavailable
    busy.content = b""

    # First pass: KEY succeeds, KEY2 is busy; the retry only sends to KEY2
    mock_post.side_effect = [good, busy, good]

    aobj = apprise.Apprise()
    assert aobj.add(f"opush://{KEY}/{KEY2}?retry=1&wait=0")
    with mock.patch("apprise.apprise.time.sleep"):
        assert aobj.notify(body="body")

    urls = [c[0][0] for c in mock_post.call_args_list]
    assert urls == [
        f"https://opu.sh/{KEY}",
        f"https://opu.sh/{KEY2}",
        f"https://opu.sh/{KEY2}",
    ]
