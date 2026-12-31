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

from datetime import datetime, timedelta, timezone
from json import dumps, loads

# Disable logging for a cleaner testing output
import logging
import re
from unittest import mock
from zoneinfo import ZoneInfo

from helpers import AppriseURLTester
import pytest
import requests

from apprise import (
    Apprise,
    AppriseAsset,
    AppriseConfig,
    NotifyType,
    OverflowMode,
)
from apprise.exception import AppriseImproperlyConfigured
from apprise.plugins.base import _delivery_memo, _delivery_tracker
from apprise.plugins.textbee import NotifyTextbee

logging.disable(logging.CRITICAL)

# A key in the format textbee hands out
APIKEY = "txb_" + "a1b2" * 8

# A Device ID in the format textbee hands out
DEVICE = "6750f0c2a1b2c3d4e5f60718"

# Where every request goes
NOTIFY_URL = "https://api.textbee.dev/api/v1/gateway/send-sms"

# What textbee answers when it accepts a send
ACCEPTED = {
    "data": {
        "success": True,
        "message": "SMS added to queue for processing",
        "smsBatchId": "6750f0c2a1b2c3d4e5f60799",
        "recipientCount": 1,
    },
}

# The form textbee reads a time in
IS_UTC_TIME = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z$")

# Coordinated Universal Time
UTC = timezone.utc

# The system time zone some tests below pretend to run in
NEW_YORK = ZoneInfo("America/New_York")


class LocalTime(datetime):
    """A datetime that reads a time without an offset in New York time, as
    it would on a system set to that time zone."""

    @classmethod
    def fromisoformat(cls, value):
        parsed = datetime.fromisoformat(value)
        return cls(
            parsed.year,
            parsed.month,
            parsed.day,
            parsed.hour,
            parsed.minute,
            parsed.second,
            parsed.microsecond,
            tzinfo=parsed.tzinfo,
        )

    def astimezone(self, tz=None):
        if self.tzinfo is None:
            return self.replace(tzinfo=NEW_YORK).astimezone(tz)

        return super().astimezone(tz)


class BrokenLocalTime(LocalTime):
    """A datetime on a system that can not place a time in its time
    zone."""

    def astimezone(self, tz=None):
        if self.tzinfo is None:
            raise OSError("mktime argument out of range")

        return super().astimezone(tz)


