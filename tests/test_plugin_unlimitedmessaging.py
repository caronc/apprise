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

# Disable logging for a cleaner testing output
import logging
from unittest import mock

from helpers import AppriseURLTester
import pytest
import requests

from apprise import Apprise, NotifyType
from apprise.exception import AppriseImproperlyConfigured
from apprise.plugins.unlimitedmessaging import NotifyUnlimitedMessaging

logging.disable(logging.CRITICAL)


# Our Testing URLs
apprise_url_tests = (
    (
        "umsg://",
        {
            # No token
            "instance": TypeError,
        },
    ),
    (
        "umsg://{}".format("a" * 10),
        {
            # A token but no target
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "umsg://{}/{}".format("b" * 10, "5" * 2),
        {
            # Only an invalid target, so nobody to notify
            "instance": NotifyUnlimitedMessaging,
            "notify_response": False,
        },
    ),
    (
        "umsg://{}/{}".format("c" * 10, "3" * 11),
        {
            "instance": NotifyUnlimitedMessaging,
            # Our expected url(privacy=True) startswith() response:
            "privacy_url": "umsg://c...c/33333333333",
        },
    ),
    (
        "unlimitedmessaging://{}/user@example.com/{}/abcd".format(
            "d" * 10, "4" * 11
        ),
        {
            # an email, a phone and a garbage entry (dropped)
            "instance": NotifyUnlimitedMessaging,
            "privacy_url": "umsg://d...d/user@example.com/44444444444/abcd",
        },
    ),
    (
        "umsg://acc_123@{}/{}".format("e" * 10, "4" * 11),
        {
            # The sending account given as the user
            "instance": NotifyUnlimitedMessaging,
            "privacy_url": "umsg://acc_123@e...e/44444444444",
        },
    ),
    (
        "umsg://?token={}&to={}&account=acc_9".format("f" * 10, "6" * 11),
        {
            # use get args to acomplish the same thing
            "instance": NotifyUnlimitedMessaging,
        },
    ),
    (
        "umsg://{}/{}".format("g" * 10, "5" * 11),
        {
            "instance": NotifyUnlimitedMessaging,
            # throw a bizarre code forcing us to fail to look it up
            "response": False,
            "requests_response_code": 999,
        },
    ),
    (
        "umsg://{}/{}".format("h" * 10, "5" * 11),
        {
            "instance": NotifyUnlimitedMessaging,
            # Throws a series of i/o exceptions with this flag
            # is set and tests that we gracefully handle them
            "test_requests_exceptions": True,
        },
    ),
)


def test_plugin_unlimitedmessaging_urls():
    """NotifyUnlimitedMessaging() Apprise URLs."""

    # Run our general tests
    AppriseURLTester(tests=apprise_url_tests).run_all()


@mock.patch("requests.post")
def test_plugin_unlimitedmessaging_payloads(mock_post):
    """NotifyUnlimitedMessaging() phone and email payloads."""

    response = requests.Request()
    response.status_code = requests.codes.created
    mock_post.return_value = response

    obj = Apprise.instantiate(
        "umsg://acc_1@ak_token/+15551231234/user@example.com/12"
    )
    assert isinstance(obj, NotifyUnlimitedMessaging)

    # One phone and one email, the short number is dropped
    assert len(obj) == 2

    assert (
        obj.notify(body="body", title="title", notify_type=NotifyType.INFO)
        is True
    )
    assert mock_post.call_count == 2

    details = mock_post.call_args_list[0]
    assert details[0][0] == "https://api.unlimitedmessaging.app/message"
    assert details[1]["headers"]["Authorization"] == "Bearer ak_token"
    assert details[1]["headers"]["X-UM-Client"] == "apprise"
    payload = loads(details[1]["data"])
    assert payload == {
        "recipient": "+15551231234",
        "text": "title\r\nbody",
        "accountId": "acc_1",
    }

    details = mock_post.call_args_list[1]
    payload = loads(details[1]["data"])
    assert payload == {
        "recipient": "user@example.com",
        "text": "body",
        "subject": "title",
        "accountId": "acc_1",
    }

    # Without a title nothing is added, and without an account none is sent
    mock_post.reset_mock()
    obj = Apprise.instantiate("umsg://ak_token/user@example.com/15551231234")
    assert obj.notify(body="only body") is True
    assert loads(mock_post.call_args_list[0][1]["data"]) == {
        "recipient": "user@example.com",
        "text": "only body",
    }
    assert loads(mock_post.call_args_list[1][1]["data"]) == {
        "recipient": "+15551231234",
        "text": "only body",
    }

    # The URL round-trips
    assert obj.url().startswith("umsg://ak_token/user@example.com/15551231234")
    again = Apprise.instantiate(obj.url())
    assert again.targets == obj.targets


@mock.patch("requests.post")
def test_plugin_unlimitedmessaging_invalid_targets_kept(mock_post):
    """Refused targets are kept in the URL and never notified."""

    obj = NotifyUnlimitedMessaging(token="ak_token", targets=["abcd", "123"])
    assert obj.targets == []
    assert obj.notify("body") is False

    again = Apprise.instantiate(obj.url())
    assert again.targets == []
    assert again.notify("body") is False
    assert mock_post.call_count == 0

    # A bad token is refused
    with pytest.raises(AppriseImproperlyConfigured):
        NotifyUnlimitedMessaging(token="  ", targets=["15551231234"])
