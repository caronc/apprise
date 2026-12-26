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

"""Tests for the EasySendSMS integration; no live SMS requests."""

from json import dumps, loads
import logging
from unittest import TestCase, mock

from helpers import AppriseURLTester
import pytest
import requests

from apprise import Apprise, AppriseConfig
from apprise.exception import AppriseImproperlyConfigured
from apprise.fields import fields_to_url
from apprise.plugins.easysendsms import NotifyEasySendSMS

logging.disable(logging.CRITICAL)

KEY = "MockKey/+=Case"
PHONE1 = "15555550123"
PHONE2 = "15555550124"
URL = "easysendsms://MockKey%2F%2B%3DCase/Alert/" + PHONE1
ACCEPTED = {
    "status": "OK",
    "scheduled": "Now",
    "messageIds": ["OK: 69991a73-a560-429f-9c5a-3251dc1522bb"],
}


def response(status=200, data=ACCEPTED):
    """Provide a mocked API response."""
    return mock.Mock(status_code=status, content=dumps(data).encode())


# Our Testing URLs
apprise_url_tests = (
    (
        "easysendsms://",
        {
            # No API Key specified
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "easysendsms://:@/",
        {
            # No API Key specified
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "easysendsms://apikey",
        {
            # No Sender ID specified
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "easysendsms://apikey/SenderTooLong/15555550123",
        {
            # Text senders are limited to 11 characters
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "easysendsms://apikey/Alert",
        {
            # No phone numbers to notify
            "instance": NotifyEasySendSMS,
            "notify_response": False,
        },
    ),
    (
        "easysendsms://apikey/Alert/1234",
        {
            # Only an invalid phone number
            "instance": NotifyEasySendSMS,
            "notify_response": False,
        },
    ),
    (
        "easysendsms://apikey/Alert/15555550123/%2B15555550124",
        {
            "instance": NotifyEasySendSMS,
            "requests_response_text": ACCEPTED,
            "privacy_url": "easysendsms://a...y/Alert/15555550123/",
        },
    ),
    (
        "easysendsms://apikey/15555550100/15555550123",
        {
            # A numeric Sender ID
            "instance": NotifyEasySendSMS,
            "requests_response_text": ACCEPTED,
        },
    ),
    (
        "easysendsms://apikey/My-App%20%26%20Co/15555550123",
        {
            # Other characters are left for the service to judge
            "instance": NotifyEasySendSMS,
            "requests_response_text": ACCEPTED,
        },
    ),
    (
        "easysendsms://?key=apikey&from=Alert&to=15555550123",
        {
            # Everything provided as arguments
            "instance": NotifyEasySendSMS,
            "requests_response_text": ACCEPTED,
            "privacy_url": "easysendsms://a...y/Alert/15555550123",
        },
    ),
    (
        "easysendsms://Alert/15555550123?key=apikey",
        {
            # Only the API Key is provided as an argument
            "instance": NotifyEasySendSMS,
            "requests_response_text": ACCEPTED,
            "privacy_url": "easysendsms://a...y/Alert/15555550123",
        },
    ),
    (
        "easysendsms://apikey/Alert/15555550123/?unicode=yes&batch=yes",
        {
            "instance": NotifyEasySendSMS,
            "requests_response_text": ACCEPTED,
        },
    ),
    (
        "easysendsms://apikey/Alert/15555550123",
        {
            # A good HTTP code without a confirmation
            "instance": NotifyEasySendSMS,
            "response": False,
        },
    ),
    (
        "easysendsms://apikey/Alert/15555550123",
        {
            "instance": NotifyEasySendSMS,
            "response": False,
            "requests_response_code": requests.codes.internal_server_error,
        },
    ),
    (
        "easysendsms://apikey/Alert/15555550123",
        {
            # Throw a bizarre code forcing us to fail to look it up
            "instance": NotifyEasySendSMS,
            "response": False,
            "requests_response_code": 999,
        },
    ),
    (
        "easysendsms://apikey/Alert/15555550123",
        {
            # Throws a series of i/o exceptions with this flag
            "instance": NotifyEasySendSMS,
            "test_requests_exceptions": True,
        },
    ),
)


def test_plugin_easysendsms_urls():
    """NotifyEasySendSMS() Apprise URLs"""
    AppriseURLTester(tests=apprise_url_tests).run_all()


def test_plugin_easysendsms_invalid_recipients_kept():
    """Refused phone numbers survive a url() round trip."""
    for targets, valid, invalid in (
        ([PHONE1, "1234"], [PHONE1], ["1234"]),
        (["1234", "abc"], [], ["1234", "abc"]),
        (";", [], []),
        (None, [], []),
    ):
        obj = NotifyEasySendSMS(apikey=KEY, sender="Alert", targets=targets)
        again = Apprise.instantiate(obj.url())
        for entry in (obj, again):
            assert entry.targets == valid
            assert entry.invalid_targets == invalid
            assert len(entry) == 1


@pytest.mark.parametrize("key", ("secret key", "secretk\u00e9y"))
def test_plugin_easysendsms_key_not_shown(key, caplog):
    """A refused API Key never reaches a log or an exception."""
    logging.disable(logging.NOTSET)
    try:
        with pytest.raises(AppriseImproperlyConfigured) as exc:
            NotifyEasySendSMS(apikey=key, sender="Alert", targets=PHONE1)

    finally:
        logging.disable(logging.CRITICAL)

    assert "secret" not in str(exc.value)
    assert "secret" not in caplog.text


@mock.patch("requests.post")
def test_plugin_easysendsms_connection_options(mock_post):
    """The verify= and redirect= options of the URL are honoured."""
    mock_post.return_value = response()
    for flag, expected in (("yes", True), ("no", False)):
        obj = Apprise.instantiate(f"{URL}?verify={flag}&redirect={flag}")
        assert obj.notify(body="test") is True
        assert mock_post.call_args.kwargs["verify"] is expected
        assert mock_post.call_args.kwargs["allow_redirects"] is expected


@mock.patch("requests.post")
def test_plugin_easysendsms_long_message(mock_post):
    """Long messages are left for the service to accept or refuse."""
    mock_post.return_value = response()
    obj = Apprise.instantiate(URL)

    # Longer than 5 Unicode SMS parts
    body = "\u0639" * 336
    assert obj.notify(body=body) is True
    assert loads(mock_post.call_args.kwargs["data"])["text"] == body


@mock.patch("requests.post")
def test_plugin_easysendsms_unicode_split(mock_post):
    """The Unicode option splits a long message at its shorter limit."""
    mock_post.return_value = response()
    for flag, limit in (("yes", 335), ("no", 765)):
        mock_post.reset_mock()
        obj = Apprise.instantiate(f"{URL}?unicode={flag}&overflow=split")
        assert obj.body_maxlen == limit
        assert Apprise.instantiate(obj.url()).body_maxlen == limit

        # One character more than a single message can hold
        assert obj.notify(body="\u0639" * (limit + 1)) is True
        sent = [
            loads(call.kwargs["data"]) for call in mock_post.call_args_list
        ]
        assert len(sent) == 2
        assert all(len(payload["text"]) <= limit for payload in sent)
        assert all(payload["type"] == "1" for payload in sent)


@mock.patch("requests.post")
def test_plugin_easysendsms_unicode_forced(mock_post):
    """The Unicode option also applies to plain text."""
    mock_post.return_value = response()
    assert Apprise.instantiate(f"{URL}?unicode=yes").notify(body="test")
    assert loads(mock_post.call_args.kwargs["data"])["type"] == "1"


@mock.patch("requests.post")
def test_plugin_easysendsms_batch(mock_post):
    """Batch mode groups up to 30 phone numbers in each request."""

    def handler(*args, **kwargs):
        # Accept every phone number we were given
        count = len(loads(kwargs["data"])["to"].split(","))
        return response(data={"status": "OK", "messageIds": ["OK: 1"] * count})

    mock_post.side_effect = handler
    phones = [str(15555550100 + no) for no in range(31)]
    for flag, sizes in (("yes", [30, 1]), ("no", [1] * 31)):
        mock_post.reset_mock()
        obj = Apprise.instantiate(
            "easysendsms://apikey/Alert/{}?batch={}".format(
                "/".join(phones), flag
            )
        )
        assert len(obj) == len(sizes)
        assert len(Apprise.instantiate(obj.url())) == len(sizes)
        assert obj.notify(body="test") is True

        sent = [
            loads(call.kwargs["data"])["to"].split(",")
            for call in mock_post.call_args_list
        ]
        assert [len(entry) for entry in sent] == sizes
        assert [phone for entry in sent for phone in entry] == phones


@mock.patch("requests.post")
def test_plugin_easysendsms_batch_retry(mock_post):
    """A retry only carries the phone numbers that were refused."""
    mock_post.side_effect = [
        response(data={"status": "OK", "messageIds": ["OK: 1", "ERR: 4012"]}),
        response(),
    ]
    aobj = Apprise()
    assert aobj.add(f"{URL}/{PHONE2}?batch=yes&retry=1&wait=0")
    assert aobj.notify(body="test")
    assert [
        loads(call.kwargs["data"])["to"] for call in mock_post.call_args_list
    ] == [f"{PHONE1},{PHONE2}", PHONE2]


@mock.patch("requests.post")
def test_plugin_easysendsms_batch_incomplete(mock_post):
    """A batch fails when a phone number is missing from the answer."""
    mock_post.return_value = response()
    obj = Apprise.instantiate(f"{URL}/{PHONE2}?batch=yes")
    assert obj.notify(body="test") is False


class TestEasySendSMS(TestCase):
    """Verify credentials, request schema, response handling and retries."""

    def setUp(self):
        self.api = Apprise()
        self.assertTrue(self.api.add(URL))
        self.service = self.api[0]
        self.service.throttle = mock.Mock()

    def test_url_round_trip(self):
        self.assertEqual(self.service.apikey, KEY)
        self.assertEqual(self.service.sender, "Alert")
        self.assertEqual(self.service.targets, [PHONE1])
        self.assertNotIn("MockKey", self.service.url(privacy=True))
        other = Apprise()
        self.assertTrue(other.add(self.service.url()))
        self.assertEqual(other[0].apikey, KEY)
        self.assertEqual(other[0].targets, [PHONE1])

    def test_query_and_duplicate_targets(self):
        other = Apprise()
        self.assertTrue(
            other.add(
                "easysendsms://?key=MockKey&from=Alert&to="
                f"%2B{PHONE1},{PHONE1},{PHONE2}"
            )
        )
        self.assertEqual(other[0].targets, [PHONE1, PHONE2])

    def test_yaml_config(self):
        config = AppriseConfig()
        self.assertTrue(
            config.add_config(
                "urls:\n"
                "  - easysendsms://:\n"
                "      key: MockKey\n"
                "      from: Alert\n"
                '      to: "15555550123,15555550124"\n'
            )
        )
        other = Apprise()
        self.assertTrue(other.add(config))
        self.assertEqual(len(other), 1)
        self.assertEqual(other[0].targets, [PHONE1, PHONE2])

    def test_fields_round_trip(self):
        fields = self.service.url_fields()
        other = Apprise()
        self.assertTrue(other.add(fields_to_url(fields)))
        self.assertEqual(other[0].apikey, KEY)
        self.assertEqual(other[0].sender, "Alert")
        self.assertEqual(other[0].targets, [PHONE1])

    def test_invalid_configuration(self):
        for key, sender, targets in (
            ("", "Alert", [PHONE1]),
            ("abc\r\nBad", "Alert", [PHONE1]),
            (KEY, "", [PHONE1]),
            (KEY, "   ", [PHONE1]),
            (KEY, "SenderTooLong", [PHONE1]),
            (KEY, "1" * 16, [PHONE1]),
        ):
            with self.assertRaises(AppriseImproperlyConfigured):
                NotifyEasySendSMS(apikey=key, sender=sender, targets=targets)

    @mock.patch("apprise.plugins.easysendsms.requests.post")
    def test_gsm_request(self, post):
        post.return_value = response()
        self.assertTrue(self.api.notify(body="Alert {EUR} €"))
        post.assert_called_once()
        args, kwargs = post.call_args
        self.assertEqual(args[0], self.service.notify_url)
        self.assertEqual(kwargs["headers"]["apikey"], KEY)
        self.assertEqual(
            loads(kwargs["data"]),
            {
                "from": "Alert",
                "to": PHONE1,
                "text": "Alert {EUR} €",
                "type": "0",
            },
        )
        self.assertTrue(kwargs["verify"])
        self.assertEqual(kwargs["timeout"], self.service.request_timeout)

    @mock.patch("apprise.plugins.easysendsms.requests.post")
    def test_unicode_and_title(self, post):
        post.return_value = response()
        self.assertTrue(self.api.notify(body="تنبيه", title="Server"))
        payload = loads(post.call_args.kwargs["data"])
        self.assertEqual(payload["type"], "1")
        self.assertIn("Server", payload["text"])
        self.assertIn("تنبيه", payload["text"])

    @mock.patch("apprise.plugins.easysendsms.requests.post")
    def test_message_type(self, post):
        post.return_value = response()
        for body, kind in (
            ("Plain text", "0"),
            ("{€} [~] ^|\\", "0"),
            ("ع", "1"),
            ("😀", "1"),
        ):
            with self.subTest(body=body):
                self.assertTrue(self.service.send(body))
                payload = loads(post.call_args.kwargs["data"])
                self.assertEqual(payload["type"], kind)
                self.assertEqual(payload["text"], body)

    def test_invalid_url(self):
        self.assertIsNone(NotifyEasySendSMS.parse_url(None))

    @mock.patch("apprise.plugins.easysendsms.requests.post")
    def test_failure_responses(self, post):
        for status, data in (
            (401, {"error": 4003}),
            (402, {"error": 4015}),
            (500, {"error": 4008}),
            (503, {"error": 4009}),
            (302, ACCEPTED),
            (200, None),
            (200, []),
            (200, {"status": "OK", "messageIds": []}),
            (200, {"status": "OK", "messageIds": ["ERR: 4012"]}),
            (200, {"status": "OK", "messageIds": "OK: A"}),
            (200, {"status": "OK", "messageIds": [None]}),
        ):
            with self.subTest(status=status, data=data):
                post.return_value = response(status, data)
                self.assertFalse(self.api.notify(body="test"))

    @mock.patch("apprise.plugins.easysendsms.requests.post")
    def test_non_json_failure(self, post):
        post.return_value = response()
        post.return_value.content = b"not JSON"
        self.assertFalse(self.api.notify(body="test"))

    @mock.patch("apprise.plugins.easysendsms.requests.post")
    def test_rate_limit_retry_skips_success(self, post):
        other = Apprise()
        self.assertTrue(other.add(URL + "/" + PHONE2 + "?retry=1&wait=0"))
        other[0].throttle = mock.Mock()
        post.side_effect = [response(), response(429, {}), response()]
        self.assertTrue(other.notify(body="test"))
        self.assertEqual(
            [loads(call.kwargs["data"])["to"] for call in post.call_args_list],
            [PHONE1, PHONE2, PHONE2],
        )

    @mock.patch("apprise.plugins.easysendsms.requests.post")
    def test_no_retry_after_ambiguous_failure(self, post):
        other = Apprise()
        self.assertTrue(other.add(URL + "?retry=2&wait=0"))
        other[0].throttle = mock.Mock()
        for failure in (
            response(500, {"error": 4008}),
            response(503, {"error": 4009}),
            requests.ReadTimeout(),
        ):
            with self.subTest(failure=failure):
                post.reset_mock()
                post.side_effect = [failure]
                self.assertFalse(other.notify(body="test"))
                post.assert_called_once()

    @mock.patch("apprise.plugins.easysendsms.requests.post")
    def test_retry_after_connection_failure(self, post):
        other = Apprise()
        self.assertTrue(other.add(URL + "?retry=1&wait=0"))
        for failure in (requests.ConnectionError(), requests.ConnectTimeout()):
            with self.subTest(failure=failure):
                post.reset_mock()
                post.side_effect = [failure, response()]
                self.assertTrue(other.notify(body="test"))
                self.assertEqual(post.call_count, 2)

    @mock.patch("apprise.plugins.easysendsms.requests.post")
    def test_partial_success_is_failure(self, post):
        other = Apprise()
        self.assertTrue(other.add(URL + "/" + PHONE2))
        other[0].throttle = mock.Mock()
        post.side_effect = [response(), response(400, {"error": 4012})]
        self.assertFalse(other.notify(body="test"))
        self.assertEqual(post.call_count, 2)