# Our Testing URLs
apprise_url_tests = (
    (
        "textbee://",
        {
            # No API Key
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "textbee://:@/",
        {
            # invalid API Key
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "textbee://15555550123?key=bad%20key",
        {
            # The API Key may not contain spaces
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        f"textbee://{APIKEY}",
        {
            # No phone number to notify
            "instance": NotifyTextbee,
            # Expected notify() response because we have no one to notify
            "notify_response": False,
        },
    ),
    (
        f"textbee://{APIKEY}/abcd/12",
        {
            # Nothing that is a phone number; both are kept for url()
            "instance": NotifyTextbee,
            "notify_response": False,
            "privacy_url": "textbee://t...2/abcd/12",
        },
    ),
    (
        f"textbee://{APIKEY}/+15555550123",
        {
            "instance": NotifyTextbee,
            # Our expected url(privacy=True) startswith() response:
            "privacy_url": "textbee://t...2/+15555550123/?batch=yes",
            "requests_response_text": ACCEPTED,
        },
    ),
    (
        f"textbee://{APIKEY}/+15555550123/15555550124/900/abcd/",
        {
            # A short code (900) is kept; a garbage string (abcd) is dropped
            "instance": NotifyTextbee,
            "privacy_url": "textbee://t...2/+15555550123/15555550124/900/abcd",
            "requests_response_text": ACCEPTED,
        },
    ),
    (
        f"textbee://15555550123?key={APIKEY}&to=+15555550124,15555550125",
        {
            # Use ?key= and ?to=; the host is a phone number then
            "instance": NotifyTextbee,
            "privacy_url": (
                "textbee://t...2/15555550123/+15555550124/15555550125"
            ),
            "requests_response_text": ACCEPTED,
        },
    ),
    (
        f"textbee://?key={APIKEY}&to=+15555550123",
        {
            # No host at all
            "instance": NotifyTextbee,
            "requests_response_text": ACCEPTED,
        },
    ),
    (
        f"textbee://api.textbee.dev/{APIKEY}/+15555550123",
        {
            # api.textbee.dev written out; the API Key leads the path
            "instance": NotifyTextbee,
            "privacy_url": "textbee://t...2/+15555550123",
            "requests_response_text": ACCEPTED,
        },
    ),
    (
        f"textbee://api.textbee.dev/+15555550123?key={APIKEY}",
        {
            # api.textbee.dev with ?key=; it is not a phone number to notify
            "instance": NotifyTextbee,
            "privacy_url": "textbee://t...2/+15555550123/?",
            "requests_response_text": ACCEPTED,
        },
    ),
    (
        "textbee://api.textbee.dev",
        {
            # api.textbee.dev with nothing after it has no API Key
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        f"textbee://{APIKEY}/+15555550123?device={DEVICE}",
        {
            # Choose the device that sends
            "instance": NotifyTextbee,
            "privacy_url": (
                f"textbee://t...2/+15555550123/?batch=yes&device={DEVICE}"
            ),
            "requests_response_text": ACCEPTED,
        },
    ),
    (
        f"textbee://{APIKEY}/+15555550123?device=bad%20id",
        {
            # A Device ID may not contain spaces
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        f"textbee://{APIKEY}/+15555550123?device=6750f0c2a1b2c3d4e5f6071g",
        {
            # A Device ID holds hexadecimal digits only
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        f"textbee://{APIKEY}/+15555550123?sim=2",
        {
            # Send from the second SIM
            "instance": NotifyTextbee,
            "privacy_url": "textbee://t...2/+15555550123/?batch=yes&sim=2",
            "requests_response_text": ACCEPTED,
        },
    ),
    (
        f"textbee://{APIKEY}/+15555550123?sim=0",
        {
            # SIMs are counted from 1
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        f"textbee://{APIKEY}/+15555550123?sim=9",
        {
            # A device has 8 SIM slots at most
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        f"textbee://{APIKEY}/+15555550123?sim=x",
        {
            # Not a number
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        f"textbee://{APIKEY}/+15555550123?delay=30m",
        {
            # Send in 30 minutes
            "instance": NotifyTextbee,
            "privacy_url": "textbee://t...2/+15555550123/?batch=yes&delay=30m",
            "requests_response_text": ACCEPTED,
        },
    ),
    (
        f"textbee://{APIKEY}/+15555550123?schedule=1h30m",
        {
            # ?schedule= is another name for ?delay=
            "instance": NotifyTextbee,
            "privacy_url": (
                "textbee://t...2/+15555550123/?batch=yes&delay=1h30m"
            ),
            "requests_response_text": ACCEPTED,
        },
    ),
    (
        f"textbee://{APIKEY}/+15555550123?delay=2999-12-24T09:00:00Z",
        {
            # Send at a fixed time
            "instance": NotifyTextbee,
            "requests_response_text": ACCEPTED,
        },
    ),
    (
        f"textbee://{APIKEY}/+15555550123?delay=soon",
        {
            # Neither a duration nor a time
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        f"textbee://{APIKEY}/+15555550123?delay=0m",
        {
            # A duration of zero is no delay at all
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        f"textbee://{APIKEY}/+15555550123/+15555550124?batch=no",
        {
            # One request per phone number
            "instance": NotifyTextbee,
            "privacy_url": (
                "textbee://t...2/+15555550123/+15555550124/?batch=no"
            ),
            "requests_response_text": ACCEPTED,
        },
    ),
    (
        f"textbee://{APIKEY}/+15555550123",
        {
            "instance": NotifyTextbee,
            # A response that tells us nothing at all
            "response": False,
            "requests_response_code": requests.codes.ok,
        },
    ),
    (
        f"textbee://{APIKEY}/+15555550123",
        {
            "instance": NotifyTextbee,
            # A proxy's page (200) is not textbee accepting it
            "response": False,
            "requests_response_code": requests.codes.ok,
            "requests_response_text": "<html>Sign in</html>",
        },
    ),
    (
        f"textbee://{APIKEY}/+15555550123",
        {
            "instance": NotifyTextbee,
            # textbee did not accept it
            "response": False,
            "requests_response_code": requests.codes.ok,
            "requests_response_text": {"data": {"success": False}},
        },
    ),
    (
        f"textbee://{APIKEY}/+15555550123",
        {
            "instance": NotifyTextbee,
            # A wrong ?device=
            "response": False,
            "requests_response_code": requests.codes.not_found,
            "requests_response_text": {
                "success": False,
                "error": "Device not found",
            },
        },
    ),
    (
        f"textbee://{APIKEY}/+15555550123",
        {
            "instance": NotifyTextbee,
            # A device that is turned off
            "response": False,
            "requests_response_code": requests.codes.bad_request,
            "requests_response_text": {
                "success": False,
                "error": "Device does not exist or is not enabled",
            },
        },
    ),
    (
        f"textbee://{APIKEY}/+15555550123",
        {
            "instance": NotifyTextbee,
            # textbee refuses the key
            "response": False,
            "requests_response_code": requests.codes.unauthorized,
            "requests_response_text": {
                "error": "Unauthorized",
                "code": "AUTH_INVALID",
            },
        },
    ),
    (
        f"textbee://{APIKEY}/+15555550123",
        {
            "instance": NotifyTextbee,
            # The plan's message limit is reached
            "response": False,
            "requests_response_code": requests.codes.too_many_requests,
            "requests_response_text": {
                "message": "You have reached your daily message limit.",
                "hasReachedLimit": True,
            },
        },
    ),
    (
        f"textbee://{APIKEY}/+15555550123",
        {
            "instance": NotifyTextbee,
            # throw a bizarre code forcing us to fail to look it up
            "response": False,
            "requests_response_code": 999,
        },
    ),
    (
        f"textbee://{APIKEY}/+15555550123",
        {
            "instance": NotifyTextbee,
            # Throws a series of i/o exceptions with this flag
            # is set and tests that we gracefully handle them
            "test_requests_exceptions": True,
        },
    ),
)


def test_plugin_textbee_urls():
    """NotifyTextbee() Apprise URLs."""

    # Run our general tests
    AppriseURLTester(tests=apprise_url_tests).run_all()


def _response(content, status_code=requests.codes.ok, headers=None):
    """Prepare a response textbee gives."""
    response = requests.Request()
    response.status_code = status_code
    response.content = dumps(content) if isinstance(content, dict) else content
    response.headers = headers or {}
    return response


def _payloads(mock_post):
    """Return the payload of every request made."""
    return [loads(c[1]["data"]) for c in mock_post.call_args_list]


def _keys(mock_post):
    """Return the Idempotency-Key of every request made."""
    return [
        c[1]["headers"]["Idempotency-Key"] for c in mock_post.call_args_list
    ]


@mock.patch("requests.post")
def test_plugin_textbee_edge_cases(mock_post):
    """NotifyTextbee() Edge Cases."""

    # Prepare Mock
    mock_post.return_value = _response(ACCEPTED)

    targets = [
        "+1(555) 555-0123",
        "1555 5550124",
        # A short code
        "900",
        # A garbage entry
        "12",
    ]

    # Instantiate our object; a Device ID in upper case is read too
    obj = Apprise.instantiate(
        "textbee://{}/{}?device={}&sim=2".format(
            APIKEY, "/".join(targets), DEVICE.upper()
        )
    )
    assert isinstance(obj, NotifyTextbee)

    # All the phone numbers go in one request
    assert len(obj) == 1

    assert (
        bool(
            obj.notify(body="body", title="title", notify_type=NotifyType.INFO)
        )
        is True
    )

    # One request carried all of the phone numbers
    assert mock_post.call_count == 1

    details = mock_post.call_args_list[0]
    assert details[0][0] == NOTIFY_URL
    assert details[1]["headers"]["x-api-key"] == APIKEY
    assert details[1]["headers"]["Content-Type"] == "application/json"
    assert details[1]["headers"]["Accept"] == "application/json"
    assert details[1]["headers"]["User-Agent"] == "Apprise"
    assert re.match(
        r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$",
        details[1]["headers"]["Idempotency-Key"],
    )
    assert loads(details[1]["data"]) == {
        # The number written with its + keeps it; the others are sent as
        # written, for the device to read in the country of its SIM
        "message": "title\r\nbody",
        "recipients": ["+15555550123", "15555550124", "900"],
        "deviceId": DEVICE,
        # textbee counts its SIM slots from 0
        "simSlotIndex": 1,
    }

    # Verify our URL looks good
    assert obj.url().startswith(
        f"textbee://{APIKEY}/+15555550123/15555550124/900/12/"
        f"?batch=yes&device={DEVICE}&sim=2"
    )

    # The device, the SIM and the time are only sent when asked for
    mock_post.reset_mock()
    obj = Apprise.instantiate(f"textbee://{APIKEY}/+15555550123")
    assert obj.notify(body="body") is True
    assert mock_post.call_count == 1
    assert _payloads(mock_post) == [
        {"message": "body", "recipients": ["+15555550123"]},
    ]


@mock.patch("requests.post")
def test_plugin_textbee_batches(mock_post):
    """NotifyTextbee() Batches of phone numbers."""

    mock_post.return_value = _response(ACCEPTED)

    # 60 phone numbers
    targets = [f"+1555555{n:04d}" for n in range(100, 160)]

    # Up to 50 phone numbers go in one request
    obj = NotifyTextbee(apikey=APIKEY, targets=targets)
    obj.request_rate_per_sec = 0
    assert len(obj) == 2
    assert obj.notify(body="body") is True
    assert mock_post.call_count == 2
    first, second = _payloads(mock_post)
    assert first["recipients"] == targets[:50]
    assert second["recipients"] == targets[50:]

    # Each request carries a key of its own
    first, second = _keys(mock_post)
    assert first != second

    # One request per phone number
    mock_post.reset_mock()
    obj = NotifyTextbee(apikey=APIKEY, targets=targets[:3], batch=False)
    obj.request_rate_per_sec = 0
    assert len(obj) == 3
    assert obj.notify(body="body") is True
    assert mock_post.call_count == 3
    assert [p["recipients"] for p in _payloads(mock_post)] == [
        [targets[0]],
        [targets[1]],
        [targets[2]],
    ]

    # A retry skips the batch that already went out
    mock_post.reset_mock()
    obj = NotifyTextbee(apikey=APIKEY, targets=targets)
    obj.request_rate_per_sec = 0
    mock_post.side_effect = [
        _response(ACCEPTED),
        _response(b"", requests.codes.service_unavailable),
    ]

    tracker = _delivery_tracker.set(set())
    memo = _delivery_memo.set({})
    try:
        assert obj.notify(body="body") is False
        assert mock_post.call_count == 2
        refused = _keys(mock_post)[1]

        mock_post.reset_mock()
        mock_post.side_effect = None
        assert obj.notify(body="body") is True

        # Only the second batch was sent again, with the key it had
        assert mock_post.call_count == 1
        assert _payloads(mock_post)[0]["recipients"] == targets[50:]
        assert _keys(mock_post) == [refused]

    finally:
        _delivery_memo.reset(memo)
        _delivery_tracker.reset(tracker)


@mock.patch("requests.post")
def test_plugin_textbee_idempotency(mock_post):
    """NotifyTextbee() A retry reuses the Idempotency-Key it sent."""

    # Two phone numbers, one request each
    obj = NotifyTextbee(
        apikey=APIKEY, targets=["+15555550123", "+15555550124"], batch=False
    )
    obj.request_rate_per_sec = 0

    # The first text is accepted, but its answer never arrives
    mock_post.side_effect = [
        requests.exceptions.ReadTimeout("lost"),
        _response(ACCEPTED),
    ]

    tracker = _delivery_tracker.set(set())
    memo = _delivery_memo.set({})
    try:
        assert obj.notify(body="body") is False
        lost, delivered = _keys(mock_post)
        assert lost != delivered

        # The retry sends the first text again with the same key, and
        # textbee answers with what it said the first time
        mock_post.reset_mock()
        mock_post.side_effect = [
            _response(ACCEPTED, headers={"Idempotent-Replayed": "true"}),
        ]
        with mock.patch.object(obj.logger, "debug") as mock_debug:
            assert obj.notify(body="body") is True

        assert _keys(mock_post) == [lost]
        assert _payloads(mock_post)[0]["recipients"] == ["+15555550123"]
        replayed = "textbee returned its answer to an earlier attempt."
        assert mock.call(replayed) in mock_debug.call_args_list

    finally:
        _delivery_memo.reset(memo)
        _delivery_tracker.reset(tracker)

    # A request still in progress (409) is a failure, left for a retry
    mock_post.reset_mock()
    mock_post.side_effect = None
    mock_post.return_value = _response(
        {
            "message": "A request with this Idempotency-Key is in progress.",
            "error": "Conflict",
            "statusCode": 409,
        },
        requests.codes.conflict,
    )
    with mock.patch.object(obj.logger, "warning") as mock_warning:
        assert obj.notify(body="body") is False

    args = mock_warning.call_args_list[0][0]
    assert args[2] == "A request with this Idempotency-Key is in progress"
    assert args[4] == 409


@mock.patch("requests.post")
def test_plugin_textbee_delay(mock_post):
    """NotifyTextbee() Sends later."""

    mock_post.return_value = _response(ACCEPTED)

    def sent_at():
        """Return the time of the last request as a datetime."""
        value = _payloads(mock_post)[-1]["scheduledAt"]
        assert IS_UTC_TIME.match(value)
        return datetime.fromisoformat(value.replace("Z", "+00:00"))

    # A duration is counted from the notification
    obj = Apprise.instantiate(f"textbee://{APIKEY}/+15555550123?delay=30m")
    assert obj.delay_duration == timedelta(minutes=30)
    before = datetime.now(timezone.utc).replace(microsecond=0)
    assert obj.notify(body="body") is True
    after = datetime.now(timezone.utc)
    assert (
        before + timedelta(minutes=30)
        <= sent_at()
        <= after + timedelta(minutes=30)
    )

    # Every part may be given
    obj = NotifyTextbee(
        apikey=APIKEY, targets="+15555550123", delay="1d2H3m4s"
    )
    assert obj.delay_duration == timedelta(
        days=1, hours=2, minutes=3, seconds=4
    )

    # ?delay= wins over ?schedule=
    obj = Apprise.instantiate(
        f"textbee://{APIKEY}/+15555550123?delay=2h&schedule=45s"
    )
    assert obj.delay == "2h"
    assert "delay=2h" in obj.url()

    # A fixed time in each form ISO 8601 allows
    for value, expected in (
        ("2999-12-24T09:00:00Z", "2999-12-24T09:00:00.000Z"),
        ("2999-12-24T09:00:00+01:00", "2999-12-24T08:00:00.000Z"),
        ("2999-12-24T09:00:00-0130", "2999-12-24T10:30:00.000Z"),
        ("2999-12-24T09:00:00.5Z", "2999-12-24T09:00:00.500Z"),
        ("2999-12-24T09:00:00.1234567z", "2999-12-24T09:00:00.123Z"),
        ("2999-12-24 09:00Z", "2999-12-24T09:00:00.000Z"),
    ):
        mock_post.reset_mock()
        obj = NotifyTextbee(apikey=APIKEY, targets="+15555550123", delay=value)
        assert obj.delay == value
        assert obj.notify(body="body") is True
        assert _payloads(mock_post)[0]["scheduledAt"] == expected

    # A time without an offset is read in the ?tz= time zone
    mock_post.reset_mock()
    obj = Apprise.instantiate(
        f"textbee://{APIKEY}/+15555550123?delay=2999-12-24T09:00:00"
        "&tz=Europe/Berlin"
    )
    assert obj.notify(body="body") is True
    assert _payloads(mock_post)[0]["scheduledAt"] == (
        "2999-12-24T08:00:00.000Z"
    )

    # It survives a url() round trip as it was written
    clone = Apprise.instantiate(obj.url())
    assert clone.delay == "2999-12-24T09:00:00"
    assert clone.delay_time == obj.delay_time

    # A blank value sends now
    obj = NotifyTextbee(apikey=APIKEY, targets="+15555550123", delay=" ")
    assert obj.delay is None
    assert "delay=" not in obj.url()

    # Anything else is refused
    for value in (
        "soon",
        "0m",
        "0d0h",
        "100000d",
        "2026-12-24",
        "2026-13-40T09:00:00",
        "2999-12-24T09:00:00+25:00",
        # Too early to be written in UTC
        "0001-01-01T00:30:00+01:00",
    ):
        with pytest.raises(AppriseImproperlyConfigured):
            NotifyTextbee(apikey=APIKEY, targets="+15555550123", delay=value)

    # A fixed time that has passed is never sent now instead
    mock_post.reset_mock()
    obj = NotifyTextbee(
        apikey=APIKEY, targets="+15555550123", delay="2000-01-01T00:00:00Z"
    )
    with mock.patch.object(obj.logger, "warning") as mock_warning:
        assert obj.notify(body="body") is False

    assert mock_post.call_count == 0
    assert mock_warning.call_args[0][0].startswith(
        "The textbee delay time (%s) has passed"
    )


def test_plugin_textbee_delay_local_time():
    """NotifyTextbee() Reads a time without an offset in the system's time
    zone, with its summer time rules, unless a time zone was asked for."""

    url = f"textbee://{APIKEY}/+15555550123?delay="
    with mock.patch("apprise.plugins.textbee.datetime", LocalTime):
        # Summer time (UTC-4) and winter time (UTC-5), whatever the time of
        # year it is now
        for value, expected in (
            ("2999-07-04T09:00:00", datetime(2999, 7, 4, 13, tzinfo=UTC)),
            ("2999-12-24T09:00:00", datetime(2999, 12, 24, 14, tzinfo=UTC)),
        ):
            obj = Apprise.instantiate(f"{url}{value}")
            assert obj.delay_time == expected, value

            # No time zone is written, so the copy reads it the same way
            assert "tz=" not in obj.url()
            assert Apprise.instantiate(obj.url()).delay_time == expected

        # ?tz= wins over the system's time zone
        obj = Apprise.instantiate(f"{url}2999-07-04T09:00:00&tz=Europe/Berlin")
        assert obj.delay_time == datetime(2999, 7, 4, 7, tzinfo=UTC)

        obj = Apprise.instantiate(f"{url}2999-07-04T09:00:00&tz=UTC")
        assert obj.delay_time == datetime(2999, 7, 4, 9, tzinfo=UTC)

        # The copy built from url() still reads the time as UTC
        assert "tz=UTC" in obj.url()
        assert Apprise.instantiate(obj.url()).delay_time == datetime(
            2999, 7, 4, 9, tzinfo=UTC
        )

        # So does a time zone the asset names
        obj = NotifyTextbee(
            apikey=APIKEY,
            targets="+15555550123",
            delay="2999-07-04T09:00:00",
            asset=AppriseAsset(timezone="Europe/Berlin"),
        )
        assert obj.delay_time == datetime(2999, 7, 4, 7, tzinfo=UTC)

        # A time with an offset is read as written
        obj = Apprise.instantiate(f"{url}2999-07-04T09:00:00Z")
        assert obj.delay_time == datetime(2999, 7, 4, 9, tzinfo=UTC)

    # A system that can not place the time in its time zone
    with mock.patch("apprise.plugins.textbee.datetime", BrokenLocalTime):
        with pytest.raises(AppriseImproperlyConfigured):
            NotifyTextbee(
                apikey=APIKEY,
                targets="+15555550123",
                delay="2999-07-04T09:00:00",
            )

        # It is not asked when a time zone was given
        obj = NotifyTextbee(
            apikey=APIKEY,
            targets="+15555550123",
            delay="2999-07-04T09:00:00",
            tz="Europe/Berlin",
        )
        assert obj.delay_time == datetime(2999, 7, 4, 7, tzinfo=UTC)


@mock.patch("requests.post")
def test_plugin_textbee_delay_once(mock_post):
    """NotifyTextbee() Works out the time once per notification."""

    # 60 phone numbers, so 2 requests for each piece of the message
    targets = [f"+1555555{n:04d}" for n in range(100, 160)]
    obj = NotifyTextbee(apikey=APIKEY, targets=targets, delay="30m")
    obj.request_rate_per_sec = 0

    # The second request of the first piece is refused
    accepted = _response(ACCEPTED)
    refused = _response(b"", requests.codes.service_unavailable)
    mock_post.side_effect = [accepted, refused, accepted, accepted]

    tracker = _delivery_tracker.set(set())
    memo = _delivery_memo.set({})
    # A long message is sent as 2 pieces
    body = "a" * 2000
    split = OverflowMode.SPLIT

    try:
        assert obj.notify(body=body, overflow=split) is False
        assert mock_post.call_count == 4
        first = _payloads(mock_post)

        # Every request asked for the same time
        times = {p["scheduledAt"] for p in first}
        assert len(times) == 1

        # The retry sends the refused request alone, with the same time
        # and the same key; the time is not worked out again
        keys = _keys(mock_post)
        mock_post.reset_mock()
        mock_post.side_effect = None
        mock_post.return_value = accepted
        with mock.patch("apprise.plugins.textbee.datetime") as mock_dt:
            assert obj.notify(body=body, overflow=split) is True

        assert mock_dt.now.call_count == 0
        assert mock_post.call_count == 1
        assert _payloads(mock_post) == [first[1]]
        assert _keys(mock_post) == [keys[1]]

    finally:
        _delivery_memo.reset(memo)
        _delivery_tracker.reset(tracker)

    # Apprise's own retry gives the same result
    mock_post.reset_mock()
    mock_post.side_effect = [accepted, refused, accepted]
    with (
        mock.patch("apprise.plugins.base.time.sleep"),
        mock.patch("apprise.apprise.time.sleep"),
    ):
        aobj = Apprise()
        assert aobj.add(
            "textbee://{}/{}?delay=30m&retry=1&wait=0".format(
                APIKEY, "/".join(targets)
            )
        )
        assert bool(aobj.notify(body="body")) is True

    assert mock_post.call_count == 3
    sends = _payloads(mock_post)
    assert sends[2] == sends[1]
    assert sends[0]["scheduledAt"] == sends[2]["scheduledAt"]
    assert sends[0]["recipients"] == targets[:50]
    assert sends[2]["recipients"] == targets[50:]
    keys = _keys(mock_post)
    assert keys[2] == keys[1] != keys[0]


@mock.patch("requests.post")
def test_plugin_textbee_accepted(mock_post):
    """NotifyTextbee() What textbee reports about an accepted send."""

    mock_post.return_value = _response(
        {
            "data": {
                "success": True,
                "smsBatchId": "6750f0c2a1b2c3d4e5f60799",
                "recipientCount": 2,
                "warning": {
                    "code": "SMS_PERMISSION_MISSING",
                    "message": "The device has not allowed textbee to send "
                    "SMS.",
                },
                "failureCount": 2,
                "estimatedCompletionAt": "2026-12-24T09:00:00.000Z",
            },
        }
    )

    obj = NotifyTextbee(
        apikey=APIKEY, targets=["+15555550123", "+15555550124"]
    )

    # The batch exists, so the notification went out
    with (
        mock.patch.object(obj.logger, "warning") as mock_warning,
        mock.patch.object(obj.logger, "info") as mock_info,
    ):
        assert obj.notify(body="body") is True

    lines = [call[0][0] % call[0][1:] for call in mock_warning.call_args_list]
    assert lines == [
        "textbee accepted the notification with a warning: The device has "
        "not allowed textbee to send SMS.",
        "textbee could not reach the device for 2 message(s) yet.",
    ]

    lines = [call[0][0] % call[0][1:] for call in mock_info.call_args_list]
    expected = (
        "textbee expects to finish sending by '2026-12-24T09:00:00.000Z'."
    )
    assert expected in lines
    expected = (
        "Sent textbee notification to 2 phone number(s) "
        "(batch '6750f0c2a1b2c3d4e5f60799')."
    )
    assert expected in lines

    # Details we can not read are left out
    mock_post.return_value = _response(
        {
            "data": {
                "success": True,
                "warning": "unexpected",
                # A yes or no is not a count
                "failureCount": True,
            },
        }
    )
    with (
        mock.patch.object(obj.logger, "warning") as mock_warning,
        mock.patch.object(obj.logger, "info") as mock_info,
    ):
        assert obj.notify(body="body") is True

    assert mock_warning.call_count == 0
    lines = [call[0][0] % call[0][1:] for call in mock_info.call_args_list]
    assert "Sent textbee notification to 2 phone number(s)." in lines


@mock.patch("requests.post")
def test_plugin_textbee_accepted_log(mock_post, caplog):
    """NotifyTextbee() keeps what textbee reports on single log lines."""

    mock_post.return_value = _response(
        {
            "data": {
                "success": True,
                "smsBatchId": "batch_123\nfake",
                "estimatedCompletionAt": "2026-12-24\nfake",
            },
        }
    )

    obj = NotifyTextbee(apikey=APIKEY, targets="+15555550123")
    logging.disable(logging.NOTSET)
    try:
        with caplog.at_level(logging.INFO, logger="apprise"):
            assert obj.send(body="test") is True

    finally:
        logging.disable(logging.CRITICAL)

    messages = [r.getMessage() for r in caplog.records]
    assert len(messages) == 2
    assert "2026-12-24" in messages[0]
    assert "batch_123" in messages[1]
    assert not any("\n" in message for message in messages)


@mock.patch("requests.post")
def test_plugin_textbee_deep_reply(mock_post):
    """NotifyTextbee() sends the next batch when a reply is too deep."""

    mock_post.side_effect = [_response(b"[" * 200000), _response(ACCEPTED)]

    obj = NotifyTextbee(
        apikey=APIKEY, targets=["+15555550123", "+15555550124"], batch=False
    )

    # The first number was not confirmed, but the second was still tried
    assert obj.send(body="body") is False
    assert mock_post.call_count == 2


@mock.patch("requests.post")
def test_plugin_textbee_errors(mock_post):
    """NotifyTextbee() Error reporting."""

    obj = NotifyTextbee(
        apikey=APIKEY, targets=["+15555550123", "15555550124"], batch=False
    )

    # No delays between our requests
    obj.request_rate_per_sec = 0

    def answer(content, status_code):
        """Prepare the response textbee gives."""
        mock_post.return_value = _response(content, status_code)

    def warning():
        """Send and return the warning logged about the failure."""
        mock_post.reset_mock()
        with mock.patch.object(obj.logger, "warning") as mock_warning:
            assert obj.notify(body="body") is False

        # Each phone number was tried and reported on its own
        assert mock_post.call_count == 2
        assert mock_warning.call_count == 2
        return mock_warning.call_args_list[0][0]

    # textbee explains what went wrong; we keep its words
    answer(
        {"success": False, "error": "Device not found"},
        requests.codes.not_found,
    )
    args = warning()
    assert args[1] == 1
    assert args[2] == "Device not found"
    assert args[4] == 404

    # A plan limit; its closing full stop is left out, as ", error=429"
    # follows it
    answer(
        {
            "message": "You have reached your daily message limit.",
            "hasReachedLimit": True,
        },
        requests.codes.too_many_requests,
    )
    args = warning()
    assert args[2] == "You have reached your daily message limit"
    assert args[4] == 429

    # Each detail of a request that failed validation is kept; "error"
    # only names the status code then
    answer(
        {
            "message": [
                "simSlotIndex must not be greater than 7.",
                "message should not be empty",
            ],
            "error": "Bad Request",
            "statusCode": 400,
        },
        requests.codes.bad_request,
    )
    args = warning()
    assert args[2] == (
        "simSlotIndex must not be greater than 7; message should not be empty"
    )

    # A bad API Key; a sentence that only names the status code gives way
    # to our own text for it
    answer(
        {"error": "Unauthorized", "code": "AUTH_INVALID"},
        requests.codes.unauthorized,
    )
    args = warning()
    assert args[2] == "Unauthorized - The API Key is missing or invalid."
    assert args[4] == 401

    answer(
        {"message": "Not Found", "error": "not found.", "statusCode": 404},
        requests.codes.not_found,
    )
    args = warning()
    assert args[2] == (
        "Not Found - The device was not found on this account; check the "
        "Device ID."
    )

    # A device that is turned off
    answer(
        {"success": False, "error": "Device does not exist or is not enabled"},
        requests.codes.bad_request,
    )
    args = warning()
    assert args[2] == "Device does not exist or is not enabled"
    assert args[4] == 400

    # An error without an explanation falls back to the status code
    answer({"success": False, "message": ""}, requests.codes.conflict)
    args = warning()
    assert args[2] == "Conflict - An earlier attempt is still being processed."

    # The answer is not JSON
    answer(b"Forbidden", requests.codes.forbidden)
    args = warning()
    assert args[2] == "Forbidden - This API Key may not send messages."
    assert args[4] == 403

    # JSON that is not an object tells us nothing
    answer(b"[]", requests.codes.unprocessable_entity)
    args = warning()
    assert args[2] == "Unprocessable Entity - The Idempotency-Key was reused."

    # Something other than textbee answered
    answer(b"<html>Sign in</html>", requests.codes.ok)
    args = warning()
    assert args[2] == "The response was not a textbee confirmation"
    assert args[4] == 200

    answer({"data": {"success": False}}, requests.codes.created)
    args = warning()
    assert args[2] == "The response was not a textbee confirmation"
    assert args[4] == 201

    # Only a success of true confirms the send
    for data in (
        {},
        {"success": None},
        {"success": 0},
        {"success": 1},
        {"success": "true"},
        {"success": "false"},
    ):
        answer({"data": data}, requests.codes.ok)
        args = warning()
        assert args[2] == "The response was not a textbee confirmation"

    answer({"error": "Not Found"}, requests.codes.ok)
    args = warning()
    assert args[2] == "The response was not a textbee confirmation"

    # textbee is busy and gave no body at all
    answer(None, requests.codes.service_unavailable)
    args = warning()
    assert args[4] == 503

    # textbee could not be reached
    mock_post.reset_mock()
    mock_post.side_effect = requests.RequestException("refused")
    with mock.patch.object(obj.logger, "warning") as mock_warning:
        assert obj.notify(body="body") is False

    assert mock_post.call_count == 2
    assert mock_warning.call_args[0][0] == (
        "A Connection error occurred sending textbee notification."
    )


def test_plugin_textbee_settings():
    """NotifyTextbee() Phone numbers, device, SIM and batch settings."""

    # A number written with its + keeps the +.  Every other number is sent
    # as its digits alone, as written; one written with 00 keeps its 00 and
    # no + is added to it.
    obj = NotifyTextbee(
        apikey=APIKEY,
        targets=["+1 555 555 0123", "001 555 555 0124", "(555) 555-0125"],
    )
    assert obj.targets == ["+15555550123", "0015555550124", "5555550125"]
    assert obj.invalid_targets == []

    # Anything that is not a phone number is dropped, but kept for url()
    obj = NotifyTextbee(apikey=APIKEY, targets=["12", "abcd"])
    assert obj.targets == []
    assert obj.invalid_targets == ["12", "abcd"]
    assert len(obj) == 1

    # A blank Device ID or SIM is treated as unset
    obj = NotifyTextbee(
        apikey=APIKEY, targets="+15555550123", device="  ", sim=" "
    )
    assert obj.device is None
    assert obj.sim is None
    assert obj.delay is None
    assert obj.batch is True
    assert "device=" not in obj.url()
    assert "sim=" not in obj.url()

    # A SIM from a configuration file may be a number
    obj = NotifyTextbee(apikey=APIKEY, targets="+15555550123", sim=8)
    assert obj.sim == 8

    for sim in (0, 9, "1.5", "-1", True, "two"):
        with pytest.raises(AppriseImproperlyConfigured):
            NotifyTextbee(apikey=APIKEY, targets="+15555550123", sim=sim)

    # A missing API Key
    with pytest.raises(AppriseImproperlyConfigured):
        NotifyTextbee(apikey=None, targets="+15555550123")

    # An API Key far longer than any textbee hands out
    with pytest.raises(AppriseImproperlyConfigured):
        NotifyTextbee(apikey="a" * 129, targets="+15555550123")

    # The URL we build loads back into the same settings
    obj = NotifyTextbee(
        apikey=APIKEY,
        targets=["+15555550123", "5555550124", "abcd"],
        device=DEVICE,
        sim="2",
        delay="1h30m",
        batch=False,
    )
    clone = Apprise.instantiate(obj.url())
    assert clone.targets == obj.targets == ["+15555550123", "5555550124"]
    assert clone.invalid_targets == obj.invalid_targets == ["abcd"]
    assert clone.device == DEVICE
    assert clone.sim == 2
    assert clone.delay == "1h30m"
    assert clone.batch is False
    assert clone.url_identifier == obj.url_identifier

    # The device that sends is part of what identifies us; the phone
    # numbers, the SIM and the delay are not
    one = NotifyTextbee(apikey=APIKEY, targets="+15555550123")
    two = NotifyTextbee(apikey=APIKEY, targets="+15555550123", device=DEVICE)
    assert one.url_identifier != two.url_identifier
    assert one.url_id() != two.url_id()

    three = NotifyTextbee(
        apikey=APIKEY, targets="+15555550124", sim=2, delay="30m"
    )
    assert one.url_identifier == three.url_identifier

    # api.textbee.dev written out names the same sender
    for url in (
        f"textbee://api.textbee.dev/{APIKEY}/+15555550123",
        f"textbee://api.textbee.dev./{APIKEY}/+15555550123",
        f"textbee://API.TEXTBEE.DEV/+15555550123?key={APIKEY}",
    ):
        obj = Apprise.instantiate(url)
        assert obj.apikey == APIKEY, url
        assert obj.targets == ["+15555550123"], url
        assert obj.url_identifier == one.url_identifier, url

    # The same settings from a configuration file
    obj = Apprise.instantiate(
        {
            "schema": "textbee",
            "apikey": APIKEY,
            "targets": "+15555550123, +15555550124",
            "device": DEVICE,
            "sim": 2,
            "delay": "30m",
        }
    )
    assert obj.targets == ["+15555550123", "+15555550124"]
    assert obj.device == DEVICE
    assert obj.sim == 2
    assert obj.delay == "30m"

    # The same settings from a YAML configuration file
    ac = AppriseConfig()
    assert ac.add_config(
        content=f"""
urls:
  - textbee://:
      key: {APIKEY}
      to: +15555550123, +15555550124
      device: {DEVICE}
      sim: 2
      schedule: 30m
""",
        format="yaml",
    )
    services = ac.services()
    assert len(services) == 1
    obj = services[0]
    assert isinstance(obj, NotifyTextbee)
    assert obj.apikey == APIKEY
    assert obj.targets == ["+15555550123", "+15555550124"]
    assert obj.device == DEVICE
    assert obj.sim == 2
    assert obj.delay == "30m"


def test_plugin_textbee_batch_setting():
    """NotifyTextbee() Reads batch the same way from every source."""

    url = f"textbee://{APIKEY}/+15555550123"

    # Text from a configuration file is read as yes or no
    for value, expected in (("no", False), ("yes", True), (False, False)):
        obj = Apprise.instantiate(
            {
                "schema": "textbee",
                "apikey": APIKEY,
                "targets": "+15555550123",
                "batch": value,
            }
        )
        assert obj.batch is expected

    # The URL gives the same answers
    assert Apprise.instantiate(f"{url}?batch=no").batch is False
    assert Apprise.instantiate(f"{url}?batch=yes").batch is True

    # A value we can not read keeps the default (batching on)
    assert Apprise.instantiate(f"{url}?batch=garbage").batch is True
    assert NotifyTextbee(apikey=APIKEY, batch="garbage").batch is True


def test_plugin_textbee_invalid_key_hidden(caplog):
    """An invalid API Key never shows in the log or the exception."""

    # A real key with a stray space is still a secret
    secret = f"{APIKEY} x"

    logging.disable(logging.NOTSET)
    try:
        with (
            caplog.at_level(logging.DEBUG),
            pytest.raises(AppriseImproperlyConfigured) as excinfo,
        ):
            NotifyTextbee(apikey=secret, targets="+15555550123")

    finally:
        logging.disable(logging.CRITICAL)

    assert APIKEY not in str(excinfo.value)
    assert APIKEY not in caplog.text
    assert "invalid textbee API Key" in caplog.text
