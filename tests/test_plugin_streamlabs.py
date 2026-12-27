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
import logging
from unittest import mock

from helpers import AppriseURLTester
import pytest
import requests

import apprise
from apprise.exception import AppriseImproperlyConfigured
from apprise.plugins.streamlabs import NotifyStreamlabs

logging.disable(logging.CRITICAL)

# Our Testing URLs
apprise_url_tests = (
    (
        "strmlabs://",
        {
            # No Access Token specified
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "strmlabs://a_bd_/",
        {
            # invalid Access Token
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "strmlabs://IcIcArukDQtuC1is1X1UdKZjTg118Lag2vScOmso",
        {
            # access token
            "instance": NotifyStreamlabs,
            # Our expected url(privacy=True) startswith() response:
            "privacy_url": "strmlabs://I...o",
        },
    ),
    # Test incorrect currency
    (
        "strmlabs://IcIcArukDQtuC1is1X1UdKZjTg118Lag2vScOmso/?currency=ABCD",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    # Test incorrect donation amounts and alert durations
    *(
        (
            f"strmlabs://IcIcArukDQtuC1is1X1UdKZjTg118Lag2vScOmso/?{value}",
            {
                "instance": AppriseImproperlyConfigured,
            },
        )
        for value in (
            "amount=abc",
            "amount=-5",
            "amount=nan",
            "amount=inf",
            "duration=abc",
            "duration=-1",
            "duration=1.5",
        )
    ),
    # Donations take a decimal amount
    (
        (
            "strmlabs://IcIcArukDQtuC1is1X1UdKZjTg118Lag2vScOmso/"
            "?amount=4.99&call=donations"
        ),
        {
            "instance": NotifyStreamlabs,
        },
    ),
    # Test complete params - donations
    (
        (
            "strmlabs://IcIcArukDQtuC1is1X1UdKZjTg118Lag2vScOmso/"
            "?name=tt&identifier=pyt&amount=20&currency=USD&call=donations"
        ),
        {
            "instance": NotifyStreamlabs,
        },
    ),
    # Test complete params - donations
    (
        (
            "strmlabs://IcIcArukDQtuC1is1X1UdKZjTg118Lag2vScOmso/"
            "?image_href=https://example.org/rms.jpg"
            "&sound_href=https://example.org/rms.mp3"
        ),
        {
            "instance": NotifyStreamlabs,
        },
    ),
    # Test complete params - alerts
    (
        (
            "strmlabs://IcIcArukDQtuC1is1X1UdKZjTg118Lag2vScOmso/"
            "?duration=1000&image_href=&"
            "sound_href=&alert_type=donation&special_text_color=crimson"
        ),
        {
            "instance": NotifyStreamlabs,
        },
    ),
    # Test incorrect call
    (
        (
            "strmlabs://IcIcArukDQtuC1is1X1UdKZjTg118Lag2vScOmso/"
            "?name=tt&identifier=pyt&amount=20&currency=USD&call=rms"
        ),
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    # Test incorrect alert_type
    (
        (
            "strmlabs://IcIcArukDQtuC1is1X1UdKZjTg118Lag2vScOmso/"
            "?name=tt&identifier=pyt&amount=20&currency=USD&alert_type=rms"
        ),
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    # Test incorrect name
    (
        "strmlabs://IcIcArukDQtuC1is1X1UdKZjTg118Lag2vScOmso/?name=t",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "strmlabs://IcIcArukDQtuC1is1X1UdKZjTg118Lag2vScOmso/?call=donations",
        {
            "instance": NotifyStreamlabs,
            # A failure has status set to zero
            # Test without an 'error' flag
            "requests_response_text": {
                "status": 0,
            },
            # throw a bizarre code forcing us to fail to look it up
            "response": False,
            "requests_response_code": 999,
        },
    ),
    (
        "strmlabs://IcIcArukDQtuC1is1X1UdKZjTg118Lag2vScOmso/?call=alerts",
        {
            "instance": NotifyStreamlabs,
            # A failure has status set to zero
            # Test without an 'error' flag
            "requests_response_text": {
                "status": 0,
            },
            # throw a bizarre code forcing us to fail to look it up
            "response": False,
            "requests_response_code": 999,
        },
    ),
    (
        "strmlabs://IcIcArukDQtuC1is1X1UdKZjTg118Lag2vScOmso/?call=alerts",
        {
            "instance": NotifyStreamlabs,
            # Throws a series of i/o exceptions with this flag
            # is set and tests that we gracefully handle them
            "test_requests_exceptions": True,
        },
    ),
    (
        "strmlabs://IcIcArukDQtuC1is1X1UdKZjTg118Lag2vScOmso/?call=donations",
        {
            "instance": NotifyStreamlabs,
            # Throws a series of i/o exceptions with this flag
            # is set and tests that we gracefully handle them
            "test_requests_exceptions": True,
        },
    ),
)


def test_plugin_streamlabs_urls():
    """NotifyStreamlabs() Apprise URLs."""

    # Run our general tests
    AppriseURLTester(tests=apprise_url_tests).run_all()


@mock.patch("requests.post")
def test_plugin_streamlabs_alert_payload(mock_post):
    """NotifyStreamlabs() alert places title and body correctly."""

    mock_post.return_value = mock.Mock()
    mock_post.return_value.status_code = requests.codes.ok

    obj = apprise.Apprise.instantiate(
        "strmlabs://IcIcArukDQtuC1is1X1UdKZjTg118Lag2vScOmso/?call=alerts"
    )
    assert isinstance(obj, NotifyStreamlabs)

    # Title is the heading and the body is the second line
    assert obj.notify(body="the body", title="the title") is True
    data = mock_post.call_args[1]["data"]
    assert data["message"] == "the title"
    assert data["user_message"] == "the body"
    assert "user_massage" not in data

    # Without a title, the body is the heading so it is still shown
    mock_post.reset_mock()
    assert obj.notify(body="the body") is True
    data = mock_post.call_args[1]["data"]
    assert data["message"] == "the body"
    assert data["user_message"] == ""


@mock.patch("requests.post")
def test_plugin_streamlabs_donation_payload(mock_post):
    """NotifyStreamlabs() donation keeps the title in its message."""

    mock_post.return_value = mock.Mock()
    mock_post.return_value.status_code = requests.codes.ok

    obj = apprise.Apprise.instantiate(
        "strmlabs://IcIcArukDQtuC1is1X1UdKZjTg118Lag2vScOmso/?call=donations"
    )
    assert isinstance(obj, NotifyStreamlabs)

    # The title leads the message
    assert obj.notify(body="the body", title="the title") is True
    data = mock_post.call_args[1]["data"]
    assert data["message"] == "the title\r\nthe body"

    # Without a title, only the body is sent
    mock_post.reset_mock()
    assert obj.notify(body="the body") is True
    assert mock_post.call_args[1]["data"]["message"] == "the body"

    # The message stays under 255 characters by default
    mock_post.reset_mock()
    assert obj.notify(body="b" * 255, title="t" * 20) is True
    assert len(mock_post.call_args[1]["data"]["message"]) == 254

    # Splitting keeps every character
    mock_post.reset_mock()
    assert obj.notify(body="b" * 300, overflow="split") is True
    sent = [c[1]["data"]["message"] for c in mock_post.call_args_list]
    assert [len(message) for message in sent] == [254, 46]

    # The URL can choose too
    mock_post.reset_mock()
    obj = apprise.Apprise.instantiate(
        "strmlabs://IcIcArukDQtuC1is1X1UdKZjTg118Lag2vScOmso/"
        "?call=donations&overflow=upstream"
    )
    assert obj.notify(body="b" * 300) is True
    assert mock_post.call_args[1]["data"]["message"] == "b" * 300


@mock.patch("requests.post")
def test_plugin_streamlabs_long_alert_is_kept(mock_post):
    """The donation limit does not shorten an alert."""
    mock_post.return_value = mock.Mock(status_code=requests.codes.ok)
    obj = apprise.Apprise.instantiate(
        "strmlabs://IcIcArukDQtuC1is1X1UdKZjTg118Lag2vScOmso/"
    )
    assert obj.notify(body="b" * 5000, title="the title") is True
    data = mock_post.call_args[1]["data"]
    assert data["message"] == "the title"
    assert data["user_message"] == "b" * 5000


@mock.patch("requests.post")
def test_plugin_streamlabs_preserves_case(mock_post):
    """NotifyStreamlabs() does not change the case of user values."""

    mock_post.return_value = mock.Mock()
    mock_post.return_value.status_code = requests.codes.ok

    obj = apprise.Apprise.instantiate(
        "strmlabs://IcIcArukDQtuC1is1X1UdKZjTg118Lag2vScOmso/?call=donations"
        "&name=Chris&identifier=MyDonor"
    )
    assert isinstance(obj, NotifyStreamlabs)

    assert obj.notify(body="the body") is True
    data = mock_post.call_args[1]["data"]
    assert data["name"] == "Chris"
    assert data["identifier"] == "MyDonor"

    # The case also survives a round trip through url()
    obj = apprise.Apprise.instantiate(obj.url())
    assert isinstance(obj, NotifyStreamlabs)
    assert obj.name == "Chris"
    assert obj.identifier == "MyDonor"

    # URLs are case sensitive
    obj = apprise.Apprise.instantiate(
        "strmlabs://IcIcArukDQtuC1is1X1UdKZjTg118Lag2vScOmso/?call=alerts"
        "&sound_href=https://example.org/Sounds/Alert.mp3"
    )
    assert isinstance(obj, NotifyStreamlabs)

    mock_post.reset_mock()
    assert obj.notify(body="the body") is True
    data = mock_post.call_args[1]["data"]
    assert data["sound_href"] == "https://example.org/Sounds/Alert.mp3"


def test_plugin_streamlabs_alert_type_case():
    """NotifyStreamlabs() accepts alert_type= in any case."""
    obj = apprise.Apprise.instantiate(
        "strmlabs://IcIcArukDQtuC1is1X1UdKZjTg118Lag2vScOmso/"
        "?call=alerts&alert_type=Follow"
    )
    assert isinstance(obj, NotifyStreamlabs)
    assert obj.alert_type == "follow"

    # Surrounding whitespace is accepted too
    obj = NotifyStreamlabs(
        access_token="IcIcArukDQtuC1is1X1UdKZjTg118Lag2vScOmso",
        call="ALERTS",
        alert_type=" HOST ",
    )
    assert obj.alert_type == "host"

    # The normalized value is written back by url()
    obj2 = apprise.Apprise.instantiate(obj.url())
    assert isinstance(obj2, NotifyStreamlabs)
    assert obj2.alert_type == "host"


def test_plugin_streamlabs_alert_type_error():
    """An invalid alert_type= is named in the error, not the call."""
    with pytest.raises(AppriseImproperlyConfigured, match=r"\(bogus\)"):
        NotifyStreamlabs(
            access_token="IcIcArukDQtuC1is1X1UdKZjTg118Lag2vScOmso",
            alert_type="bogus",
        )


def test_plugin_streamlabs_call_case():
    """NotifyStreamlabs() accepts call= in any case."""
    obj = NotifyStreamlabs(
        access_token="IcIcArukDQtuC1is1X1UdKZjTg118Lag2vScOmso",
        call="donations",
    )
    assert obj.call == "DONATIONS"

    # Surrounding whitespace is accepted too
    obj = NotifyStreamlabs(
        access_token="IcIcArukDQtuC1is1X1UdKZjTg118Lag2vScOmso",
        call=" Alerts ",
    )
    assert obj.call == "ALERTS"

    # The normalized value is written back by url()
    obj2 = apprise.Apprise.instantiate(obj.url())
    assert isinstance(obj2, NotifyStreamlabs)
    assert obj2.call == "ALERTS"

    # YAML tokens are passed as-is and override the URL arguments
    config = apprise.AppriseConfig()
    assert config.add_config(
        """
        urls:
          - strmlabs://IcIcArukDQtuC1is1X1UdKZjTg118Lag2vScOmso:
            - call: donations
        """,
        format="yaml",
    )
    servers = config.services()
    assert len(servers) == 1
    assert isinstance(servers[0], NotifyStreamlabs)
    assert servers[0].call == "DONATIONS"

    # Invalid calls are still rejected
    with pytest.raises(AppriseImproperlyConfigured, match=r"\(bogus\)"):
        NotifyStreamlabs(
            access_token="IcIcArukDQtuC1is1X1UdKZjTg118Lag2vScOmso",
            call="bogus",
        )


def test_plugin_streamlabs_amount_and_duration():
    """NotifyStreamlabs() amount= and duration= values."""

    url = "strmlabs://IcIcArukDQtuC1is1X1UdKZjTg118Lag2vScOmso/?call=donations"

    # Defaults
    obj = apprise.Apprise.instantiate(url)
    assert obj.amount == 0
    assert obj.duration == 1000

    # Whole and decimal amounts, and a duration, are kept as numbers
    obj = apprise.Apprise.instantiate(f"{url}&amount=20&duration=2500")
    assert obj.amount == 20
    assert isinstance(obj.amount, int)
    assert obj.duration == 2500
    assert "amount=20&" in obj.url()

    obj = apprise.Apprise.instantiate(f"{url}&amount=4.99")
    assert obj.amount == 4.99
    assert "amount=4.99&" in obj.url()

    # A copy built from url() reads the same values
    obj = apprise.Apprise.instantiate(obj.url())
    assert obj.amount == 4.99
    assert obj.duration == 1000


@pytest.mark.parametrize(
    "kwargs",
    (
        {"duration": float("inf")},
        {"duration": None},
        {"amount": 10**400},
        {"amount": None},
    ),
)
def test_plugin_streamlabs_number_errors(kwargs):
    """Numbers from YAML or Python that cannot be used are refused."""
    with pytest.raises(AppriseImproperlyConfigured):
        NotifyStreamlabs(
            access_token="IcIcArukDQtuC1is1X1UdKZjTg118Lag2vScOmso",
            **kwargs,
        )


@pytest.mark.parametrize("call", ("alerts", "donations"))
@mock.patch("requests.post")
def test_plugin_streamlabs_throttle(mock_post, call):
    """Alerts and donations both wait their turn before being sent."""

    mock_post.return_value = mock.Mock()
    mock_post.return_value.status_code = requests.codes.ok

    obj = apprise.Apprise.instantiate(
        f"strmlabs://IcIcArukDQtuC1is1X1UdKZjTg118Lag2vScOmso/?call={call}"
    )

    # Nothing may be posted until throttle() has been called
    with mock.patch.object(
        obj, "throttle", side_effect=lambda: mock_post.assert_not_called()
    ) as mock_throttle:
        assert obj.send(body="the body") is True

    assert mock_throttle.call_count == 1
    assert mock_post.call_count == 1


@mock.patch("requests.post")
def test_plugin_streamlabs_number_payload(mock_post):
    """The amount and duration are sent to Streamlabs as given."""

    mock_post.return_value = mock.Mock()
    mock_post.return_value.status_code = requests.codes.ok

    url = (
        "strmlabs://IcIcArukDQtuC1is1X1UdKZjTg118Lag2vScOmso/"
        "?amount=4.99&duration=2500"
    )

    # Donations carry the amount
    obj = apprise.Apprise.instantiate(f"{url}&call=donations")
    assert obj.notify(body="the body") is True
    assert mock_post.call_args[1]["data"]["amount"] == 4.99

    # Alerts carry the duration
    mock_post.reset_mock()
    obj = apprise.Apprise.instantiate(f"{url}&call=alerts")
    assert obj.notify(body="the body") is True
    assert mock_post.call_args[1]["data"]["duration"] == 2500
