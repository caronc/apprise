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

"""Tests for the easysendsms integration; no live SMS requests."""

from unittest import TestCase, mock

import requests

from apprise import Apprise, AppriseConfig
from apprise.exception import AppriseImproperlyConfigured
from apprise.fields import fields_to_url
from apprise.plugins.easysendsms import NotifyEasySendSMS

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
    result = mock.Mock(status_code=status)
    result.json.return_value = data
    return result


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
            (KEY, "Alert", []),
            (KEY, "Alert", ["0015555550123"]),
            (KEY, "Alert", [PHONE1, "1234"]),
            (KEY, "Alert", ["abc15555550123"]),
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
            kwargs["json"],
            {
                "from": "Alert",
                "to": PHONE1,
                "text": "Alert {EUR} €",
                "type": "0",
            },
        )
        self.assertTrue(kwargs["verify"])
        self.assertFalse(kwargs["allow_redirects"])
        self.assertEqual(kwargs["timeout"], self.service.request_timeout)

    @mock.patch("apprise.plugins.easysendsms.requests.post")
    def test_unicode_and_title(self, post):
        post.return_value = response()
        self.assertTrue(self.api.notify(body="تنبيه", title="Server"))
        payload = post.call_args.kwargs["json"]
        self.assertEqual(payload["type"], "1")
        self.assertIn("Server", payload["text"])
        self.assertIn("تنبيه", payload["text"])

    def test_encoding_limits(self):
        classify = self.service._message_type
        self.assertEqual(classify("A" * 765), "0")
        self.assertIsNone(classify("A" * 766))
        self.assertEqual(classify("€" * 382), "0")
        self.assertIsNone(classify("€" * 383))
        self.assertEqual(classify("ع" * 335), "1")
        self.assertIsNone(classify("ع" * 336))
        self.assertEqual(classify("😀" * 167), "1")
        self.assertIsNone(classify("😀" * 168))
        self.assertIsNone(classify("  "))
        self.assertIsNone(classify("\ud800"))

    def test_invalid_url(self):
        self.assertIsNone(NotifyEasySendSMS.parse_url("not a url"))

    @mock.patch("apprise.plugins.easysendsms.requests.post")
    def test_oversize_no_request(self, post):
        self.assertFalse(self.service.send("ع" * 336))
        post.assert_not_called()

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
            (200, {"status": "OK", "messageIds": ["OK: "]}),
            (200, {"status": "OK", "messageIds": ["OK: A", "ERR: 4012"]}),
        ):
            with self.subTest(status=status, data=data):
                post.return_value = response(status, data)
                self.assertFalse(self.api.notify(body="test"))

    @mock.patch("apprise.plugins.easysendsms.requests.post")
    def test_non_json_failure(self, post):
        post.return_value = response()
        post.return_value.json.side_effect = ValueError("not JSON")
        self.assertFalse(self.api.notify(body="test"))

    @mock.patch("apprise.plugins.easysendsms.requests.post")
    def test_rate_limit_retry_skips_success(self, post):
        other = Apprise()
        self.assertTrue(other.add(URL + "/" + PHONE2 + "?retry=1&wait=0"))
        other[0].throttle = mock.Mock()
        post.side_effect = [response(), response(429, {}), response()]
        self.assertTrue(other.notify(body="test"))
        self.assertEqual(
            [call.kwargs["json"]["to"] for call in post.call_args_list],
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
            requests.Timeout(),
        ):
            with self.subTest(failure=failure):
                post.reset_mock()
                post.side_effect = [failure]
                self.assertFalse(other.notify(body="test"))
                post.assert_called_once()

    @mock.patch("apprise.plugins.easysendsms.requests.post")
    def test_partial_success_is_failure(self, post):
        other = Apprise()
        self.assertTrue(other.add(URL + "/" + PHONE2))
        other[0].throttle = mock.Mock()
        post.side_effect = [response(), response(400, {"error": 4012})]
        self.assertFalse(other.notify(body="test"))
        self.assertEqual(post.call_count, 2)
